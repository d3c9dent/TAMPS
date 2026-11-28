"""Context integrity, actual-source retrieval protocol, and incremental indexing controls."""
import asyncio
import contextlib
import json
from pathlib import Path

import pytest

from tamps import backend, knowledge, protocol
from tamps.config import load_config
from tamps.runtime import Context
from tamps.store import Store

SOURCE = r"""\documentclass{article}
\begin{document}
Assume a fixed positive rate. The endpoint convention is x=0.
\begin{lemma}\label{lem:applied}Bound the energy.\end{lemma}
\begin{proof}""" + "Positive energy. " * 40 + r"""\end{proof}
\begin{lemma}\label{lem:spare}The second identity holds.\end{lemma}
\begin{proof}""" + "Second argument. " * 40 + r"""\end{proof}
\begin{theorem}\label{thm:main}The endpoint is included.\end{theorem}
\begin{proof}Use Lemma~\ref{lem:applied}.\end{proof}
\end{document}"""
CLAIMS = [{"id": key, "labels":[key], "protected": key=="thm:main", "dependencies": [], "file":"paper.tex",
           "statement_quote":key} for key in ("lem:applied","lem:spare","thm:main")]


def test_graph_scoped_proofs_keep_contract_endpoints_and_definitions(tmp_path):
    sources = {"paper.tex":SOURCE}
    idx = knowledge.index_sources(tmp_path,sources)
    filtered, omitted = knowledge.select_discussion(sources,idx,{"results":CLAIMS},[{"A":"Consider thm:main"}])
    assert [x["id"] for x in omitted] == ["lem:spare"]
    assert "Second argument." not in filtered["paper.tex"] and "Positive energy." in filtered["paper.tex"]
    assert "The second identity holds." in filtered["paper.tex"] and "x=0." in filtered["paper.tex"]
    assert knowledge.select_discussion(sources,idx,{"results":CLAIMS},[])[0] == sources
    assert knowledge.select_discussion(sources,idx,{"results":CLAIMS},["lem:spare"])[0] == sources


def test_unknown_contract_dependency_and_global_macro_default_to_complete(tmp_path):
    modified = SOURCE.replace("Second argument.",r"\newcommand{\foo}{x}")
    sources = {"paper.tex":modified}
    idx = knowledge.index_sources(tmp_path,sources)
    assert knowledge.select_discussion(sources,idx,{"results":CLAIMS},["thm:main"])[0] == sources
    sources = {"paper.tex":SOURCE}
    idx = knowledge.index_sources(tmp_path,sources)
    for changed in ({"dependencies":["implicit unfamiliar argument"]}, {"labels":[], "id":"missing"}):
        claims = [*CLAIMS[:2],{**CLAIMS[2], **changed}]
        assert knowledge.select_discussion(sources,idx,{"results":claims},["thm:main"])[0] == sources


@pytest.mark.parametrize("reference", [r"\vref{lem:spare}", r"\ref{\dynamic}", r"\ref{absent}",
                                       r"\ref{lem:{nested}}"])
def test_unresolved_manuscript_reference_preserves_complete_source(tmp_path, reference):
    sources = {"paper.tex": SOURCE.replace("Use Lemma", reference + " and use Lemma")}
    idx = knowledge.index_sources(tmp_path,sources)
    assert knowledge.select_discussion(sources,idx,{"results":CLAIMS},["thm:main"]) == (sources, [])


def test_ambiguous_contract_alias_preserves_complete_source(tmp_path):
    sources = {"paper.tex":SOURCE}
    idx = knowledge.index_sources(tmp_path,sources)
    claims = [{**CLAIMS[0], "labels":["lem:applied", "lem:spare"]}, *CLAIMS[1:]]
    assert knowledge.select_discussion(sources,idx,{"results":claims},["thm:main"]) == (sources, [])


def test_invalidation_and_rebinding(tmp_path):
    sources = {"paper.tex":SOURCE}
    first = knowledge.index_sources(tmp_path,sources)
    replay = knowledge.index_sources(tmp_path,sources,first)
    assert replay["affected"] == []
    assert replay["analyses_new"] == 0 and replay["outgoing_edges_reused"] == len(first["sections"])
    edited = {"paper.tex":SOURCE.replace("Positive energy. ", "Different energy. ",1)}
    second = knowledge.index_sources(tmp_path,edited,first)
    assert second["analyses_new"] == 1
    assert set(second["affected"]) == {first["owners"]["thm:main"],first["owners"]["lem:applied"]}
    relabeled = {"paper.tex":SOURCE.replace(r"\label{lem:applied}",r"\label{lem:renamed}")}
    third = knowledge.index_sources(tmp_path,relabeled,second)
    assert third["graph"][third["owners"]["thm:main"]] == []
    assert third["owners"]["thm:main"] in third["affected"]


def test_quotations_are_losslessly_bound_to_current_unicode_source():
    quote = "αβ∀∃" * 40
    item = {**CLAIMS[0], "statement_quote":quote}
    base = {"paper.tex":"段\n" + quote}
    transformed = knowledge.bind_quotes({"results":[item]},base)["results"][0]
    begin,end = transformed["statement_quote_span"]
    assert base["paper.tex"][begin:end] == quote and "statement_quote" not in transformed
    assert knowledge.bind_quotes({"results":[item]},{"paper.tex":"new"})["results"] == [item]


def test_successful_compilation_context_preserves_diagnostics_and_failures():
    build = {"ok":True,"pages":1,"runs":[{"argv":["pdflatex","paper.tex"],"ok":True,"exit_code":0,
             "stderr":"diagnostic detail","stdout":"package list\nUnderfull box here\nWarning: trouble"}]}
    reduced = knowledge.compact_build(build)
    assert "Underfull box here" in reduced["runs"][0]["diagnostics"]
    assert reduced["runs"][0]["stderr"] == "diagnostic detail"
    assert knowledge.compact_build({**build,"ok":False})["runs"] == build["runs"]


