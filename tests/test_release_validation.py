"""The release record binds the files actually executed, including untracked additions."""
import importlib.util
import json
import sqlite3
import subprocess
import zipfile
from pathlib import Path

import pytest


def script(name):
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location(name, root / f"scripts/{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_exact_source_verification(tmp_path, monkeypatch):
    tool = script("benchmark_release")
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    (repo/"paper.tex").write_text("public test")
    subprocess.run(["git","add","paper.tex"],cwd=repo,check=True)
    subprocess.run(["git","-c","user.name=TAMPS","-c","user.email=tamps@example.invalid",
                    "commit","-qm","fixture"],cwd=repo,check=True)
    monkeypatch.setattr(tool, "ROOT", repo)
    archive = tmp_path/"tree.zip"
    subprocess.run(["git","archive","--format=zip","-o",str(archive),"HEAD"],cwd=repo,check=True)
    source = tmp_path/"extracted"
    with zipfile.ZipFile(archive) as bundle:
        bundle.extractall(source)
    assert tool.verify_tree("HEAD",source) == 1
    (source/"extra.py").write_text("# untracked")
    with pytest.raises(ValueError,match="unexpected"):
        tool.verify_tree("HEAD",source)
    (source/"paper.tex").write_text("changed")
    with pytest.raises(ValueError,match="differs"):
        tool.verify_tree("HEAD",source)


def test_usage_reconciles_partial_receipts_and_byte_counts(tmp_path):
    import hashlib
    tool = script("measure_run")
    payload = {"accepted":{"main.tex":"For all x, x = x."}}
    journal = tmp_path/"logs/invocations/abc"
    journal.mkdir(parents=True)
    (journal/"request.json").write_text(json.dumps({"data":payload}))
    receipt = {"status":"completed","provider":"openai","model":"example","reasoning":"low",
               "payload_sha256":hashlib.sha256(tool.wire(payload)).hexdigest(),
               "usage":{"input_tokens":90,"output_tokens":10,"cached_input_tokens":30}}
    with sqlite3.connect(tmp_path/"state.sqlite") as db:
        db.executescript("CREATE TABLE attempts(id,key,role,receipt,tokens,started); "
                         "CREATE TABLE meta(id,body); CREATE TABLE cycles(cycle);")
        db.execute("INSERT INTO meta VALUES(1,?)",(json.dumps({"status":"PAUSED","version":0}),))
        db.execute("INSERT INTO attempts VALUES('abc','iterations/cycle_0001/r1/A','A',?,100,1)",(json.dumps(receipt),))
        db.execute("INSERT INTO attempts VALUES('def','iterations/cycle_0001/r1/B','B',?,8,2)",
                   (json.dumps({"provider":{"status":"incomplete","usage":{"input_tokens":8}}}),))
    data = tool.measure(tmp_path)
    assert data["totals"]["reported_tokens"] == 108
    assert data["totals"]["cached_input_tokens"] == 30
    assert data["totals"]["hashed_initial_payload_bytes"] == len(tool.wire(payload))
    assert data["reported_tokens_from_incomplete_attempts"] == 8
    assert "For all x" not in json.dumps(data)
