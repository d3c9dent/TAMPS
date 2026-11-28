#!/usr/bin/env python3
"""Attribute reported usage and model input data bytes without exporting research text."""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import re
import sqlite3
from pathlib import Path


def wire(data, compact=False):
    options = {"separators": (",", ":")} if compact else {}
    return json.dumps(data, ensure_ascii=False, sort_keys=True, allow_nan=False, **options).encode()


def phase(key: str) -> str:
    if key.startswith(("preflight/", "contract/")):
        return key.split("/")[0]
    if re.search(r"/r[123]/", key):
        return "discussion"
    if "/review-" in key or "/final-review-" in key:
        return "review"
    if key.endswith("/author"):
        return "construction"
    if "/literature" in key:
        return "literature"
    return "direction_and_decisions"


def measure(root: Path) -> dict:
    dbpath = (root/"state.sqlite").resolve()
    groups: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    fields: collections.Counter = collections.Counter()
    settings: collections.Counter = collections.Counter()
    preflight: list[int] = []
    before_retry = 0
    sessions = set()
    turns = set()
    with sqlite3.connect(dbpath.as_uri()+"?mode=ro", uri=True) as db:
        rows = db.execute("SELECT id,key,role,receipt,tokens FROM attempts WHERE role!='TOOL' ORDER BY started")
        for attempt, key, role, raw, observed in rows:
            group = groups[phase(key)]
            group["attempts"] += 1
            group["reported_tokens"] += observed
            rec = json.loads(raw) if raw else {}
            receipt = rec["provider"] if isinstance(rec.get("provider"), dict) else rec
            if receipt.get("status") != "completed":
                before_retry += observed
            usage = receipt.get("usage", {})
            if receipt.get("status") == "completed":
                group["successful_sessions"] += 1
                if receipt.get("session_id"):
                    sessions.add(receipt["session_id"])
                if receipt.get("turn_id"):
                    turns.add(receipt["turn_id"])
                retrieval = receipt.get("source_retrieval") or {}
                if retrieval.get("request_turn_id"):
                    turns.add(retrieval["request_turn_id"])
                if phase(key) == "preflight":
                    preflight.append(usage.get("input_tokens", 0))
            for k in ("input_tokens","output_tokens","cached_input_tokens","reasoning_output_tokens"):
                group[k] += usage.get(k, 0)
            if receipt.get("model"):
                settings[(receipt["model"], receipt.get("reasoning"), role)] += 1
            request = root/"logs/invocations"/attempt/"request.json"
            if not request.is_file() or not receipt.get("payload_sha256"):
                continue
            data = json.loads(request.read_text())["data"]
            compact = False
            payload = wire(data)
            if hashlib.sha256(payload).hexdigest() != receipt["payload_sha256"]:
                compact = True
                payload = wire(data, True)
            if hashlib.sha256(payload).hexdigest() != receipt["payload_sha256"]:
                raise ValueError("Model input data differs from the invocation fingerprint")
            group["hashed_initial_payload_bytes"] += len(payload)
            group["additional_source_bytes"] += (receipt.get("source_retrieval") or {}).get("bytes", 0)
            if receipt.get("source_retrieval"):
                group["full_source_retrievals"] += 1
            for key, value in data.items():
                fields[key] += len(wire(value, compact))
        state = json.loads(db.execute("SELECT body FROM meta WHERE id=1").fetchone()[0])
        cycles = db.execute("SELECT count(*) FROM cycles").fetchone()[0]
    total: collections.Counter = collections.Counter()
    for s in groups.values():
        total.update(s)
    return {"status":state["status"],"accepted_versions":state["version"],"complete_cycles":cycles,
            "elapsed_active_seconds":state.get("elapsed"),"distinct_successful_native_sessions":len(sessions),
            "distinct_successful_native_turns":len(turns),"totals":dict(total),"phases":dict(sorted(groups.items())),
            "initial_data_field_bytes":dict(fields.most_common()),
            "preflight_input_token_range":[min(preflight),max(preflight)] if preflight else [],
            "reported_tokens_from_incomplete_attempts":before_retry,
            "model_settings":[{"model":m,"reasoning":e,"role":r,"attempts":n}
                              for (m,e,r),n in sorted(settings.items())],
            "byte_scope":"UTF-8 JSON of initial data confirmed against native receipt. Field totals exclude keys and delimiters. "
                         "Provider tokens also include role instructions, schemas and native runtime context; cache and reasoning counts are subsets."}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("project",type=Path)
    print(json.dumps(measure(p.parse_args().project),indent=2,sort_keys=True))
