"""Protocol regression tests. Scripted reviewers exercise gates; they are not mathematical validation."""

import asyncio
import hashlib
import json
import re
import shutil
import uuid
from pathlib import Path

import pytest

from tamps import literature, protocol as p, workflow
from tamps.config import load_config
from tamps.runtime import Context
from tamps.store import Store

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/telescoping/main.tex"
VALID = r"""For $n=0$ the empty sum vanishes. Otherwise expand the adjacent differences
in order. Every interior $a_j$ occurs once with each sign, while the two endpoints
occur once. Their contribution is $a_n-a_0$."""
WRONG = r"All terms cancel in pairs, so the sum equals zero."
ISSUES = {
    "incorrect": "At n=1, a_0=0 and a_1=1 give a sum of one. The endpoints do not cancel.",
    "assumptions": "The candidate excludes the endpoint n=0 and strengthens the hypotheses.",
    "conclusion": "A bound on the magnitude loses the exact signed value in the protected identity.",
    "rate": "The new O(1) remainder loses the exact zero error uniformly in the sequence.",
}
MAYBE_LONGER = VALID + r"""
To see the cancellation explicitly, fix any integer $j$ strictly between zero and $n$.
The $k=j$ summand supplies $+a_j$ and the $k=j+1$ summand supplies $-a_j$.
This matching accounts for every interior occurrence. Only the negative term at $k=1$
and the positive term at $k=n$ remain. For $n=1$ their difference is already
the sole summand. This also explains the separate empty-sum convention."""


def fixture_value(schema):
    if "enum" in schema:
        return schema["enum"][0]
    if schema["type"] == "object":
        return {key: fixture_value(value) for key, value in schema["properties"].items()}
    return {"string": "scripted fixture evidence", "boolean": True, "array": []}[schema["type"]]


