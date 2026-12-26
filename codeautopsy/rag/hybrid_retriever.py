"""
rag/hybrid_retriever.py — Production Hybrid Retriever

Replaces the fixed-weight linear combination in retriever.py with:

1. Adaptive weight selection per QueryType
   WHERE_IS  → keyword-heavy (BM25 0.6, semantic 0.4)
   HOW_DOES  → semantic-heavy (semantic 0.7, BM25 0.3)
   WHAT_IS   → balanced (0.5 / 0.5)
   WHAT_CALLS → BM25 dominant (BM25 0.7)

2. Reciprocal Rank Fusion (RRF)
   Combines semantic rank + keyword rank + entity rank using
   RRF(k=60) — mathematically superior to weighted score addition.

3. Cross-encoder reranking
   Top-30 candidates after RRF are reranked by
   cross-encoder/ms-marco-MiniLM-L-6-v2.
   Falls back to RRF scores if cross-encoder unavailable.

4. MMR diversity
   MaxMarginal Relevance ensures the final K chunks span multiple
   files and architectural layers, not just the top-scoring cluster.

5. BM25 over identifier-aware tokens (rag/tokenization.py)
   Stemmed tokenization improves recall for morphological variants
   (e.g., "authenticate" matches "authentication", "authenticates").

Backward compat
---------------
HybridRetriever inherits from the original Retriever and overrides
only the score combination / reranking methods so all other retrieval
paths (graph expansion, entity lookup, etc.) are reused unchanged.
"""

from __future__ import annotations

import logging
import math
import re
from typing import Optional

logger = logging.getLogger(__name__)

# Try to import the original retriever to extend it
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from config import BM25_NAME_WEIGHT, BM25_REJOIN_DOUBLED_STEMS, MMR_LAMBDA, RERANK_ENABLED, RERANK_MAX_CHARS, RERANK_TIMEOUT_SECONDS
from rag.tokenization import TOKENIZER_VERSION, tokenize, tokenize_rejoined
from rag.reranking import ScoreDirection, order_by_score, pool_relevance, position_score, predict_scores
from rag.exact_source import _TEST_FILE
from rag.retriever import Retriever
from rag import ProcessedQuery, RetrievedChunk, QueryType
from utils.local_models import load_model
from chunking.vector_store import VectorStore
from chunking.embedder import Embedder


# ---------------------------------------------------------------------------
# Adaptive weight tables
# ---------------------------------------------------------------------------

_ADAPTIVE_WEIGHTS: dict[str, tuple[float, float]] = {
    # (semantic_weight, keyword_weight)
    QueryType.WHAT_IS.value:       (0.55, 0.45),
    QueryType.HOW_DOES.value:      (0.70, 0.30),
    QueryType.WHERE_IS.value:      (0.35, 0.65),
    QueryType.WHY_IS.value:        (0.65, 0.35),
    QueryType.WHAT_CALLS.value:    (0.25, 0.75),
    QueryType.WHAT_IMPORTS.value:  (0.30, 0.70),
    QueryType.WHAT_BREAKS.value:   (0.45, 0.55),
    QueryType.COMPARE.value:       (0.60, 0.40),
    QueryType.EXPLAIN.value:       (0.70, 0.30),
    QueryType.GENERAL.value:       (0.50, 0.50),
}

_DEFAULT_WEIGHTS = (0.50, 0.50)

# RRF constant — 60 is the standard literature value
_RRF_K = 60

MAX_TEST_CHUNKS = 2                       # in the code for an answer, see retrieve_for_answer
_CODE_NAME = re.compile(r"[A-Z_.]")       # Signer, get_user, app.py; plain words of a question are entities too

# Cross-encoder rerank pool — rerank top N before returning final K
_RERANK_POOL = 30


# ---------------------------------------------------------------------------
# Cross-encoder loader (lazy singleton)
# ---------------------------------------------------------------------------

_cross_encoder = None
_cross_encoder_available = False


def _load_cross_encoder():
    global _cross_encoder, _cross_encoder_available
    if _cross_encoder is not None:
        return _cross_encoder
    try:
        from sentence_transformers import CrossEncoder  # type: ignore
        _cross_encoder = load_model("cross-encoder/ms-marco-MiniLM-L-6-v2", lambda source: CrossEncoder(source, max_length=512))
        # One raw relevance logit per pair (Identity activation): unbounded, often negative, higher is better.
        _cross_encoder.score_direction = ScoreDirection.HIGHER_IS_BETTER
        _cross_encoder_available = True
        logger.info("Cross-encoder loaded: ms-marco-MiniLM-L-6-v2")
    except Exception as exc:
        logger.warning(
            "Cross-encoder unavailable (%s). Using RRF scores only.", exc
        )
        _cross_encoder_available = False
    return _cross_encoder


