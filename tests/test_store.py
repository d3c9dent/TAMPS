import asyncio
import contextlib
import json
import sqlite3
import uuid
from pathlib import Path

import pytest

from tamps.config import load_config
from tamps.project import comparison, export, initialize
from tamps.runtime import Context, drive
from tamps.store import Busy, Interrupted, Store, director_lock, restore

SCHEMA = {"type":"object", "properties":{"ok":{"type":"boolean"}}, "required":["ok"]}


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("TAMPS_HOME", str(tmp_path / "projects"))
    entry = tmp_path / "paper.tex"
    entry.write_text(r"\documentclass{article}\begin{document}An example.\end{document}")
    return initialize(entry)


class CountBackend:
    def __init__(self):
        self.calls = 0

    async def invoke(self, role, instructions, data, schema):
        self.calls += 1
        return {"ok":True}, {"session_id":uuid.uuid4().hex, "tokens":3,
                             "usage":{"input_tokens":2, "output_tokens":1}, "test_fixture":True}


def test_duplicate_director(project):
    with director_lock(project), pytest.raises(Busy), director_lock(project):
        pass


def test_fence_rejects_stale_response(project):
    with contextlib.closing(Store(project)) as store:
        store.start(False)
        stale, _ = store.take("task", "fp", "A")
        current, _ = store.take("task", "fp", "A")
        with pytest.raises(RuntimeError, match="Stale response"):
            store.complete("task", stale, {}, {})
        store.complete("task", current, {"math":5}, {"session_id":"fixture-A"})
        assert store.take("task", "fp", "A") == (None, {"math":5})


def test_crash_reuse_and_rollback(project, tmp_path):
    backend = CountBackend()
    with contextlib.closing(Store(project)) as store:
        store.start(False)
        ctx = Context(store,load_config(),backend)
        args = ("cycle-1/A","A","Investigate",{"proof":"given"},SCHEMA)
        assert asyncio.run(ctx.call(*args))["ok"]
        store.take("orphan","fixed","C")
    with contextlib.closing(Store(project)) as store:
        store.start(True)
        ctx = Context(store,load_config(),backend)
        assert asyncio.run(ctx.call(*args)) == {"ok":True}
        assert backend.calls == 1
        assert store.db.execute("select state from tasks where key='orphan'").fetchone()[0] == "abandoned"
        with pytest.raises(RuntimeError, match="Inputs changed"):
            asyncio.run(ctx.call("cycle-1/A","A","Other task",{},SCHEMA))
        candidate = tmp_path / "candidate"
        candidate.mkdir()
        (candidate/"paper.tex").write_text("A revised and independently reviewed proof.")
        assert ctx.commit("accepted-task",candidate,{"reason":"one identity"}) == 1
        assert ctx.commit("accepted-task",candidate,{"reason":"one identity"}) == 1
        store.control("PAUSED")
        with pytest.raises(Interrupted):
            ctx.commit("rejected-task",candidate,{})
        assert (ctx.accepted/"paper.tex").read_text().startswith("A revised")
        assert (project/"original/paper.tex").read_text().startswith(r"\documentclass")


def test_replay_session_is_rejected(project):
    with contextlib.closing(Store(project)) as store:
        store.start(False)
        a, _ = store.take("a", "a", "A")
        b, _ = store.take("b", "b", "B")
        store.complete("a", a, {}, {"session_id":"same-thread"})
        with pytest.raises(sqlite3.IntegrityError):
            store.complete("b", b, {}, {"session_id":"same-thread"})
        assert store.db.execute("SELECT state FROM tasks WHERE key='b'").fetchone()[0] == "running"


def test_pause_resume_and_stop(project):
    with contextlib.closing(Store(project)) as db:
        db.start(False)
        handle, _ = db.take("task", "x", "A")
        db.control("PAUSED")
        with pytest.raises(Interrupted):
            db.complete("task",handle,{}, {})
        db.start(True)
        assert db.meta["control"] is None
        db.control("STOPPED_BY_USER")
        with pytest.raises(ValueError,match="already"):
            db.start(True)


