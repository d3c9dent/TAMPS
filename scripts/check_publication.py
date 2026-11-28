"""Inspect every tracked release file and optionally save a digest inventory."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRIVATE_PARTS = {".tamps", ".codex", ".ssh", ".aws", "projects", "iterations", "checkpoints", "logs",
                 "accepted", "candidates", "rejected", ".venv", "__pycache__"}
PRIVATE_SUFFIXES = {".sqlite", ".db", ".log", ".pem", ".key", ".pdf", ".zip", ".whl", ".p12", ".jsonl"}
PATTERNS = [
    re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"),
    re.compile(rb"(?:gh[pousr]_|github_pat_|sk-(?:proj-)?)" + rb"[A-Za-z0-9_-]{24,}"),
    re.compile(rb"AKIA" + rb"[A-Z0-9]{16}\b"),
    re.compile(rb"xox[baprs]-" + rb"[0-9a-zA-Z-]{20,}"),
    re.compile(rb"https?://[^\s/@]+:[^\s/@]+@"),
    re.compile(rb"/(?:Users|home)/[\w.@+-]+/(?:Documents|Downloads|\.codex)"),
]


def scan():
    paths = subprocess.check_output(["git","ls-files","-z"],cwd=ROOT).decode().split("\0")
    files, bad = [], []
    for name in filter(None, paths):
        path = Path(name)
        target = ROOT/path
        if (PRIVATE_PARTS.intersection(path.parts) or path.suffix in PRIVATE_SUFFIXES
                or path.name in {".pypirc", ".netrc", "credentials", "state.sqlite-wal","state.sqlite-shm"}
                or (path.name.startswith(".env") and path.name != ".env.example")
                or (path.suffix in {".tex",".bib"} and path.parts[0] != "examples")
                or target.is_symlink() or not target.is_file()):
            bad.append(name)
            continue
        data = target.read_bytes()
        if b"\0" in data or any(pattern.search(data) for pattern in PATTERNS):
            bad.append(name)
            continue
        files.append({"path": name, "bytes":len(data), "sha256":hashlib.sha256(data).hexdigest()})
    return files, bad


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest",type=Path,help="Write the inspected file inventory to a new JSON file")
    args = p.parse_args()
    files, bad = scan()
    if bad:
        print("Review these tracked paths before release:", *bad, sep="\n", file=sys.stderr)
        return 1
    if args.manifest:
        if args.manifest.exists():
            p.error("Choose a new manifest filename")
        commit = subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
        args.manifest.write_text(json.dumps({"commit":commit,"files":files},indent=2)+"\n")
    print(f"Publication scan passed for {len(files)} tracked files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
