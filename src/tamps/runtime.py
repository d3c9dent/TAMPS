"""Recoverable execution context shared by discussion, construction and verification."""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import shutil
import time
from pathlib import Path

from jsonschema import validate

from .config import load_config
from .store import Interrupted, Store, director_lock, encoded, local_path, write_json


class Context:
    def __init__(self, store, config, backend):
        self.store = store
        self.root = store.root
        self.config = config
        self.backend = backend
        self.entry = store.meta["entry"]
        rates = [config["runtime"][k] for k in ("input_usd_per_million", "output_usd_per_million")]
        pricing = None if None in rates else rates
        if store.meta.get("pricing") != pricing:
            store.mark(pricing=pricing)
        self.pending: set[asyncio.Task] = set()
        self.source_library: dict | None = None

    @property
    def version(self) -> int:
        return self.store.meta["version"]

    @property
    def accepted(self) -> Path:
        rel = self.store.db.execute("SELECT path FROM versions WHERE version=?", (self.version,)).fetchone()[0]
        return self.root / rel

    @property
    def cycles(self) -> list[dict]:
        return [json.loads(row[0]) for row in self.store.db.execute("SELECT decision FROM cycles ORDER BY cycle")]

    def save(self, relpath, value):
        write_json(local_path(self.root, str(relpath)), value)

    def mark(self, **fields):
        self.check()
        if "phase" in fields:
            fields["stage"] = fields["phase"]
        self.store.mark(**fields)

    def check(self):
        self.store.guard()
        limits = self.config["resources"]
        status = self.store.status()
        for name, used in (("max_runtime", status["elapsed"]), ("max_tokens", status["usage"]["tokens"]),
                           ("max_cost", status["usage"]["estimated_usd"])):
            if limits[name] is not None and used >= limits[name]:
                raise Interrupted("BUDGET_EXHAUSTED", f"{name} reached ({used})")

    def receipt(self, key) -> dict:
        row = self.store.db.execute("SELECT a.receipt FROM attempts a JOIN tasks t ON t.generation=a.id "
                                    "WHERE t.key=? AND t.state='done'", (key,)).fetchone()
        if not row:
            raise ValueError(f"No completed receipt at {key}")
        return json.loads(row[0])

    def _account(self, receipt):
        tokens = receipt.get("tokens")
        usage = receipt.get("usage", {})
        rates = self.config["runtime"]
        if (rates["input_usd_per_million"] is not None and rates["output_usd_per_million"] is not None
                and all(type(usage.get(k)) is int for k in ("input_tokens", "output_tokens"))):
            receipt["cost"] = (rates["input_usd_per_million"] * usage["input_tokens"]
                               + rates["output_usd_per_million"] * usage["output_tokens"]) / 1e6
            receipt["cost_basis"] = "Configured per-million input and output rates, USD estimate"
        return tokens if type(tokens) is int and tokens >= 0 else 0, receipt.get("cost") or 0

    def _fingerprint(self, value):
        return hashlib.sha256(encoded(value).encode()).hexdigest()

    async def call(self, key, role, instruction, payload, schema, *, retries=None, reasoning=None):
        self.check()
        from .backend import SOURCE_INSTRUCTION, cancellation_receipt
        if reasoning is not None and reasoning not in self.config["research"]["allowed_reasoning"]:
            raise ValueError("Unapproved adaptive reasoning setting")
        contextual = getattr(self.backend, "invoke_with_context", None)
        source_library = self.source_library
        if source_library and all(v in payload.values() for v in source_library.values()):
            source_library = None
        if source_library:
            can_request = any(field == {"type":"string"} for field in schema.get("properties", {}).values())
            if contextual and can_request:
                instruction += SOURCE_INSTRUCTION
            else:
                # A backend or role schema without a source-request channel receives the full texts up front.
                payload = {**payload, "complete_manuscripts": source_library}
                source_library = None
        if reasoning is not None and not contextual:
            raise ValueError("Backend cannot attest the allocated reasoning setting")
        options = self.config["models"][role]
        spec = [role, instruction, payload, schema, options]
        if source_library:
            spec.append(self._fingerprint(source_library))
        if reasoning is not None:
            spec.append(reasoning)
        fingerprint = self._fingerprint(spec)
        retry = self.config["runtime"]["retries"] if retries is None else retries

        async def invoke(partial_receipt):
            try:
                if contextual and (source_library or reasoning is not None):
                    return await contextual(role, instruction, payload, schema,
                                            sources=source_library, reasoning=reasoning)
                return await self.backend.invoke(role, instruction, payload, schema)
            except asyncio.CancelledError as exc:
                # wait_for can propagate the supervisor's own cancellation instead of the worker's.
                partial_receipt.update(cancellation_receipt(exc))
                raise

        for number in range(retry + 1):
            self.check()
            attempt, cached = self.store.take(key, fingerprint, role)
            if attempt is None:
                return cached
            path = f"logs/invocations/{attempt}"
            self.save(f"{path}/request.json", dict(key=key, role=role, instruction=instruction,
                                                    data=payload, schema=schema))
            receipt: dict = {}
            try:
                worker = asyncio.create_task(invoke(receipt))
                self.pending.add(worker)
                try:
                    value, receipt = await asyncio.wait_for(worker, self.config["runtime"]["agent_timeout_seconds"] + 10)
                finally:
                    self.pending.discard(worker)
                if not isinstance(receipt.get("session_id"), str) or not receipt["session_id"]:
                    raise ValueError("Missing provider session ID")
                if type(receipt.get("tokens")) is not int or receipt["tokens"] < 0:
                    raise ValueError("Missing provider token accounting")
                if receipt.get("source_retrieval"):
                    if not source_library or self._fingerprint(source_library) != receipt["source_retrieval"]["sha256"]:
                        raise ValueError("Returned source retrieval fingerprint differs from the authorized manuscript packet")
                    self.save(f"{path}/retrieved-sources.json", source_library)
                tokens, cost = self._account(receipt)
                self.save(f"{path}/response.json", {"response":value, "receipt":receipt})
                validate(instance=value, schema=schema)
                self.store.complete(key, attempt, value, receipt, tokens, cost)
                self.check()
                return value
            except Interrupted as exc:
                self.store.failed(key, attempt, str(exc), receipt, *self._account(receipt))
                raise
            except asyncio.CancelledError:
                self.store.failed(key, attempt, "Invocation interrupted", receipt, *self._account(receipt))
                raise
            except Exception as exc:
                receipt = getattr(exc, "receipt", None) or receipt
                self.store.failed(key, attempt, str(exc), receipt, *self._account(receipt))
                if number == retry or self.config["resources"]["max_tokens"] is not None or self.config["resources"]["max_cost"] is not None:
                    raise RuntimeError(f"{role} failed at {key}: {exc}") from exc
                await asyncio.sleep(min(2 ** number, 8))
        raise AssertionError("Unreachable retry state")

    async def step(self, key, function):
        self.check()
        attempt, cached = self.store.take(key, self._fingerprint(["tool", key]), "TOOL")
        if attempt is None:
            return cached
        # Keep the project lock until a bounded local tool has exited, including on pause.
        worker = asyncio.create_task(asyncio.to_thread(function))
        self.pending.add(worker)
        try:
            value = await asyncio.shield(worker)
            self.store.complete(key, attempt, value, {"kind":"local_tool", "key":key})
            return value
        except asyncio.CancelledError:
            await asyncio.gather(worker, return_exceptions=True)
            self.store.failed(key, attempt, "Local tool interrupted")
            raise
        except Exception as exc:
            self.store.failed(key, attempt, str(exc))
            raise
        finally:
            self.pending.discard(worker)

    def prior_version(self, digest, task):
        # Exclude this same promotion when replaying a crash between commit and finish_cycle.
        row = self.store.db.execute("SELECT version FROM versions WHERE digest=? AND task!=? "
                                    "ORDER BY version DESC LIMIT 1", (digest, task)).fetchone()
        return row[0] if row else None

    def commit(self, key, tree, decision):
        self.check()
        version = self.store.accept(key, tree, decision)
        self.store.snapshot()
        return version

    def finish_cycle(self, n, accepted, decision):
        self.check()
        self.store.finish_cycle(n, accepted, decision)
        self.store.snapshot()

    def end(self, status, report):
        from .store import TERMINAL
        if status not in TERMINAL:
            raise ValueError("Invalid terminal state")
        with self.store.tx():
            control = self.store.meta["control"]
            if control:
                status = control
                report = {"reason":"User control request", "status":status}
            self.store._update(status=status, stage=status.lower(), report=report, heartbeat=time.time())
            self.store.event("disposition", status=status, report=report)
        self.save("final/termination.json", {"status":status, "report":report})
        self.store.snapshot()


