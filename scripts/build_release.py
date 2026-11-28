#!/usr/bin/env python3
"""Build a tagged archive, sdist and wheel into a new local output directory."""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TAG = "v0.2.0"


def run(*args, cwd=ROOT, env=None):
    subprocess.run(args, cwd=cwd, check=True, env=env)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    destination = args.output.resolve()
    if destination.exists():
        parser.error("Choose a new output directory")
    changes = subprocess.check_output(["git","status","--porcelain"],cwd=ROOT)
    head = subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT)
    tag = subprocess.check_output(["git","rev-parse",f"{TAG}^{{commit}}"],cwd=ROOT)
    if changes or head != tag:
        parser.error(f"Release requires a clean checkout of {TAG}")
    run(sys.executable, "scripts/check_publication.py")
    epoch = subprocess.check_output(["git","show","-s","--format=%ct",TAG],cwd=ROOT).decode().strip()
    destination.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as scratch:
        workspace = Path(scratch)
        stage = workspace / "release"
        stage.mkdir()
        archive = stage / f"TAMPS-{TAG}-source.zip"
        run("git","archive","--format=zip",f"--prefix=TAMPS-{TAG}/","-o",str(archive),TAG)
        with zipfile.ZipFile(archive) as source:
            source.extractall(workspace)
        checkout = workspace / f"TAMPS-{TAG}"
        # build creates the wheel from the sdist, catching missing package data.
        run(sys.executable, "-m", "build", "--no-isolation", "--outdir", str(stage),
            cwd=checkout, env={**os.environ,"SOURCE_DATE_EPOCH":epoch})
        packages = [*stage.glob("*.whl"), *stage.glob("*.tar.gz")]
        if len(packages) != 2:
            raise RuntimeError("Expected one wheel and one source distribution")
        run(sys.executable,"-m","twine","check","--strict",*map(str,packages))
        checksums = "".join(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n"
                            for path in sorted([archive,*packages]))
        (stage/"SHA256SUMS").write_text(checksums,encoding="ascii")
        shutil.move(str(stage), destination)
    print(destination)


if __name__ == "__main__":
    main()
