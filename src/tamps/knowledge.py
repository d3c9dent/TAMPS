"""Reproducible, version-bound mathematical context derived from private project records."""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata

from .store import write_json

# Exact source substrings: lexical selection is used only for research discussion.
_SECTION = re.compile(r"(?=\\(?:part|chapter|section|subsection)\*?(?:\[|\{)|\\begin\{(?:theorem|proposition|lemma|corollary)\})")
_LABEL = re.compile(r"\\label\s*\{([^{}]+)\}")
_REF = re.compile(r"\\(?:ref|eqref|[cC]ref|autoref)\*?\s*\{([^{}]+)\}")
_REF_COMMAND = re.compile(r"\\[a-z@]*ref[a-z@]*\b", re.I)
_PROOF = re.compile(r"\\end\{(?P<env>theorem|proposition|lemma|corollary)\}(?P<gap>\s*)"
                   r"\\begin\{proof\}(?P<body>.*?)\\end\{proof\}", re.S)
# A proof with local definitions, labels, inputs, counters, or theorem-like declarations
# could influence later source; preserve it in the research packet.
_EFFECT = re.compile(r"\\(?:[gex]?def|let|global|new\w*|renew\w*|provide\w*|Declare\w*|"
                     r"input|include|label|setcounter|addtocounter|catcode|csname|write|read|openout)\b")


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def summarize_section(source: str) -> dict:
    labels = _LABEL.findall(source)
    refs = sorted({r.strip() for group in _REF.findall(source) for r in group.split(",")})
    removable = []
    proof = _PROOF.search(source)
    if proof and source.startswith("\\begin{" + proof["env"] + "}"):
        claim_ids = _LABEL.findall(source[:proof.start()])
        if len(claim_ids) == 1 and not _EFFECT.search(proof["body"]):
            removable.append({"claim": claim_ids[0], "start": proof.start("body"), "end": proof.end("body")})
    opaque_references = any(_REF.match(source, command.start()) is None for command in _REF_COMMAND.finditer(source))
    return {"labels": labels, "references": refs, "opaque_references": opaque_references, "proofs": removable}


def index_sources(root, sources, previous=None) -> dict:
    """Reuse content-addressed section analyses; propagate invalidations on the old and new graphs."""
    cache = root / "knowledge" / "sections-v1"
    sections: dict = {}
    reused = 0
    analyzed = 0
    owners: dict = {}
    duplicate_labels = set()
    for name, text in sorted(sources.items()):
        parts = [s for s in _SECTION.split(text) if s]
        offset = 0
        for i, part in enumerate(parts):
            sha = digest(part)
            path = cache / f"{sha}.json"
            facts = None
            if path.is_file():
                try:
                    cached = json.loads(path.read_text(encoding="utf-8"))
                    checksum = digest(json.dumps([sha, cached["analysis"]], sort_keys=True))
                    if checksum == cached["checksum"] and "opaque_references" in cached["analysis"]:
                        facts = cached["analysis"]
                except (ValueError, KeyError, TypeError):
                    # Rebuild a damaged or older cache record from the authoritative source.
                    pass
            if facts is None:
                facts = summarize_section(part)
                checksum = digest(json.dumps([sha, facts], sort_keys=True))
                write_json(path, {"analysis":facts, "checksum":checksum})
                analyzed += 1
            else:
                reused += 1
            key = f"{name}:{i}"
            sections[key] = {"file": name, "offset": offset, "sha256": sha, **facts}
            for label in facts["labels"]:
                if label in owners:
                    duplicate_labels.add(label)
                owners[label] = key
            offset += len(part)
    old = (previous or {}).get("sections", {})
    old_graph = (previous or {}).get("graph", {})
    old_owners = (previous or {}).get("owners", {})
    rebound = {label for label in set(owners) | set(old_owners) if owners.get(label) != old_owners.get(label)}
    changed = {key for key in set(old) | set(sections) if old.get(key, {}).get("sha256") != sections.get(key, {}).get("sha256")}
    graph = {}
    edges_reused = 0
    for key, sec in sections.items():
        if key in old_graph and key not in changed and not rebound.intersection(sec["references"]):
            graph[key] = old_graph[key]
            edges_reused += 1
        else:
            graph[key] = sorted({owners[r] for r in sec["references"] if r in owners})
            if key in old_graph and graph[key] != old_graph[key]:
                changed.add(key)
    affected = set(changed)
    while True:
        extra = {key for g in (old_graph, graph) for key, deps in g.items() if affected.intersection(deps)}
        if extra <= affected:
            break
        affected.update(extra)
    return {"sections": sections, "graph": graph, "owners": owners, "duplicate_labels": sorted(duplicate_labels),
            "changed": sorted(changed), "affected": sorted(affected), "outgoing_edges_reused":edges_reused, "analyses_new": analyzed, "analyses_reused": reused}