class PaperFixture:
    def __init__(self, variant="valid", repair=False, refuse_final=False):
        self.variant = variant
        self.repair = repair
        self.refuse_final = refuse_final
        self.calls = []
        self.active = 0
        self.simultaneous = 0
        self.current_cycle = 0
        self.round_completed = []

    async def invoke(self, role, instruction, payload, schema):
        self.calls.append((role, payload, schema))
        response = fixture_value(schema)
        if schema == p.CONTRACT:
            claims = []
            for env, body in re.findall(r"\\begin\{(lemma|theorem)\}(.*?)\\end\{\1\}",
                                        payload["original"]["main.tex"], re.S):
                identifier = re.search(r"\\label\{([^}]+)\}", body)[1]
                claims.append({**fixture_value(p.CLAIM), "id": identifier, "file": "main.tex",
                               "statement_quote": body.strip(), "protected": env == "theorem",
                               "quantifiers": "For every permitted integer n and every real sequence",
                               "conclusions": "Exact equality", "errors_rates": "Zero error"})
            response.update(results=claims, objective="Replace the two reindexing lemmas.")
        if schema in (p.EXPLORATION, p.EXAMINATION, p.SYNTHESIS):
            self.active += 1
            self.simultaneous = max(self.active, self.simultaneous)
            await asyncio.sleep(0.004)
            self.active -= 1
            self.round_completed.append((role, len(payload["prior_rounds"])))
        if schema == p.PLAN:
            self.current_cycle += 1
            response.update(action="construct" if self.current_cycle == 1 else "defer",
                            strategy="pair interior terms", objective="Eliminate two reindexing lemmas.",
                            need_literature=False, new_information="", obstructions=[])
        if schema == p.CANDIDATE:
            tex = payload["accepted"]["main.tex"]
            issue = "valid" if payload["targeted_repair"] else self.variant
            lhs, rest = tex.split(r"\begin{lemma}", 1)
            lemmas, thm = rest.split(r"\begin{theorem}", 1)
            proof = thm.split(r"\begin{proof}", 1)[1].split(r"\end{proof}", 1)[0].strip()
            edits = [{"path": "main.tex", "before": r"\begin{lemma}" + lemmas, "after": "\n"},
                     {"path": "main.tex", "before": proof,
                      "after": WRONG if issue == "incorrect" else MAYBE_LONGER if issue == "longer" else VALID}]
            if issue == "assumptions":
                edits.append({"path": "main.tex", "before": r"$n\ge 0$", "after": r"$n\ge 1$"})
            if issue in ("conclusion", "rate"):
                edits.append({"path": "main.tex", "before": r"(a_k-a_{k-1})=a_n-a_0,",
                              "after": (r"(a_k-a_{k-1})\le |a_n-a_0|," if issue == "conclusion"
                                        else r"(a_k-a_{k-1})=a_n-a_0+O(1),")})
            response.update(status="complete", derivation=VALID, benefit="Eliminate both reindexing lemmas.",
                            edits=edits)
        if schema == p.REVIEW:
            tex = payload["candidate"]["main.tex"]
            issue = next((kind for kind, needle in [
                ("incorrect", WRONG), ("assumptions", r"For every integer $n\ge 1$"),
                ("conclusion", r"\le |a_n-a_0|"), ("rate", "+O(1),"),
            ] if needle in tex), None)
            response.update(protected_results=[{"id": "thm:sum", "passed": issue not in ("assumptions", "conclusion", "rate"),
                                                "comparison": ISSUES.get(issue, "All n >= 0 and exact equality retained.")}],
                            reconstruction=ISSUES.get(issue, VALID))
            if issue:
                gate = "B" if issue == "incorrect" else "A"
                response[gate] = {"passed": False, "evidence": ISSUES[issue]}
                response["issues"] = [ISSUES[issue]]
        if schema == p.JUDGMENT:
            # Intentionally try to accept a failed candidate unless this case tests targeted repair.
            do_repair = self.repair and payload["findings"]["issues"]
            response.update(action="repair" if do_repair else "accept",
                            rationale="Pair the interior terms in one argument.",
                            targeted_changes=[VALID] if do_repair else [])
        if schema == p.ASSESS:
            response.update(action="converge", rationale="The one-step cancellation covers arbitrary n.",
                            remaining_structures=["One endpoint identity."],
                            unexplored_approaches=["Induction adds a base case and step."],
                            obstructions=["The endpoint terms must survive."])
        if schema == p.FINAL_REVIEW and self.refuse_final:
            response.update(convergence_justified=False, issues=["An unexplored route remains."])
        return response, {"session_id": uuid.uuid4().hex, "tokens": 1, "usage": {}}


def stub_compile(tree, entry, out):
    """A software-only compiler fixture. The manuscript suite runs the TeX engine."""
    assert (tree / entry).is_file()
    out.mkdir(parents=True, exist_ok=True)
    pdf = b"test-only placeholder"
    (out / "manuscript.pdf").write_bytes(pdf)
    return {"ok": True, "pages": 1, "error": "", "runtime_error": False, "sha256": hashlib.sha256(pdf).hexdigest()}


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(workflow, "compile_project", stub_compile)
    original = tmp_path / "original"
    original.mkdir()
    shutil.copyfile(EXAMPLE, original / "main.tex")
    store = Store(tmp_path, create=True)
    store.initialize("main.tex")
    store.start(False)
    cfg = load_config()
    cfg["convergence"]["max_cycles"] = 3

    def context(**opts):
        return Context(store, cfg, PaperFixture(**opts))

    yield context
    store.close()


def run(ctx):
    asyncio.run(workflow.run_workflow(ctx))
    return ctx.store.meta["status"]


