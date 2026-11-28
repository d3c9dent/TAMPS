"""Audit-only fixtures. No model or compiler actually ran for these tests."""

import contextlib
import hashlib
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

from tamps.store import Store

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/audit_run.py"
spec = importlib.util.spec_from_file_location("tamps_run_audit", SCRIPT)
assert spec and spec.loader
audit_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit_module)


def fixture_project(root):
    original = root / "original"
    original.mkdir()
    (original / "private-title.tex").write_text("Secret unpublished result")
    with contextlib.closing(Store(root, create=True)) as db:
        db.initialize("private-title.tex")
        db.start(False)
        pdf = root / "baseline-build" / "manuscript.pdf"
        pdf.parent.mkdir()
        pdf.write_bytes(b"%PDF-test-fixture")
        generation, _ = db.take("baseline/compile", "fixture", "TOOL")
        db.complete("baseline/compile", generation, {"ok": True, "sha256": hashlib.sha256(pdf.read_bytes()).hexdigest()},
                    {"kind": "test fixture"})
        db.mark(status="PAUSED")
    return pdf


def test_audit_is_read_only_and_summary_is_private(tmp_path):
    fixture_project(tmp_path)
    before = sorted((p.relative_to(tmp_path), p.stat().st_mtime_ns) for p in tmp_path.rglob("*"))
    completed = subprocess.run([sys.executable, str(SCRIPT), str(tmp_path), "--require-e2e"],
                               capture_output=True, text=True, check=False)
    assert completed.returncode == 2
    report = json.loads(completed.stdout)
    assert report["completed_native_invocations"] == 0 and not report["end_to_end_demonstrated"]
    assert report["accepted_versions"][0]["pdf_sha256"]
    assert "Secret" not in completed.stdout and "private-title" not in completed.stdout
    assert str(tmp_path) not in completed.stdout
    assert before == sorted((p.relative_to(tmp_path), p.stat().st_mtime_ns) for p in tmp_path.rglob("*"))


@pytest.mark.parametrize("path", ["original/private-title.tex", "baseline-build/manuscript.pdf"])
def test_audit_rejects_modified_artifact(tmp_path, path):
    fixture_project(tmp_path)
    (tmp_path / path).write_text("modified")
    with pytest.raises(audit_module.AuditFailure, match="fingerprint differs"):
        audit_module.audit(tmp_path)
