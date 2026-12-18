"""
blueprint/store.py — write and read ``parsed/repo_blueprint.json``.

Writing: build -> validate -> temporary file -> atomic rename.  A reader therefore sees the old file, the new file or no
file, never half of one, and an invalid blueprint never reaches the disk.

Reading: :func:`load_blueprint` refuses a file of another schema version, one whose content does not match its own hash,
and one whose source artifacts have changed since.  Consumers should use it instead of opening the JSON.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from pydantic import ValidationError

from blueprint import sources as S
from blueprint.builder import build, content_hash
from blueprint.errors import BlueprintError, BlueprintVersionError
from blueprint.models import BLUEPRINT_SCHEMA_VERSION, RepoBlueprint
from blueprint.validator import require_valid
from utils.logger import get_logger

logger = get_logger(__name__)

BLUEPRINT_PATH = "parsed/repo_blueprint.json"


def write_atomic(path: Path, text: str) -> None:
    """Replace ``path`` with ``text`` in one step; on any failure the previous file is untouched."""
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def build_and_save(repo_folder: Path) -> RepoBlueprint:
    """Build, validate and store the blueprint of a parsed repository.

    Raises:
        BlueprintError: no valid blueprint could be produced; nothing was written.
    """
    try:
        bp = build(repo_folder)
        require_valid(bp, repo_folder)
    except ValidationError as exc:
        first = exc.errors()[0]                     # location and message only: the input value could be repository text
        raise BlueprintError(f"schema violation at {'.'.join(map(str, first['loc']))}: {first['msg']}") from exc
    write_atomic(repo_folder / BLUEPRINT_PATH, json.dumps(bp.model_dump(mode="json"), ensure_ascii=False, indent=1))
    e = bp.completeness.entities
    logger.info("Blueprint (%s): %d components, %d entry points, %d relationships, %d evidence references, hash %s.", bp.completeness.status, e["components"], e["entry_points"], len(bp.relationships), e["evidence"], bp.content_hash[:12])
    return bp


def load_blueprint(repo_folder: Path) -> RepoBlueprint:
    """Read the stored blueprint if it is usable.

    Raises:
        FileNotFoundError:     there is none.
        BlueprintVersionError: other schema version, damaged, or older than the artifacts next to it.
    """
    try:
        raw = json.loads((repo_folder / BLUEPRINT_PATH).read_text(encoding="utf-8"))
        version = raw.get("schema_version") if isinstance(raw, dict) else None
        if version != BLUEPRINT_SCHEMA_VERSION:
            raise BlueprintVersionError(f"blueprint schema {version}, this code reads {BLUEPRINT_SCHEMA_VERSION}; rebuild it")
        bp = RepoBlueprint.model_validate(raw)
    except ValueError as exc:                       # includes JSONDecodeError and pydantic's ValidationError
        raise BlueprintVersionError(f"blueprint cannot be read ({type(exc).__name__}); rebuild it") from exc
    if content_hash(bp) != bp.content_hash:
        raise BlueprintVersionError("blueprint content does not match its hash; rebuild it")
    now = S.current_digests(repo_folder)
    changed = [s.name for s in bp.sources if s.name in now and s.digest != now[s.name]]
    if changed:
        raise BlueprintVersionError(f"made from other versions of {', '.join(changed)}; rebuild it")
    return bp


def is_current(repo_folder: Path) -> bool:
    """True if :func:`load_blueprint` would succeed."""
    try:
        load_blueprint(repo_folder)
        return True
    except (OSError, BlueprintError):
        return False


def blueprint_status(bp: RepoBlueprint) -> dict:
    """The few numbers shown in job status and CLI output."""
    e = bp.completeness.entities
    return {"status": bp.completeness.status, "reasons": bp.completeness.reasons, "reproducible": bp.reproducible, "commit_sha": bp.snapshot.commit_sha, "content_hash": bp.content_hash,
            "components": e["components"], "entry_points": e["entry_points"], "relationships": len(bp.relationships), "evidence": e["evidence"]}