def test_three_round_barriers_role_memory_and_fresh_reviews(setup):
    ctx = setup()
    assert run(ctx) == "CONVERGED"
    assert ctx.version == 1
    assert [c["accepted"] for c in ctx.cycles] == [True, False, False]
    fixture = ctx.backend
    assert fixture.simultaneous == 3
    assert [j for _, j in fixture.round_completed] == ([0] * 3 + [1] * 3 + [2] * 3) * 3
    rounds = [x for x in fixture.calls if x[2] in (p.EXPLORATION, p.EXAMINATION, p.SYNTHESIS)]
    assert len(rounds) == 27
    for i, (_, payload, _) in enumerate(rounds):
        previous = payload["prior_rounds"]
        assert len(previous) == i // 3 % 3
        assert all(set(r) == {"A", "B", "C"} for r in previous)
        assert len(payload["own_prior_cycles"]) == i // 9
    reviews = [x for x in fixture.calls if x[2] == p.REVIEW]
    assert [role for role, _, _ in reviews] == ["REVIEW_1", "REVIEW_2"]
    assert all(not {"plan", "discussion", "prior_rounds", "targeted_repair", "derivation"} & x[1].keys()
               for x in reviews)
    assert all("research_syntheses" not in x[1] for x in reviews)
    author_inputs = [x[1] for x in fixture.calls if x[2] == p.CANDIDATE]
    assert set(author_inputs[0]["research_syntheses"]) == {"A", "B", "C"}
    assert all(x[0] != "LITERATURE" for x in fixture.calls)
    assert (ctx.root / "contract/frozen.json").is_file()
    assert len(list(ctx.root.glob("iterations/cycle_*/discussion/round_*/*.json"))) == 27
    assert (ctx.root / ctx.cycles[0]["pdf"]).is_file()
    assert (ctx.root / "original/main.tex").read_bytes() == EXAMPLE.read_bytes()


@pytest.mark.parametrize("variant", ["incorrect", "assumptions", "conclusion", "rate"])
def test_mathematical_regressions_survive_favorable_main_request(setup, variant):
    ctx = setup(variant=variant)
    ctx.config["convergence"]["max_cycles"] = 1
    assert run(ctx) == "BUDGET_EXHAUSTED"
    assert ctx.version == 0
    rejected = json.loads(next(ctx.root.glob("rejected/*.json")).read_text())
    assert any(ISSUES[variant] in item for item in rejected["issues"])


def test_targeted_repair_and_fresh_reverification(setup):
    ctx = setup(variant="incorrect", repair=True)
    assert run(ctx) == "CONVERGED"
    assert ctx.version == 1
    assert len(ctx.cycles[0]["attempts"]) == 2
    assert sum(x[2] == p.REVIEW for x in ctx.backend.calls) == 4
    assert WRONG not in (ctx.accepted / "main.tex").read_text()
    assert VALID in (ctx.accepted / "main.tex").read_text()


def test_longer_direct_argument_can_pass(setup):
    ctx = setup(variant="longer")
    assert run(ctx) == "CONVERGED"
    revised = (ctx.accepted / "main.tex").read_text()
    original_proof = EXAMPLE.read_text().split(r"\begin{proof}")[-1].split(r"\end{proof}")[0]
    assert len(MAYBE_LONGER) > len(original_proof)
    assert MAYBE_LONGER in revised
    assert r"\begin{lemma}" not in revised


def test_final_reviewer_can_prevent_convergence(setup):
    ctx = setup(refuse_final=True)
    assert run(ctx) == "BUDGET_EXHAUSTED"
    assert len(ctx.cycles[-1]["final_reviews"]) == 2
    final_packet = next(payload for _, payload, schema in ctx.backend.calls if schema == p.FINAL_REVIEW)
    assert all(item["assessment"] and item["distinct_discussion_sessions"] == 9
               for item in final_packet["completed_cycles"])
    verdict = next(payload for _, payload, _ in ctx.backend.calls if "all_passed" in payload)
    assert verdict["all_passed"] is False
    assert any("unexplored route" in reason for reason in verdict["blocking_findings"])


def test_unknown_or_incomplete_review_coverage():
    review = fixture_value(p.REVIEW)
    review.update(new_source_ids=["unknown"], protected_results=[])
    assert len(workflow.review_problems(review, {"thm:sum"}, set())) == 2


