"""Native protocol validation with a simulated stdio peer and no account access."""

import asyncio
import json
import os
import sys
import textwrap
from pathlib import Path

import pytest

from tamps.backend import BackendError, NativeBackend, _attest, _client_env, cancellation_receipt, health, preflight_models


SCHEMA = {
    "type": "object", "properties": {"answer": {"type": "integer"}},
    "required": ["answer"], "additionalProperties": False,
}
SESSION = {
    "thread": {"id": "s", "ephemeral": True, "environments": []},
    "runtimeWorkspaceRoots": [], "instructionSources": [], "model": "configured-model",
    "reasoningEffort": "medium", "sandbox": {"type": "readOnly", "networkAccess": False},
    "approvalPolicy": "never", "modelProvider": "openai",
}


@pytest.mark.parametrize("changed,reason", [
    ({"model": "unselected-model"}, "negotiated model"),
    ({"reasoningEffort": "low"}, "reasoning effort"),
    ({"runtimeWorkspaceRoots": ["/tmp"]}, "isolated"),
    ({"approvalPolicy": "on-request"}, "isolated"),
    ({"sandbox": {"type": "readOnly", "networkAccess": True}}, "isolated"),
    ({"instructionSources": ["project instructions"]}, "isolated"),
    ({"thread": {"id": "s", "parentThreadId": "other", "environments": [], "ephemeral": True}}, "isolated"),
    ({"thread": {"id": "s", "ephemeral": False}}, "isolated"),
])
def test_attested_controls(changed, reason):
    with pytest.raises(BackendError, match=reason):
        _attest({**SESSION, **changed}, "configured-model", "medium")


def _simulation(tmp: Path, mode: str, timeout=3):
    # The simulation is an ordinary executable so cancellation, stdio framing
    # and timeouts exercise the production process lifecycle.
    path = tmp / "fake-codex"
    script = textwrap.dedent("""
        import os, sys, json, time
        from pathlib import Path

        def send(record):
            print(json.dumps(record), flush=True)

        for line in sys.stdin:
            f = json.loads(line)
            method, params = f['method'], f['params']
            if method == 'initialize':
                reply = {}
            elif method == 'thread/start':
                assert params['allowProviderModelFallback'] is False
                assert params['approvalPolicy'] == 'never' and params['environments'] == []
                assert params['sandbox'] == 'read-only' and params['dynamicTools'] == []
                assert 'model supplied manuscript data' not in params['developerInstructions']
                reply = SESSION
            elif method == 'mcpServerStatus/list':
                reply = {'data': [{'name': 'test', 'runtimeStatus': 'connected' if MODE == 'connected' else 'disabled', 'tools': {'shell': {}} if MODE == 'tools' else {}}]}
            elif method == 'turn/start':
                assert json.loads(params['input'][0]['text'])['data'] == 'model supplied manuscript data'
                assert params['environments'] == []
                if MODE == 'wait':
                    Path(PID_FILE).write_text(str(os.getpid()))
                    time.sleep(60)
                reply = {'turn': {'id': 't'}}
            else:
                sys.exit(7)
            send({'id': f['id'], 'result': reply})
            if method == 'turn/start':
                if MODE == 'reroute':
                    send({'method': 'model/rerouted', 'params': {'threadId': 's', 'turnId': 't'}})
                kind = 'commandExecution' if MODE == 'tool-item' else 'agentMessage'
                answer = '{"answer":"fake"}' if MODE == 'bad' else '{"answer":43}'
                send({'method': 'item/completed', 'params': {'item': {'type': kind, 'text': answer}}})
                if MODE != 'no-usage':
                    send({'method':'thread/tokenUsage/updated','params':{'tokenUsage':{'total':{
                        'totalTokens': 123, 'inputTokens': 114, 'outputTokens': 9,
                        'cachedInputTokens': 44, 'reasoningOutputTokens': 5}}}})
                send({'method': 'turn/completed', 'params': {'turn': {'id': 't', 'status': 'completed'}}})
    """)
    path.write_text(
        f"#!{sys.executable}\nSESSION = {SESSION!r}\nMODE = {mode!r}\nPID_FILE = {str(tmp/'pid')!r}\n" + script
    )
    path.chmod(0o700)
    return NativeBackend({"runtime": {"codex_executable": str(path), "agent_timeout_seconds": timeout},
                          "models": {"A": {"model": "configured-model", "reasoning": "medium"}}})


