"""
Reranker reliability: score direction, ordering, invalid output, hybrid fusion, provenance and confidence.

These tests EXERCISE the reranking path: a fake cross-encoder is installed where the real one is loaded.
(The other RAG tests switch reranking off.) A fake model shows that ordering and fallback are correct; it says
nothing about retrieval quality, which eval/rerank_eval.py measures with the real model.
"""

import json
import math
import threading

import pytest

from rag import ProcessedQuery, QueryType, RetrievedChunk, RetrievedContext
from rag import hybrid_retriever as hr
from rag.response_formatter import ResponseFormatter

HIGHER = "higher_is_better"


class FakeReranker:
    """Scores a (query, content) pair by looking the content up."""

    def __init__(self, scores: dict, direction=HIGHER, raw=None, error=None, wait=None):
        self.scores, self.raw, self.error, self.wait = scores, raw, error, wait
        if direction is not None:
            self.score_direction = direction

    def predict(self, pairs, show_progress_bar=False):
        if self.wait:
            self.wait.wait(5)
        if self.error:
            raise self.error
        return self.raw if self.raw is not None else [self.scores[content] for _, content in pairs]


def chunk(name, source="semantic", **metadata):
    # Content words are unique per chunk, so MMR's diversity penalty is zero and order is relevance alone.
    meta = {"file_path": f"src/{name}.py", "start_line": 1, "end_line": 5, "qualified_name": f"func_{name}",
            "chunk_type": "FUNCTION", **metadata}
    return RetrievedChunk(chunk_id=f"id-{name}", content=name, metadata=meta, semantic_score=0.0,
                          keyword_score=0.0, combined_score=0.0, retrieval_source=source, rank=0)


def query(query_type=QueryType.HOW_DOES, hyde=None):
    return ProcessedQuery(original="q", cleaned="q", query_type=query_type, expanded_queries=[], hyde_document=hyde,
                          extracted_entities=["x"], keywords=["q"], is_multi_hop=False, is_graph_query=False)


@pytest.fixture(autouse=True)
def reranking_enabled(monkeypatch):
    monkeypatch.setattr(hr, "RERANK_ENABLED", True)         # off by default in the application


@pytest.fixture
def run(monkeypatch):
    """HybridRetriever.retrieve() over given ranked lists, with a given reranker (None: unavailable)."""

    def _run(model, semantic, keyword=(), hyde=(), entity=(), k=10, query_type=QueryType.HOW_DOES):
        retriever = object.__new__(hr.HybridRetriever)          # no index: the three searches are replaced
        retriever._mmr_lambda = 0.7
        retriever._semantic_search = lambda text, n, source: list(hyde if source == "hyde" else semantic)
        retriever._keyword_search_stemmed = lambda keywords, n: list(keyword)
        retriever._entity_lookup = lambda entities: list(entity)
        monkeypatch.setattr(hr, "_load_cross_encoder", lambda: model)
        monkeypatch.setattr(hr, "_cross_encoder_available", model is not None)
        return retriever.retrieve(query(query_type, hyde="doc" if hyde else None), n_results=k)

    return _run


def names(results):
    return [c.content for c in results]


def fused(run, scores, k=10, **kw):
    """Candidates enter fusion in the order given (worst first where the test wants reranking to reorder)."""
    model = FakeReranker(scores, **kw)
    return run(model, [chunk(n) for n in scores], k=k)


# ── Defaults and the keyword signal ─────────────────────────────────────────

def test_reranking_is_off_unless_enabled(run, monkeypatch):
    import config
    assert config.RERANK_ENABLED is False and config.MMR_LAMBDA == 1.0

    def loaded():
        raise AssertionError("the model must not be loaded")

    monkeypatch.setattr(hr, "RERANK_ENABLED", False)
    results = run(FakeReranker({"x": 0.0, "y": 9.0}), [chunk("x"), chunk("y")])
    monkeypatch.setattr(hr, "_load_cross_encoder", loaded)
    retriever = object.__new__(hr.HybridRetriever)
    assert names(retriever._cross_encode("q", results)) == ["x", "y"]
    assert {c.ranking_method for c in results} == {"fusion:reranker_disabled"}