# ---------------------------------------------------------------------------
# HybridRetriever
# ---------------------------------------------------------------------------

class HybridRetriever(Retriever):
    """
    Production hybrid retriever with:
    - Adaptive per-QueryType fusion weights
    - Reciprocal Rank Fusion (RRF)
    - Optional cross-encoder reranking (top-30 → top-K, RERANK_ENABLED), under the contract in rag/reranking.py
    - Optional MMR diversity selection (MMR_LAMBDA below 1)

    What a returned chunk's numbers mean:

    - ``rank``           final position (1 = first), after diversity selection
    - ``combined_score`` ordering key in (0, 1] from the reranked position; NOT a relevance or confidence
    - ``rerank_score``   raw model output (uncalibrated logit), or None when reranking did not happen
    - ``fusion_score`` / ``fusion_rank`` / ``source_ranks``  the RRF result and each signal's 1-based rank
    - ``ranking_method`` "cross_encoder", or "fusion:<why>" when the RRF order was kept

    Usage::

        retriever = HybridRetriever(vector_store, embedder, "pallets", "itsdangerous")
        chunks = retriever.retrieve(processed_query, n_results=10)
    """

    def __init__(
        self,
        vector_store: VectorStore,
        embedder: Embedder,
        repo_owner: str,
        repo_name: str,
        knowledge_graph=None,
        mmr_lambda: float = MMR_LAMBDA,
        preload_cross_encoder: bool = True,
    ):
        super().__init__(vector_store, embedder, repo_owner, repo_name, knowledge_graph)
        self._mmr_lambda = mmr_lambda   # 1.0 = pure relevance, 0.0 = pure diversity
        if preload_cross_encoder and RERANK_ENABLED:
            _load_cross_encoder()

        # Rebuild BM25 with stemming (replaces parent's plain-split index)
        self._rebuild_stemmed_bm25()

    # ------------------------------------------------------------------
    # BM25 rebuild with stemming
    # ------------------------------------------------------------------

    _tokenize = staticmethod(tokenize_rejoined if BM25_REJOIN_DOUBLED_STEMS else tokenize)   # chunks and queries alike
    bm25_names = None                       # second field: symbol name and file path

    def _rebuild_stemmed_bm25(self) -> None:
        """Replace the parent's BM25 index with identifier-aware content and name fields."""
        try:
            from rank_bm25 import BM25Okapi  # type: ignore
        except ImportError:
            logger.warning("rank-bm25 not installed; skipping stemmed BM25 rebuild")
            return

        self.bm25 = BM25Okapi([self._tokenize(c.get('content', '')) for c in self.chunks_data])
        self.bm25_names = BM25Okapi([                     # only when the field is switched on: it costs memory
            self._tokenize(f"{c.get('qualified_name', '')} {c.get('file_path', '')}") or [""]
            for c in self.chunks_data
        ]) if BM25_NAME_WEIGHT else None
        self._stemmed = True
        logger.info("BM25 index built (%d docs, tokenizer %s)", len(self.chunks_data), TOKENIZER_VERSION)

    # ------------------------------------------------------------------
    # Main retrieve() — overrides parent
    # ------------------------------------------------------------------

    def retrieve_for_answer(self, query: ProcessedQuery) -> list[RetrievedChunk]:
        """
        The chunks for an answer: ten, or fifteen when the question names no code, because a description finds its code later in the list.

        At most MAX_TEST_CHUNKS of them are tests, unless the question is about tests or little else was found: tests repeat the words of
        a question and pushed the implementation out.
        """
        wanted = 10 if any(_CODE_NAME.search(e) for e in query.extracted_entities) else 15
        if "test" in query.cleaned:
            return self.retrieve(query, wanted)
        found = self.retrieve(query, wanted + 15)
        is_test = [bool(_TEST_FILE.search(c.metadata.get("file_path") or "")) for c in found]
        if is_test.count(False) < 3:
            return found[:wanted]
        kept, tests = [], 0
        for chunk, test in zip(found, is_test):
            tests += test
            if not test or tests <= MAX_TEST_CHUNKS:
                kept.append(chunk)
        return kept[:wanted]

    def retrieve(
        self,
        query: ProcessedQuery,
        n_results: int = 10,
    ) -> list[RetrievedChunk]:
        """
        Retrieve top-n chunks using adaptive fusion + RRF + cross-encoder.
        """
        from config import TOP_K_SEMANTIC, TOP_K_KEYWORD, TOP_K_HYDE

        semantic_w, keyword_w = _ADAPTIVE_WEIGHTS.get(
            query.query_type.value, _DEFAULT_WEIGHTS
        )
        logger.debug(
            "HybridRetriever: type=%s, weights=(sem=%.2f, kw=%.2f)",
            query.query_type.value, semantic_w, keyword_w,
        )

        # ── Collect ranked lists from each signal ────────────────────
        sem_ranked: list[RetrievedChunk] = self._semantic_search(
            query.cleaned, TOP_K_SEMANTIC, "semantic"
        )
        kw_ranked: list[RetrievedChunk] = self._keyword_search_stemmed(
            query.keywords, TOP_K_KEYWORD
        )
        entity_chunks: list[RetrievedChunk] = self._entity_lookup(
            query.extracted_entities
        )
        hyde_ranked: list[RetrievedChunk] = []
        if query.hyde_document:
            hyde_ranked = self._semantic_search(
                query.hyde_document, TOP_K_HYDE, "hyde"
            )

        # ── RRF fusion ───────────────────────────────────────────────
        fused: dict[str, RetrievedChunk] = {}
        rrf_scores: dict[str, float] = {}

        def _apply_rrf(ranked: list[RetrievedChunk], weight: float) -> None:
            for rank, chunk in enumerate(ranked, start=1):
                cid = chunk.chunk_id
                rrf_increment = weight / (_RRF_K + rank)
                rrf_scores[cid] = rrf_scores.get(cid, 0.0) + rrf_increment
                _merge(chunk, rank)

        def _merge(chunk: RetrievedChunk, rank: int) -> None:
            # A chunk found by several signals keeps one object; every signal's rank and score survive.
            kept = fused.setdefault(chunk.chunk_id, chunk)
            kept.source_ranks.setdefault(chunk.retrieval_source, rank)
            kept.semantic_score = max(kept.semantic_score, chunk.semantic_score)
            kept.keyword_score = max(kept.keyword_score, chunk.keyword_score)

        _apply_rrf(sem_ranked,  semantic_w)
        _apply_rrf(kw_ranked,   keyword_w)
        _apply_rrf(hyde_ranked, semantic_w * 0.6)    # HyDE gets partial semantic weight

        # Entity lookups get a high fixed RRF contribution (exact match)
        for rank, chunk in enumerate(entity_chunks, start=1):
            cid = chunk.chunk_id
            rrf_scores[cid] = rrf_scores.get(cid, 0.0) + 0.9   # near-max boost
            _merge(chunk, rank)

        # Attach RRF score to chunks
        for cid, chunk in fused.items():
            chunk.fusion_score = rrf_scores.get(cid, 0.0)

        # Sort by RRF score → take top-RERANK_POOL for cross-encoder
        pool = sorted(fused.values(), key=lambda c: c.fusion_score, reverse=True)
        pool = pool[:_RERANK_POOL]

        # ── Cross-encoder reranking ──────────────────────────────────
        pool = self._cross_encode(query.cleaned, pool)

        # ── Query-type filters (from parent) ─────────────────────────
        pool = self._apply_filters(pool, query)

        # ── MMR diversity selection ──────────────────────────────────
        final = self._mmr_select(pool, n_results, query.cleaned)

        # Assign ranks
        for i, chunk in enumerate(final, 1):
            chunk.rank = i

        logger.info(
            "HybridRetriever: %d candidates → %d final (ranking=%s)",
            len(fused), len(final), final[0].ranking_method if final else "none",
        )
        return final

    # ------------------------------------------------------------------
    # Stemmed BM25 search (replaces parent _keyword_search)
    # ------------------------------------------------------------------

    def _keyword_search_stemmed(
        self, keywords: list[str], n_results: int
    ) -> list[RetrievedChunk]:
        """
        BM25 search over chunk content, plus BM25_NAME_WEIGHT times the score of the name field.

        Only chunks sharing a token with the query are returned. A chunk with none is not a keyword hit: ranking
        it would hand it an RRF share for its position in the file list. The test is token overlap, not
        score > 0, because BM25 scores a term found in exactly half of the chunks as 0.
        """
        if not keywords:
            return []

        query_tokens = self._tokenize(' '.join(keywords))
        scores = self.bm25.get_scores(query_tokens)
        fields = [self.bm25]
        if BM25_NAME_WEIGHT and self.bm25_names is not None:
            scores = scores + BM25_NAME_WEIGHT * self.bm25_names.get_scores(query_tokens)
            fields.append(self.bm25_names)

        tokens = set(query_tokens)
        ranked = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
        top_indices = []
        for i in ranked:
            if any(tokens & field.doc_freqs[i].keys() for field in fields):
                top_indices.append(i)
                if len(top_indices) == n_results:
                    break

        max_score = max((scores[i] for i in top_indices), default=1.0)
        if max_score == 0:
            max_score = 1.0

        chunks: list[RetrievedChunk] = []
        for idx in top_indices:
            cd = self.chunks_data[idx]
            chunks.append(RetrievedChunk(
                chunk_id=cd['chunk_id'],
                content=cd.get('content', ''),
                metadata=cd,
                semantic_score=0.0,
                keyword_score=scores[idx] / max_score,
                combined_score=0.0,
                retrieval_source="keyword_stemmed",
                rank=0,
            ))
        return chunks

    # ------------------------------------------------------------------
    # Cross-encoder reranking
    # ------------------------------------------------------------------

    def _cross_encode(
        self, query_text: str, pool: list[RetrievedChunk]
    ) -> list[RetrievedChunk]:
        """
        Rerank the fused pool (given in fusion order). All or nothing: if the reranker is unavailable,
        declares no score direction or returns anything unusable, the fusion order is returned unchanged.
        """
        for position, chunk in enumerate(pool, start=1):
            chunk.fusion_rank = position
            chunk.rerank_score = None
            chunk.selection_relevance = None

        order = list(range(len(pool)))
        method = "fusion:reranker_unavailable" if RERANK_ENABLED else "fusion:reranker_disabled"
        model = _load_cross_encoder() if RERANK_ENABLED else None
        if _cross_encoder_available and model is not None and pool:
            try:
                direction = ScoreDirection(getattr(model, "score_direction", None))
                pairs = [(query_text, c.content[:RERANK_MAX_CHARS]) for c in pool]
                scores = predict_scores(model, pairs, RERANK_TIMEOUT_SECONDS)
                order = order_by_score(scores, direction)
                for chunk, score, relevance in zip(pool, scores, pool_relevance(scores, direction)):
                    chunk.rerank_score = score
                    chunk.selection_relevance = relevance
                method = "cross_encoder"
            except Exception as exc:
                logger.warning("Reranking failed, keeping the fusion order: %s", exc)
                method = "fusion:reranker_failed"

        ranked = [pool[i] for i in order]
        for index, chunk in enumerate(ranked):
            chunk.combined_score = position_score(index, len(ranked))
            chunk.ranking_method = method
        return ranked

    # ------------------------------------------------------------------
    # MMR diversity selection
    # ------------------------------------------------------------------

    def _mmr_select(
        self,
        pool: list[RetrievedChunk],
        k: int,
        query_text: str,
    ) -> list[RetrievedChunk]:
        """
        Maximal Marginal Relevance selection.

        Selects k chunks that maximise:
            lambda * relevance - (1 - lambda) * max_similarity_to_selected

        ``pool`` is in ranked order. Relevance is the pool's ``selection_relevance`` values when it was
        reranked, else its position (RRF sums include a fixed entity boost, so their gaps mean nothing).
        No score is rewritten. Uses bag-of-words cosine similarity (no GPU needed). Ties keep the ranked order.
        """
        lam = self._mmr_lambda
        if len(pool) <= k or lam >= 1.0:       # nothing to choose, or no diversity asked for
            return pool[:k]

        def _bag(text: str) -> dict[str, int]:
            counts: dict[str, int] = {}
            for tok in text.lower().split():
                counts[tok] = counts.get(tok, 0) + 1
            return counts

        def _cosine(a: dict, b: dict) -> float:
            shared = sum(a.get(w, 0) * b.get(w, 0) for w in a)
            mag_a = math.sqrt(sum(v * v for v in a.values())) or 1e-9
            mag_b = math.sqrt(sum(v * v for v in b.values())) or 1e-9
            return shared / (mag_a * mag_b)

        if all(c.selection_relevance is not None for c in pool):
            # Handed out in pool order, so a query-type filter that moved a chunk down also lowers it here.
            values = sorted((c.selection_relevance for c in pool), reverse=True)
        else:
            values = [position_score(i, len(pool)) for i in range(len(pool))]
        relevance = {c.chunk_id: value for c, value in zip(pool, values)}

        selected: list[RetrievedChunk] = []
        remaining = list(pool)
        bags = {c.chunk_id: _bag(c.content) for c in pool}

        while remaining and len(selected) < k:
            if not selected:
                # First pick: highest relevance
                best = max(remaining, key=lambda c: relevance[c.chunk_id])
            else:
                selected_bags = [bags[s.chunk_id] for s in selected]
                best = max(
                    remaining,
                    key=lambda c: (
                        lam * relevance[c.chunk_id]
                        - (1 - lam) * max(
                            _cosine(bags[c.chunk_id], sb) for sb in selected_bags
                        )
                    ),
                )
            selected.append(best)
            remaining.remove(best)

        return selected