def _invoke(backend):
    return backend.invoke("A", "Compute the answer", {"data": "model supplied manuscript data"}, SCHEMA)


def test_structured_answer_and_usage(tmp_path):
    response, receipt = asyncio.run(_invoke(_simulation(tmp_path, "good")))
    assert response == {"answer": 43}
    assert receipt["status"] == "completed" and receipt["tokens"] == 123
    assert receipt["session_id"] == "s" and receipt["turn_id"] == "t"
    assert receipt["usage"]["input_tokens"] == 114 and receipt["usage"]["cached_input_tokens"] == 44
    assert receipt["cost"] is None
    assert receipt["started_at"] <= receipt["turn_started_at"] <= receipt["turn_finished_at"] <= receipt["finished_at"]
    assert len(receipt["event_stream_sha256"]) == 64


@pytest.mark.parametrize("mode,reason", [
    ("connected", "Enabled MCP"), ("tools", "Enabled MCP"), ("reroute", "model change"), ("bad", "response schema"),
    ("no-usage", "token usage"), ("tool-item", "unexpected item type"),
])
def test_fail_closed_and_partial_receipts(tmp_path, mode, reason):
    with pytest.raises(BackendError, match=reason) as error:
        asyncio.run(_invoke(_simulation(tmp_path, mode)))
    assert error.value.receipt["status"] == "incomplete"
    assert error.value.receipt["session_id"] == "s"
    if mode == "bad":
        assert error.value.receipt["tokens"] == 123


def test_timeout_kills_native_process(tmp_path):
    with pytest.raises(BackendError, match="timeout"):
        asyncio.run(_invoke(_simulation(tmp_path, "wait", timeout=0.7)))
    with pytest.raises(ProcessLookupError):
        os.kill(int((tmp_path / "pid").read_text()), 0)


def test_cancel_kills_native_process(tmp_path):
    async def exercise():
        task = asyncio.create_task(_invoke(_simulation(tmp_path, "wait")))
        for _ in range(100):
            if (tmp_path / "pid").exists():
                break
            await asyncio.sleep(0.02)
        task.cancel()
        with pytest.raises(asyncio.CancelledError) as error:
            await task
        assert task.cancelled()
        receipt = cancellation_receipt(error.value)
        assert receipt["session_id"] == "s" and receipt["status"] == "incomplete"
    asyncio.run(exercise())
    with pytest.raises(ProcessLookupError):
        os.kill(int((tmp_path / "pid").read_text()), 0)


def test_secret_environment_filter(monkeypatch):
    for key in ("GITHUB_TOKEN", "OTHER_SECRET", "CODEX_APP_TOOLS_PIPE_PATH"):
        monkeypatch.setenv(key, "private")
        assert key not in _client_env()
    assert "executable" in health({"runtime": {"codex_executable": "/nonexistent/tamps-codex"}})


class FakePreflightContext:
    def __init__(self, mode):
        self.mode = mode
        roles = ["MAIN", "A", "B", "C", "REVIEW_1", "REVIEW_2", "LITERATURE"]
        self.config = {"models": {role: {} for role in roles}}
        self.receipts = {}
        self.saved = {}

    async def call(self, key, role, instruction, payload, schema):
        await asyncio.sleep(0)
        self.receipts[key] = {
            "session_id": role if self.mode != "reused" else "same", "model": "test-only",
            "turn_started_at": 10, "turn_finished_at": 9 if self.mode == "serial" and role == "A" else 18,
        }
        return {"answer": 0 if self.mode == "wrong" else sum(payload["integers"])}

    def receipt(self, key):
        return self.receipts[key]

    def save(self, path, value):
        self.saved[path] = value


@pytest.mark.parametrize("mode,match", [
    ("wrong", "challenge"), ("serial", "overlap"), ("reused", "distinct sessions"),
])
def test_preflight_rejects_invalid_evidence(mode, match):
    with pytest.raises(BackendError, match=match):
        asyncio.run(preflight_models(FakePreflightContext(mode)))


def test_preflight_evidence_is_fresh_and_complete():
    ctx = FakePreflightContext("valid")
    first = asyncio.run(preflight_models(ctx))
    second = asyncio.run(preflight_models(ctx))
    assert first["independent_sessions"] == 7
    assert first["roles"]["MAIN"]["key"] != second["roles"]["MAIN"]["key"]
    assert json.loads(json.dumps(ctx.saved["logs/preflight/models.json"])) == second
