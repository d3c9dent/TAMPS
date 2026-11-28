#!/usr/bin/env python3
"""Audit a local run and print only aggregate evidence and artifact fingerprints."""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path
from typing import Any

# Works from an extracted release without installing any third-party dependencies.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from tamps.store import local_path, tree_hash  # noqa: E402


class AuditFailure(ValueError):
    """Messages contain only fixed labels, never manuscript text or host paths."""


def require(value: Any, message: str) -> None:
    if not value:
        raise AuditFailure(message)


def digest(value: Any) -> str:
    canonical = json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False).encode()
    return hashlib.sha256(canonical).hexdigest()


def file_digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def read_json(path: Path) -> Any:
    return json.loads(path.read_bytes())


def audit(root: Path) -> dict:
    root = root.resolve(strict=True)
    db_path = local_path(root, "state.sqlite")
    # In a running project the writer already owns both WAL sidecars. A closed
    # database without a WAL can be read immutably, without creating sidecars.
    wal = db_path.with_name(db_path.name + "-wal")
    shm = db_path.with_name(db_path.name + "-shm")
    require(not wal.is_file() or shm.is_file(), "Uncheckpointed WAL lacks a read-only shared memory index.")
    mode = "?mode=ro" if wal.is_file() else "?mode=ro&immutable=1"
    with contextlib.closing(sqlite3.connect(db_path.as_uri() + mode, uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        require(db.execute("PRAGMA quick_check").fetchone()[0] == "ok", "SQLite integrity check failed.")
        state = json.loads(db.execute("SELECT body FROM meta WHERE id=1").fetchone()[0])
        require(state["status"] in {"READY", "RUNNING", "PAUSED", "STOPPED_BY_USER", "BLOCKED_RUNTIME",
                "BASELINE_ERROR", "BLOCKED_MATHEMATICS", "BUDGET_EXHAUSTED", "CONVERGED"}, "Unknown status.")
        tasks = db.execute(
            "SELECT t.key,t.result,a.id,a.role,a.receipt,a.tokens FROM tasks t JOIN attempts a "
            "ON a.id=t.generation WHERE t.state='done' ORDER BY t.key"
        ).fetchall()
        versions = db.execute("SELECT * FROM versions ORDER BY version").fetchall()
        decisions = db.execute("SELECT cycle,decision FROM cycles ORDER BY cycle").fetchall()
        usage = db.execute("SELECT COUNT(*),COALESCE(SUM(tokens),0) FROM attempts").fetchone()

    model_calls = {}
    results = {}
    sessions: set[str] = set()
    turns: set[str] = set()
    roles: Counter[str] = Counter()
    observed_tokens = 0
    comp_records = 0
    for row in tasks:
        key = row["key"]
        results[key] = result = json.loads(row["result"])
        if row["role"] == "TOOL":
            if "/computations/" in key:
                folder = local_path(root, key)
                require(read_json(local_path(root, key + "/receipt.json")) == result, "Computation receipt differs from checkpoint.")
                if result.get("code_sha256"):
                    scripts = list(folder.glob("calculation.*"))
                    require(len(scripts) == 1 and not scripts[0].is_symlink() and file_digest(scripts[0]) == result["code_sha256"],
                            "Computation source fingerprint does not match.")
                comp_records += 1
            continue
        receipt = json.loads(row["receipt"])
        require(receipt.get("backend") == "native_codex" and receipt.get("status") == "completed",
                "Completed model task lacks a native receipt.")
        role = row["role"]
        require(re.fullmatch(r"MAIN|A|B|C|REVIEW_[1-9][0-9]*|LITERATURE", role), "Unknown role identifier.")
        require(role == receipt["role"] and receipt.get("mcp_capabilities") == 0, "Invalid role or tool scope.")
        sid, tid = receipt["session_id"], receipt["turn_id"]
        require(bool(sid and tid) and sid not in sessions and tid not in turns, "Duplicate or missing native identity.")
        require(receipt["requested_model"] is None or receipt["requested_model"] == receipt["model"],
                "A requested model was substituted.")
        sessions.add(sid)
        turns.add(tid)
        roles[role] += 1
        observed_tokens += row["tokens"]
        folder_key = "logs/invocations/" + row["id"]
        request = read_json(local_path(root, folder_key + "/request.json"))
        response = read_json(local_path(root, folder_key + "/response.json"))
        require(request["key"] == key and request["role"] == role, "Request receipt routing differs.")
        require(request["data"] is not None and digest(request["data"]) == receipt["payload_sha256"]
                and digest(request["schema"]) == receipt["schema_sha256"]
                and hashlib.sha256(request["instruction"].encode()).hexdigest() == receipt["instruction_sha256"],
                "Request fingerprint differs from native receipt.")
        require(response["response"] == result and response["receipt"] == receipt
                and digest(result) == receipt["response_sha256"] and row["tokens"] == receipt["tokens"],
                "Response transcript or accounting differs from native receipt.")
        retrieval = receipt.get("source_retrieval")
        if retrieval:
            access = read_json(local_path(root, folder_key + "/retrieved-sources.json"))
            require(set(access) == {"original", "accepted"} and digest(access) == retrieval["sha256"],
                    "Supplemental source packet differs from its receipt.")
            require(len(json.dumps(access, sort_keys=True, ensure_ascii=False, allow_nan=False).encode())
                    == retrieval["bytes"], "Supplemental source byte count differs.")
            require(retrieval["request_turn_id"] not in turns and 0 < retrieval["first_turn_tokens"] <= receipt["tokens"],
                    "Source request identity or cumulative accounting differs.")
            turns.add(retrieval["request_turn_id"])
        model_calls[key] = (receipt, request["data"])

    audited_versions: list[dict] = []
    verified_reviews = 0
    for row in versions:
        num = row["version"]
        require(type(num) is int and num == len(audited_versions), "Invalid version numbering.")
        require(tree_hash(local_path(root, row["path"])) == row["digest"], "Accepted manuscript fingerprint differs.")
        key = "baseline/compile" if num == 0 else row["task"] + "/compile"
        build = results.get(key, {})
        pdf_hash = None
        if num:
            require(build.get("ok"), "Accepted version lacks a successful compilation.")
            decision = json.loads(row["decision"])
            ref = decision["pdf"]
            if "candidate_sha256" in decision:
                require(decision["candidate_sha256"] == row["digest"], "Reviewed and accepted trees differ.")
            review_keys = [k for k in model_calls if re.fullmatch(re.escape(row["task"]) + r"/review-[0-9]+", k)]
            require(len(review_keys) >= 2, "Accepted version lacks two independent reviews.")
            accepted_source = local_path(root, row["path"])
            for k in review_keys:
                packet = model_calls[k][1]
                require(not ({"prior_rounds", "discussion", "draft", "plan", "targeted_repair", "author"} & packet.keys()),
                        "A reviewer received proof-construction context.")
                if "candidate_sha256" in packet:
                    require(packet["candidate_sha256"] == row["digest"], "Reviewer received a different tree digest.")
                for path, text in packet["candidate"].items():
                    require(local_path(accepted_source, path).read_text(encoding="utf-8") == text,
                            "Reviewer candidate source differs from accepted manuscript.")
                require(all(results[k][gate]["passed"] for gate in "ABCDE"), "Accepted version has a failed review gate.")
            verified_reviews += len(review_keys)
        else:
            ref = "baseline-build/manuscript.pdf"
        if build.get("ok"):
            pdf_hash = file_digest(local_path(root, ref))
            require(pdf_hash == build["sha256"], "Compiled PDF fingerprint differs from the build receipt.")
        audited_versions.append({"version": num, "source_sha256": row["digest"], "pdf_sha256": pdf_hash})

    cycles = []
    for row in decisions:
        n = row["cycle"]
        prefix = f"iterations/cycle_{n:04}"
        file_record = read_json(local_path(root, prefix + "/decision.json"))
        decision = json.loads(row["decision"])
        require(file_record == decision, "Cycle disposition differs from checkpoint.")
        prior: list[dict] = []
        previous_end = 0.0
        overlap_seconds = []
        for index in (1, 2, 3):
            keys = {role: f"{prefix}/r{index}/{role}" for role in "ABC"}
            require(all(k in model_calls for k in keys.values()), "A completed cycle lacks its nine native responses.")
            latest_start = max(model_calls[k][0]["turn_started_at"] for k in keys.values())
            earliest_start = min(model_calls[k][0]["turn_started_at"] for k in keys.values())
            first_end = min(model_calls[k][0]["turn_finished_at"] for k in keys.values())
            require(earliest_start >= previous_end, "A discussion round crossed its barrier.")
            overlap_seconds.append(round(first_end - latest_start, 3))
            previous_end = max(model_calls[k][0]["turn_finished_at"] for k in keys.values())
            for role, key in keys.items():
                require(model_calls[key][1]["prior_rounds"] == prior, "A round received incorrect discussion history.")
                saved = read_json(local_path(root, f"{prefix}/discussion/round_{index:02}/{role}.json"))
                require(saved == results[key], "Persisted research transcript differs from the native response.")
            prior.append({role: results[k] for role, k in keys.items()})
        require(prefix + "/plan" in model_calls and prefix + "/assessment" in model_calls,
                "The cycle lacks a MAIN research decision.")
        cycles.append({"cycle": n, "accepted": decision["accepted"], "responses": 9,
                       "common_turn_lifetime_seconds": overlap_seconds})

    final_reviews = sum("final-review-" in key for key in model_calls)
    overlap = all(value > 0 for c in cycles for value in c["common_turn_lifetime_seconds"])
    complete = (len(audited_versions) > 1 and bool(cycles) and overlap and verified_reviews >= 2
                and (len(cycles) > 1 or state["status"] == "CONVERGED" and final_reviews >= 2))
    return {"format_version": 1, "disposition": state["status"], "end_to_end_demonstrated": complete,
            "total_attempts_including_tools": usage[0], "accounted_tokens": usage[1],
            "completed_native_invocations": len(model_calls), "distinct_native_sessions": len(sessions),
            "completed_native_tokens": observed_tokens, "native_role_counts": dict(sorted(roles.items())),
            "accepted_versions": audited_versions, "complete_cycles": cycles,
            "accepted_candidate_review_count": verified_reviews, "final_review_count": final_reviews,
            "calculation_records_checked": comp_records}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path, help="Private TAMPS project directory")
    parser.add_argument("--require-e2e", action="store_true", help="Exit 2 until a complete demonstration exists")
    args = parser.parse_args()
    try:
        report = audit(args.project)
    except AuditFailure as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 1
    except (OSError, sqlite3.Error, KeyError, ValueError, TypeError):
        print('{"error":"Project evidence is missing, unreadable or inconsistent."}', file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2, sort_keys=True))
    return 2 if args.require_e2e and not report["end_to_end_demonstrated"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