def test_checkpoint_restore_and_export(project,tmp_path):
    with contextlib.closing(Store(project)) as db:
        db.start(False)
        ctx = Context(db,load_config(), CountBackend())
        ctx.finish_cycle(1,False,{"obstructions":["missing estimate"]})
        ctx.end("BLOCKED_MATHEMATICS",{"reason":"Individual route incomplete"})
        db.mark(decision="Later state")
    restore(project)
    with contextlib.closing(Store(project)) as db:
        assert db.meta["status"] == "PAUSED"
        assert comparison(db,0,0)["from"] == 0
    out = export(project,tmp_path/"export")
    assert (out/"source/paper.tex").is_file()
    assert json.loads((out/"research-history.json").read_text())[0]["cycle"] == 1
    assert "PAUSED" in (out/"REPORT.md").read_text()
    with pytest.raises(ValueError,match="already exists"):
        export(project,out)


def test_hash_tampering_detected(project):
    (project/"original/paper.tex").write_text("changed")
    with contextlib.closing(Store(project)) as db, pytest.raises(RuntimeError, match="integrity"):
        db.check_integrity()


def test_limits_and_control_during_inflight_calls(project):
    (project/"tamps.yaml").write_text("resources: {max_tokens: 3}")
    async def run(ctx):
        await ctx.call("x","A","Check",{},SCHEMA)
        pytest.fail("Token limit did not stop the director")
    result = asyncio.run(drive(project, backend=CountBackend(), protocol=run, preflight=False))
    assert result["status"] == "BUDGET_EXHAUSTED"
    assert result["usage"]["tokens"] == 3


def test_cancel_runner_and_resume(project):
    async def scenario():
        event = asyncio.Event()
        async def job(ctx):
            async def slow():
                event.set()
                await asyncio.sleep(10)
            await slow()
        task = asyncio.create_task(drive(project, backend=CountBackend(), protocol=job, preflight=False))
        await event.wait()
        with contextlib.closing(Store(project)) as db:
            db.control("PAUSED")
        result = await asyncio.wait_for(task,2)
        assert result["status"] == "PAUSED"

        async def finish(ctx):
            ctx.end("BLOCKED_MATHEMATICS",{"reason":"endpoint invalid"})
        result = await drive(project, resume=True, backend=CountBackend(), protocol=finish, preflight=False)
        assert result["status"] == "BLOCKED_MATHEMATICS"
    asyncio.run(scenario())


def test_cancel_call_records_observed_usage_once(project):
    async def scenario(db):
        observed = asyncio.Event()
        exited = asyncio.Event()

        class PartialBackend:
            calls = 0

            async def invoke(self, role, instructions, data, schema):
                self.calls += 1
                receipt = {"session_id": "partial-test-session", "tokens": 13,
                           "usage": {"input_tokens": 10, "output_tokens": 3}}
                observed.set()
                try:
                    await asyncio.Future()
                except asyncio.CancelledError as exc:
                    receipt["status"] = "incomplete"
                    setattr(exc, "receipt", receipt)
                    raise
                finally:
                    exited.set()

        cfg = load_config()
        cfg["runtime"].update(retries=2, input_usd_per_million=2, output_usd_per_million=4)
        backend = PartialBackend()
        ctx = Context(db, cfg, backend)
        call = asyncio.create_task(ctx.call("cancelled", "A", "Check", {}, SCHEMA))
        await asyncio.wait_for(observed.wait(), 3)
        call.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(call, 3)
        assert call.cancelled() and exited.is_set()
        assert backend.calls == 1 and not ctx.pending

    with contextlib.closing(Store(project)) as db:
        db.start(False)
        asyncio.run(scenario(db))
    with contextlib.closing(Store(project)) as db:
        state = db.db.execute("SELECT state FROM tasks WHERE key='cancelled'").fetchone()[0]
        assert state == "failed"
        attempts = db.db.execute("SELECT receipt,tokens,cost FROM attempts WHERE key='cancelled'").fetchall()
        assert len(attempts) == 1
        row = attempts[0]
        receipt = json.loads(row["receipt"])["provider"]
        assert receipt["session_id"] == "partial-test-session" and receipt["status"] == "incomplete"
        assert row["tokens"] == receipt["tokens"] == 13
        assert row["cost"] == pytest.approx(32 / 1_000_000)
        usage = db.status()["usage"]
        assert usage["tokens"] == 13 and usage["estimated_usd"] == pytest.approx(row["cost"])


