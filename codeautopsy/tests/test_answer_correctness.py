"""
tests/test_answer_correctness.py — defects found by tracing wrong answers (project-records/evaluation/ANSWER_CORRECTNESS_FORENSIC_AUDIT.md).

The same question about the same code has to reach the model with the same code beside it, and with the code that decides it.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from chunking import vector_store as vs
from graph import KnowledgeGraph
from graph.code_knowledge_graph import CodeKnowledgeGraph
from rag import QueryType, RetrievedChunk
from rag.query_processor import QueryProcessor
from rag.response_formatter import MAX_SOURCES, ResponseFormatter

ROOT = Path(__file__).parent.parent
_ORDER = """
import json, sys
import networkx as nx
from graph import KnowledgeGraph
from graph.code_knowledge_graph import CodeKnowledgeGraph
out = []
for cls, kind in ((KnowledgeGraph, nx.DiGraph), (CodeKnowledgeGraph, nx.MultiDiGraph)):
    kg = cls.__new__(cls); kg.G = kind(); kg._adj = {}
    for a, b in (("handler", "load"), ("main", "handler"), ("load", "read"), ("load", "parse"), ("read", "open_file"), ("job", "load")): kg.G.add_edge(a, b)
    out.append(kg.get_neighbors("load", depth=2))
