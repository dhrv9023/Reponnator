"""
ingestion/snapshot.py — which exact version of a repository was ingested (Phase 3A).

A branch name is a moving pointer: between "list the files" and "download the last file" somebody can
push.  Ingestion therefore resolves the branch to a commit once, and every later request names that commit.

``Snapshot`` is the ``snapshot`` object of ``manifest.json``.  Its states:

``pinned``           the tree and every file were requested by ``commit_sha``; provenance may cite that commit.
``unpinned``         the commit could not be resolved, files were requested by branch name.  ``commit_sha`` is null.
``legacy_unpinned``  the manifest predates Phase 3.  We do not know the commit, and looking up the branch today
                     would not tell us (it may have moved since), so it stays null until the repository is re-ingested.

A 40-character SHA found in an old manifest's ``branch`` field is NOT trusted either: nothing recorded
that the files were verified against it.
"""

from __future__ import annotations

import hashlib
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, model_validator

SNAPSHOT_SCHEMA_VERSION = 1

SHA_PATTERN = r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$"         # SHA-1 and SHA-256 object formats


class Snapshot(BaseModel):
    """Identity of one ingested repository version."""

    model_config = ConfigDict(extra="forbid")

    schema_version: int = SNAPSHOT_SCHEMA_VERSION
    status: Literal["pinned", "unpinned", "legacy_unpinned"]
    url: str
    owner: str
    name: str
    requested_ref: Optional[str] = None                   # what the user asked for; None = default branch
    default_branch: Optional[str] = None
    commit_sha: Optional[str] = None
    tree_sha: Optional[str] = None
    tree_truncated: Optional[bool] = None                 # GitHub cut the file list (very large repositories)
    files_verified: Optional[int] = None                  # files whose bytes hashed to the blob SHA of the tree
    ingested_at: Optional[str] = None
    reason: Optional[str] = None                          # why it is not pinned

    @model_validator(mode="after")
    def _commit_only_when_pinned(self) -> "Snapshot":
        import re
        if self.status == "pinned":
            if not re.match(SHA_PATTERN, self.commit_sha or ""):
                raise ValueError("a pinned snapshot needs a full commit SHA")
        elif self.commit_sha is not None:
            raise ValueError("only a pinned snapshot may name a commit")
        return self

    @property
    def pinned(self) -> bool:
        return self.status == "pinned"


def git_blob_sha(data: bytes, like: str = "") -> str:
    """Git's id of a file's content: ``sha("blob <size>\\0" + bytes)``.  ``like`` selects SHA-1 or SHA-256 by length."""
    algo = hashlib.sha256 if len(like) == 64 else hashlib.sha1
    return algo(b"blob %d\0" % len(data) + data).hexdigest()


def snapshot_of_manifest(manifest: dict[str, Any]) -> Snapshot:
    """Read the snapshot of an ingested repository; manifests from before Phase 3 become ``legacy_unpinned``.

    Raises:
        ValueError: the manifest has a ``snapshot`` object that this code cannot read (corrupt or newer schema).
    """
    raw = manifest.get("snapshot")
    if raw is not None:
        if not isinstance(raw, dict) or raw.get("schema_version") != SNAPSHOT_SCHEMA_VERSION:
            raise ValueError("manifest.json has a snapshot of an unsupported schema version; re-ingest the repository")
        return Snapshot.model_validate(raw)
    repo = manifest.get("repo", {})
    owner, name = repo.get("owner", "unknown"), repo.get("name", "unknown")
    return Snapshot(
        status="legacy_unpinned", url=repo.get("url") or f"https://github.com/{owner}/{name}", owner=owner, name=name,
        requested_ref=repo.get("branch"), ingested_at=manifest.get("fetch_timestamp"),
        reason="ingested before commit SHAs were recorded; re-ingest with --force to pin it",
    )


def content_fingerprint(manifest: dict[str, Any]) -> str:
    """Hash of all (path, blob sha) pairs that were ingested: changes when, and only when, the ingested content does."""
    blobs = "\n".join(sorted(f"{e.get('path', '')} {e.get('sha', '')}" for e in manifest.get("files", [])))
    return hashlib.sha256(blobs.encode("utf-8")).hexdigest()[:16]
