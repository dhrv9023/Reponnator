"""
api/citations.py — turn the pipeline's citations into API citations without adding anything that is not on disk.

The pipeline cites retrieved chunks by ``chunk_id``.  A chunk records its file, lines and the file's content hash, not
its raw source, so the snippet is read from the stored file.  Line numbers, snippet and link are dropped whenever they
cannot be trusted: no usable range, the range is outside the file, or the file changed after the chunk was made.
"""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import quote

from api.models import Citation
from parsing.extractors.redaction import redact_text

MAX_CITATIONS = 5
SNIPPET_LINES = 12
SNIPPET_LINE_CHARS = 200


def build_citations(citations: list, chunks_by_id: dict, repo_folder: Path) -> list[Citation]:
    """API citations for ``rag.Citation`` objects; anything that is not a known chunk of this repository is dropped."""
    try:
        manifest = json.loads((repo_folder / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        manifest = {}
    hashes = {f.get("path"): f.get("sha") for f in manifest.get("files", [])}
    snapshot = manifest.get("snapshot") or {}
    commit = snapshot.get("commit_sha") if snapshot.get("status") == "pinned" else None
    files_root = (repo_folder / "files").resolve()

    out: list[Citation] = []
    for citation in citations:
        chunk = chunks_by_id.get(citation.chunk_id)
        path = citation.file_path
        if chunk is None or not path or path == "unknown":
            continue
        start, end = citation.start_line, citation.end_line
        current = not (chunk.get("sha") and path in hashes and hashes[path] != chunk["sha"])
        source = (files_root / path).resolve()
        lines = []
        if current and source.is_relative_to(files_root) and source.is_file():
            lines = source.read_text(encoding="utf-8", errors="replace").split("\n")
        usable = current and isinstance(start, int) and isinstance(end, int) and 1 <= start <= end and (not lines or end <= len(lines))
        snippet = None
        if usable and lines:
            excerpt = lines[start - 1:min(end, start - 1 + SNIPPET_LINES)]
            snippet = redact_text("\n".join(line.rstrip("\r")[:SNIPPET_LINE_CHARS] for line in excerpt))
        url = None
        if commit and current and path in hashes and snapshot.get("owner") and snapshot.get("name"):
            url = f"https://github.com/{snapshot['owner']}/{snapshot['name']}/blob/{commit}/{quote(path)}"
            if usable:
                url += f"#L{start}-L{end}"
        out.append(Citation(
            filename=path, line_start=start if usable else None, line_end=end if usable else None, snippet=snippet,
            symbol=citation.function_name or citation.class_name or None, chunk_id=citation.chunk_id,
            commit_sha=commit if current else None, source_url=url,
        ))
        if len(out) == MAX_CITATIONS:
            break
    return out
