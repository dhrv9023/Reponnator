"""
api/source_window.py — part of one ingested file, for the read-only source panel.

Only files listed in the manifest can be read, and only from the repository's own ``files`` folder.  Line numbers must match the
file on GitHub, so masking never adds or removes a line.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Optional
from urllib.parse import quote

from parsing.extractors.redaction import MASK, redact_text

CONTEXT = 150            # lines before and after the lines of interest: enough to scroll, small enough to draw at once
MAX_LINES = 800
LINE_CHARS = 500
_KEY_BLOCK = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S)


def redact_lines(text: str) -> list[str]:
    """The lines of ``text`` with secrets masked; the number of lines never changes."""
    text = _KEY_BLOCK.sub(lambda m: "\n".join([MASK] * (m.group(0).count("\n") + 1)), text)
    lines = text.split("\n")
    whole = redact_text(text).split("\n")
    # a value that spans lines collapses when masked as a whole; then mask line by line to keep the numbering
    return whole if len(whole) == len(lines) else [redact_text(line) for line in lines]


def read_window(repo_folder: Path, path: str, start: int = 1, end: Optional[int] = None) -> Optional[dict[str, Any]]:
    """Lines ``start``-``end`` with their surroundings, or None when the file is not part of the analysed repository."""
    try:
        manifest = json.loads((repo_folder / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    entry = next((f for f in manifest.get("files", []) if f.get("path") == path), None)
    if entry is None:                                    # before the path is used: resolving one with a NUL raises
        return None
    root = (repo_folder / "files").resolve()
    target = (root / path).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        return None
    lines = [line.rstrip("\r")[:LINE_CHARS] for line in redact_lines(target.read_text(encoding="utf-8", errors="replace"))]
    start = min(start, len(lines))
    end = max(start, min(end or start, len(lines)))
    first = max(1, start - CONTEXT)
    last = min(len(lines), end + CONTEXT, first + MAX_LINES - 1)
    snapshot = manifest.get("snapshot") or {}
    commit = snapshot.get("commit_sha") if snapshot.get("status") == "pinned" else None
    url = f"https://github.com/{snapshot['owner']}/{snapshot['name']}/blob/{commit}/{quote(path)}" if commit and snapshot.get("owner") and snapshot.get("name") else None
    return {"path": path, "language": entry.get("language") or "", "commit_sha": commit, "source_url": url, "first_line": first, "lines": lines[first - 1:last], "total_lines": len(lines)}
