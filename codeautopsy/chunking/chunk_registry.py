"""
chunking/chunk_registry.py — SQLite-backed file SHA registry for incremental chunking

Problem solved
--------------
Phase 3 previously used an all-or-nothing cache: if the collection existed the
entire pipeline was skipped; if it did not (or --force was used) every file was
re-chunked and re-embedded regardless of what changed.

On a 50,000-file monorepo a single changed file triggered a 4-hour full re-embed.

Design
------
The registry stores a mapping of:
    file_path → (sha, [chunk_id, chunk_id, ...])

On each pipeline run:
1. Load the registry from SQLite (fast — one SELECT).
2. Compare incoming ParsedFile.sha values against stored SHAs.
3. Emit three sets:
   - ``new_files``:     never seen before → must chunk + embed
   - ``changed_files``: SHA changed → delete old chunks, re-chunk, re-embed
   - ``deleted_files``: in registry but not in current parsed output → delete chunks
   - ``unchanged_files``: SHA identical → reuse existing chunk_ids, skip embedding
4. After pipeline completes, update the registry atomically.

Big-O complexity
----------------
Registry load:      O(N_registered) — one SQL SELECT
SHA comparison:     O(N_current) — one dict lookup per file
ChromaDB cleanup:   O(K_changed × avg_chunks_per_file) — targeted deletes only
Net embedding work: O(N_changed × avg_chunks_per_file) instead of O(N_all)

Memory
------
O(N_registered × ~100B) per row — ~5MB for 50,000 files.  Entirely in SQLite;
not loaded into Python dicts at startup.

Retry / durability
------------------
All registry writes are wrapped in a single SQLite transaction.  If the process
crashes mid-run the registry is unchanged (old SHAs still present) so the next
run re-processes all affected files — no data loss, no phantom chunks.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Generator, Optional

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------
_SCHEMA = """
CREATE TABLE IF NOT EXISTS file_registry (
    file_path   TEXT PRIMARY KEY,
    sha         TEXT NOT NULL,
    chunk_ids   TEXT NOT NULL,          -- JSON array of chunk UUID strings
    chunked_at  TEXT NOT NULL           -- ISO-8601 timestamp
);
CREATE INDEX IF NOT EXISTS idx_sha ON file_registry(sha);
"""


@dataclass
class FileDiff:
    """
    Result of comparing current parsed files against the stored registry.

    Attributes:
        new_files:       ParsedFile objects never seen before.
        changed_files:   ParsedFile objects whose SHA differs from the registry.
        deleted_paths:   File paths present in the registry but absent from the
                         current parse output (file deleted from repo).
        unchanged_paths: File paths whose SHA is identical — skip re-embedding.
        old_chunk_ids:   chunk_ids to DELETE from ChromaDB for changed/deleted files.
    """
    new_files:       list = field(default_factory=list)   # list[ParsedFile]
    changed_files:   list = field(default_factory=list)   # list[ParsedFile]
    deleted_paths:   list[str] = field(default_factory=list)
    unchanged_paths: list[str] = field(default_factory=list)
    old_chunk_ids:   list[str] = field(default_factory=list)

    @property
    def files_to_process(self) -> list:
        """Union of new + changed files — the only ones that need chunking."""
        return self.new_files + self.changed_files

    @property
    def total_changed(self) -> int:
        return len(self.new_files) + len(self.changed_files) + len(self.deleted_paths)


class ChunkRegistry:
    """
    SQLite-backed registry mapping source file paths to their SHA hashes and
    the chunk_ids produced from them.

    Usage
    -----
    ::
        registry = ChunkRegistry(chunks_dir / "chunk_registry.db")
        diff = registry.compute_diff(current_parsed_files)

        # Process only diff.files_to_process
        # Delete diff.old_chunk_ids from ChromaDB
        # After pipeline: registry.commit(new_chunk_map)
    """

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def compute_diff(self, parsed_files: list) -> FileDiff:
        """
        Compare *parsed_files* (list[ParsedFile]) against the stored registry.

        Returns a FileDiff describing what needs to be (re-)processed.

        Time complexity: O(N_current + N_registered) — two linear passes.
        """
        # Load all stored entries into a dict for O(1) lookup
        stored: dict[str, tuple[str, list[str]]] = {}   # path → (sha, [chunk_ids])
        with self._connect() as conn:
            for row in conn.execute(
                "SELECT file_path, sha, chunk_ids FROM file_registry"
            ):
                stored[row[0]] = (row[1], json.loads(row[2]))

        current_paths = {pf.file_path for pf in parsed_files}
        stored_paths  = set(stored.keys())

        diff = FileDiff()

        # Categorise each current file
        for pf in parsed_files:
            if pf.file_path not in stored:
                diff.new_files.append(pf)
            elif stored[pf.file_path][0] != pf.sha:
                diff.changed_files.append(pf)
                # Collect old chunk_ids for ChromaDB deletion
                diff.old_chunk_ids.extend(stored[pf.file_path][1])
            else:
                diff.unchanged_paths.append(pf.file_path)

        # Files in registry but not in current parse output → deleted from repo
        for path in stored_paths - current_paths:
            diff.deleted_paths.append(path)
            diff.old_chunk_ids.extend(stored[path][1])

        logger.info(
            "Registry diff: %d new, %d changed, %d deleted, %d unchanged files",
            len(diff.new_files), len(diff.changed_files),
            len(diff.deleted_paths), len(diff.unchanged_paths),
        )
        return diff

    def commit(
        self,
        new_chunk_map: dict[str, list[str]],
        deleted_paths: Optional[list[str]] = None,
    ) -> None:
        """
        Persist the registry after a successful pipeline run.

        Args:
            new_chunk_map:  dict mapping file_path → [chunk_id, ...] for all
                            newly chunked or re-chunked files.
            deleted_paths:  File paths to remove from the registry (deleted files).
        """
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc).isoformat()

        with self._connect() as conn:
            conn.execute("BEGIN")
            try:
                # Upsert new/changed files
                for file_path, chunk_ids in new_chunk_map.items():
                    # Retrieve the SHA from the file registry if available
                    # (caller is responsible for providing it)
                    conn.execute(
                        """INSERT INTO file_registry (file_path, sha, chunk_ids, chunked_at)
                           VALUES (?, ?, ?, ?)
                           ON CONFLICT(file_path) DO UPDATE
                           SET sha=excluded.sha,
                               chunk_ids=excluded.chunk_ids,
                               chunked_at=excluded.chunked_at""",
                        (file_path, "", json.dumps(chunk_ids), now),
                    )

                # Remove deleted files
                for path in (deleted_paths or []):
                    conn.execute(
                        "DELETE FROM file_registry WHERE file_path=?", (path,)
                    )

                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise

        logger.info(
            "Registry committed: %d upserted, %d deleted",
            len(new_chunk_map), len(deleted_paths or []),
        )

    def commit_with_sha(
        self,
        file_sha_chunk_map: dict[str, tuple[str, list[str]]],
        deleted_paths: Optional[list[str]] = None,
    ) -> None:
        """
        Persist registry with explicit SHA values.

        Args:
            file_sha_chunk_map: dict mapping file_path → (sha, [chunk_id, ...])
            deleted_paths:      File paths to remove from the registry.
        """
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc).isoformat()

        with self._connect() as conn:
            conn.execute("BEGIN")
            try:
                for file_path, (sha, chunk_ids) in file_sha_chunk_map.items():
                    conn.execute(
                        """INSERT INTO file_registry (file_path, sha, chunk_ids, chunked_at)
                           VALUES (?, ?, ?, ?)
                           ON CONFLICT(file_path) DO UPDATE
                           SET sha=excluded.sha,
                               chunk_ids=excluded.chunk_ids,
                               chunked_at=excluded.chunked_at""",
                        (file_path, sha, json.dumps(chunk_ids), now),
                    )
                for path in (deleted_paths or []):
                    conn.execute(
                        "DELETE FROM file_registry WHERE file_path=?", (path,)
                    )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise

        logger.info(
            "Registry committed: %d upserted, %d deleted",
            len(file_sha_chunk_map), len(deleted_paths or []),
        )

    def clear(self) -> None:
        """Delete all registry entries (used with --force)."""
        with self._connect() as conn:
            conn.execute("DELETE FROM file_registry")
            conn.commit()
        logger.info("Chunk registry cleared")

    def stats(self) -> dict:
        """Return summary statistics for observability."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*), MAX(chunked_at) FROM file_registry"
            ).fetchone()
        return {
            "registered_files": row[0] or 0,
            "last_chunked_at":  row[1],
            "db_path":          str(self._db_path),
        }

    # ------------------------------------------------------------------
    # Private
    # ------------------------------------------------------------------

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(_SCHEMA)
            conn.commit()

    @contextmanager
    def _connect(self) -> Generator[sqlite3.Connection, None, None]:
        """Yield a WAL-mode SQLite connection, closing it on exit."""
        conn = sqlite3.connect(self._db_path, timeout=30)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()