def test_keyword_search_returns_only_chunks_sharing_a_token():
    retriever = object.__new__(hr.HybridRetriever)
    texts = ["nothing here", "alpha one", "unrelated words", "alpha two"]      # "alpha" is in half: BM25 idf 0
    retriever.chunks_data = [{"chunk_id": str(i), "content": text} for i, text in enumerate(texts)]
    retriever._rebuild_stemmed_bm25()
    assert [c.chunk_id for c in retriever._keyword_search_stemmed(["alpha"], 10)] == ["1", "3"]
    assert retriever._keyword_search_stemmed(["absent"], 10) == []


# ── A-E: every sign of score ────────────────────────────────────────────────

@pytest.mark.parametrize("scores, expected", [
    ({"worst": -11.0, "mid": -8.0, "best": -2.0}, ["best", "mid", "worst"]),     # A all negative
    ({"low": 0.2, "top": 0.9, "second": 0.7}, ["top", "second", "low"]),         # B all positive
    ({"bad": -8.0, "good": 2.0, "so_so": -0.5}, ["good", "so_so", "bad"]),       # C mixed
    ({"c": -5.0, "a": 0.0, "b": -2.0}, ["a", "b", "c"]),                         # D zero maximum
    ({"first": -2.0, "second": -2.0, "third": -2.0}, ["first", "second", "third"]),  # E ties: fusion order
])
def test_ranking_follows_the_scores(run, scores, expected):
    for k in (1, 2, 3, 10):      # below the pool size MMR runs, at or above it the pool is returned
        results = fused(run, scores, k=k)
        assert names(results) == expected[:k]
        assert [c.rank for c in results] == list(range(1, len(results) + 1))
        assert [c.rerank_score for c in results] == [scores[n] for n in expected[:k]]     # raw scores untouched
        keys = [c.combined_score for c in results]
        assert keys == sorted(keys, reverse=True) and all(0 < key <= 1 for key in keys)
        assert {c.ranking_method for c in results} == {"cross_encoder"}


@pytest.mark.parametrize("offset", [-100.0, -7.0, 0.0, 100.0])
def test_diversity_selection_does_not_depend_on_the_sign_or_offset_of_scores(run, offset):
    # Overlapping words, so MMR has a real similarity penalty to weigh against relevance.
    scores = {"alpha shared words": 6.0, "beta shared words": 5.5, "gamma unrelated": -4.0, "delta other": -5.0}
    model = FakeReranker({name: score + offset for name, score in scores.items()})
    assert names(run(model, [chunk(n) for n in reversed(list(scores))], k=2)) == [
        "alpha shared words", "beta shared words"]
    flipped = FakeReranker({name: -(score + offset) for name, score in scores.items()}, direction="lower_is_better")
    assert names(run(flipped, [chunk(n) for n in scores], k=2)) == ["alpha shared words", "beta shared words"]


def test_lower_is_better_contract(run):
    scores = {"far": 9.0, "near": 0.1, "middle": 3.0}
    assert names(fused(run, scores, k=2, direction="lower_is_better")) == ["near", "middle"]


def test_original_incident(run):
    """-2 / -8 / -11 with k=2 used to return the two worst, rated high (score / negative maximum)."""
    results = fused(run, {"worst": -11.0, "mid": -8.0, "best": -2.0}, k=2)
    assert names(results) == ["best", "mid"]
    assert answer_confidence(results, "func_best and func_mid do it.")[0] != "high"


# ── G: unusable reranker output ─────────────────────────────────────────────

@pytest.mark.parametrize("broken", [
    dict(raw=[1.0, math.nan, 3.0]), dict(raw=[1.0, math.inf, 3.0]), dict(raw=[1.0, -math.inf, 3.0]),
    dict(raw=[1.0, None, 3.0]), dict(raw=[1.0, "2", 3.0]), dict(raw=[1.0, 2.0]), dict(raw=[1.0, 2.0, 3.0, 4.0]),
    dict(raw=[]), dict(raw=7.0), dict(raw=[[1.0, 2.0], [1.0, 2.0], [1.0, 2.0]]),
    dict(error=RuntimeError("model crashed")), dict(direction=None), dict(direction="biggest_first"),
], ids=["nan", "inf", "-inf", "none", "string", "short", "long", "empty", "scalar", "two-labels", "raises",
        "undeclared", "unknown-direction"])
def test_unusable_output_keeps_fusion_order_for_every_candidate(run, broken):
    results = fused(run, {"x": 1.0, "y": 2.0, "z": 3.0}, **broken)
    assert names(results) == ["x", "y", "z"]                                   # the fusion order
    assert [c.rerank_score for c in results] == [None] * 3                     # nothing half-assigned
    assert {c.ranking_method for c in results} == {"fusion:reranker_failed"}
    assert all(math.isfinite(c.combined_score) for c in results)