def test_literature_primary_passage_and_fabricated_quote():
    body = "A continuously differentiable function on a compact interval is Lipschitz."
    source = {"id": "1234.5678", "title": "A public source", "text": body, "url": "https://arxiv.org/html/1234.5678",
              "sha256": "example"}
    checked = {**fixture_value(p.SOURCE_CHECK), "statement_quote": body, "source_id": source["id"]}
    raw = {"sources": [source], "issues": []}
    valid = literature.grounded_checks(raw, {"verified": [checked], "unresolved": []})
    assert valid["verified"][0]["url"] == source["url"]
    checked["statement_quote"] = "A different theorem that does not occur here."
    assert not literature.grounded_checks(raw, {"verified": [checked], "unresolved": []})["verified"]


@pytest.mark.parametrize(("policy", "need", "expected"),
                         [("always", False, True), ("never", True, False), ("auto", False, False), ("auto", True, True)])
def test_literature_policy_and_worker_calls(setup, monkeypatch, policy, need, expected):
    ctx = setup()
    ctx.config["literature"]["policy"] = policy
    calls = []
    def retrieve(words, ids):
        calls.append((words, ids))
        return {"sources": [], "unavailable": False, "issues": ["No matching original."]}
    monkeypatch.setattr(literature, "lookup", retrieve)
    plan = {**fixture_value(p.PLAN), "need_literature": need}
    asyncio.run(workflow.get_references(ctx, "iterations/probe", plan, {}))
    assert bool(calls) == expected
    assert bool([x for x in ctx.backend.calls if x[0] == "LITERATURE"]) == expected


def test_restart_between_atomic_acceptance_and_cycle_checkpoint(setup, monkeypatch):
    ctx = setup()
    original = ctx.finish_cycle
    def interrupted(n, accepted, decision):
        raise RuntimeError("simulated power loss after acceptance")
    monkeypatch.setattr(ctx, "finish_cycle", interrupted)
    with pytest.raises(RuntimeError, match="simulated power loss"):
        run(ctx)
    assert ctx.version == 1 and not ctx.cycles
    before = len(ctx.backend.calls)
    monkeypatch.setattr(ctx, "finish_cycle", original)
    assert run(ctx) == "CONVERGED"
    assert ctx.version == 1
    assert not any(schema in (p.CANDIDATE, p.REVIEW) for _, _, schema in ctx.backend.calls[before:])
    assert [c["base_version"] for c in ctx.cycles] == [0, 1, 1]


def test_failed_computation_reproduction_overrides_reviews(setup, monkeypatch):
    ctx = setup()
    ctx.config["convergence"]["max_cycles"] = 1
    invoke = ctx.backend.invoke
    async def planned(role, instruction, payload, schema):
        result, receipt = await invoke(role, instruction, payload, schema)
        if schema == p.PLAN:
            result["calculations"] = [{"adapter": "python", "code": "print(42)"}]
        return result, receipt
    ctx.backend.invoke = planned
    executions = []
    def unstable(spec, out, **kwargs):
        executions.append(out)
        return {"ok": True, "result": str(len(executions)), "error": ""}
    monkeypatch.setattr(workflow, "run_calculation", unstable)
    assert run(ctx) == "BUDGET_EXHAUSTED"
    assert ctx.version == 0
    assert len(set(executions)) == 2
    rejection = json.loads(next(ctx.root.glob("rejected/*.json")).read_text())
    assert any("Gate C:" in reason for reason in rejection["issues"])


def test_bad_contract_cannot_start_a_cycle(setup):
    ctx = setup()
    invoke = ctx.backend.invoke
    async def ungrounded(role, instruction, payload, schema):
        result, receipt = await invoke(role, instruction, payload, schema)
        if schema == p.CONTRACT:
            result["results"][0]["statement_quote"] = "A mathematical statement missing from the manuscript."
        return result, receipt
    ctx.backend.invoke = ungrounded
    assert run(ctx) == "BLOCKED_MATHEMATICS"
    assert ctx.version == 0 and not ctx.cycles
    assert not (ctx.root / "contract/frozen.json").exists()
    assert sum(schema == p.CONTRACT for _, _, schema in ctx.backend.calls) == 2


