#!/usr/bin/env python3
"""Measure explicit context transformations on a fixed historical request sequence."""
from __future__ import annotations

import argparse
import contextlib
import json
import re
import sqlite3
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from tamps import knowledge  # noqa: E402


def size(value):
    return len(json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False).encode())


def components(key, packet, cache):
    if re.search(r"/r[123]/[ABC]$", key):
        sources, contract = packet["accepted"], packet["contract"]
        index = knowledge.index_sources(cache, sources)
        selected, markers = knowledge.select_discussion(sources, index, contract, packet["prior_rounds"])
        before, after = {"accepted": sources}, {"accepted": selected}
        if markers:
            after["omitted_auxiliary_proofs"] = markers
        yield "discussion_source_and_manifest", before, after
        if all("statement_quote" in claim for claim in contract["results"]):
            yield "discussion_contract", contract, knowledge.bind_quotes(contract, selected)
        memory = packet["own_prior_cycles"]
        yield "prior_role_syntheses", memory, [
            {k: item[k] for k in ("plan", "missing_lemmas", "counterexamples")} for item in memory]
    if "compilation" in packet and "candidate" in packet:
        build = packet["compilation"]
        if build.get("ok") and any("stdout" in r for r in build["runs"]):
            yield "review_build", build, knowledge.compact_build(build)
    previous = packet.get("targeted_repair")
    if previous and "attempt" in previous["failed"]:
        yield "targeted_repair", previous, knowledge.repair_context(previous["failed"], previous["previous_author_output"])
    if "accepted_evidence" in packet:
        build = packet["accepted_evidence"]["baseline_build"]
        if build.get("ok") and any("stdout" in r for r in build["runs"]):
            yield "final_review_baseline_build", build, knowledge.compact_build(build)


def replay(root):
    root = Path(root).resolve(strict=True)
    result = defaultdict(lambda: {"calls":0,"baseline_bytes":0,"projected_bytes":0})
    uri = (root / "state.sqlite").as_uri() + "?mode=ro"
    with contextlib.closing(sqlite3.connect(uri, uri=True)) as db, tempfile.TemporaryDirectory() as cache:
        rows = db.execute("SELECT a.id,a.key FROM attempts a JOIN tasks t ON t.generation=a.id "
                          "WHERE t.state='done' AND a.session_id IS NOT NULL")
        for ident, key in rows:
            if not re.fullmatch(r"[a-fA-F0-9-]{1,64}",ident):
                raise ValueError("Invalid invocation identifier")
            packet = json.loads((root / "logs" / "invocations" / ident / "request.json").read_text())["data"]
            for group, before, after in components(key, packet, Path(cache)):
                result[group]["calls"] += 1
                result[group]["baseline_bytes"] += size(before)
                result[group]["projected_bytes"] += size(after)
    return {"method":"Fixed historical responses; UTF-8 canonical JSON of named fields only.",
            "scope":"Excludes model system prompts, tokenization, extra source requests, new instructions, "
                    "and discretionary v0.2 calls. These are component measurements, not provider token estimates.",
            "fields":dict(sorted(result.items()))}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path, help="Recorded v0.1 project")
    print(json.dumps(replay(parser.parse_args().project), indent=2))