def tools_preflight(ctx):
    from .manuscript import compile_project
    from .computations import available_tools, run_calculation

    folder = ctx.root / "logs" / "preflight"
    folder.mkdir(parents=True, exist_ok=True)
    paper = folder / "fixture"
    paper.mkdir(exist_ok=True)
    (paper / "test.tex").write_text(r"\documentclass{article}\begin{document}TAMPS preflight.\end{document}")
    build = compile_project(paper, "test.tex", folder / "build")
    tools = {name: shutil.which(exe) for name, exe in (("python","python3"), ("sage","sage"),
                                                        ("lean","lean"), ("mathematica","wolframscript"))}
    evidence = {}
    if "python" in ctx.config["tools"]["allowed_adapters"]:
        evidence = run_calculation({"adapter":"python","code":"print(19 * 23)"}, folder / "arithmetic")
    if not build["ok"] or (evidence and (not evidence["ok"] or evidence["result"].strip() != "437")):
        raise RuntimeError(f"Local preflight failed. TeX: {build.get('error')}; calculation: {evidence.get('error')}")
    installed = available_tools()
    result = {"compilation":build,"calculation":evidence,"available_executables":tools,"adapters":installed}
    if "sympy" in ctx.config["tools"]["allowed_adapters"] and installed["sympy"]:
        symbolic = run_calculation({"adapter":"sympy","code":
            "from sympy import symbols, expand\nx = symbols('x')\nprint(expand((x+1)**2 - x**2 - 2*x - 1))"},
            folder / "symbolic")
        if not symbolic["ok"] or symbolic["result"].strip() != "0":
            raise RuntimeError(f"SymPy preflight failed: {symbolic['error']}")
        result["symbolic"] = symbolic
    ctx.save("logs/preflight/tools.json", result)
    return result


