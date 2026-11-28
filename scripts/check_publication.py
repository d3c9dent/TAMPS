"""Check the tracked release surface for private runtime data and common credentials."""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRIVATE_PARTS = {".tamps", ".codex", "projects", "iterations", "checkpoints", "logs", ".venv", "__pycache__"}
PRIVATE_SUFFIXES = {".sqlite", ".db", ".log", ".pem", ".key", ".pdf", ".zip", ".whl"}
PATTERNS = [
    re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"),
    re.compile(rb"(?:gh[pousr]_|github_pat_|sk-(?:proj-)?)" + rb"[A-Za-z0-9_-]{24,}"),
    re.compile(rb"/(?:Users|home)/[\w.@+-]+/(?:Documents|Downloads|\.codex)"),
]


def main():
    paths = subprocess.check_output(["git","ls-files","-z"],cwd=ROOT).decode().split("\0")
    bad = []
    for name in filter(None, paths):
        path = Path(name)
        if (PRIVATE_PARTS.intersection(path.parts) or path.suffix in PRIVATE_SUFFIXES
                or (path.name.startswith(".env") and path.name != ".env.example")
                or (path.suffix in {".tex",".bib"} and path.parts[0] != "examples")):
            bad.append(name)
            continue
        data = (ROOT / path).read_bytes()
        if any(pattern.search(data) for pattern in PATTERNS):
            bad.append(name)
    if bad:
        print("Review these tracked paths before release:", *bad, sep="\n", file=sys.stderr)
        return 1
    print(f"Publication scan passed for {sum(bool(p) for p in paths)} tracked files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
