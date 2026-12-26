"""
api/repo_paths.py — the only way a request's ``repo_key`` becomes a filesystem path.

A key arrives from the URL or the body, already percent-decoded, so ``%2E%2E`` is simply ``..`` here.  Two independent
checks, both before any file is touched:

1. the text has the shape of a key: ``owner__repo`` with GitHub's characters, so no separators, drive letters, ``..``
   or trailing dot (Windows silently drops trailing dots);
2. the canonical path is a direct child of the repository storage with that very name, so neither a symlink nor a
   junction can point the key at the storage root, a parent, a sibling or anywhere else.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from api.middleware import RepoNotFoundError
from ingestion.storage import is_older_copy

_REPO_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}__(?!\.+$)[A-Za-z0-9._-]{1,100}(?<!\.)")


def repo_folder(repo_key: str, storage_root: Path) -> Path:
    """``storage_root / repo_key``, or RepoNotFoundError (404) if the key could name anything else.  The folder need not exist."""
    error = RepoNotFoundError(str(repo_key)[:100])
    if not _REPO_KEY.fullmatch(repo_key) or is_older_copy(repo_key):       # what an earlier fetch left behind is no repository of its own
        raise error
    folder = storage_root / repo_key
    if os.path.islink(folder) or getattr(os.path, "isjunction", lambda _: False)(folder):
        raise error
    resolved = folder.resolve()
    if resolved.parent != storage_root.resolve() or os.path.normcase(resolved.name) != os.path.normcase(repo_key):
        raise error
    return folder
