"""Project creation, history comparison and reproducible export."""
from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path

from .config import load_config, template
from .store import Store, atomic, director_lock, local_path, tree_hash, write_json


def home() -> Path:
    return Path(os.environ.get("TAMPS_HOME", ".tamps/projects")).expanduser().resolve()


def project_path(name: str) -> Path:
    explicit = Path(name).expanduser()
    if (explicit / "state.sqlite").is_file():
        return explicit.resolve()
    if not re.fullmatch(r"[\w.-]+", name) or name in {".", ".."}:
        raise ValueError(f"Expected a project name or existing project directory: {name}")
    return home() / name


def initialize(entry: Path, *, source_root=None, config=None, name=None):
    from .manuscript import import_project
    settings = load_config(config)
    label = name or entry.stem
    if not re.fullmatch(r"[\w.-]+", label) or label in {".", ".."}:
        raise ValueError("Use --name to supply a project name using letters, numbers, dots, underscores or hyphens")
    root = home() / label
    if root.exists():
        raise ValueError(f"Project already exists at {root}. Use start or resume")
    root.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.TemporaryDirectory(dir=root.parent) as temp:
        stage = Path(temp) / "project"
        stage.mkdir(mode=0o700)
        entry_path = import_project(entry, stage / "original", source_root)
        atomic(stage / "tamps.yaml", config.read_bytes() if config else template().encode())
        for folder in ("logs","checkpoints","iterations","contract","accepted","candidates","rejected","final"):
            (stage / folder).mkdir(mode=0o700)
        with contextlib.closing(Store(stage, create=True)) as store:
            store.initialize(entry_path)
            display = settings["project"]["name"]
            store.mark(project_name=label if display == "tamps-project" else display)
            store.snapshot()
        os.rename(stage, root)
    return root


def version_info(store, number):
    row = store.db.execute("SELECT * FROM versions WHERE version=?", (number,)).fetchone()
    if not row:
        raise ValueError(f"Unknown accepted version {number}")
    return {**dict(row), "decision":json.loads(row["decision"])}


def comparison(store, first, second):
    from .manuscript import metrics
    old, new = version_info(store, first), version_info(store, second)
    sources = [local_path(store.root, row["path"]) for row in (old,new)]
    pages = []
    for row in (old, new):
        task = f"{row['task']}/compile" if row["version"] else "baseline/compile"
        build = store.db.execute("SELECT result FROM tasks WHERE key=? AND state='done'", (task,)).fetchone()
        pages.append(json.loads(build[0]).get("pages") if build else row["decision"].get("pages"))
    assessments = []
    for row in (old, new):
        if row["version"]:
            evidence, side = row["decision"], "after"
        else:
            first_change = store.db.execute("SELECT decision FROM versions WHERE version=1").fetchone()
            evidence, side = (json.loads(first_change[0]) if first_change else {}), "before"
        side_assessments = []
        for review in evidence.get("reviews", []):
            if side in review:
                axes = review[side]
                counts = {axis: len(items) for axis, items in axes.items() if isinstance(items, list)}
                side_assessments.append({**axes, "counts": counts})
        assessments.append(side_assessments)
    return {"from":first, "to":second, "original_metrics":metrics(sources[0], pages[0]),
            "revised_metrics":metrics(sources[1], pages[1]), "original_reviewer_assessments":assessments[0],
            "revised_reviewer_assessments":assessments[1], "decision":new["decision"]}


def export(root: Path, dest: Path):
    dest = dest.resolve()
    if dest.exists():
        raise ValueError(f"Export destination already exists: {dest}")
    if dest == root or root in dest.parents:
        raise ValueError("Choose an export destination outside the private project")
    dest.parent.mkdir(parents=True, exist_ok=True)
    # One stable view, including private model transcripts. Never publish automatically.
    with director_lock(root), contextlib.closing(Store(root)) as db, tempfile.TemporaryDirectory(dir=dest.parent) as temp:
        row = version_info(db, db.meta["version"])
        source = local_path(root, row["path"])
        if tree_hash(source) != row["digest"]:
            raise ValueError("Cannot export a modified accepted snapshot")
        stage = Path(temp) / "export"
        stage.mkdir(mode=0o700)
        shutil.copytree(source, stage / "source")
        for folder in ("contract","iterations","rejected","final"):
            if (root / folder).is_dir():
                shutil.copytree(root / folder, stage / folder)
        pdf = row["decision"].get("pdf") if row["version"] else "baseline-build/manuscript.pdf"
        build_key = f"{row['task']}/compile" if row["version"] else "baseline/compile"
        build = db.db.execute("SELECT result FROM tasks WHERE key=? AND state='done'", (build_key,)).fetchone()
        if row["version"] or (build and json.loads(build[0]).get("ok")):
            shutil.copyfile(db.checked_pdf(build_key, pdf), stage / "manuscript.pdf")
        write_json(stage / "complexity-comparison.json", comparison(db, 0, row["version"]))
        history = [json.loads(item[0]) for item in db.db.execute("SELECT decision FROM cycles ORDER BY cycle")]
        receipts = [{**dict(r), "receipt":json.loads(r["receipt"]) if r["receipt"] else None}
                    for r in db.db.execute("SELECT * FROM attempts ORDER BY started")]
        write_json(stage / "invocations.json", receipts)
        write_json(stage / "research-history.json", history)
        write_json(stage / "status.json", db.status())
        lines = ["# TAMPS simplification report", "", f"Disposition: {db.meta['status']}.",
                 f"Accepted version: {row['version']}.", f"Source SHA-256: {row['digest']}.", "",
                 "## Research decisions", ""]
        for item in history:
            lines += [f"### Cycle {item['cycle']}", "", "~~~json", json.dumps(item, indent=2, ensure_ascii=False), "~~~", ""]
        lines += ["## Final assessment", "", "~~~json", json.dumps(db.meta.get("report", {}), indent=2, ensure_ascii=False),
                  "~~~", "", "Independent mathematical reviews are AI assessments. Individual tool receipts document their scope."]
        (stage / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        os.rename(stage, dest)
    return dest
