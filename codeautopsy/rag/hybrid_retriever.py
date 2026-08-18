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

5. BM25 with Porter stemming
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
from typing import Optional

logger = logging.getLogger(__name__)

# Try to import the original retriever to extend it
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from rag.retriever import Retriever
from rag import ProcessedQuery, RetrievedChunk, QueryType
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
        _cross_encoder = CrossEncoder(
            "cross-encoder/ms-marco-MiniLM-L-6-v2",
            max_length=512,
        )
        _cross_encoder_available = True
        logger.info("Cross-encoder loaded: ms-marco-MiniLM-L-6-v2")
    except Exception as exc:
        logger.warning(
            "Cross-encoder unavailable (%s). Using RRF scores only.", exc
        )
        _cross_encoder_available = False
    return _cross_encoder


# ---------------------------------------------------------------------------
# Stemmed BM25 tokeniser
# ---------------------------------------------------------------------------

def _stem_tokenize(text: str) -> list[str]:
    """Lowercase + Porter-stem tokenization for BM25."""
    tokens = text.lower().split()
    try:
        from nltk.stem import PorterStemmer  # type: ignore
        stemmer = PorterStemmer()
        return [stemmer.stem(t) for t in tokens]
    except Exception:
        return tokens   # fallback: unstemmed


# ---------------------------------------------------------------------------
# HybridRetriever
# ---------------------------------------------------------------------------

class HybridRetriever(Retriever):
    """
    Production hybrid retriever with:
    - Adaptive per-QueryType fusion weights
    - Reciprocal Rank Fusion (RRF)
    - Cross-encoder reranking (top-30 → top-K)
    - MMR diversity selection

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
        mmr_lambda: float = 0.7,
        preload_cross_encoder: bool = True,
    ):
        super().__init__(vector_store, embedder, repo_owner, repo_name, knowledge_graph)
        self._mmr_lambda = mmr_lambda   # 1.0 = pure relevance, 0.0 = pure diversity
        if preload_cross_encoder:
            _load_cross_encoder()

        # Rebuild BM25 with stemming (replaces parent's plain-split index)
        self._rebuild_stemmed_bm25()

    # ------------------------------------------------------------------
    # BM25 rebuild with stemming
    # ------------------------------------------------------------------

    def _rebuild_stemmed_bm25(self) -> None:
        """Replace the parent's BM25 index with a stemmed version."""
        try:
            from rank_bm25 import BM25Okapi  # type: ignore
        except ImportError:
            logger.warning("rank-bm25 not installed; skipping stemmed BM25 rebuild")
            return

        corpus = [_stem_tokenize(c.get('content', '')) for c in self.chunks_data]
        self.bm25 = BM25Okapi(corpus)
        self._stemmed = True
        logger.info("Stemmed BM25 index built (%d docs)", len(corpus))

    # ------------------------------------------------------------------
    # Main retrieve() — overrides parent
    # ------------------------------------------------------------------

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
                if cid not in fused:
                    fused[cid] = chunk

        _apply_rrf(sem_ranked,  semantic_w)
        _apply_rrf(kw_ranked,   keyword_w)
        _apply_rrf(hyde_ranked, semantic_w * 0.6)    # HyDE gets partial semantic weight

        # Entity lookups get a high fixed RRF contribution (exact match)
        for chunk in entity_chunks:
            cid = chunk.chunk_id
            rrf_scores[cid] = rrf_scores.get(cid, 0.0) + 0.9   # near-max boost
            if cid not in fused:
                fused[cid] = chunk

        # Attach RRF score to chunks
        for cid, chunk in fused.items():
            chunk.combined_score = rrf_scores.get(cid, 0.0)

        # Sort by RRF score → take top-RERANK_POOL for cross-encoder
        pool = sorted(fused.values(), key=lambda c: c.combined_score, reverse=True)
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
            "HybridRetriever: %d candidates → %d final (cross_encoder=%s)",
            len(fused), len(final), _cross_encoder_available,
        )
        return final

    # ------------------------------------------------------------------
    # Stemmed BM25 search (replaces parent _keyword_search)
    # ------------------------------------------------------------------

    def _keyword_search_stemmed(
        self, keywords: list[str], n_results: int
    ) -> list[RetrievedChunk]:
        """BM25 search using stemmed query tokens."""
        if not keywords:
            return []

        query_tokens = _stem_tokenize(' '.join(keywords))
        scores = self.bm25.get_scores(query_tokens)

        top_indices = sorted(
            range(len(scores)), key=lambda i: scores[i], reverse=True
        )[:n_results]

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
        """Rerank pool using cross-encoder; fall back to RRF scores."""
        model = _load_cross_encoder()
        if not _cross_encoder_available or model is None or not pool:
            return pool

        pairs = [(query_text, c.content[:512]) for c in pool]
        try:
            scores = model.predict(pairs, show_progress_bar=False)
            for chunk, score in zip(pool, scores):
                chunk.combined_score = float(score)
            pool = sorted(pool, key=lambda c: c.combined_score, reverse=True)
        except Exception as exc:
            logger.warning("Cross-encoder prediction failed: %s", exc)

        return pool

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

        Uses TF-IDF style bag-of-words cosine similarity (no GPU needed).
        """
        if len(pool) <= k:
            return pool

        lam = self._mmr_lambda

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

        # Normalise combined_score to [0,1]
        max_score = max(c.combined_score for c in pool) or 1.0
        for c in pool:
            c.combined_score = c.combined_score / max_score

        selected: list[RetrievedChunk] = []
        remaining = list(pool)
        bags = {c.chunk_id: _bag(c.content) for c in pool}

        while remaining and len(selected) < k:
            if not selected:
                # First pick: highest relevance
                best = max(remaining, key=lambda c: c.combined_score)
            else:
                selected_bags = [bags[s.chunk_id] for s in selected]
                best = max(
                    remaining,
                    key=lambda c: (
                        lam * c.combined_score
                        - (1 - lam) * max(
                            _cosine(bags[c.chunk_id], sb) for sb in selected_bags
                        )
                    ),
                )
            selected.append(best)
            remaining.remove(best)

        return selected
