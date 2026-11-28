"""English command-line entry points for TAMPS."""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

from . import __version__
from .config import load_config
from .project import comparison, export, initialize, project_path
from .store import Busy, Store, restore


def parser():
    p = argparse.ArgumentParser(prog="tamps", description="Tang’s Autonomous Mathematical Proof Simplification Harness")
    p.add_argument("--version", action="version", version=f"TAMPS {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("init","run"):
        cmd = sub.add_parser(name, help="Import a manuscript" if name == "init" else "Import and run autonomously")
        cmd.add_argument("entry", type=Path)
        cmd.add_argument("--name", help="Project identifier (default: entry file stem)")
        cmd.add_argument("--source-root", type=Path, help="Explicit project source directory for multi-file imports")
        cmd.add_argument("--config", type=Path, help="YAML overrides for the project's tamps.yaml")
    for name in ("start","status","watch","pause","resume","stop","inspect","history","compare","export","restore"):
        cmd = sub.add_parser(name)
        cmd.add_argument("project", help="Project name or directory")
        if name == "compare":
            cmd.add_argument("--from", type=int, dest="first", required=True)
            cmd.add_argument("--to", type=int, dest="second", required=True)
        if name == "export":
            cmd.add_argument("--output", type=Path)
        if name == "watch":
            cmd.add_argument("--interval", type=float, default=2.0)
    doctor = sub.add_parser("doctor", help="Inspect tool availability or perform live execution probes")
    doctor.add_argument("--live", action="store_true", help="Run actual model calls, arithmetic and TeX compilation")
    doctor.add_argument("--config", type=Path)
    return p


def show(body):
    print(json.dumps(body, indent=2, ensure_ascii=False), flush=True)


def doctor(args):
    cfg = load_config(args.config)
    if not args.live:
        from .backend import health
        show({"native_client":health(cfg), "version":__version__, "backend":cfg["runtime"]["backend"],
              "executables":{k:shutil.which(k) for k in [cfg["runtime"]["codex_executable"],"latexmk",
                                                        "pdflatex","bwrap","sandbox-exec","sage","lean","wolframscript"]},
              "model_access":"Untested. Use doctor --live for invocation receipts."})
        return 0
    from .runtime import drive
    async def done(ctx):
        ctx.end("PAUSED", {"reason":"Live preflight passed"})
    with tempfile.TemporaryDirectory() as temporary:
        # doctor keeps the user's project store untouched.
        from .config import template
        root = Path(temporary)
        (root / "original").mkdir()
        (root / "original/test.tex").write_text("Preflight project")
        (root / "tamps.yaml").write_text(args.config.read_text() if args.config else template())
        with contextlib.closing(Store(root, create=True)) as store:
            store.initialize("test.tex")
        status = asyncio.run(drive(root, protocol=done))
        with contextlib.closing(Store(root)) as store:
            receipts = [json.loads(r[0]) for r in store.db.execute("SELECT receipt FROM attempts WHERE session_id IS NOT NULL")]
        show({"status":status,"receipts":receipts})
        return int(status["report"].get("reason") != "Live preflight passed")


def monitor(store):
    result = store.status()
    result["rejected_candidates"] = sorted(p.name for p in (store.root/"rejected").glob("*.json"))
    last = result.get("decision")
    obstacles = last.get("obstructions", []) if isinstance(last, dict) else []
    result["remaining_obstacles"] = (result.get("report") or {}).get("obstructions", obstacles)
    return result


def dispatch(args):
    if args.cmd == "doctor":
        return doctor(args)
    if args.cmd in ("init","run"):
        root = initialize(args.entry, config=args.config, source_root=args.source_root, name=args.name)
        if args.cmd == "init":
            print(root)
            return 0
    else:
        root = project_path(args.project)
    if args.cmd in ("start","run","resume"):
        from .runtime import drive
        result = asyncio.run(drive(root, resume=args.cmd == "resume"))
        show(result)
        return 0 if result["status"] in {"CONVERGED","PAUSED","STOPPED_BY_USER"} else 2
    if args.cmd == "restore":
        restore(root)
        print("Restored checkpoint. Use resume to restart the director.")
        return 0
    if args.cmd == "export":
        print(export(root, args.output or Path.cwd() / f"{root.name}-export"))
        return 0
    with contextlib.closing(Store(root)) as store:
        if args.cmd in ("pause","stop"):
            store.control("PAUSED" if args.cmd == "pause" else "STOPPED_BY_USER")
            show(monitor(store))
        elif args.cmd == "status":
            show(monitor(store))
        elif args.cmd == "watch":
            if args.interval <= 0:
                raise ValueError("--interval must be positive")
            previous = None
            while True:
                status = monitor(store)
                if status != previous:
                    show(status)
                    previous = status
                if status["status"] != "RUNNING":
                    break
                time.sleep(args.interval)
        elif args.cmd == "compare":
            show(comparison(store, args.first, args.second))
        elif args.cmd == "history":
            show([{"seq":r[0],"time":r[1],"kind":r[2],"detail":json.loads(r[3])} for r in store.db.execute(
                "SELECT seq,at,kind,detail FROM events ORDER BY seq")])
        elif args.cmd == "inspect":
            show({"project":str(root), "status":monitor(store),
                  "versions":[dict(r) for r in store.db.execute("SELECT version,path,digest FROM versions")],
                  "cycles":[json.loads(r[0]) for r in store.db.execute("SELECT decision FROM cycles ORDER BY cycle")],
                  "artifacts":[str(p.relative_to(root)) for p in sorted(root.glob("*/"))]})
    return 0


def main(argv=None):
    # The CLI owns its private files; child processes inherit this restriction.
    os.umask(0o077)
    try:
        return dispatch(parser().parse_args(argv))
    except KeyboardInterrupt:
        return 130
    except (ValueError, RuntimeError, OSError, sqlite3.Error, Busy) as exc:
        print(f"TAMPS: {exc}", file=sys.stderr)
        return 2