def select_discussion(sources, index, contract, previous_rounds) -> tuple[dict, list]:
    """Keep all claims, definitions, prose, macros and relevant proof bodies. Omit only named auxiliary proofs."""
    if not previous_rounds or index["duplicate_labels"]:
        return sources, []
    owners = index["owners"]
    claims = {c["id"]: c for c in contract["results"]}
    if any(section.get("opaque_references", True) or any(ref not in owners for ref in section["references"])
           for section in index["sections"].values()):
        return sources, []
    # Dynamic or foreign dependencies cannot safely be reconstructed from labels.
    aliases: dict[str, str] = {}
    for key, claim in claims.items():
        for alias in (key, *claim["labels"]):
            if alias in aliases and aliases[alias] != key:
                return sources, []
            aliases[alias] = key
    if any(dep not in aliases for claim in claims.values() for dep in claim["dependencies"]):
        return sources, []
    discussed = json.dumps(previous_rounds, ensure_ascii=False)
    seeds = {c["id"] for c in claims.values() if c["protected"] or
             any(alias in discussed for alias in [c["id"], *c["labels"]] if alias)}
    if any(not any(a in owners for a in [key, *claims[key]["labels"]]) for key in seeds):
        return sources, []
    while True:
        expanded = {aliases[d] for key in seeds for d in claims[key]["dependencies"]}
        if expanded <= seeds:
            break
        seeds.update(expanded)
    included_sections = {owners[a] for key in seeds for a in [key, *claims[key]["labels"]] if a in owners}
    while True:
        deps = {d for key in included_sections for d in index["graph"][key]}
        if deps <= included_sections:
            break
        included_sections.update(deps)
    removals: dict[str, list] = {}
    markers = []
    for key, section in index["sections"].items():
        if key in included_sections:
            continue
        for proof in section["proofs"]:
            label = proof["claim"]
            if label not in aliases or claims[aliases[label]]["protected"]:
                continue
            start, end = [section["offset"] + proof[k] for k in ("start", "end")]
            name = section["file"]
            # Small proofs cost less to transmit than their omission manifest.
            if end - start < 360:
                continue
            text = sources[name][start:end]
            marker = f"[TAMPS omitted auxiliary proof body for {label}; complete text available on request.]"
            removals.setdefault(name, []).append((start, end, marker))
            markers.append({"id": label, "file": name, "sha256": digest(text), "characters": len(text)})
    result = dict(sources)
    for name, spans in removals.items():
        for start, end, marker in sorted(spans, reverse=True):
            result[name] = result[name][:start] + marker + result[name][end:]
    return result, markers