def test_reported_original_error_needs_independent_reconstruction(setup):
    ctx = setup()
    invoke = ctx.backend.invoke
    async def baseline(role, instruction, payload, schema):
        result, receipt = await invoke(role, instruction, payload, schema)
        if schema == p.CONTRACT:
            result["baseline_errors"] = ["Fixture reports an original error."]
        if schema == p.BASELINE_REVIEW:
            result.update(error_confirmed=False, derivation="Adjacent differences do telescope for n=0, too.")
        return result, receipt
    ctx.backend.invoke = baseline
    assert run(ctx) == "BLOCKED_MATHEMATICS"
    assert sum(schema == p.BASELINE_REVIEW for _, _, schema in ctx.backend.calls) == 2
    assert not ctx.cycles


def test_literature_transport_failure_is_retryable(setup, monkeypatch):
    ctx = setup()
    ctx.config["literature"]["policy"] = "always"
    responses = iter([{"sources": [], "unavailable": True, "issues": ["Transport unavailable."]},
                      {"sources": [], "unavailable": False, "issues": []}])
    monkeypatch.setattr(literature, "lookup", lambda *args: next(responses))
    plan = fixture_value(p.PLAN)
    with pytest.raises(RuntimeError, match="retrieval unavailable"):
        asyncio.run(workflow.get_references(ctx, "iterations/probe", plan, {}))
    next_result = asyncio.run(workflow.get_references(ctx, "iterations/probe", plan, {}))
    assert not next_result["unavailable"]


def test_arxiv_search_sends_only_public_math_terms(monkeypatch):
    requested = []
    def get(url, limit):
        requested.append(url)
        if "/api/query?" in url:
            return (b'<feed xmlns="http://www.w3.org/2005/Atom"><entry>'
                    b'<id>http://arxiv.org/abs/2312.12345v2</id></entry></feed>')
        return (b"<html><title>Example theorem</title><article>A Lipschitz bound "
                b"for every admissible parameter.</article></html>")
    monkeypatch.setattr(literature, "_get", get)
    found = literature.lookup(["privatecodename", "harmonic analysis"], ["../../private"])
    assert len(requested) == 2
    assert all("private" not in url for url in requested)
    assert found["sources"][0]["id"] == "2312.12345v2"
    assert found["sources"][0]["sha256"]


def test_optional_computation_policies_require_authorized_purpose(setup):
    ctx = setup()
    ctx.config["mathematics"].update(numerical_experiments=False, counterexample_search=False)
    assert workflow.authorized_calculations(ctx, [{"adapter": "python", "purpose": "numerical_experiments"}])
    assert workflow.authorized_calculations(ctx, [{"adapter": "python", "purpose": "counterexample_search"}])
    assert not workflow.authorized_calculations(ctx, [{"adapter": "python", "purpose": "exact_arithmetic"}])
    assert workflow.authorized_calculations(ctx, [{"adapter": "mathematica", "purpose": "exact_arithmetic"}])


def _crash_with_one_round_two_response(root):
    """A separate director exits without unwinding or allowing its sibling tasks to finish."""
    import os
    from tamps.store import director_lock

    async def dispatch():
        with director_lock(root):
            store = Store(root)
            store.start(True)
            backend = PaperFixture()
            invoke = backend.invoke
            async def hang(role, instruction, payload, schema):
                if schema == p.EXAMINATION and role != "A":
                    await asyncio.Event().wait()
                return await invoke(role, instruction, payload, schema)
            backend.invoke = hang
            ctx = Context(store, load_config(), backend)
            job = asyncio.create_task(workflow.discussion(ctx, "cycle", {}, {}, 1))
            while not job.done():
                rows = dict(store.db.execute("SELECT key,state FROM tasks WHERE key LIKE 'cycle/r2/%'"))
                if rows == {"cycle/r2/A": "done", "cycle/r2/B": "running", "cycle/r2/C": "running"}:
                    os._exit(79)
                await asyncio.sleep(0.005)
            await job

    asyncio.run(dispatch())


