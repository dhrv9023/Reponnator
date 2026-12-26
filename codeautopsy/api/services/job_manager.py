"""
api/services/job_manager.py — Async job queue and status tracker

Persistent SQLite-backed job store. Jobs survive server restarts and
uvicorn --reload cycles. The database is auto-created at data/jobs.db
on first use; no migration step is needed.

Design decisions
----------------
* aiosqlite keeps every method ``async`` so it never blocks the FastAPI
  event loop with a synchronous DB call.
* A single ``_db()`` async context manager centralises all connection
  setup (path creation, WAL mode, DDL bootstrap). Each public method
  uses ``async with _db() as conn:`` — there is exactly one place to
  change if the setup ever needs to evolve.
* Status-transition guards prevent data corruption: ``mark_complete``
  and ``mark_failed`` only update rows whose current status is RUNNING.
  If 0 rows are affected a warning is logged instead of raising — callers
  are background tasks where logging is more useful than a crash.
* ``JobStorageError`` is the single domain exception for all DB failures.
  Routers catch it and return a 503 with no internal path leakage.
* The public API (create_job, start_job, update_progress, mark_complete,
  mark_failed, get_job, list_jobs, check_running_job, cleanup_old_jobs)
  is identical to the previous implementation — no callers need to change.

Industry context
----------------
This pattern (async SQLite via aiosqlite for lightweight persistence in
FastAPI services) is documented in the FastAPI official tutorials and is
production-appropriate for single-node deployments. For multi-node or
high-throughput scenarios, swap for PostgreSQL + asyncpg — the interface
is identical.
"""

from __future__ import annotations

import uuid
import logging
import aiosqlite
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import AsyncIterator, List, Optional
from dataclasses import dataclass, field, asdict
from enum import Enum

import config

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Database path — inside the existing data/ directory (already gitignored).
# Resolved relative to this file: codeautopsy/api/services/ → codeautopsy/data/
# ---------------------------------------------------------------------------
_DB_PATH: Path = config.JOBS_DB_PATH          # data/jobs.db unless CODEAUTOPSY_DATA_ROOT moves it

_CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS jobs (
    job_id           TEXT PRIMARY KEY,
    phase            TEXT NOT NULL,
    repo_key         TEXT NOT NULL,
    status           TEXT NOT NULL,
    progress_percent INTEGER NOT NULL DEFAULT 0,
    current_step     TEXT,
    started_at       TEXT,
    completed_at     TEXT,
    error            TEXT,
    created_at       TEXT NOT NULL
)
"""

# Column order must match INSERT and SELECT * below.
_COLUMNS = (
    "job_id", "phase", "repo_key", "status",
    "progress_percent", "current_step",
    "started_at", "completed_at", "error", "created_at",
)

# Statuses that are still in-flight (not yet terminal).
_ACTIVE_STATUSES = frozenset({JobStatus.QUEUED.value, JobStatus.RUNNING.value}) \
    if False else None  # forward-reference resolved below after enum definition


# ---------------------------------------------------------------------------
# Domain types
# ---------------------------------------------------------------------------

class JobStatus(str, Enum):
    """Lifecycle states for a pipeline job."""
    QUEUED   = "queued"
    RUNNING  = "running"
    COMPLETE = "complete"
    FAILED   = "failed"


# Resolved now that the enum is defined.
_ACTIVE_STATUSES: frozenset[str] = frozenset({
    JobStatus.QUEUED.value,
    JobStatus.RUNNING.value,
})
_TERMINAL_STATUSES: frozenset[str] = frozenset({
    JobStatus.COMPLETE.value,
    JobStatus.FAILED.value,
})


@dataclass
class Job:
    """Immutable view of a pipeline job record."""
    job_id:           str
    phase:            str
    repo_key:         str
    status:           JobStatus
    progress_percent: int             = 0
    current_step:     str | None      = None
    started_at:       datetime | None = None
    completed_at:     datetime | None = None
    error:            str | None      = None
    created_at:       datetime        = field(default_factory=datetime.now)

    def to_dict(self) -> dict:
        """Return a JSON-serialisable dictionary."""
        data = asdict(self)
        data["status"] = self.status.value
        for key in ("started_at", "completed_at", "created_at"):
            if data[key] is not None:
                data[key] = data[key].isoformat()
        return data


# ---------------------------------------------------------------------------
# Domain exception
# ---------------------------------------------------------------------------

class JobStorageError(RuntimeError):
    """
    Raised when the SQLite job store fails in a way the caller cannot recover
    from (corrupted DB, disk full, permission error, etc.).

    Routers should catch this and return HTTP 503 with no internal details.
    """


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _parse_dt(val: str | None) -> datetime | None:
    """Parse an ISO-8601 datetime string, returning None on failure."""
    if not val:
        return None
    try:
        return datetime.fromisoformat(val)
    except ValueError:
        logger.warning("Could not parse datetime value %r from jobs DB", val)
        return None


def _row_to_job(row: tuple) -> Job:
    """Reconstruct a Job dataclass from a SQLite row (column order = _COLUMNS)."""
    d = dict(zip(_COLUMNS, row))
    return Job(
        job_id           = d["job_id"],
        phase            = d["phase"],
        repo_key         = d["repo_key"],
        status           = JobStatus(d["status"]),
        progress_percent = d["progress_percent"] or 0,
        current_step     = d["current_step"],
        started_at       = _parse_dt(d["started_at"]),
        completed_at     = _parse_dt(d["completed_at"]),
        error            = d["error"],
        created_at       = _parse_dt(d["created_at"]) or datetime.now(),
    )


@asynccontextmanager
async def _db() -> AsyncIterator[aiosqlite.Connection]:
    """
    Async context manager that yields a ready-to-use aiosqlite Connection.

    Responsibilities (in order):
      1. Create ``data/`` directory if it does not exist.
      2. Open the SQLite database (creates the file if absent).
      3. Enable WAL journal mode for concurrent reads.
      4. Bootstrap the ``jobs`` table if it does not exist yet.
      5. Yield the connection to the caller.

    This is the single source of truth for DB setup. Every public method
    of JobManager uses ``async with _db() as conn:`` — nothing else.

    Raises:
        JobStorageError: Wraps any ``aiosqlite.Error`` so callers never
            see raw SQLite exceptions.
    """
    _DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    try:
        async with aiosqlite.connect(_DB_PATH) as conn:
            await conn.execute("PRAGMA journal_mode=WAL")
            await conn.execute(_CREATE_TABLE_SQL)
            yield conn
    except aiosqlite.Error as exc:
        raise JobStorageError(
            f"Job store unavailable ({_DB_PATH}): {exc}"
        ) from exc


# ---------------------------------------------------------------------------
# JobManager — public API
# ---------------------------------------------------------------------------

class JobManager:
    """
    Async job manager for tracking background pipeline tasks.

    Backed by an SQLite database at ``data/jobs.db``. Jobs persist across
    server restarts and uvicorn --reload cycles.

    Status transitions
    ------------------
    ::

        QUEUED → RUNNING → COMPLETE
                         ↘ FAILED

    ``mark_complete`` and ``mark_failed`` are guarded: they only update a
    row whose current status is RUNNING. Attempting to transition a job
    that is already in a terminal state is a no-op with a WARNING log.

    Thread / event-loop safety
    --------------------------
    All methods are ``async`` and open short-lived connections via the
    ``_db()`` context manager. There is no shared connection state.
    Safe to call concurrently from multiple FastAPI request handlers.
    """

    # ------------------------------------------------------------------
    # Write operations
    # ------------------------------------------------------------------

    async def create_job(self, phase: str, repo_key: str) -> str:
        """
        Create a new job in QUEUED state and persist it.

        Args:
            phase:    Pipeline phase name (ingest, parse, chunk, qa, diagram, story).
            repo_key: Repository key in ``owner__repo`` format.

        Returns:
            Unique job identifier (UUID4 string).

        Raises:
            JobStorageError: If the DB write fails.
        """
        job_id = str(uuid.uuid4())
        now    = datetime.now().isoformat()

        async with _db() as conn:
            await conn.execute(
                """INSERT INTO jobs
                   (job_id, phase, repo_key, status, progress_percent,
                    current_step, started_at, completed_at, error, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (job_id, phase, repo_key, JobStatus.QUEUED.value,
                 0, None, None, None, None, now),
            )
            await conn.commit()

        logger.info("job_id=%s  phase=%s  repo=%s  → QUEUED", job_id, phase, repo_key)
        return job_id

    async def claim_job(self, phase: str, repo_key: str) -> tuple[str, bool]:
        """
        Create a job unless one is active for this phase and repository.  Returns its id and whether it is new.

        One SQL statement, because two requests that first check and then create both find nothing active, and
        two jobs writing the same files make each other fail.  While a repository is being fetched, no other stage starts on it:
        the fetch replaces the files that stage would read.
        """
        blocking = [phase] if phase == "ingest" else [phase, "ingest"]
        slots = ", ".join("?" * len(blocking))
        while True:
            job_id = str(uuid.uuid4())
            async with _db() as conn:
                cursor = await conn.execute(
                    f"""INSERT INTO jobs (job_id, phase, repo_key, status, progress_percent, created_at)
                       SELECT ?, ?, ?, ?, 0, ?
                       WHERE NOT EXISTS (SELECT 1 FROM jobs WHERE phase IN ({slots}) AND repo_key=? AND status IN (?, ?))""",
                    (job_id, phase, repo_key, JobStatus.QUEUED.value, datetime.now().isoformat(),
                     *blocking, repo_key, JobStatus.QUEUED.value, JobStatus.RUNNING.value),
                )
                await conn.commit()
            if cursor.rowcount:
                logger.info("job_id=%s  phase=%s  repo=%s  → QUEUED", job_id, phase, repo_key)
                return job_id, True
            for name in blocking:
                existing = await self.check_running_job(name, repo_key)
                if existing:      # none: it ended just now, so try again
                    return existing, False

    async def start_job(self, job_id: str) -> None:
        """
        Transition a job from QUEUED → RUNNING.

        Args:
            job_id: Job identifier.

        Raises:
            JobStorageError: If the DB write fails.
        """
        now = datetime.now().isoformat()
        async with _db() as conn:
            cursor = await conn.execute(
                "UPDATE jobs SET status=?, started_at=? WHERE job_id=? AND status=?",
                (JobStatus.RUNNING.value, now, job_id, JobStatus.QUEUED.value),
            )
            await conn.commit()

        if cursor.rowcount == 0:
            logger.warning(
                "start_job: no QUEUED job found for job_id=%s (already running or missing)",
                job_id,
            )
        else:
            logger.info("job_id=%s  → RUNNING", job_id)

    async def update_progress(
        self,
        job_id:  str,
        percent: int,
        step:    str | None = None,
    ) -> None:
        """
        Update job progress.

        Args:
            job_id:  Job identifier.
            percent: Progress percentage; clamped to [0, 100].
            step:    Optional human-readable description of the current step.

        Raises:
            JobStorageError: If the DB write fails.
        """
        percent = max(0, min(100, percent))

        async with _db() as conn:
            if step is not None:
                await conn.execute(
                    "UPDATE jobs SET progress_percent=?, current_step=? WHERE job_id=?",
                    (percent, step, job_id),
                )
            else:
                await conn.execute(
                    "UPDATE jobs SET progress_percent=? WHERE job_id=?",
                    (percent, job_id),
                )
            await conn.commit()

        logger.debug("job_id=%s  progress=%d%%  step=%r", job_id, percent, step)

    async def mark_complete(self, job_id: str) -> None:
        """
        Transition a job from RUNNING → COMPLETE.

        Guard: only updates the row if its current status is RUNNING.
        If the job is already in a terminal state this is a no-op with a
        WARNING log (not an exception — callers are background tasks).

        Args:
            job_id: Job identifier.

        Raises:
            JobStorageError: If the DB write fails.
        """
        now = datetime.now().isoformat()
        async with _db() as conn:
            cursor = await conn.execute(
                """UPDATE jobs
                   SET status=?, progress_percent=100, completed_at=?
                   WHERE job_id=? AND status=?""",
                (JobStatus.COMPLETE.value, now, job_id, JobStatus.RUNNING.value),
            )
            await conn.commit()

        if cursor.rowcount == 0:
            logger.warning(
                "mark_complete: no RUNNING job found for job_id=%s "
                "(already in terminal state or missing)",
                job_id,
            )
        else:
            logger.info("job_id=%s  → COMPLETE", job_id)

    async def mark_failed(self, job_id: str, error_message: str) -> None:
        """
        Transition a job from RUNNING → FAILED and record the error.

        Guard: only updates the row if its current status is RUNNING.
        If the job is already in a terminal state this is a no-op with a
        WARNING log.

        Args:
            job_id:        Job identifier.
            error_message: Human-readable error description (stored verbatim).

        Raises:
            JobStorageError: If the DB write fails.
        """
        now = datetime.now().isoformat()
        async with _db() as conn:
            cursor = await conn.execute(
                """UPDATE jobs
                   SET status=?, completed_at=?, error=?
                   WHERE job_id=? AND status=?""",
                (JobStatus.FAILED.value, now, error_message,
                 job_id, JobStatus.RUNNING.value),
            )
            await conn.commit()

        if cursor.rowcount == 0:
            logger.warning(
                "mark_failed: no RUNNING job found for job_id=%s "
                "(already in terminal state or missing). error_message=%r",
                job_id, error_message,
            )
        else:
            logger.error("job_id=%s  → FAILED  error=%r", job_id, error_message)

    async def fail_interrupted_jobs(self) -> int:
        """
        Jobs run inside the server process, so one that is queued or running when the server starts will never
        finish. Left as it is, it would block a new job for that repository and keep pollers waiting.
        """
        async with _db() as conn:
            cursor = await conn.execute(
                "UPDATE jobs SET status=?, completed_at=?, error=? WHERE status IN (?, ?)",
                (JobStatus.FAILED.value, datetime.now().isoformat(),
                 "Interrupted: the server restarted before this job finished. Start it again.",
                 JobStatus.QUEUED.value, JobStatus.RUNNING.value),
            )
            await conn.commit()
        return cursor.rowcount

    # ------------------------------------------------------------------
    # Read operations
    # ------------------------------------------------------------------

    async def get_job(self, job_id: str) -> Optional[Job]:
        """
        Fetch a single job by ID.

        Args:
            job_id: Job identifier.

        Returns:
            ``Job`` if found, ``None`` otherwise.

        Raises:
            JobStorageError: If the DB read fails.
        """
        async with _db() as conn:
            async with conn.execute(
                "SELECT * FROM jobs WHERE job_id=?", (job_id,)
            ) as cursor:
                row = await cursor.fetchone()

        return _row_to_job(row) if row is not None else None

    async def list_jobs(
        self,
        repo_key: Optional[str]      = None,
        status:   Optional[JobStatus] = None,
    ) -> List[Job]:
        """
        List jobs with optional filters, ordered newest-first.

        Args:
            repo_key: Filter by repository key (exact match). Optional.
            status:   Filter by ``JobStatus``. Optional.

        Returns:
            List of matching ``Job`` objects (may be empty).

        Raises:
            JobStorageError: If the DB read fails.
        """
        conditions: list[str] = []
        params:     list[str] = []

        if repo_key:
            conditions.append("repo_key = ?")
            params.append(repo_key)
        if status is not None:
            conditions.append("status = ?")
            params.append(status.value)

        where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
        sql   = f"SELECT * FROM jobs {where} ORDER BY created_at DESC"

        async with _db() as conn:
            async with conn.execute(sql, params) as cursor:
                rows = await cursor.fetchall()

        return [_row_to_job(row) for row in rows]

    async def check_running_job(
        self, phase: str, repo_key: str
    ) -> Optional[str]:
        """
        Return the ``job_id`` of an active (QUEUED or RUNNING) job for this
        phase + repo, or ``None`` if no such job exists.

        Used by pipeline routers to prevent duplicate concurrent runs.

        Args:
            phase:    Pipeline phase name.
            repo_key: Repository key.

        Returns:
            ``job_id`` string if an active job exists, ``None`` otherwise.

        Raises:
            JobStorageError: If the DB read fails.
        """
        placeholders = ",".join("?" * len(_ACTIVE_STATUSES))
        async with _db() as conn:
            async with conn.execute(
                f"""SELECT job_id FROM jobs
                    WHERE phase=? AND repo_key=?
                    AND status IN ({placeholders})
                    LIMIT 1""",
                (phase, repo_key, *sorted(_ACTIVE_STATUSES)),
            ) as cursor:
                row = await cursor.fetchone()

        return row[0] if row else None

    async def active_job(self, repo_key: str, other_than: str = "") -> Optional[str]:
        """The id of a queued or running job of any phase for this repository, or ``None``."""
        async with _db() as conn:
            async with conn.execute(
                "SELECT job_id FROM jobs WHERE repo_key=? AND job_id<>? AND status IN (?, ?) LIMIT 1",
                (repo_key, other_than, JobStatus.QUEUED.value, JobStatus.RUNNING.value),
            ) as cursor:
                row = await cursor.fetchone()
        return row[0] if row else None

    # ------------------------------------------------------------------
    # Maintenance
    # ------------------------------------------------------------------

    async def cleanup_old_jobs(self, max_age_hours: int = 24) -> None:
        """
        Delete terminal-state jobs (COMPLETE or FAILED) older than
        ``max_age_hours``. Active jobs (QUEUED, RUNNING) are never removed.

        Args:
            max_age_hours: Age threshold in hours. Defaults to 24.

        Raises:
            JobStorageError: If the DB operation fails.
        """
        cutoff      = (datetime.now() - timedelta(hours=max_age_hours)).isoformat()
        statuses    = tuple(sorted(_TERMINAL_STATUSES))
        placeholders = ",".join("?" * len(statuses))

        async with _db() as conn:
            cursor = await conn.execute(
                f"""DELETE FROM jobs
                    WHERE status IN ({placeholders})
                    AND created_at < ?""",
                (*statuses, cutoff),
            )
            await conn.commit()

        if cursor.rowcount:
            logger.info(
                "cleanup_old_jobs: removed %d jobs older than %dh",
                cursor.rowcount, max_age_hours,
            )


# ---------------------------------------------------------------------------
# Module-level singleton — drop-in replacement for all existing callers.
# ---------------------------------------------------------------------------
job_manager = JobManager()
