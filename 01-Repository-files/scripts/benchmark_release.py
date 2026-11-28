#!/usr/bin/env python3
"""Run a public paper from byte-verified Git sources and preserve the exact research evidence."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import sqlite3
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def verify_tree(revision: str, directory: Path) -> int:
    entries = git("ls-tree", "-r", "-z", revision).split(b"\0")
    expected = set()
    for record in filter(None, entries):
        head, name = record.split(b"\t", 1)
        mode, kind, fingerprint = head.split()
        if mode not in (b"100644", b"100755") or kind != b"blob":
            raise ValueError("Only regular, tracked files are supported in the release archive")
        path = directory / name.decode()
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Missing regular release file {name!r}")
        raw = path.read_bytes()
        blob = b"blob " + str(len(raw)).encode() + b"\0" + raw
        algorithm = "sha1" if len(fingerprint) == 40 else "sha256"
        if hashlib.new(algorithm, blob).hexdigest().encode() != fingerprint:
            raise ValueError(f"Release file differs from Git: {name!r}")
        expected.add(path)
    actual = {p for p in directory.rglob("*") if p.is_file() or p.is_symlink()}
    if actual != expected:
        raise ValueError("Extracted source contains unexpected paths")
    return len(expected)


# Select exactly the archived package even when another TAMPS is installed.
LAUNCH = """
import json, os, sys
from pathlib import Path
src = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(src))
import tamps
from tamps.cli import main
assert Path(tamps.__file__).resolve() == src / "tamps/__init__.py"
Path(os.environ["TAMPS_ATTESTATION"]).write_text(json.dumps(
    {"software_version": tamps.__version__, "entry_module": "src/tamps/cli.py",
     "isolated_interpreter": bool(sys.flags.isolated), "bytecode_writes_disabled": sys.dont_write_bytecode}))
raise SystemExit(main(sys.argv[2:]))
"""


def write(path, data):
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", required=True, help="Local Git commit or tag")
    parser.add_argument("--output", required=True, type=Path, help="New directory for private evidence")
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--paper", type=Path, help="Single-file public benchmark; defaults to tagged heat-grid")
    parser.add_argument("--resume", action="store_true", help="Recover this exact source/configuration run")
    args = parser.parse_args()
    commit = git("rev-parse", "--verify", "--end-of-options", f"{args.revision}^{{commit}}").decode().strip()
    output = args.output.resolve()
    if output == ROOT or ROOT in output.parents:
        parser.error("Store research evidence outside the source repository")
    output.mkdir(mode=0o700, parents=True, exist_ok=args.resume)
    source, provenance = output / "source", output / "provenance.json"
    if not args.resume:
        archive = output / "git-source.zip"
        subprocess.run(["git", "archive", "--format=zip", "-o", str(archive), commit], cwd=ROOT, check=True)
        with zipfile.ZipFile(archive) as bundle:
            bundle.extractall(source)
    verified = verify_tree(commit, source)
    paper = args.paper.resolve() if args.paper else source / "examples/heat-grid/main.tex"
    config = args.config.read_bytes()
    record = {
        "commit": commit, "git_tree": git("rev-parse", f"{commit}^{{tree}}").decode().strip(),
        "tracked_files_verified": verified, "entry_sha256": hashlib.sha256(paper.read_bytes()).hexdigest(),
        "config_sha256": hashlib.sha256(config).hexdigest(),
        "source_archive_sha256": hashlib.sha256((output/"git-source.zip").read_bytes()).hexdigest(),
        "platform": platform.system(), "architecture": platform.machine(), "python": platform.python_version(),
    }
    settings = output/"tamps.yaml"
    if args.resume:
        prior = json.loads(provenance.read_text())
        if any(prior.get(key) != value for key, value in record.items()) or settings.read_bytes() != config:
            parser.error("Resume requires the original commit, Python, benchmark and configuration")
    else:
        settings.write_bytes(config)
        write(provenance, record)
    env = {**os.environ, "TAMPS_HOME":str(output/"projects"), "TAMPS_ATTESTATION":str(output/"import.json")}
    project = output/"projects/heat-grid"
    if args.resume and (project/"state.sqlite").is_file():
        command = ["resume", str(project)]
    else:
        command = ["run", str(paper), "--config", str(settings), "--name", "heat-grid"]
    with (output/"console.jsonl").open("ab") as log:
        proc = subprocess.run([sys.executable, "-IB", "-c", LAUNCH, str(source/"src"), *command],
                              cwd=output, env=env, stdout=log, stderr=log)
    record["tracked_files_verified_after"] = verify_tree(commit, source)
    record.update(json.loads((output/"import.json").read_text()))
    record["cli_exit"] = proc.returncode
    if (project/"state.sqlite").is_file():
        with sqlite3.connect(f"{(project/'state.sqlite').as_uri()}?mode=ro", uri=True) as db:
            state = json.loads(db.execute("SELECT body FROM meta WHERE id=1").fetchone()[0])
            record["disposition"] = state["status"]
            record["accepted_version"] = state["version"]
    write(provenance, record)
    print(json.dumps(record, indent=2))
    return proc.returncode


if __name__ == "__main__":
    sys.exit(main())