def test_real_process_crash_restores_sealed_round_and_restarts_all_partial_members(setup):
    import multiprocessing
    from tamps.store import director_lock

    ctx = setup()
    crash = multiprocessing.get_context("spawn").Process(target=_crash_with_one_round_two_response, args=(ctx.root,))
    crash.start()
    try:
        crash.join(timeout=20)
        assert crash.exitcode == 79
    finally:
        if crash.is_alive():
            crash.kill()
            crash.join()
        crash.close()

    first = dict(ctx.store.db.execute("SELECT key,generation FROM tasks WHERE key LIKE 'cycle/r1/%'"))
    old_attempt = ctx.store.db.execute("SELECT generation FROM tasks WHERE key='cycle/r2/A'").fetchone()[0]
    assert len(first) == 3
    with director_lock(ctx.root):
        ctx.store.start(True)
        replies = asyncio.run(workflow.discussion(ctx, "cycle", {}, {}, 1))
    assert dict(ctx.store.db.execute("SELECT key,generation FROM tasks WHERE key LIKE 'cycle/r1/%'")) == first
    assert len(replies) == 3
    assert [s for _, _, s in ctx.backend.calls] == [p.EXAMINATION] * 3 + [p.SYNTHESIS] * 3
    second = ctx.store.db.execute("SELECT members FROM round_seals WHERE key='cycle/r2'").fetchone()[0]
    assert old_attempt not in json.loads(second).values()
    assert (ctx.root / f"logs/invocations/{old_attempt}/response.json").is_file()
    attempts = ctx.store.db.execute("SELECT role,COUNT(*) FROM attempts WHERE key LIKE 'cycle/r2/%' GROUP BY role")
    assert dict(attempts) == {"A": 2, "B": 2, "C": 2}
    assert ctx.store.status()["usage"]["tokens"] == 10
    assert all(recorded["prior_rounds"] == replies[:2] for _, recorded, s in ctx.backend.calls if s == p.SYNTHESIS)


def test_provider_skew_retries_the_entire_cohort_and_restores_unsealed_complete_round(setup):
    ctx = setup()
    invoke = ctx.backend.invoke
    counts = {"A": 0, "B": 0, "C": 0}
    async def skewed(role, instruction, payload, schema):
        value, receipt = await invoke(role, instruction, payload, schema)
        counts[role] += 1
        # All subprocess lifetimes intersect. These declared native turns do not intersect on
        # the first dispatch; a local scheduling timestamp alone would incorrectly accept it.
        start = float("ABC".index(role) * 3) if schema == p.EXPLORATION and counts[role] == 1 else 20.0
        receipt.update(backend="native_codex", turn_started_at=start, turn_finished_at=start + 1)
        return value, receipt
    ctx.backend.invoke = skewed
    rounds = asyncio.run(workflow.discussion(ctx, "cycle", {}, {}, 1))
    assert counts == {"A": 4, "B": 4, "C": 4}
    assert ctx.store.status()["usage"]["tokens"] == 12
    # Simulate an older complete overlapping round or a crash immediately before its seal transaction.
    ctx.store.db.execute("DELETE FROM round_seals WHERE key='cycle/r3'")
    assert asyncio.run(workflow.discussion(ctx, "cycle", {}, {}, 1)) == rounds
    assert counts == {"A": 4, "B": 4, "C": 4}
    assert ctx.store.db.execute("SELECT COUNT(*) FROM round_seals").fetchone()[0] == 3