def test_strategy_key_ignores_cosmetic_differences():
    assert knowledge.strategy_key("ＦＯＵＲＩＥＲ  endpoint/identity!") == knowledge.strategy_key("Fourier-endpoint_identity")


class ContextBackend:
    def __init__(self):
        self.sources = None
        self.instruction = ""
        self.reasoning = None

    async def invoke_with_context(self, role, instruction, payload, schema, *, sources, reasoning):
        self.sources, self.instruction, self.reasoning = sources, instruction, reasoning
        return {"answer":"given"}, {"session_id":"one", "tokens":10, "usage":{}}


def test_review_can_retrieve_original_even_with_entire_accepted_and_candidate(tmp_path):
    (tmp_path/"original").mkdir()
    (tmp_path/"original/paper.tex").write_text("original")
    with contextlib.closing(Store(tmp_path,create=True)) as store:
        store.initialize("paper.tex")
        store.start(False)
        cfg = load_config()
        cfg["research"]["allowed_reasoning"] = ["high"]
        peer = ContextBackend()
        ctx = Context(store,cfg,peer)
        ctx.source_library = {"original":{"paper.tex":"original"},"accepted":{"paper.tex":"current"}}
        payload = {"accepted":{"paper.tex":"current"},"candidate":{"paper.tex":"candidate"}}
        schema = {"type":"object","properties":{"answer":{"type":"string"}},"required":["answer"]}
        asyncio.run(ctx.call("review","REVIEW_1","Evaluate proof",payload,schema,reasoning="high"))
        assert peer.sources == ctx.source_library and set(peer.sources) == {"original","accepted"}
        assert backend.SOURCE_REQUEST in peer.instruction and peer.reasoning == "high"
        with pytest.raises(ValueError,match="Unapproved"):
            asyncio.run(ctx.call("bad","A","Evaluate",payload,schema,reasoning="ultra"))


@pytest.mark.parametrize(("schema","reply"), [
    (protocol.REFERENCES, {"verified":[], "unresolved":[]}), (protocol.obj(), {}),
    (protocol.obj(status=protocol.choice("")), {"status":""}),
])
def test_schemas_without_a_free_text_channel_receive_full_manuscripts(tmp_path,schema,reply):
    class Peer:
        async def invoke(self, role, instruction, payload, expected_schema):
            assert expected_schema == schema and backend.SOURCE_REQUEST not in instruction
            assert payload["complete_manuscripts"] == {"original":{"x.tex":"a"},"accepted":{"x.tex":"b"}}
            return reply, {"session_id":"fresh", "tokens":10, "usage":{}}
        async def invoke_with_context(self, *args, **kwargs):
            pytest.fail("Schema cannot express the reserved manuscript request")
    (tmp_path/"original").mkdir()
    (tmp_path/"original/x.tex").write_text("a")
    with contextlib.closing(Store(tmp_path,create=True)) as store:
        store.initialize("x.tex")
        store.start(False)
        ctx = Context(store,load_config(),Peer())
        ctx.source_library = {"original":{"x.tex":"a"},"accepted":{"x.tex":"b"}}
        assert asyncio.run(ctx.call("reference-test","LITERATURE","Ground the quotation.",{},schema)) == reply


def test_native_second_turn_is_same_session_and_operates_only_on_supplied_text(monkeypatch):
    class Peer:
        def __init__(self):
            self.turns = []
        async def request(self, kind, params):
            if kind == "thread/start":
                return {"thread":{"id":"sid","ephemeral":True,"environments":[]},
                        "model":"sample","sandbox":{"type":"readOnly"}, "approvalPolicy":"never",
                        "modelProvider":"openai","runtimeWorkspaceRoots":[],"instructionSources":[]}
            if kind == "mcpServerStatus/list":
                return {"data":[]}
            if kind == "turn/start":
                self.turns.append(params)
                return {"turn":{"id":f"tid-{len(self.turns)}"}}
            return {}

    async def answer(peer, receipt):
        receipt["tokens"] = 100 * len(peer.turns)
        return json.dumps({"answer":backend.SOURCE_REQUEST if len(peer.turns)==1 else "done"})
    monkeypatch.setattr(backend,"_answer",answer)
    peer = Peer()
    receipt = {"requested_model":None,"requested_reasoning":None}
    sources = {"original":{"x.tex":"x"},"accepted":{"x.tex":"y"}}
    result = asyncio.run(backend.NativeBackend._turn(peer, str(Path.cwd()), "C", "Investigate", b"{}",
                                                      {}, receipt,sources))
    assert json.loads(result)["answer"] == "done"
    assert len(peer.turns) == 2 and {t["threadId"] for t in peer.turns} == {"sid"}
    assert json.loads(peer.turns[1]["input"][0]["text"]) == sources
    assert receipt["turn_id"] == "tid-2" and receipt["source_retrieval"]["request_turn_id"] == "tid-1"
    assert receipt["tokens"] == 200

def test_corrupted_section_cache_is_rebuilt_from_source(tmp_path):
    sources = {"main.tex": SOURCE}
    original = knowledge.index_sources(tmp_path,sources)
    center = original["sections"][original["owners"]["thm:main"]]
    cached = tmp_path / "knowledge" / "sections-v1" / (center["sha256"] + ".json")
    packet = json.loads(cached.read_text())
    packet["analysis"]["references"] = ["invented"]
    cached.write_text(json.dumps(packet))
    restored = knowledge.index_sources(tmp_path,sources,original)
    assert restored["analyses_new"] == 1 and restored["graph"] == original["graph"]