async def drive(root: Path, *, resume=False, backend=None, protocol=None, preflight=True):
    from .backend import NativeBackend, preflight_models
    from .workflow import run_workflow
    config = load_config(root / "tamps.yaml")
    with director_lock(root), contextlib.closing(Store(root)) as store:
        store.start(resume)
        ctx = Context(store, config, backend if backend is not None else NativeBackend(config))

        async def operate():
            store.check_integrity()
            if preflight:
                ctx.mark(phase="preflight", objective="Verify local tooling and independently callable models")
                await ctx.step("preflight/tools", lambda: tools_preflight(ctx))
                models = await preflight_models(ctx)
                ctx.save("logs/preflight/models.json", models)
            await (protocol or run_workflow)(ctx)
            if store.meta["status"] == "RUNNING":
                raise RuntimeError("Research protocol returned without a disposition")

        worker = asyncio.create_task(operate())
        last = time.monotonic()
        try:
            while not worker.done():
                await asyncio.wait({worker}, timeout=0.5)
                now = time.monotonic()
                with store.tx():
                    store._update(elapsed=store.meta["elapsed"] + now-last, heartbeat=time.time())
                last = now
                if not worker.done():
                    ctx.check()
            await worker
        except Interrupted as exc:
            ctx.end(exc.status, {"reason":str(exc)})
        except (asyncio.CancelledError, KeyboardInterrupt):
            ctx.end("PAUSED", {"reason":"Director interrupted. Resume from the last durable result."})
        except Exception as exc:
            ctx.end("BLOCKED_RUNTIME", {"reason":f"{type(exc).__name__}: {exc}"})
        finally:
            if not worker.done():
                worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)
            for task in list(ctx.pending):
                task.cancel()
            if ctx.pending:
                await asyncio.gather(*ctx.pending, return_exceptions=True)
            store.snapshot()
        return store.status()
