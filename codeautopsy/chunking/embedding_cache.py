"""
chunking/embedding_cache.py — Content-hash → embedding persistent cache

Problem solved
--------------
The embedding model (all-MiniLM-L6-v2) takes ~2ms per chunk on CPU.  For a
200,000-chunk monorepo that is 400 seconds of pure inference for content that
is 85–90% identical across CI runs.

This cache stores embeddings keyed by sha256(content + model_name) in SQLite
so that identical content is never re-embedded after the first time.

Design decisions
----------------
* **Key:** sha256(content + "|" + model_name)
  - Content is deterministic (same source code = same chunk text = same embedding).
  - Model name is included so a model change invalidates all cached vectors.
* **Value:** embedding stored as a 32-bit float binary blob (1.5KB per vector).
* **Storage:** SQLite with WAL mode — safe for concurrent readers, single writer.
* **Eviction:** LRU by ``last_used`` timestamp.  When the table exceeds
  ``max_entries``, the oldest ``max_entries * 0.1`` rows are deleted in one batch.
* **Thread safety:** SQLite WAL mode + a threading.Lock around writes.

Big-O complexity
----------------
Cache lookup:   O(1) — single indexed SELECT by primary key hash
Cache write:    O(1) — single INSERT OR REPLACE
LRU eviction:   O(K log K) where K = 0.1 × max_entries (rare; batched)

Memory usage
------------
The cache is purely on-disk (SQLite file).  Python holds no in-memory copy of
stored embeddings — each read is a fresh SELECT.

Cache hit rate expectations
---------------------------
- Stable file summary chunks:  ~99% hit rate (file unchanged = same content)
- Function chunks (minor edit): ~80% hit rate (only changed functions miss)
- First run (cold cache):       0% hit rate — warm-up cost, normal behaviour

Throughput lift (8-core, CPU-only, 200k chunks, 85% hit rate)
---------------------------------------------------------------
Before:  200,000 chunks × 2ms = 400s embedding time
After:   30,000 chunks × 2ms = 60s + 170,000 cache reads ≈ 5ms total = ~65s
Speedup: ~6× on warm cache
"""

from __future__ import annotations

import hashlib
import logging
import sqlite3
import struct
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Generator, Optional

import config

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------
_SCHEMA = """
CREATE TABLE IF NOT EXISTS embedding_cache (
    content_hash TEXT PRIMARY KEY,         -- sha256(content + "|" + model_name)
    model_name   TEXT NOT NULL,            -- embedding model that produced this vector
    embedding    BLOB NOT NULL,            -- 32-bit float binary (4 × dim bytes)
    dimensions   INTEGER NOT NULL,
    last_used    TEXT NOT NULL             -- ISO-8601; updated on every cache hit
);
CREATE INDEX IF NOT EXISTS idx_last_used ON embedding_cache(last_used);
"""

# Binary pack format: network-byte-order float32 array
_FLOAT_FMT = "!{n}f"


def _pack_embedding(embedding: list[float]) -> bytes:
    """Serialise a float list to a compact binary blob (4B × dim)."""
    return struct.pack(_FLOAT_FMT.format(n=len(embedding)), *embedding)


def _unpack_embedding(blob: bytes, dim: int) -> list[float]:
    """Deserialise a binary blob back to a float list."""
    return list(struct.unpack(_FLOAT_FMT.format(n=dim), blob))