def test_timeout_falls_back_and_does_not_stack_predictions(run, monkeypatch):
    release = threading.Event()
    monkeypatch.setattr(hr, "RERANK_TIMEOUT_SECONDS", 0.05)
    try:
        for _ in range(2):      # the second call must not start another prediction beside the stuck one
            results = fused(run, {"x": 1.0, "y": 2.0}, wait=release)
            assert names(results) == ["x", "y"] and results[0].ranking_method == "fusion:reranker_failed"
        assert [t.name for t in threading.enumerate()].count("rerank") == 1
    finally:
        release.set()
    for thread in threading.enumerate():
        if thread.name == "rerank":
            thread.join(5)
    assert names(fused(run, {"x": 1.0, "y": 2.0})) == ["y", "x"]                # recovers afterwards


def test_reranker_unavailable_and_empty_results(run):
    results = run(None, [chunk("x"), chunk("y")])
    assert names(results) == ["x", "y"] and results[0].ranking_method == "fusion:reranker_unavailable"
    assert run(FakeReranker({}), []) == []


# ── I: hybrid fusion, reranking, deduplication ──────────────────────────────

def test_fusion_uses_positions_then_reranker_orders_and_provenance_survives(run):
    semantic = [chunk("a"), chunk("b")]
    keyword = [chunk("c", "keyword_stemmed"), chunk("b", "keyword_stemmed")]
    keyword[1].keyword_score = 0.4
    hyde = [chunk("a", "hyde")]

    unranked = run(None, semantic, keyword, hyde)
    sem_w, kw_w = hr._ADAPTIVE_WEIGHTS[QueryType.HOW_DOES.value]
    expected = {"a": sem_w / 61 + sem_w * 0.6 / 61, "b": sem_w / 62 + kw_w / 62, "c": kw_w / 61}
    assert {c.content: c.fusion_score for c in unranked} == pytest.approx(expected)
    assert names(unranked) == sorted(expected, key=expected.get, reverse=True)
    by_name = {c.content: c for c in unranked}
    assert len(unranked) == 3                                                   # deduplicated
    assert by_name["b"].source_ranks == {"semantic": 2, "keyword_stemmed": 2}
    assert by_name["a"].source_ranks == {"semantic": 1, "hyde": 1}
    assert by_name["b"].keyword_score == 0.4 and by_name["b"].retrieval_source == "semantic"
    assert by_name["b"].metadata["file_path"] == "src/b.py" and by_name["b"].chunk_id == "id-b"

    fusion_order = names(unranked)
    ranked = run(FakeReranker({"a": -9.0, "b": -3.0, "c": -1.0}),
                 [chunk("a"), chunk("b")], [chunk("c", "keyword_stemmed"), chunk("b", "keyword_stemmed")])
    assert names(ranked) == ["c", "b", "a"]                                     # reranker order wins
    assert {c.content: c.fusion_rank for c in ranked} != {c.content: c.rank for c in ranked}
    assert set(names(ranked)) == set(fusion_order)


def test_entity_hit_is_recorded(run):
    results = run(None, [chunk("a"), chunk("b")], entity=[chunk("b", "entity_lookup")])
    assert names(results)[0] == "b" and results[0].source_ranks == {"semantic": 2, "entity_lookup": 1}


@pytest.mark.parametrize("top", [-1.0, 9.0], ids=["negative", "positive"])
def test_where_is_entry_point_penalty_demotes_for_any_sign(run, top):
    others = [f"other{i}" for i in range(8)]
    scores = {"main": top, "impl": top - 0.5, **{name: top - 1 - i for i, name in enumerate(others)}}
    chunks = [chunk("main", is_entry_point=True), chunk("impl"), *map(chunk, others)]
    results = run(FakeReranker(scores), chunks, query_type=QueryType.WHERE_IS)
    assert names(results) == ["impl", "main", *others]          # the 0.8 penalty demotes; it used to promote negatives


def test_context_order_follows_the_reranker(run):
    from rag.context_builder import ContextBuilder
    results = fused(run, {"worst": -11.0, "mid": -8.0, "best": -2.0})
    assert names(ContextBuilder()._prioritize_chunks(results, [])) == ["best", "mid", "worst"]


