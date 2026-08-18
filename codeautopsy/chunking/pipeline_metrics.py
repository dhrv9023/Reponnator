"""
chunking/pipeline_metrics.py — Structured per-stage pipeline telemetry

Problem solved
--------------
When Phase 3 takes 45 minutes on a monorepo it was impossible to tell whether
the bottleneck was I/O (file loading), CPU (token counting / chunk generation),
inference (embedding model), or storage (ChromaDB writes).  The only timing
available was total_duration and embed_duration.

Design
------
PipelineMetrics is a lightweight context-manager-based stopwatch for each stage.
After the pipeline completes, it serialises to ``chunks/pipeline_metrics.json``
alongside the chunk manifest.

Stages tracked
--------------
  io_load        — reading Phase 2 JSON files from disk
  chunking       — Chunker.create_chunks_from_file × all files
  splitting      — Splitter.split_large_chunks
  enrichment     — MetadataEnricher.enrich_chunks
  embedding      — Embedder.embed_chunks
  vector_store   — VectorStore.add_chunks
  total          — wall time for the entire pipeline

Additional metrics
------------------
  cache_hits / cache_misses     — embedding cache performance
  files_new / files_changed / files_unchanged  — differential chunking stats
  peak_memory_mb                — RSS at pipeline end (if psutil available)
  errors                        — list of error strings from any stage
  chunks_per_second             — total_chunks / embed_duration

Usage
-----
::
    metrics = PipelineMetrics()
    with metrics.stage("io_load"):
        parsed_files = load_all(...)
    with metrics.stage("embedding"):
        embed_chunks(...)
    metrics.set("cache_hits", cache.hits)
    metrics.save(chunks_dir / "pipeline_metrics.json")
"""

from __future__ import annotations

import json
import logging
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Generator, Optional

logger = logging.getLogger(__name__)


@dataclass
class PipelineMetrics:
    """
    Accumulates per-stage durations and scalar metrics for one pipeline run.

    All durations are wall-clock seconds (monotonic).
    """
    # Stage durations (seconds)
    stage_durations:   dict[str, float] = field(default_factory=dict)

    # Scalar metrics
    total_files:       int   = 0
    files_new:         int   = 0
    files_changed:     int   = 0
    files_unchanged:   int   = 0
    files_deleted:     int   = 0
    total_chunks:      int   = 0
    chunks_embedded:   int   = 0    # chunks that needed embedding (cache misses)
    cache_hits:        int   = 0
    cache_misses:      int   = 0
    old_chunks_deleted: int  = 0    # ChromaDB deletes for changed/deleted files
    errors:            list[str] = field(default_factory=list)

    # Runtime info
    started_at:  Optional[str] = None   # ISO-8601
    finished_at: Optional[str] = None   # ISO-8601
    peak_memory_mb: Optional[float] = None

    # Internal stopwatch state (not serialised)
    _stage_starts: dict[str, float] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        self.started_at = datetime.now(timezone.utc).isoformat()

    # ------------------------------------------------------------------
    # Context manager API
    # ------------------------------------------------------------------

    @contextmanager
    def stage(self, name: str) -> Generator[None, None, None]:
        """
        Context manager to time a named pipeline stage.

        Usage::
            with metrics.stage("io_load"):
                parsed_files = ...
        """
        t0 = time.monotonic()
        try:
            yield
        finally:
            elapsed = time.monotonic() - t0
            self.stage_durations[name] = round(elapsed, 3)
            logger.debug("Stage %-20s %.2fs", name, elapsed)

    # ------------------------------------------------------------------
    # Scalar setters
    # ------------------------------------------------------------------

    def set(self, key: str, value) -> None:
        """Set any scalar metric by attribute name."""
        if hasattr(self, key):
            setattr(self, key, value)
        else:
            logger.warning("PipelineMetrics.set: unknown key %r", key)

    def add_error(self, msg: str) -> None:
        self.errors.append(msg)

    # ------------------------------------------------------------------
    # Derived metrics
    # ------------------------------------------------------------------

    @property
    def total_duration_seconds(self) -> float:
        return self.stage_durations.get("total", 0.0)

    @property
    def embed_duration_seconds(self) -> float:
        return self.stage_durations.get("embedding", 0.0)

    @property
    def cache_hit_rate(self) -> float:
        total = self.cache_hits + self.cache_misses
        return round(self.cache_hits / total, 4) if total > 0 else 0.0

    @property
    def chunks_per_second(self) -> float:
        embed_dur = self.embed_duration_seconds
        if embed_dur <= 0 or self.total_chunks == 0:
            return 0.0
        return round(self.total_chunks / embed_dur, 1)

    @property
    def throughput_files_per_second(self) -> float:
        total_dur = self.total_duration_seconds
        if total_dur <= 0 or self.total_files == 0:
            return 0.0
        return round(self.total_files / total_dur, 1)

    # ------------------------------------------------------------------
    # Serialisation
    # ------------------------------------------------------------------

    def finalise(self) -> None:
        """
        Mark the pipeline as complete: record finish time and sample peak RSS.
        Call this once, just before save().
        """
        self.finished_at = datetime.now(timezone.utc).isoformat()
        try:
            import psutil, os
            proc = psutil.Process(os.getpid())
            self.peak_memory_mb = round(proc.memory_info().rss / 1_048_576, 1)
        except ImportError:
            pass  # psutil is optional

    def to_dict(self) -> dict:
        """Serialise to a plain dict suitable for JSON output."""
        return {
            "started_at":               self.started_at,
            "finished_at":              self.finished_at,
            "stage_durations_seconds":  self.stage_durations,
            "total_duration_seconds":   self.total_duration_seconds,
            "embed_duration_seconds":   self.embed_duration_seconds,
            "files": {
                "total":     self.total_files,
                "new":       self.files_new,
                "changed":   self.files_changed,
                "unchanged": self.files_unchanged,
                "deleted":   self.files_deleted,
            },
            "chunks": {
                "total":            self.total_chunks,
                "embedded":         self.chunks_embedded,
                "old_deleted":      self.old_chunks_deleted,
                "per_second":       self.chunks_per_second,
            },
            "embedding_cache": {
                "hits":     self.cache_hits,
                "misses":   self.cache_misses,
                "hit_rate": self.cache_hit_rate,
            },
            "throughput": {
                "files_per_second":  self.throughput_files_per_second,
                "chunks_per_second": self.chunks_per_second,
            },
            "peak_memory_mb": self.peak_memory_mb,
            "errors":         self.errors,
        }

    def save(self, path: Path) -> None:
        """Write metrics JSON to *path* (creates parent dirs if needed)."""
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(self.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        logger.info("Pipeline metrics saved → %s", path)

    def log_summary(self) -> None:
        """Log a human-readable one-line summary at INFO level."""
        logger.info(
            "Phase 3 complete | files=%d (new=%d chg=%d unch=%d) | "
            "chunks=%d | embedded=%d | cache_hit=%.0f%% | "
            "total=%.1fs | throughput=%.0f files/s",
            self.total_files, self.files_new, self.files_changed,
            self.files_unchanged, self.total_chunks, self.chunks_embedded,
            self.cache_hit_rate * 100, self.total_duration_seconds,
            self.throughput_files_per_second,
        )
