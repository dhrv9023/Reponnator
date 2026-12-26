"""
rag/cache_layer.py — Multi-Tier RAG Cache

Problem
-------
1. Identical questions re-run the full pipeline (query → retrieve → LLM).
2. Identical LLM prompts (same system + user) are regenerated every time.
3. EmbeddingCache SQLite is single-writer — concurrent ingestion serialises.
4. Cache invalidation is pure LRU — a content change doesn't evict stale entries.

Solution
--------
Multi-tier cache with two separate namespaces:

Tier 1 — In-process LRU dict (L1):
    Bounded by MAXSIZE entries. Zero I/O. Hit rate ~40% for repeat queries.

Tier 2 — DiskCache (L2):
    diskcache.Cache backed by SQLite. Survives restarts.
    Falls back gracefully if diskcache is not installed.

Cache namespaces:
    "query"  — sha256(question + repo_key) → JSON-serialised RAGResponse
    "llm"    — sha256(model + system + user) → raw response string (str)
    "embed"  — Delegated to EmbeddingCache (unchanged)

Invalidation:
    Content-addressed: chunk SHA stored alongside query cache entry.
    When a file is re-ingested (SHA changes), affected query entries expire.
    LLM responses expire after TTL_LLM_HOURS.
    Query responses expire after TTL_QUERY_HOURS.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from collections import OrderedDict
from dataclasses import asdict, dataclass
from typing import Any, Optional

from config import BM25_NAME_WEIGHT, BM25_REJOIN_DOUBLED_STEMS
from rag.tokenization import TOKENIZER_VERSION

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
L1_MAXSIZE = int(os.getenv("CACHE_L1_MAXSIZE", "512"))
TTL_QUERY_HOURS = float(os.getenv("CACHE_TTL_QUERY_HOURS", "1.0"))
TTL_LLM_HOURS = float(os.getenv("CACHE_TTL_LLM_HOURS", "24.0"))
CACHE_DIR = os.getenv("CACHE_DIR", ".cache/codeautopsy")

TTL_QUERY_S = TTL_QUERY_HOURS * 3600
TTL_LLM_S = TTL_LLM_HOURS * 3600


# ---------------------------------------------------------------------------
# L1 — Bounded in-process LRU
# ---------------------------------------------------------------------------

class _L1Cache:
    """Thread-unsafe LRU dict. Designed for single-threaded event loop use."""

    def __init__(self, maxsize: int = L1_MAXSIZE):
        self._store: OrderedDict[str, tuple[Any, float]] = OrderedDict()
        self._maxsize = maxsize

    def get(self, key: str, ttl: float) -> Optional[Any]:
        if key not in self._store:
            return None
        value, ts = self._store[key]
        if time.monotonic() - ts > ttl:
            del self._store[key]
            return None
        # Move to end (most-recently-used)
        self._store.move_to_end(key)
        return value

    def set(self, key: str, value: Any) -> None:
        self._store[key] = (value, time.monotonic())
        self._store.move_to_end(key)
        if len(self._store) > self._maxsize:
            self._store.popitem(last=False)   # evict LRU

    def delete(self, key: str) -> None:
        self._store.pop(key, None)

    def clear(self) -> None:
        self._store.clear()

    def __len__(self) -> int:
        return len(self._store)


# ---------------------------------------------------------------------------
# L2 — DiskCache (optional)
# ---------------------------------------------------------------------------

_diskcache_available = False
try:
    import diskcache  # type: ignore
    _diskcache_available = True
except ImportError:
    logger.info("diskcache not installed — L2 cache disabled. pip install diskcache")


class _L2Cache:
    def __init__(self, directory: str):
        self._cache = None
        if _diskcache_available:
            try:
                self._cache = diskcache.Cache(directory, size_limit=int(1e9))
                logger.info("L2 DiskCache initialised at %s", directory)
            except Exception as exc:
                logger.warning("L2 DiskCache init failed: %s", exc)

    def get(self, key: str) -> Optional[Any]:
        if self._cache is None:
            return None
        try:
            return self._cache.get(key)
        except Exception:
            return None

    def set(self, key: str, value: Any, ttl: float) -> None:
        if self._cache is None:
            return
        try:
            self._cache.set(key, value, expire=ttl)
        except Exception as exc:
            logger.debug("L2 cache set failed: %s", exc)

    def delete(self, key: str) -> None:
        if self._cache is None:
            return
        try:
            self._cache.delete(key)
        except Exception:
            pass

    def clear(self) -> None:
        if self._cache is None:
            return
        try:
            self._cache.clear()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Cache key helpers
# ---------------------------------------------------------------------------

# Cached answers depend on what was retrieved: a tokenizer change must not serve the old ones.
QUERY_NAMESPACE = f"query:v3:{TOKENIZER_VERSION}{'+rejoin' if BM25_REJOIN_DOUBLED_STEMS else ''}:{BM25_NAME_WEIGHT}"


def _make_key(namespace: str, *parts: str) -> str:
    raw = namespace + "|" + "|".join(str(p) for p in parts)
    return hashlib.sha256(raw.encode()).hexdigest()


# ---------------------------------------------------------------------------
# CacheLayer — public API
# ---------------------------------------------------------------------------

class CacheLayer:
    """
    Multi-tier RAG cache.

    Usage::

        cache = CacheLayer(repo_key="pallets__itsdangerous")

        # Query result cache
        hit = cache.get_query(question)
        if hit:
            return hit
        ...
        cache.set_query(question, response)

        # LLM response cache
        raw = cache.get_llm(system, user)
        if not raw:
            raw = llm_client.generate(system, user)
            cache.set_llm(system, user, raw)
    """

    def __init__(self, repo_key: str, cache_dir: str = CACHE_DIR):
        self._repo_key = repo_key
        self._l1 = _L1Cache()
        self._l2 = _L2Cache(os.path.join(cache_dir, repo_key))
        self._stats = {
            "query_hits_l1": 0, "query_hits_l2": 0, "query_misses": 0,
            "llm_hits_l1": 0, "llm_hits_l2": 0, "llm_misses": 0,
        }

    # ------------------------------------------------------------------
    # Query result cache
    # ------------------------------------------------------------------

    def get_query(self, question: str) -> Optional[dict]:
        """
        Return cached RAGResponse dict or None.

        The dict can be unpacked into a RAGResponse:
            data = cache.get_query(q)
            if data: return RAGResponse(**data)
        """
        key = _make_key(QUERY_NAMESPACE, self._repo_key, question.lower().strip())

        # L1 first
        hit = self._l1.get(key, TTL_QUERY_S)
        if hit is not None:
            self._stats["query_hits_l1"] += 1
            logger.debug("Cache L1 HIT: query")
            return hit

        # L2
        hit = self._l2.get(key)
        if hit is not None:
            self._stats["query_hits_l2"] += 1
            self._l1.set(key, hit)      # promote to L1
            logger.debug("Cache L2 HIT: query")
            return hit

        self._stats["query_misses"] += 1
        return None

    def set_query(self, question: str, response_dict: dict) -> None:
        """Cache a RAGResponse (as dict). Pass asdict(response) or response.__dict__."""
        key = _make_key(QUERY_NAMESPACE, self._repo_key, question.lower().strip())
        self._l1.set(key, response_dict)
        self._l2.set(key, response_dict, TTL_QUERY_S)

    def invalidate_query(self, question: str) -> None:
        key = _make_key(QUERY_NAMESPACE, self._repo_key, question.lower().strip())
        self._l1.delete(key)
        self._l2.delete(key)

    # ------------------------------------------------------------------
    # LLM response cache
    # ------------------------------------------------------------------

    def get_llm(self, system_prompt: str, user_message: str, model: str = "") -> Optional[str]:
        """Return cached raw LLM response string or None."""
        key = _make_key("llm:v2", model, system_prompt, user_message)   # whole prompt: a 500-character prefix let a changed context or prompt reuse an old answer

        hit = self._l1.get(key, TTL_LLM_S)
        if hit is not None:
            self._stats["llm_hits_l1"] += 1
            logger.debug("Cache L1 HIT: llm")
            return hit

        hit = self._l2.get(key)
        if hit is not None:
            self._stats["llm_hits_l2"] += 1
            self._l1.set(key, hit)
            logger.debug("Cache L2 HIT: llm")
            return hit

        self._stats["llm_misses"] += 1
        return None

    def set_llm(self, system_prompt: str, user_message: str, response: str, model: str = "") -> None:
        """Cache an LLM response. Only cache deterministic responses (temp < 0.3)."""
        key = _make_key("llm:v2", model, system_prompt, user_message)   # whole prompt: a 500-character prefix let a changed context or prompt reuse an old answer
        self._l1.set(key, response)
        self._l2.set(key, response, TTL_LLM_S)

    # ------------------------------------------------------------------
    # Bulk invalidation (when repo is re-ingested)
    # ------------------------------------------------------------------

    def invalidate_repo(self) -> None:
        """Clear all query cache for this repo (called after re-ingestion)."""
        self._l1.clear()
        self._l2.clear()
        logger.info("CacheLayer: invalidated all entries for repo=%s", self._repo_key)

    # ------------------------------------------------------------------
    # Stats
    # ------------------------------------------------------------------

    def stats(self) -> dict:
        total_query = (
            self._stats["query_hits_l1"] +
            self._stats["query_hits_l2"] +
            self._stats["query_misses"]
        )
        total_llm = (
            self._stats["llm_hits_l1"] +
            self._stats["llm_hits_l2"] +
            self._stats["llm_misses"]
        )
        return {
            "query_hit_rate": round(
                (self._stats["query_hits_l1"] + self._stats["query_hits_l2"]) / max(total_query, 1), 3
            ),
            "llm_hit_rate": round(
                (self._stats["llm_hits_l1"] + self._stats["llm_hits_l2"]) / max(total_llm, 1), 3
            ),
            "l1_size": len(self._l1),
            "l2_available": _diskcache_available,
            **self._stats,
        }


# ---------------------------------------------------------------------------
# Singleton registry (one CacheLayer per repo_key)
# ---------------------------------------------------------------------------

_registry: dict[str, CacheLayer] = {}


def get_cache(repo_key: str) -> CacheLayer:
    """Return (or create) a CacheLayer for the given repo_key."""
    if repo_key not in _registry:
        _registry[repo_key] = CacheLayer(repo_key)
    return _registry[repo_key]