print(json.dumps(out))
"""


def test_neighbours_are_nearest_first_in_every_process():
    """They came from a set, and only the first few are used: every start of the server put other functions into the prompt."""
    seen = set()
    for seed in ("1", "2", "3"):
        run = subprocess.run([sys.executable, "-c", _ORDER], cwd=ROOT, env={**os.environ, "PYTHONHASHSEED": seed}, capture_output=True, text=True, timeout=60)
        assert run.returncode == 0, run.stderr
        seen.add(run.stdout.strip().splitlines()[-1])
    assert len(seen) == 1
    for order in json.loads(seen.pop()):
        assert order == ["read", "parse", "handler", "job", "open_file", "main"]          # called by it, callers of it, then two steps away


def test_neighbours_without_networkx_have_the_same_order():
    kg = KnowledgeGraph.__new__(KnowledgeGraph)
    kg.G = None
    kg._adj = {"load": {"out": ["read", "parse"], "in": ["handler"]}, "read": {"out": ["open_file"], "in": ["load"]}, "parse": {"out": [], "in": ["load"]},
               "handler": {"out": ["load"], "in": ["main"]}, "main": {"out": ["handler"], "in": []}, "open_file": {"out": [], "in": ["read"]}}
    assert kg.get_neighbors("load", depth=1) == ["read", "parse", "handler"]
    assert kg.get_neighbors("load", depth=2) == ["read", "parse", "handler", "open_file", "main"]


class _Collection:
    """A collection whose approximate search loses the best match, as a small index did after some restarts."""
    id, name = "c", "c"

    def __init__(self, n):
        self.vectors = np.random.default_rng(0).normal(size=(n, 8))
        self.reads = 0

    def count(self): return len(self.vectors)

    def get(self, include, **_):
        self.reads += 1
        return {"ids": [str(i) for i in range(self.count())], "embeddings": self.vectors, "documents": [f"d{i}" for i in range(self.count())], "metadatas": [{"n": i} for i in range(self.count())]}

    def query(self, query_embeddings, n_results, include, **_):
        return {"ids": [["approximate"]], "documents": [["x"]], "metadatas": [[{}]], "distances": [[0.5]]}


def test_vector_search_returns_the_closest_chunks_exactly():
    store, c = vs.VectorStore.__new__(vs.VectorStore), _Collection(300)
    for wanted in (7, 123):
        got = store.query(c, (c.vectors[wanted] * 3).tolist(), n_results=5)
        q = c.vectors[wanted]
        cos = c.vectors @ q / np.linalg.norm(c.vectors, axis=1) / np.linalg.norm(q)
        assert [r["chunk_id"] for r in got] == [str(i) for i in np.argsort(-cos)[:5]]
        assert got[0]["chunk_id"] == str(wanted) and got[0]["similarity_score"] == pytest.approx(1.0) and got[0]["distance"] == pytest.approx(0.0, abs=1e-6)
        assert got[0]["content"] == f"d{wanted}" and got[0]["metadata"] == {"n": wanted}
    assert c.reads == 1                                                         # the vectors are read once, not for every question


def test_a_large_or_filtered_search_still_uses_the_index(monkeypatch):
    store, c = vs.VectorStore.__new__(vs.VectorStore), _Collection(30)
    assert store.query(c, [1.0] * 8, where_filter={"n": 1})[0]["chunk_id"] == "approximate"
    monkeypatch.setattr(vs, "EXACT_SEARCH_MAX", 10)
    assert store.query(c, [1.0] * 8)[0]["chunk_id"] == "approximate"


@pytest.mark.parametrize("question, entities, multi", [
    ("how many path combinations are allowed at most?", ["many", "path", "combinations", "allowed"], False),            # plain words are not code
    ("how do Signer, TimestampSigner and url_safe work together?", ["Signer", "TimestampSigner", "url_safe"], True),
    ("compare get_user and set_user", ["get_user", "set_user"], True),
])
def test_only_code_names_make_a_question_about_several_places(question, entities, multi):
    assert QueryProcessor._is_multi_hop(None, question.lower(), QueryType.GENERAL, entities) is multi


def _chunk(cid, name, path, content, score):
    return RetrievedChunk(chunk_id=cid, content=content, metadata={"qualified_name": name, "file_path": path, "start_line": 1, "end_line": 2}, semantic_score=0.0,
                          keyword_score=0.0, combined_score=score, retrieval_source="semantic", rank=0)


def test_the_source_that_shows_the_answer_comes_first_and_the_list_is_short():
    chunks = [_chunk(f"t{i}", f"test_unsign_{i}", "tests/test_signer.py", "def test(): Signer().unsign(value) # Signer unsign value", 0.9 - i / 100) for i in range(12)]
    chunks.append(_chunk("x", "Signer.unsign", "src/signer.py", "def unsign(self, value):\n    if self.sep not in value:\n        raise BadSignature('No sep found')", 0.1))
    context = type("C", (), {"primary_chunks": chunks, "expanded_chunks": []})()
    cited = ResponseFormatter()._extract_citations("`Signer.unsign` raises `BadSignature` when `sep` is not in the value.", context)
    assert cited[0].chunk_id == "x" and len(cited) <= MAX_SOURCES < 10


def test_a_plain_word_that_is_also_a_function_does_not_hide_the_constants(monkeypatch):
    """"How many times does ky retry by default?": `retry` is a function there, so the constants with the default were left out."""
    from tests import rag_fixtures
    from rag import rag_pipeline

    rag_fixtures.build_indexed_repo()
    monkeypatch.setattr(rag_pipeline, "LLMClient", rag_fixtures.FakeLLM)
    p = rag_pipeline.RAGPipeline(rag_fixtures.OWNER, rag_fixtures.NAME)
    p.cache = None
    asked = []
    real = p.exact_source.values
    p.exact_source.values = lambda question, only_named=False: asked.append(only_named) or real(question, only_named)
    p.model_router.generate = lambda *a, **k: "x"
    p.faithfulness_guard = None
    p.exact_source.known = lambda question, names=(): ["retry"]
    p.ask("How many times does it retry by default?", skip_cache=True)
    p.ask("What happens when its signal is aborted?", skip_cache=True)            # not about a setting: a constant with similar words misled the model
    p.exact_source.known = lambda question, names=(): ["Signer.sign"]
    p.ask("What does Signer.sign return by default?", skip_cache=True)
    assert asked == [False, True, True]


@pytest.mark.parametrize("question, verdict_first", [
    ("Is StrictSlash on by default?", True), ("And does it follow symlinks?", True),
    ("How many times does ky retry a failed request by default?", False), ("What does Get return when the item has expired?", False),
])
def test_yes_or_no_is_asked_for_only_when_the_question_is_one(question, verdict_first):
    from prompts.prompt_engine import YES_NO, PromptEngine
    system, _ = PromptEngine().build("general", question, "code", "o", "r")
    assert (YES_NO in system) is verdict_first and "Begin with one sentence that answers the question directly." in system


def test_no_invented_code_is_asked_for_before_the_search(monkeypatch):
    """The sample changed from run to run, and with it the evidence; without it the deciding code was found as often."""
    q = QueryProcessor.__new__(QueryProcessor)
    q.llm_client = type("L", (), {"generate_short": lambda *a, **k: pytest.fail("the model was asked")})()
    assert q._generate_hyde("How does signing work?", QueryType.HOW_DOES) is None


def _retriever(found):
    from rag.hybrid_retriever import HybridRetriever
    r = HybridRetriever.__new__(HybridRetriever)
    r.asked = []
    r.retrieve = lambda query, n: r.asked.append(n) or found[:n]
    return r


def _query(text, entities=()):
    return type("Q", (), {"cleaned": text, "extracted_entities": list(entities)})()


def test_a_question_without_code_names_gets_more_code_and_few_tests():
    """Of 25 such questions, 17 had the deciding code in the prompt with ten results and 22 with fifteen and at most two tests."""
    tests = [_chunk(f"t{i}", "t", f"tests/test_{i}.py", "", 1.0) for i in range(8)]
    code = [_chunk(f"c{i}", "c", f"src/{i}.py", "", 0.5) for i in range(20)]
    got = _retriever(tests + code).retrieve_for_answer(_query("how are values encoded", ["values", "encoded"]))
    assert [c.chunk_id for c in got] == ["t0", "t1"] + [f"c{i}" for i in range(13)]
    got = _retriever(tests + code).retrieve_for_answer(_query("what does get_user return", ["get_user"]))
    assert [c.chunk_id for c in got] == ["t0", "t1"] + [f"c{i}" for i in range(8)]


def test_tests_stay_when_they_are_asked_for_or_are_all_there_is():
    tests = [_chunk(f"t{i}", "t", f"tests/test_{i}.py", "", 1.0) for i in range(12)]
    assert len(_retriever(tests).retrieve_for_answer(_query("which test covers signing"))) == 12
    assert len(_retriever(tests + [_chunk("c", "c", "a.py", "", 0.1)]).retrieve_for_answer(_query("how is it signed"))) == 13


def test_no_ready_made_refusal_is_offered():
    from prompts.prompt_engine import PromptEngine
    system, _ = PromptEngine().build("general", "Which status does a request with a wrong method get?", "code", "o", "r")
    assert "Insufficient context" not in system and "may use other words than the code" in system


@pytest.mark.parametrize("answer, mode", [("Not shown.", "insufficient"), ("Insufficient context.", "insufficient"), ("Not shown. Both functions use the `rewrite` helper.", "answer")])
def test_a_bare_not_shown_is_no_answer(answer, mode):
    from api.routers.qa import answer_mode
    assert answer_mode(answer) == mode


class TestUnconfirmedAnswers:
    """The entailment model rarely confirms short sentences about code.  17 of 517 measured answers were replaced for that reason, and most of
    them were right or partly right."""
    CODE = "def send(self, sender):\n    for receiver in self.receivers_for(sender):\n        result = receiver(sender)\n\ndef default_decode(value):\n    try:\n        return unquote(value)\n    except ValueError:\n        return value"

    def verify(self, monkeypatch, answer, question):
        from rag import faithfulness_guard as g
        nothing_confirmed = type("M", (), {"predict": lambda self, pairs, apply_softmax=True: [[0.05, 0.05, 0.9] for _ in pairs]})()
        monkeypatch.setattr(g, "_load_nli_model", lambda: nothing_confirmed)
        monkeypatch.setattr(g, "_nli_available", True)
        return g.FaithfulnessGuard().verify(answer, self.CODE, question=question)

    @pytest.mark.parametrize("answer, question", [
        ("When a receiver raises an exception, the exception propagates up.", "What happens when a receiver raises an exception?"),
        ("The original text is returned without any changes.", "What happens when something cannot be decoded?")])
    def test_a_plain_answer_about_the_code_is_shown_with_a_note(self, monkeypatch, answer, question):
        shown = self.verify(monkeypatch, answer, question).final_answer
        assert shown.startswith(answer) and "could not be confirmed automatically" in shown

    @pytest.mark.parametrize("answer, question", [
        ("Failed receivers are reported to `SlackNotifier`.", "What happens when a receiver raises an exception?"),
        ("Cards are charged once a month.", "How are payments billed?")])
    def test_invented_names_and_foreign_subjects_are_still_refused(self, monkeypatch, answer, question):
        assert "enough verified context" in self.verify(monkeypatch, answer, question).final_answer