@pytest.mark.parametrize("text",[
    "research: {discussion_agents: 1}", "verification: {require_proof_review: false}",
    "project: {typo: x}", "resources: {max_cost: 2}", "convergence: {stagnation_cycles: true}",
    "runtime: {retries: -2}", "models: {A: {model: 2}}", "security: {allow_shell_escape: true}",
    "tools: {allowed_adapters: [shell]}", "research: {discussion_rounds: 3.0}",
    "literature: {policy: sometimes}",
])
def test_invalid_config(tmp_path,text):
    path = tmp_path/"tamps.yaml"
    path.write_text(text)
    with pytest.raises(ValueError):
        load_config(path)


def test_packaged_config_matches_repo():
    from tamps.config import template
    assert template() == (Path(__file__).resolve().parents[1]/"configs/tamps.yaml").read_text()


def test_changed_reviewed_tree_rejected(project, tmp_path):
    with contextlib.closing(Store(project)) as store:
        store.start(False)
        tree = tmp_path/"candidate"
        tree.mkdir()
        (tree/"paper.tex").write_text("unreviewed")
        with pytest.raises(RuntimeError,match="after independent review"):
            store.accept("bad",tree,{"candidate_sha256":"old"})
        assert store.meta["version"] == 0


def test_os_process_crash_does_not_lose_completed_acceptance(project):
    import os
    import subprocess
    import sys
    env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1]/"src"))
    code = """
import os, sys
from pathlib import Path
from tamps.store import Store, director_lock
root = Path(sys.argv[1])
with director_lock(root):
    store = Store(root)
    store.start(False)
    tree = root/'candidates'/'built'
    tree.mkdir()
    (tree/'paper.tex').write_text('durable candidate')
    store.accept('cycle-1',tree,{'rationale':'checked'})
    os._exit(42)
"""
    assert subprocess.run([sys.executable,"-c",code,str(project)],env=env).returncode == 42
    with director_lock(project), contextlib.closing(Store(project)) as db:
        db.start(True)
        db.check_integrity()
        assert db.meta["version"] == 1
        assert db.accept("cycle-1",project/"candidates/built",{"rationale":"checked"}) == 1


def test_restore_valid_checkpoint_over_corrupt_database(project):
    (project/"state.sqlite").write_bytes(b"corrupt database")
    restore(project)
    with contextlib.closing(Store(project)) as db:
        assert db.meta["status"] == "PAUSED"
        db.check_integrity()
    assert next(project.glob("checkpoints/before-restore-*/state.sqlite")).read_bytes() == b"corrupt database"


def test_export_detects_modified_compiled_pdf(project,tmp_path):
    import hashlib
    with contextlib.closing(Store(project)) as db:
        db.start(False)
        attempt, _ = db.take("baseline/compile","fp","TOOL")
        db.complete("baseline/compile",attempt,{"ok":True,"sha256":hashlib.sha256(b"reviewed").hexdigest()},{})
    (project/"baseline-build").mkdir()
    (project/"baseline-build/manuscript.pdf").write_bytes(b"changed")
    with pytest.raises(ValueError,match="PDF integrity"):
        export(project,tmp_path/"export")
    assert not (tmp_path/"export").exists()


def test_additional_reviewer_has_independent_model_settings(tmp_path):
    cfg = tmp_path/"tamps.yaml"
    cfg.write_text("verification: {independent_reviewers: 3}\nmodels: {REVIEW_3: {model: custom-reviewer, reasoning: max}}")
    assert load_config(cfg)["models"]["REVIEW_3"]["model"] == "custom-reviewer"


def test_unpriced_calls_remain_unpriced_until_rates_are_supplied(project):
    with contextlib.closing(Store(project)) as db:
        db.start(False)
        ctx = Context(db,load_config(),CountBackend())
        asyncio.run(ctx.call("paid","A","Check",{},SCHEMA))
        assert db.status()["usage"]["estimated_usd"] is None
        cfg = load_config()
        cfg["runtime"].update(input_usd_per_million=1,output_usd_per_million=2)
        Context(db,cfg,CountBackend())
        assert db.status()["usage"]["estimated_usd"] == 0.000004