# ── Confidence ──────────────────────────────────────────────────────────────

def answer_confidence(results, answer):
    context = RetrievedContext(query=query(), primary_chunks=results, expanded_chunks=[], total_chunks=len(results),
                               total_tokens=10, context_text="", source_files=[])
    response = ResponseFormatter().format("q", answer, context, query(), "s", 1, "fake", 0.0)
    return response.confidence, response.confidence_reason, response.citations


@pytest.mark.parametrize("scores", [{"aaa": 12.0, "bbb": 11.0, "ccc": 10.0}, {"aaa": -10.0, "bbb": -11.0, "ccc": -12.0},
                                    {"aaa": -2.0, "bbb": -2.0, "ccc": -2.0}], ids=["large", "weak", "tied"])
def test_confidence_never_high_and_ignores_score_magnitude(run, scores):
    level, reason, citations = answer_confidence(fused(run, scores), "func_aaa, func_bbb and func_ccc.")
    assert (level, len(citations)) == ("medium", 3) and "not calibrated" in reason


def test_confidence_low_without_support_or_with_doubt(run):
    for model_args in ({}, {"error": RuntimeError("x")}):
        results = fused(run, {"aaa": -2.0, "bbb": -3.0}, **model_args)
        assert answer_confidence(results, "Nothing relevant.")[0] == "low"
        assert answer_confidence(results, "func_aaa might do it.")[0] == "low"
        assert answer_confidence(results, "I am not sure about func_aaa.")[0] == "low"


def test_citations_are_listed_in_ranked_order(run):
    results = fused(run, {"worst": -11.0, "mid": -8.0, "best": -2.0})
    citations = answer_confidence(results, "func_worst, func_mid, func_best")[2]
    assert [c.chunk_id for c in citations] == ["id-best", "id-mid", "id-worst"]


def test_answers_cached_before_the_fix_are_not_served(tmp_path):
    from rag import cache_layer
    cache = cache_layer.CacheLayer("o__n", str(tmp_path))
    cache._l2.set(cache_layer._make_key("query", "o__n", "q"), {"confidence": "high"}, 60)
    assert cache.get_query("q") is None


# ── The real indexing pipeline over the vendored itsdangerous snapshot ──────

def test_reranking_a_real_index_preserves_chunk_ids_and_source_references(itsdangerous_repo, monkeypatch):
    from chunking.chunk_orchestrator import chunk_and_embed_repository
    from chunking.embedder import Embedder
    from chunking.vector_store import VectorStore
    from parsing.parse_orchestrator import parse_repository

    parse_repository(itsdangerous_repo, force_reparse=True)
    chunk_and_embed_repository(itsdangerous_repo, force_rechunk=True)
    lines = (itsdangerous_repo / "chunks" / "chunks.jsonl").read_text(encoding="utf-8").splitlines()
    index = {c["chunk_id"]: c for c in map(json.loads, lines)}

    class NegativeLogits:
        score_direction = HIGHER

        def predict(self, pairs, show_progress_bar=False):
            return [-5.0 - i for i in range(len(pairs))][::-1]                  # reverses the fusion order

    monkeypatch.setattr(hr, "_load_cross_encoder", lambda: NegativeLogits())
    monkeypatch.setattr(hr, "_cross_encoder_available", True)
    retriever = hr.HybridRetriever(VectorStore(), Embedder(), "pallets", "itsdangerous", preload_cross_encoder=False)
    q = ProcessedQuery(original="How does Signer verify a signature?", cleaned="how does signer verify a signature?",
                       query_type=QueryType.HOW_DOES, expanded_queries=[], hyde_document=None,
                       extracted_entities=["Signer"], keywords=["signer", "verify", "signature"],
                       is_multi_hop=False, is_graph_query=False)
    results = retriever.retrieve(q, n_results=8)

    assert len(results) == 8 and len({c.chunk_id for c in results}) == 8
    assert {c.ranking_method for c in results} == {"cross_encoder"}
    for c in results:
        stored = index[c.chunk_id]
        assert c.metadata["file_path"] == stored["file_path"] and c.content == stored["content"]
        assert int(c.metadata["start_line"]) == int(stored["start_line"]) and c.source_ranks
    by_logit = sorted(results, key=lambda c: c.rerank_score, reverse=True)
    assert [c.combined_score for c in by_logit] == sorted((c.combined_score for c in results), reverse=True)