def test_one_failed_discussant_retries_all_roles_in_one_cohort(setup):
    ctx = setup()
    invoke = ctx.backend.invoke
    seen = {"A": 0, "B": 0, "C": 0}
    async def transient(role, instruction, payload, schema):
        if schema == p.EXPLORATION:
            seen[role] += 1
            if role == "C" and seen[role] == 1:
                await asyncio.sleep(0.025)
                raise ValueError("Test-only transient provider failure")
        return await invoke(role, instruction, payload, schema)
    ctx.backend.invoke = transient
    asyncio.run(workflow.discussion(ctx, "cycle", {}, {}, 1))
    assert seen == {"A": 2, "B": 2, "C": 2}
    assert ctx.store.status()["usage"]["tokens"] == 11
    superseded = json.loads(ctx.store.db.execute(
        "SELECT detail FROM events WHERE kind='discussion_round_superseded'").fetchone()[0])["members"]
    selected = json.loads(ctx.store.db.execute("SELECT members FROM round_seals WHERE key='cycle/r1'").fetchone()[0])
    assert set(superseded) == set(selected)
    assert not set(superseded.values()) & set(selected.values())


@pytest.mark.parametrize(("evidence", "should_accept"), [("None.", False), ("A newly verified dependency.", True)])
def test_reinstating_exact_source_needs_new_information_and_justification(setup, evidence, should_accept):
    # Script both favorable reviews to isolate the separate historical-repetition guard.
    ctx = setup()
    ctx.config["convergence"]["max_cycles"] = 2
    invoke = ctx.backend.invoke
    async def reversal(role, instruction, payload, schema):
        cycle_two = ctx.backend.current_cycle == 2
        if schema == p.CANDIDATE and cycle_two:
            source = payload["accepted"]["main.tex"]
            answer = {**fixture_value(schema), "edits": [
                {"path": "main.tex", "before": source, "after": EXAMPLE.read_text()}]}
        elif schema == p.RETURN_JUDGMENT:
            assert payload["findings"]["earlier_accepted_version"] == 0
            answer = {**fixture_value(schema), "action": "accept", "new_mathematical_information": evidence,
                      "reason_to_reinstate": "Use the earlier pair of indexed identities in a verified dependency."}
        elif schema == p.REVIEW and cycle_two:
            answer = {**fixture_value(schema), "protected_results": [
                {"id": "thm:sum", "passed": True, "comparison": "The original exact identity is present."}]}
        else:
            answer, receipt = await invoke(role, instruction, payload, schema)
            if schema == p.PLAN and ctx.backend.current_cycle == 2:
                answer.update(action="construct", strategy="Restore the exact earlier source.")
            return answer, receipt
        return answer, {"session_id": uuid.uuid4().hex, "tokens": 1, "usage": {}}
    ctx.backend.invoke = reversal
    assert run(ctx) == "BUDGET_EXHAUSTED"
    assert ctx.cycles[1]["accepted"] is should_accept
    if should_accept:
        assert (ctx.accepted / "main.tex").read_text() == EXAMPLE.read_text()
    else:
        assert ctx.version == 1 and VALID in (ctx.accepted / "main.tex").read_text()
        assert any("Gate E: an exact earlier version" in issue for issue in ctx.cycles[1]["obstructions"])


def test_physical_page_size_change_blocks_main_acceptance(setup, monkeypatch):
    ctx = setup()
    ctx.config["convergence"]["max_cycles"] = 1

    def compile_with_boxes(tree, entry, out):
        receipt = stub_compile(tree, entry, out)
        width = 612 if out.name == "baseline-build" else 720
        boxes = {k: [0, 0, width, 792] for k in ("MediaBox", "CropBox", "BleedBox", "TrimBox", "ArtBox")}
        return {**receipt, "page_geometry": [{"pages": 1, "format": {"rotation": 0, **boxes}}]}

    monkeypatch.setattr(workflow, "compile_project", compile_with_boxes)
    assert run(ctx) == "BUDGET_EXHAUSTED"
    assert ctx.version == 0
    rejection = json.loads(next(ctx.root.glob("rejected/*.json")).read_text())
    assert rejection["judgment"]["action"] == "accept"
    assert rejection["geometry_check"]["status"] == "changed"
    assert any("Gate D: Physical PDF page boxes" in item for item in rejection["issues"])
