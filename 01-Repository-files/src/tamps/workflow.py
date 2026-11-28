"""Replayable mathematical research protocol. The runtime owns execution and transactions."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
from pathlib import Path
from typing import Any

from . import knowledge, literature
from . import protocol as p
from .computations import run_calculation
from .manuscript import apply_edits, compare_page_geometry, compile_project, metrics, source_bundle
from .store import Interrupted, local_path, tree_hash


async def ask(ctx, key, role, task, evidence, schema, *, reasoning=None):
    return await ctx.call(key, role, p.BOUNDARY + "\n\n" + task, evidence, schema, reasoning=reasoning)


async def concurrent(coroutines):
    """Cancel outstanding tasks on error and consume their terminal results."""
    tasks = [asyncio.create_task(job) for job in coroutines]
    try:
        return await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def independent_sessions(ctx, keys):
    sessions = [ctx.receipt(key)["session_id"] for key in keys]
    if len(set(sessions)) != len(sessions):
        raise RuntimeError("Native sessions overlap across independent investigator or reviewer calls.")


def source_problems(contract, original):
    claims = contract["results"]
    problems = []
    if not any(item["protected"] for item in claims):
        problems.append("The contract identifies no protected mathematical result.")
    ids = [item["id"] for item in claims]
    if len(ids) != len(set(ids)) or any(not key.strip() for key in ids):
        problems.append("Contract result identifiers must be nonempty and unique.")
    for item in claims:
        quote = item["statement_quote"]
        if not quote.strip() or quote not in original.get(item["file"], ""):
            problems.append(f"Result {item['id']} has no exact source witness in {item['file']}.")
        if not item["conclusions"].strip():
            problems.append(f"Result {item['id']} has no stated conclusion.")
    return problems


async def confirm_error(ctx, key, original, claims, alleged):
    verdicts = await concurrent(
        ask(ctx, f"{key}/{role}", role, "Independently test the alleged error in the original manuscript. "
            "Provide a mathematical reconstruction or counterexample and identify the affected results.",
            {"original": original, "contract": claims, "alleged_errors": alleged}, p.BASELINE_REVIEW)
        for role in ("REVIEW_1", "REVIEW_2")
    )
    confirmed = all(v["error_confirmed"] and v["derivation"].strip() and v["affected_results"] for v in verdicts)
    status = "BASELINE_ERROR" if confirmed else "BLOCKED_MATHEMATICS"
    ctx.end(status, {"reason": "Original mathematical error reported; see independent reconstructions.",
                     "allegations": alleged, "reviews": verdicts})


async def freeze(ctx, original):
    ctx.mark(phase="contract", objective="Freeze all original mathematical claims and their scope")
    evidence = {"entry": ctx.entry, "original": original}
    audit_schema = p.obj(complete=p.BOOL, omissions=p.STRINGS, reasoning=p.TEXT)
    for attempt in (1, 2):
        contract = await ask(ctx, f"contract/extract-{attempt}", "MAIN", p.CONTRACT_TASK, evidence, p.CONTRACT)
        problems = source_problems(contract, original)
        audit = await ask(ctx, f"contract/audit-{attempt}", "REVIEW_1",
                          "Independently inventory the original statements and compare them with the proposed "
                          "contract. Check all principal results are protected, every supporting result is "
                          "accounted for and every quantitative scope is preserved. Identify concrete omissions.",
                          {"original": original, "proposed_contract": contract}, audit_schema)
        if not audit["complete"] or not audit["reasoning"].strip() or audit["omissions"]:
            problems.extend(audit["omissions"] or ["Independent contract inventory did not pass."])
        ctx.save(f"contract/audit-{attempt}.json", {"audit": audit, "problems": problems})
        if not problems:
            ctx.save("contract/frozen.json", contract)
            return contract
        evidence = {**evidence, "previous_contract": contract, "repair_obligations": problems}
    ctx.end("BLOCKED_MATHEMATICS", {"reason": "A complete grounded contract could not be established.",
                                    "obstructions": problems})
    return None


def recent_history(cycles):
    fields = ("cycle", "accepted", "strategy", "rationale", "obstructions", "assessment", "version")
    return [{k: cycle[k] for k in fields if k in cycle} for cycle in cycles]


async def run_round(ctx, key, requests):
    """One retry unit is one concurrent discussion round; all receipts remain billable."""
    keys = [request[0] for request in requests]
    retry = ctx.config["runtime"]["retries"]
    if any(ctx.config["resources"][k] is not None for k in ("max_tokens", "max_cost")):
        retry = 0
    for number in range(retry + 1):
        ctx.check()
        sealed = ctx.store.prepare_round(key, keys)
        try:
            # Sealed calls validate their input fingerprints and return the persisted results.
            answers = await concurrent(ctx.call(*request, retries=0) for request in requests)
            ctx.store.seal_round(key, keys)
            return answers
        except Interrupted:
            raise
        except RuntimeError:
            if sealed or number == retry:
                raise
            await asyncio.sleep(min(2 ** number, 8))
    raise AssertionError("Unreachable round retry state")


async def discussion(ctx, prefix, base, common, n, source_index=None):
    rounds: list[dict] = []
    for index, (instructions, schema) in enumerate(p.ROUND, 1):
        ctx.mark(phase="discussion", cycle=n, discussion_round=index)
        requests = []
        key = f"{prefix}/r{index}"
        selected = base
        omitted: list[dict] = []
        if source_index and ctx.config["research"]["context_policy"] == "dependency_aware":
            selected, omitted = knowledge.select_discussion(base, source_index, common["contract"], rounds)
        ctx.save(f"{prefix}/knowledge/round_{index:02}-selection.json", {"omitted_proofs": omitted})
        for role, role_task in p.ROLE.items():
            # The durable own-role transcript carries mathematical continuity across fresh executions.
            memory = []
            for previous in ctx.cycles:
                fn = ctx.root / f"iterations/cycle_{previous['cycle']:04}/discussion/round_03/{role}.json"
                if fn.is_file():
                    prior = json.loads(fn.read_text(encoding="utf-8"))
                    memory.append({k: prior[k] for k in ("plan", "missing_lemmas", "counterexamples")})
            task = p.BOUNDARY + "\n\n" + role_task + " " + instructions
            task += (" Cite exact claim labels and decisive identities. Keep each field concise; "
                     "avoid restating the same derivation in multiple fields. Preserve every needed condition.")
            evidence = {**common, "accepted": selected, "prior_rounds": list(rounds), "own_prior_cycles": memory}
            if source_index and ctx.config["research"]["context_policy"] == "dependency_aware":
                evidence["contract"] = knowledge.bind_quotes(common["contract"], selected)
                task += " Any statement_quote_span is an exact pair of Python character offsets into its supplied file."
            if omitted:
                evidence["omitted_auxiliary_proofs"] = omitted
            requests.append((f"{key}/{role}", role, task, evidence, schema))
        answers = dict(zip(p.ROLE, await run_round(ctx, key, requests)))
        independent_sessions(ctx, [f"{prefix}/r{j}/{role}" for j in range(1, index + 1) for role in p.ROLE])
        for role, answer in answers.items():
            ctx.save(f"{prefix}/discussion/round_{index:02}/{role}.json", answer)
        rounds.append(answers)
    return rounds


async def get_references(ctx, prefix, plan, contract):
    policy = ctx.config["literature"]["policy"]
    authorized = policy == "always" or (policy == "auto" and plan["need_literature"])
    gate = {"policy": policy, "authorized": authorized, "reason": plan["literature_reason"]}
    ctx.mark(literature="retrieving primary sources" if authorized else "skipped by policy or MAIN")
    ctx.save(f"{prefix}/literature/gate.json", gate)
    if not authorized:
        return {"verified": [], "unresolved": [], "unavailable": False}
    def retrieve():
        data = literature.lookup(plan["public_keywords"], plan["arxiv_ids"])
        if data["unavailable"] and not data["sources"]:
            ctx.save(f"{prefix}/literature/retrieval-error.json", data)
            raise RuntimeError("Authorized literature retrieval unavailable: " + "; ".join(data["issues"]))
        return data

    raw = await ctx.step(f"{prefix}/lookup", retrieve)
    ctx.save(f"{prefix}/literature/retrieved.json", raw)
    findings = await ask(ctx, f"{prefix}/references", "LITERATURE",
                         "Check actual retrieved original passages against the frozen contract. For every useful "
                         "result give the exact source id, theorem number or locator, verbatim statement quote, "
                         "hypotheses, conclusion, precise applicability and limitations. Flag anything missing. "
                         "Do not certify a theorem from its abstract or title.",
                         {"objective": plan["objective"], "contract": contract, "retrieved": raw}, p.REFERENCES)
    result = literature.grounded_checks(raw, findings)
    result["unavailable"] = raw["unavailable"] and not raw["sources"]
    ctx.save(f"{prefix}/literature/assessment.json", result)
    return result


async def compute(ctx, prefix, specs, phase):
    records = []
    for i, spec in enumerate(specs):
        key = f"{prefix}/computations/{phase}/{i}"
        out = ctx.root / key
        def execute(spec=spec, out=out):
            result = run_calculation(spec, out, allow_mathematica="mathematica" in ctx.config["tools"]["allowed_adapters"])
            if result.get("runtime_error"):
                raise RuntimeError(f"Computation runtime unavailable: {result['error']}")
            return result

        record = await ctx.step(key, execute)
        records.append({"spec": spec, "receipt": record})
    return records


def prepare_tree(base: Path, target: Path, edits: list[dict]) -> dict:
    target.parent.mkdir(parents=True, exist_ok=True)
    # This private path belongs to this one serialized attempt. A SIGKILL
    # can leave a partial edit there before the candidate directory is renamed.
    stage = target.parent / ".tamps-assembly"
    try:
        if stage.exists():
            shutil.rmtree(stage)
        stage.mkdir(mode=0o700)
        try:
            tree = stage / "source"
            apply_edits(base, tree, edits)
            if source_bundle(base) == source_bundle(tree):
                raise ValueError("The candidate leaves all source text unchanged.")
            if target.exists():
                if tree_hash(tree) != tree_hash(target):
                    raise ValueError("The replayed candidate differs from its persisted source.")
            else:
                os.rename(tree, target)
        finally:
            shutil.rmtree(stage)
    except (ValueError, OSError, RuntimeError) as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "error": ""}


def review_problems(review, protected, source_ids):
    problems = []
    for gate in "ABCDE":
        if not review[gate]["passed"] or not review[gate]["evidence"].strip():
            problems.append(f"Gate {gate}: {review[gate]['evidence'] or 'missing evidence'}")
    checks = review["protected_results"]
    checked = [r["id"] for r in checks]
    if len(checked) != len(set(checked)) or set(checked) != protected:
        problems.append("Gate A: incomplete or duplicate protected-result coverage.")
    problems.extend(f"Gate A ({r['id']}): {r['comparison'] or 'missing comparison'}" for r in checks
                    if not r["passed"] or not r["comparison"].strip())
    if not review["reconstruction"].strip():
        problems.append("Gate B: proof reconstruction is missing.")
    if not set(review["new_source_ids"]).issubset(source_ids):
        problems.append("Gate B: a newly used external result lacks checked original-source evidence.")
    for side in ("before", "after"):
        if not review[side]["readability"].strip() or not review[side]["quantitative_strength"].strip():
            problems.append(f"Gate E: missing {side} readability or quantitative assessment.")
    problems.extend(review["issues"])
    return problems


def has_new_evidence(text):
    return text.lower().strip().rstrip(".").strip() not in {
        "", "none", "n/a", "no", "no new information", "no new evidence",
    }


def authorized_calculations(ctx, specs):
    settings = ctx.config["mathematics"]
    allowed = set(ctx.config.get("tools", {}).get("allowed_adapters", ["python", "sympy", "sage", "lean"]))
    forbidden = [s["adapter"] for s in specs if s["adapter"] not in allowed or
                 (not settings["symbolic_computation"] and s["adapter"] in {"sympy", "sage", "mathematica"})]
    problems = [f"Computation adapter disabled by project policy: {name}" for name in forbidden]
    for spec in specs:
        purpose = spec.get("purpose")
        if purpose in {"symbolic_computation", "numerical_experiments", "counterexample_search"} and not settings[purpose]:
            problems.append(f"Computation purpose disabled by project policy: {purpose}")
    return problems


def selected_effort(plan, kind):
    effort = plan.get("reasoning_allocation", {}).get(kind, "configured")
    return None if effort == "configured" else effort


async def attempt(ctx, prefix, num, base_path, source, common, plan, references, records, prev, base_build):
    key = f"{prefix}/attempt_{num}"
    result: dict[str, Any] = {"attempt": num, "accepted": False, "issues": [], "reviews": []}
    sources = {ref["source_id"] for ref in references}
    ctx.mark(phase="construction", verification="pending", objective=plan["objective"])
    evidence = {**common, "accepted": source, "plan": plan, "checked_sources": references,
                "computations": records, "targeted_repair": prev}
    draft = await ask(ctx, f"{key}/author", "A", p.AUTHOR_TASK, evidence, p.CANDIDATE,
                      reasoning=selected_effort(plan, "author"))
    ctx.save(f"{key}/derivation.json", draft)
    problems = result["issues"]
    if draft["status"] != "complete" or draft["missing"]:
        problems.extend(draft["missing"] or ["The proof author reported an incomplete derivation."])
    if not all((draft["derivation"].strip(), draft["benefit"].strip(), draft["edits"])):
        problems.append("Candidate lacks a derivation, mathematical benefit, or source edits.")
    if not set(draft["new_source_ids"]).issubset(sources):
        problems.append("The candidate relies on an unchecked external theorem.")
    tree = ctx.root / key / "source"
    if not problems:
        edited = await ctx.step(f"{key}/edit", lambda: prepare_tree(base_path, tree, draft["edits"]))
        if not edited["ok"]:
            problems.append(edited["error"])
    if not problems:
        ctx.mark(phase="verification", verification="compiling candidate")
        digest = await ctx.step(f"{key}/candidate-digest", lambda: tree_hash(tree))
        if tree_hash(tree) != digest:
            raise RuntimeError("Candidate tree differs from its persisted digest.")
        result["candidate_sha256"] = digest
        earlier = ctx.prior_version(digest, key)
        if earlier is not None:
            result["earlier_accepted_version"] = earlier
        build_path = ctx.root / key / "build"
        build = await ctx.step(f"{key}/compile", lambda: compile_checked(tree, ctx.entry, build_path))
        ctx.save(f"{key}/verification/compile.json", build)
        if not build["ok"]:
            problems.append(f"Gate D: {build['error']}")
        else:
            geometry = compare_page_geometry(base_build, build)
            result["geometry_check"] = geometry
            if geometry["status"] in {"changed", "uncomparable"}:
                problems.append(f"Gate D: {geometry['detail']}")
    if not problems:
        replay = await compute(ctx, key, plan["calculations"], "reproduction")
        for initial, repeated in zip(records, replay):
            x, y = initial["receipt"], repeated["receipt"]
            if not x["ok"] or not y["ok"] or x["result"] != y["result"]:
                problems.append("Gate C: computation failed or produced a different result on reproduction.")
        before = common["metrics"]
        after = metrics(tree, build["pages"])
        ctx.save(f"{key}/verification/complexity.json", {"before": before, "after": after})
        if tree_hash(tree) != digest:
            raise RuntimeError("Candidate source changed during compilation or computation.")
        independent = {"contract": common["contract"], "candidate_sha256": digest, "entry": ctx.entry, "accepted": source,
                       "candidate": source_bundle(tree), "references": references, "compilation": knowledge.compact_build(build),
                       "geometry_check": result["geometry_check"],
                       "computations": {"initial": records, "reproduced": replay}, "structural_metrics":
                       {"before": before, "after": after}}
        ctx.mark(verification="independent reviews A–E")
        count = ctx.config["verification"]["independent_reviewers"]
        reviews = await concurrent(ask(ctx, f"{key}/review-{i}", f"REVIEW_{i}", p.REVIEW_TASK, independent, p.REVIEW,
                                       reasoning=selected_effort(plan, "reviewer"))
                                   for i in range(1, count + 1))
        independent_sessions(ctx, [f"{key}/author", *(f"{key}/review-{i}" for i in range(1, count + 1))])
        protected = {c["id"] for c in common["contract"]["results"] if c["protected"]}
        for i, review in enumerate(reviews, 1):
            problems.extend(f"Reviewer {i}: {issue}" for issue in review_problems(review, protected, sources))
            ctx.save(f"{key}/verification/review-{i}.json", review)
        result.update(reviews=reviews, pdf=f"{key}/build/manuscript.pdf", pages=build["pages"], metrics=after,
                      computations=replay, references=references)
    ctx.mark(verification="MAIN disposition")
    judgment_task = ("Decide accept, repair or reject. Acceptance requires all independent gates, a "
                     "complete derivation and a concrete mathematical simplification. Identify exactly "
                     "which proof mechanisms changed. For a repair prescribe mathematically targeted changes.")
    restoring = "earlier_accepted_version" in result
    if restoring:
        judgment_task += (
            " This candidate exactly reproduces an earlier accepted source tree. Identify the new mathematical "
            "information that warrants reinstating it, and justify its benefit over the current accepted "
            "proof. If either is missing, reject or prescribe a targeted mathematical repair."
        )
    judgment = await ask(ctx, f"{key}/judgment", "MAIN", judgment_task, {"plan": plan, "draft": draft,
                         "findings": result}, p.RETURN_JUDGMENT if restoring else p.JUDGMENT)
    if restoring and judgment["action"] == "accept" and not all(
        has_new_evidence(judgment[field]) for field in ("new_mathematical_information", "reason_to_reinstate")
    ):
        problems.append("Gate E: an exact earlier version lacks new mathematical evidence or a reason to reinstate it.")
    result["judgment"] = judgment
    result["rationale"] = judgment["rationale"]
    if judgment["action"] == "accept" and judgment["rationale"].strip() and not problems and result["reviews"]:
        result["accepted"] = True
        result["version"] = ctx.commit(key, tree, dict(result))
    elif judgment["action"] == "accept" and problems:
        result["rationale"] += " Gate failures prevented acceptance."
    ctx.save(f"{key}/verification/decision.json", result)
    if not result["accepted"]:
        ctx.save(f"rejected/{prefix.split('/')[-1]}-attempt_{num}.json", result)
    return result


async def assess_cycle(ctx, prefix, decision, contract, original, common, stagnation, accepted_evidence):
    threshold = ctx.config["convergence"]["stagnation_cycles"]
    evaluation = await ask(ctx, f"{prefix}/assessment", "MAIN",
                           "Decide whether to continue, converge, or report a genuine mathematical obstruction. "
                           "Inventory remaining difficult structures, examine previously unexplored approaches "
                           "and remaining obstructions. Explain why further work is or is not justified now. "
                           "Convergence requires the configured consecutive complete non-improving cycles. "
                           "Review the accepted manuscript independently of rejected candidates. Never infer "
                           "global proof minimality. Resource limits are handled separately by the scheduler.",
                           {"contract": contract, "accepted": source_bundle(ctx.accepted), "cycle_decision": decision,
                            "prior_cycles": common["history"], "consecutive_stagnant": stagnation,
                            "required_stagnation": threshold}, p.ASSESS)
    decision["assessment"] = evaluation
    if evaluation["action"] == "blocked" and evaluation["obstructions"] and evaluation["rationale"].strip():
        return "BLOCKED_MATHEMATICS"
    if evaluation["action"] != "converge" or stagnation < threshold or not evaluation["rationale"].strip():
        return None
    ctx.mark(verification="final independent mathematical and convergence review")
    history = recent_history([*ctx.cycles, decision])
    for item in history:
        cycle_key = f"iterations/cycle_{item['cycle']:04}"
        sessions = {ctx.receipt(f"{cycle_key}/r{n}/{role}")["session_id"]
                    for n in (1, 2, 3) for role in ("A", "B", "C")}
        item["distinct_discussion_sessions"] = len(sessions)
    independent = {"contract": contract, "original": original, "accepted": source_bundle(ctx.accepted),
                   "convergence_rationale": evaluation, "completed_cycles": history,
                   "consecutive_stagnant": stagnation, "required_stagnation": threshold,
                   "accepted_evidence": accepted_evidence}
    reviews = await concurrent(ask(ctx, f"{prefix}/final-review-{i}", f"REVIEW_{i}",
                                   "Independently reconstruct the accepted proofs and assess the original contract "
                                   "and the convergence rationale. Identify unexamined worthwhile routes or open "
                                   "proof obligations. Use issues for unresolved defects that block convergence and observations "
                                   "for informational comments. Convergence is a scoped research judgment.",
                                   independent, p.FINAL_REVIEW)
                               for i in range(1, ctx.config["verification"]["independent_reviewers"] + 1))
    independent_sessions(ctx, [f"{prefix}/assessment", *(
        f"{prefix}/final-review-{i}" for i in range(1, ctx.config["verification"]["independent_reviewers"] + 1))])
    decision["final_reviews"] = reviews
    ctx.save(f"{prefix}/verification/final-reviews.json", reviews)
    failures = []
    for index, review in enumerate(reviews, 1):
        for field in ("accepted_proof_valid", "contract_complete_and_preserved", "convergence_justified",
                      "reconstruction", "assessment"):
            if not review[field] or isinstance(review[field], str) and not review[field].strip():
                failures.append(f"Reviewer {index}: missing or negative {field}")
        failures.extend(f"Reviewer {index}: {issue}" for issue in review["issues"])
    permitted = not failures
    final = await ask(ctx, f"{prefix}/termination", "MAIN",
                      "Evaluate the independent final reports. Converge only if all accepted proofs and the "
                      "convergence rationale passed; otherwise continue on the stated route or explicitly "
                      "report the remaining mathematical obstruction. Explain the scope of termination.",
                      {"assessment": evaluation, "reviews": reviews, "all_passed": permitted, "blocking_findings": failures}, p.ASSESS)
    decision["termination_review"] = final
    if permitted and final["action"] == "converge" and final["rationale"].strip():
        return "CONVERGED"
    decision["obstructions"].extend(x for review in reviews for x in review["issues"])
    if final["action"] == "blocked" and final["obstructions"] and final["rationale"].strip():
        return "BLOCKED_MATHEMATICS"
    return None


def finish(ctx, status, decision):
    report = {"status": status, "accepted_version": ctx.version, "cycles": len(ctx.cycles),
              "decision": decision, "verification": "Independent AI mathematical review",
              "scope": "Convergence concerns the explored approaches and the frozen contract."}
    ctx.save("final/decision.json", report)
    ctx.end(status, report)


async def run_workflow(ctx):
    """Run from the last complete cycle. All model and tool keys are stable across a restart."""
    ctx.check()
    ctx.source_library = None
    if ctx.cycles and ctx.cycles[-1].get("terminal"):
        finish(ctx, ctx.cycles[-1]["terminal"], ctx.cycles[-1])
        return
    original_path = ctx.root / "original"
    original = source_bundle(original_path)
    build_dir = ctx.root / "baseline-build"
    build = await ctx.step("baseline/compile", lambda: compile_checked(original_path, ctx.entry, build_dir))
    ctx.save("contract/baseline-build.json", build)
    if not build["ok"]:
        ctx.end("BASELINE_ERROR", {"reason": "Original manuscript compilation or integrity check failed.",
                                   "compilation": build})
        return
    contract = await freeze(ctx, original)
    if contract is None:
        return
    if contract["baseline_errors"]:
        await confirm_error(ctx, "baseline/error", original, contract, contract["baseline_errors"])
        return

    while True:
        ctx.check()
        cycles = ctx.cycles
        n = len(cycles) + 1
        limit = ctx.config["convergence"]["max_cycles"]
        if limit is not None and n > limit:
            finish(ctx, "BUDGET_EXHAUSTED", {"reason": "Configured cycle limit reached.", "max_cycles": limit})
            return
        prefix = f"iterations/cycle_{n:04}"
        # A crash after commit and before finish_cycle must still replay against the old input.
        current = {"path": ctx.accepted.relative_to(ctx.root).as_posix(), "version": ctx.version}
        pin = await ctx.step(f"{prefix}/base", lambda current=current: current)
        base_path = ctx.root / pin["path"]
        accepted = source_bundle(base_path)
        previous: dict = next((c for c in reversed(cycles) if c["accepted"]), {})
        before = previous.get("metrics") or metrics(base_path, build["pages"])
        common = {"entry": ctx.entry, "contract": contract, "history": recent_history(cycles),
                  "metrics": before, "mathematics_policy": ctx.config["mathematics"]}
        ctx.source_library = {"original": original, "accepted": accepted}
        prior_index = None
        prior_path = ctx.root / f"iterations/cycle_{n-1:04}/knowledge/accepted-index.json"
        if prior_path.is_file():
            prior_index = json.loads(prior_path.read_text(encoding="utf-8"))
        source_index = await ctx.step(f"{prefix}/index", lambda: knowledge.index_sources(
            ctx.root, accepted, prior_index))
        ctx.save(f"{prefix}/knowledge/index.json", source_index)
        memory = knowledge.research_memory(ctx, cycles, contract, pin["version"], source_index)
        ctx.save(f"{prefix}/knowledge/memory.json", memory)
        if memory["checked_proofs"]:
            common["verified_knowledge"] = {
                "accepted_version": pin["version"], "tree_sha256":memory["checked_proofs"][0]["source_tree_sha256"],
                "checked_result_ids":[r["contract_record"]["id"] for r in memory["reviewed_claims"]],
                "scope":"Independent AI review of the current accepted source under the frozen contract."}
        if memory["attempts"]:
            common["failed_routes"] = [{"cycle": item["cycle"], "strategy": item["strategy"],
                                       "obstructions": item["obstructions"]} for item in memory["attempts"]
                                      if not item["accepted"]]
        question = ctx.config["research"]["question"]
        if question:
            common["operator_research_question"] = question
        rounds = await discussion(ctx, prefix, accepted, common, n, source_index)
        limited = not all(common["mathematics_policy"][name] for name in (
            "symbolic_computation", "numerical_experiments", "counterexample_search"))
        plan_schema = p.POLICY_PLAN if limited else p.PLAN
        task = p.PLAN_TASK
        allowed = ctx.config["research"]["allowed_reasoning"]
        if allowed:
            levels = p.choice("configured", *allowed)
            plan_schema = p.obj(**plan_schema["properties"], reasoning_allocation=p.obj(
                author=levels, reviewer=levels, rationale=p.TEXT))
            task += (" Allocate operator-authorized reasoning levels to proof construction and independent review "
                     "according to the mathematical difficulty. Explain the allocation. Preserve all review gates.")
        if question:
            task += (" Address the operator research question while preserving all contract and review requirements. "
                     "A computational witness must be reproducible and bounded in scope.")
        if limited:
            task += " Honor all mathematics_policy flags and declare the purpose of each calculation."
        plan = await ask(ctx, f"{prefix}/plan", "MAIN", task,
                         {**common, "accepted": accepted, "discussion": rounds,
                          "literature_policy": ctx.config["literature"]["policy"]}, plan_schema)
        ctx.mark(phase="direction", objective=plan["objective"], main_decision=plan["action"])
        ctx.save(f"{prefix}/mathematics/plan.json", plan)
        findings = await get_references(ctx, prefix, plan, contract)
        if plan["action"] == "baseline_error":
            await confirm_error(ctx, f"{prefix}/baseline-error", original, contract, plan["obstructions"])
            return
        decision: dict[str, Any] = {"cycle": n, "base_version": pin["version"], "accepted": False,
                                    "strategy": plan["strategy"], "obstructions": list(plan["obstructions"]),
                                    "rationale": plan["objective"], "version": pin["version"], "attempts": []}
        prior_refs = previous.get("references", [])
        references = prior_refs + [r for r in findings["verified"] if r not in prior_refs]
        obstacles = authorized_calculations(ctx, plan["calculations"])
        strategy = knowledge.strategy_key(plan["strategy"])
        if any(not c["accepted"] and knowledge.strategy_key(c["strategy"]) == strategy for c in cycles):
            if not has_new_evidence(plan["new_information"]):
                obstacles.append("Repeated failed strategy has no new mathematical evidence.")
        attempted = [item for item in memory["attempts"] if
                     knowledge.strategy_key(item["strategy"]) == strategy]
        if (attempted and not attempted[-1]["accepted"] and not has_new_evidence(plan["new_information"])
                and not obstacles):
            obstacles.append("The proposed strategy matches a recorded failed proof attempt with no new evidence.")
        previously_failed = (attempted and not attempted[-1]["accepted"]) or any(
            not c["accepted"] and knowledge.strategy_key(c["strategy"]) == strategy for c in cycles)
        if plan["action"] == "construct" and previously_failed and not obstacles:
            prior_attempts = [c for c in cycles if knowledge.strategy_key(c["strategy"]) == strategy]
            check = await ask(ctx, f"{prefix}/new-evidence", "C",
                              "Compare the claimed new evidence with the actual previous failure. Identify the "
                              "specific new identity, estimate, lemma or counterexample and whether it gives a "
                              "mathematical reason to retry this route. Reject a paraphrase or a promise to try.",
                              {"plan":plan, "earlier_attempts":attempted, "earlier_cycles":recent_history(prior_attempts),
                               "current_syntheses":rounds[-1], "contract":contract, "accepted":accepted},
                              p.obj(justifies_retrial=p.BOOL, comparison=p.TEXT))
            ctx.save(f"{prefix}/mathematics/retrial.json", check)
            if not check["justifies_retrial"] or not check["comparison"].strip():
                obstacles.append("Critic identified no new mathematical evidence for the repeated route: "
                                 + check["comparison"])
        decision["obstructions"].extend(obstacles)
        if plan["action"] == "construct" and not obstacles:
            base_build = build
            if pin["version"]:
                if previous.get("version") != pin["version"]:
                    raise RuntimeError("Cannot locate the pinned accepted version's compilation evidence.")
                acceptance = local_path(ctx.root, previous["pdf"]).parents[1]
                base_build = json.loads((acceptance / "verification/compile.json").read_text(encoding="utf-8"))
            initial = await compute(ctx, prefix, plan["calculations"], "initial")
            feedback = None
            max_attempts = 2 if ctx.config["verification"]["auto_repair"] else 1
            for num in range(1, max_attempts + 1):
                result = await attempt(ctx, prefix, num, base_path, accepted,
                                       {**common, "research_syntheses": rounds[-1]}, plan, references,
                                       initial, feedback, base_build)
                decision["attempts"].append(f"{prefix}/attempt_{num}/verification/decision.json")
                decision["obstructions"].extend(result["issues"])
                decision["rationale"] = result["rationale"]
                if result["accepted"]:
                    for field in ("accepted", "version", "pdf", "pages", "metrics", "references", "computations"):
                        decision[field] = result[field]
                    break
                if result["judgment"]["action"] != "repair" or not result["judgment"]["targeted_changes"]:
                    break
                feedback = knowledge.repair_context(result, json.loads(
                    (ctx.root / prefix / f"attempt_{num}/derivation.json").read_text(encoding="utf-8")))
        stagnation = 0
        for item in reversed([*cycles, decision]):
            if item["accepted"]:
                break
            stagnation += 1
        evidence = {"baseline_build": knowledge.compact_build(build), "latest_metrics": decision.get("metrics", before),
                    "references": decision.get("references", prior_refs),
                    "computations": [c.get("computations", []) for c in [*cycles, decision] if c["accepted"]],
                    "accepted_pdf": decision.get("pdf", previous.get("pdf", "baseline-build/manuscript.pdf"))}
        ctx.source_library = {"original": original, "accepted": source_bundle(ctx.accepted)}
        status = await assess_cycle(ctx, prefix, decision, contract, original, common, stagnation, evidence)
        decision["terminal"] = status
        ctx.save(f"{prefix}/decision.json", decision)
        # Include a final accepted revision even if no further cycle is launched.
        final_index = source_index
        if decision["accepted"]:
            final_index = knowledge.index_sources(ctx.root, source_bundle(ctx.accepted), source_index)
        ctx.save(f"{prefix}/knowledge/accepted-index.json", final_index)
        ctx.save("knowledge/current.json", knowledge.research_memory(
            ctx, [*cycles, decision], contract, ctx.version, final_index))
        ctx.finish_cycle(n, decision["accepted"], decision)
        if status:
            finish(ctx, status, decision)
            return


def compile_checked(tree, entry, out):
    result = compile_project(tree, entry, out)
    if result.get("runtime_error"):
        raise RuntimeError(f"LaTeX runtime unavailable: {result['error']}")
    return result
