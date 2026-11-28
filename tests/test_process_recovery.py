"""SIGKILL a real director in three production stages; mathematical replies are fixtures."""
from __future__ import annotations

import asyncio
import contextlib
import fcntl
import json
import multiprocessing
import os
import shutil
import signal
import tempfile
import time
import uuid
from pathlib import Path
from unittest.mock import patch

import pytest

from tamps import protocol, workflow
from tamps.computations import run_calculation
from tamps.config import load_config
from tamps.runtime import Context, drive
from tamps.store import Busy, Store, director_lock, tree_hash
from test_backend import SCHEMA, _simulation
from test_workflow import EXAMPLE, VALID, PaperFixture, fixture_value, stub_compile

SECOND_PROOF = VALID + "\nThis pairing uses each interior index exactly once."
CALC = """from fractions import Fraction
from pathlib import Path
import fcntl, time
with open('live.lock', 'w') as locked:
    fcntl.flock(locked, fcntl.LOCK_EX)
    Path('ready').touch()
    deadline = time.monotonic() + 12
    while not Path('release').exists() and time.monotonic() < deadline:
        time.sleep(.02)
    print(sum(Fraction(1, k*(k+1)) for k in range(1, 10)))
"""


class RecoveryFixture(PaperFixture):
    def __init__(self, phase, interrupt):
        super().__init__()
        self.phase = phase
        self.interrupt = interrupt

    async def invoke(self, role, instruction, payload, schema):
        if schema == protocol.CANDIDATE and VALID in payload["accepted"]["main.tex"]:
            response = {**fixture_value(schema), "status": "complete", "derivation": SECOND_PROOF,
                        "edits": [{"path": "main.tex", "before": VALID, "after": SECOND_PROOF}]}
            return response, {"session_id": uuid.uuid4().hex, "tokens": 1, "usage": {}}
        if (self.interrupt and self.phase == "review" and schema == protocol.REVIEW and role == "REVIEW_2"
                and SECOND_PROOF in payload["candidate"]["main.tex"]):
            await asyncio.Event().wait()
        result, receipt = await super().invoke(role, instruction, payload, schema)
        if schema == protocol.PLAN and payload["history"]:
            result.update(action="construct", strategy="Explicitly count the paired interior indices.")
            if self.phase == "compute":
                result["calculations"] = [{"adapter": "python", "code": CALC}]
        return result, receipt


def _director(root, phase, interrupt):
    # Place scratch under a fixture-owned path. The test can observe the genuine
    # tool from outside the sandbox, and release it on a successful restart.
    scratch = root / "test-temp"
    scratch.mkdir(exist_ok=True)
    tempfile.tempdir = str(scratch)
    ordinary_write = Path.write_bytes

    def stage_write(path, data):
        written = ordinary_write(path, data)
        if interrupt and phase == "edit" and path.name == "main.tex" and SECOND_PROOF.encode() in data:
            (root / "partial-edit").write_text(str(path))
            signal.pause()
        return written

    with patch.object(workflow, "compile_project", stub_compile), patch.object(Path, "write_bytes", stage_write):
        result = asyncio.run(drive(root, resume=not interrupt, backend=RecoveryFixture(phase, interrupt),
                                   preflight=False))
    if result["status"] != "BUDGET_EXHAUSTED":
        raise RuntimeError(f"Unexpected test director disposition: {result.get('report')}")


def _wait(predicate, process, seconds=20):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        if value := predicate():
            return value
        if not process.is_alive():
            pytest.fail(f"Fault target exited before the selected stage ({process.exitcode})")
        time.sleep(.02)
    pytest.fail("Director did not enter the selected stage before the timeout")


def _release_replays(root):
    for ready in (root / "test-temp").glob("tamps-calc-*/ready"):
        try:
            (ready.parent / "release").touch()
        except FileNotFoundError:
            pass  # The previous tool completed between glob and touch.


def _unlocked(path):
    with path.open("rb") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        return True