def research_memory(ctx, cycles, contract, version, index) -> dict:
    """Classify source/audit evidence separately from unverified proposals and counterexamples."""
    attempts = []
    for c in cycles:
        for rel in c["attempts"]:
            record = json.loads((ctx.root / rel).read_text(encoding="utf-8"))
            attempts.append({"cycle": c["cycle"], "strategy": c["strategy"], "accepted": record["accepted"],
                             "obstructions": record["issues"], "rationale": record["rationale"], "evidence": rel})
    claims = []
    checked_proofs = []
    if version:
        row = ctx.store.db.execute("SELECT decision,digest,task,path FROM versions WHERE version=?", (version,)).fetchone()
        decision = json.loads(row[0])
        checks = [r["protected_results"] for r in decision.get("reviews", [])]
        proof = ctx.root / row[2] / "derivation.json"
        if len(checks) >= 2 and proof.is_file():
            checked_proofs.append({"source_tree_sha256":row[1], "accepted_source":row[3],
                                   "proof_author_derivation":json.loads(proof.read_text())["derivation"],
                                   "review_reconstructions":[r["reconstruction"] for r in decision["reviews"]],
                                   "verification_decision":row[2]+"/verification/decision.json",
                                   "scope":"The accepted manuscript and the reviewers' stated scopes."})
        for claim in contract["results"]:
            if claim["protected"] and len(checks) >= 2 and all(
                any(r["id"] == claim["id"] and r["passed"] for r in review) for review in checks
            ):
                claims.append({"contract_record": claim, "source_tree_sha256": row[1],
                               "review_count": len(checks), "scope": "independently AI-reviewed protected result"})
    counterexamples = []
    for cycle in cycles:
        for role in ("A", "B", "C"):
            rel = f"iterations/cycle_{cycle['cycle']:04}/discussion/round_03/{role}.json"
            path = ctx.root / rel
            if path.is_file():
                item = json.loads(path.read_text(encoding="utf-8"))
                counterexamples.append({"cycle":cycle["cycle"], "role":role, "proposed":item["counterexamples"], "source":rel})
    return {"version":version, "frozen_contract":contract, "reviewed_claims":claims, "checked_proofs":checked_proofs, "attempts": attempts,
            "counterexample_hypotheses":counterexamples, "remaining_obstructions":
            [{"cycle": c["cycle"], "obstructions": c["obstructions"]} for c in cycles],
            "dependencies":index["graph"]}


def compact_build(build):
    """Keep every diagnostic line and stage result. Full process streams are persisted in build.json."""
    if not build.get("ok"):
        return build
    summary = {k: v for k, v in build.items() if k != "runs"}
    runs = []
    for run in build.get("runs", []):
        diagnostics = [line for field in ("stdout", "stderr") for line in run.get(field, "").splitlines()
                       if re.search(r"warning|error|undefined|missing|multiply.defined|overfull|underfull", line, re.I)]
        runs.append({"tool": run.get("argv", ["unknown"])[0], "ok": run.get("ok"),
                     "exit_code": run.get("exit_code"), "stderr":run.get("stderr", ""), "diagnostics":diagnostics})
    summary["runs"] = runs
    return summary


def bind_quotes(contract, sources):
    """Losslessly identify source quotations already present in the same model packet."""
    claims = []
    for item in contract["results"]:
        text = sources.get(item["file"], "")
        quote = item["statement_quote"]
        start = text.find(quote)
        if len(quote) > 100 and start >= 0:
            retained = {key: value for key, value in item.items() if key != "statement_quote"}
            retained["statement_quote_span"] = [start, start + len(quote)]
            claims.append(retained)
        else:
            claims.append(item)
    return {**contract, "results": claims}


def repair_context(result, previous_author):
    """Remove passing reviewer inventories from repair traffic; retain every blocking finding."""
    return {"failed": {"issues": result["issues"], "judgment": result["judgment"],
                       "reviews": [{**{k:r[k] for k in "ABCDE" if not r[k]["passed"]},
                                    "issues": r["issues"], "protected_failures":
                                    [c for c in r["protected_results"] if not c["passed"]]}
                                   for r in result["reviews"]]},
            "previous_author_output": previous_author}


def strategy_key(value):
    """Ignore punctuation, case and Unicode presentation differences in a strategy name."""
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", value).casefold()))