class EmbeddingCache:
    """
    Persistent, LRU-evicted embedding cache backed by SQLite.

    Thread-safe: multiple threads can read concurrently; writes are serialised
    via a threading.Lock.  WAL mode allows reads during writes.
    """

    def __init__(
        self,
        db_path: Path,
        model_name: str = config.EMBEDDING_MODEL_NAME,
        max_entries: int = config.EMBEDDING_CACHE_MAX_ENTRIES,
    ) -> None:
        self._db_path    = db_path
        self._model_name = model_name
        self._max_entries = max_entries
        self._dim        = config.EMBEDDING_DIMENSIONS
        self._write_lock = threading.Lock()
        self._hits       = 0
        self._misses     = 0

        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()
        logger.debug(
            "EmbeddingCache initialised at %s (model=%s, max=%d)",
            db_path, model_name, max_entries,
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def get(self, content: str) -> Optional[list[float]]:
        """
        Return the cached embedding for *content*, or None on cache miss.

        Updates ``last_used`` timestamp on hit so LRU eviction works correctly.
        """
        key = self._hash(content)
        try:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT embedding, dimensions FROM embedding_cache WHERE content_hash=?",
                    (key,),
                ).fetchone()

            if row is None:
                self._misses += 1
                return None

            blob, dim = row[0], row[1]
            self._hits += 1

            # Update last_used in background (non-critical — OK if it fails)
            self._touch(key)
            return _unpack_embedding(blob, dim)

        except sqlite3.Error as exc:
            logger.warning("EmbeddingCache.get failed (%s) — treating as miss", exc)
            self._misses += 1
            return None

    def put(self, content: str, embedding: list[float]) -> None:
        """
        Store *embedding* for *content*.  Triggers LRU eviction if the cache
        exceeds ``max_entries``.

        Thread-safe — guarded by a write lock.
        """
        key = self._hash(content)
        blob = _pack_embedding(embedding)
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc).isoformat()

        with self._write_lock:
            try:
                with self._connect() as conn:
                    conn.execute(
                        """INSERT OR REPLACE INTO embedding_cache
                           (content_hash, model_name, embedding, dimensions, last_used)
                           VALUES (?, ?, ?, ?, ?)""",
                        (key, self._model_name, blob, len(embedding), now),
                    )
                    conn.commit()
            except sqlite3.Error as exc:
                logger.warning("EmbeddingCache.put failed (%s) — continuing without cache", exc)
                return

        # Evict if over capacity (outside write lock to avoid blocking reads)
        self._maybe_evict()

    def get_stats(self) -> dict:
        """Return cache performance statistics."""
        total = self._hits + self._misses
        hit_rate = self._hits / total if total > 0 else 0.0
        try:
            with self._connect() as conn:
                count = conn.execute(
                    "SELECT COUNT(*) FROM embedding_cache"
                ).fetchone()[0]
        except sqlite3.Error:
            count = -1
        return {
            "hits":          self._hits,
            "misses":        self._misses,
            "hit_rate":      round(hit_rate, 4),
            "cached_entries": count,
            "max_entries":   self._max_entries,
            "model_name":    self._model_name,
            "db_path":       str(self._db_path),
        }

    def clear(self) -> None:
        """Wipe all cached embeddings (used with --force or model change)."""
        with self._write_lock:
            with self._connect() as conn:
                conn.execute("DELETE FROM embedding_cache")
                conn.commit()
        logger.info("EmbeddingCache cleared")

    # ------------------------------------------------------------------
    # Private
    # ------------------------------------------------------------------

    def _hash(self, content: str) -> str:
        """Compute the cache key: sha256(content + model_name)."""
        raw = (content + "|" + self._model_name).encode("utf-8", errors="replace")
        return hashlib.sha256(raw).hexdigest()

    def _touch(self, key: str) -> None:
        """Update last_used for LRU tracking (best-effort; non-blocking)."""
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc).isoformat()
        try:
            with self._write_lock:
                with self._connect() as conn:
                    conn.execute(
                        "UPDATE embedding_cache SET last_used=? WHERE content_hash=?",
                        (now, key),
                    )
                    conn.commit()
        except sqlite3.Error:
            pass  # non-critical — LRU accuracy degrades gracefully

    def _maybe_evict(self) -> None:
        """Delete the oldest 10% of entries when the cache exceeds max_entries."""
        try:
            with self._connect() as conn:
                count = conn.execute(
                    "SELECT COUNT(*) FROM embedding_cache"
                ).fetchone()[0]

            if count <= self._max_entries:
                return

            evict_count = max(1, int(self._max_entries * 0.10))
            with self._write_lock:
                with self._connect() as conn:
                    conn.execute(
                        """DELETE FROM embedding_cache
                           WHERE content_hash IN (
                               SELECT content_hash FROM embedding_cache
                               ORDER BY last_used ASC
                               LIMIT ?
                           )""",
                        (evict_count,),
                    )
                    conn.commit()
            logger.debug("EmbeddingCache: evicted %d oldest entries", evict_count)

        except sqlite3.Error as exc:
            logger.warning("EmbeddingCache eviction failed (%s)", exc)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(_SCHEMA)
            conn.commit()

    @contextmanager
    def _connect(self) -> Generator[sqlite3.Connection, None, None]:
        conn = sqlite3.connect(self._db_path, timeout=10)
        conn.execute("PRAGMA journal_mode=WAL")
        try:
            yield conn
        finally:
            conn.close()