@pytest.mark.parametrize("phase", ["compute", "edit", "review"])
def test_real_director_death_during_second_cycle(tmp_path, phase):
    if phase == "compute":
        probe = run_calculation({"adapter":"python","code":"print(1)"}, tmp_path/"tool-probe")
        if probe["runtime_error"] and ("sandbox_apply: Operation not permitted" in probe["error"]
                                        or "bwrap" in probe["error"]):
            pytest.skip("Requires a functioning OS tool sandbox")
        assert probe["ok"], probe["error"]
    root = tmp_path/"project"
    original = root/"original"
    original.mkdir(parents=True)
    shutil.copyfile(EXAMPLE, original/"main.tex")
    (root/"tamps.yaml").write_text("convergence: {max_cycles: 2}\n")
    prefix = "iterations/cycle_0002"
    attempt = prefix + "/attempt_1"
    key = {"compute": prefix+"/computations/initial/0", "edit": attempt+"/edit", "review": attempt+"/review-2"}[phase]
    with contextlib.closing(Store(root, create=True)) as store:
        store.initialize("main.tex")
        workers = multiprocessing.get_context("spawn")
        crash = workers.Process(target=_director, args=(root, phase, True))
        crash.start()
        calc_lock = None
        try:
            def ready():
                if phase == "compute":
                    return next((root/"test-temp").glob("tamps-calc-*/ready"), None)
                if phase == "edit":
                    return (root/"partial-edit").exists()
                rows = dict(store.db.execute("SELECT key,state FROM tasks WHERE key LIKE ?", (attempt+"/review-%",)))
                return rows == {attempt+"/review-1":"done", attempt+"/review-2":"running"}

            marker = _wait(ready, crash)
            if phase == "compute":
                calc_lock = marker.parent/"live.lock"
                assert not _unlocked(calc_lock)
            if phase == "edit":
                private_stage = Path((root/"partial-edit").read_text())
                assert SECOND_PROOF in private_stage.read_text()
                assert not (root/attempt/"source").exists()
            previous = store.db.execute("SELECT path,digest FROM versions WHERE version=1").fetchone()
            assert tree_hash(root/previous["path"]) == previous["digest"]
            assert store.meta["version"] == 1
            stale = store.db.execute("SELECT generation FROM tasks WHERE key=?", (key,)).fetchone()[0]
            with pytest.raises(Busy), director_lock(root):
                pass
            crash.kill()
            crash.join(5)
            assert crash.exitcode == -signal.SIGKILL
            if calc_lock:
                # A surviving orphan would hold its lock for a further 12 seconds.
                until = time.monotonic() + 3
                while not _unlocked(calc_lock) and time.monotonic() < until:
                    time.sleep(.02)
                assert _unlocked(calc_lock), "Sandboxed computation outlived its killed director"
        finally:
            if crash.is_alive():
                crash.kill()
                crash.join()
            crash.close()
            _release_replays(root)

        recovery = workers.Process(target=_director, args=(root, phase, False))
        recovery.start()
        try:
            until = time.monotonic() + 20
            while recovery.is_alive() and time.monotonic() < until:
                if phase == "compute":
                    _release_replays(root)
                recovery.join(.03)
            assert recovery.exitcode == 0
        finally:
            if recovery.is_alive():
                recovery.kill()
                recovery.join()
            recovery.close()
        store.check_integrity()
        assert tree_hash(root/previous["path"]) == previous["digest"]
        assert (root/"original/main.tex").read_bytes() == EXAMPLE.read_bytes()
        assert store.meta["status"] == "BUDGET_EXHAUSTED" and store.meta["version"] == 2
        assert store.db.execute("SELECT count(*) FROM cycles").fetchone()[0] == 2
        rows = store.db.execute("SELECT id,ended FROM attempts WHERE key=?", (key,)).fetchall()
        assert len(rows) == 2 and all(row["ended"] for row in rows)
        winning = store.db.execute("SELECT generation FROM tasks WHERE key=? AND state='done'", (key,)).fetchone()[0]
        assert stale != winning
        if phase == "edit":
            assert not (root/attempt/".tamps-assembly").exists()
        if phase == "review":
            assert store.db.execute("SELECT count(*) FROM attempts WHERE key=?", (attempt+"/review-1",)).fetchone()[0] == 1
        if phase == "compute":
            outputs = [json.loads(file.read_text())["result"] for file in (root/prefix).rglob("receipt.json")]
            assert outputs == ["9/10", "9/10"]


def test_retry_after_native_transport_timeout(tmp_path):
    # The simulated stdio peer intentionally hangs after its first turn starts.
    # The production backend times out and reaps it; the retry uses a new peer.
    (tmp_path/"original").mkdir()
    (tmp_path/"original/main.tex").write_text("public fixture")
    with contextlib.closing(Store(tmp_path, create=True)) as store:
        store.initialize("main.tex")
        store.start(False)
        cfg = load_config()
        cfg["runtime"]["retries"] = 1
        first_peer = _simulation(tmp_path, "wait", timeout=.7)

        class Transient:
            calls = 0

            async def invoke(self, *args):
                self.calls += 1
                if self.calls == 1:
                    return await first_peer.invoke(*args)
                with pytest.raises(ProcessLookupError):
                    os.kill(int((tmp_path/"pid").read_text()), 0)
                return await _simulation(tmp_path, "good").invoke(*args)

        ctx = Context(store, cfg, Transient())
        value = asyncio.run(ctx.call("retry", "A", "Compute the answer",
                                     {"data":"model supplied manuscript data"}, SCHEMA))
        assert value == {"answer": 43}
        attempts = store.db.execute("SELECT receipt,tokens FROM attempts ORDER BY started").fetchall()
        assert len(attempts) == 2 and attempts[1]["tokens"] == 123
        assert json.loads(attempts[0]["receipt"])["provider"]["status"] == "incomplete"
