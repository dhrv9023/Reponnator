"""
tests/itsdangerous_fixture.py — what ingestion would have written for pallets/itsdangerous, built from the vendored snapshot
(tests/fixtures/README.md).  Tests that need that repository provision it here; none reads a developer's data folder.
"""

from __future__ import annotations

import json
from pathlib import Path

from ingestion.file_filter import get_doc_file_label, get_file_language, should_fetch_file
from ingestion.snapshot import git_blob_sha

SNAPSHOT = Path(__file__).parent / "fixtures" / "itsdangerous"


def make_itsdangerous(root: Path) -> Path:
    repo = root / "pallets__itsdangerous"
    entries = []
    for source in sorted(SNAPSHOT.rglob("*")):
        rel = source.relative_to(SNAPSHOT).as_posix()
        if not source.is_file() or "__pycache__" in rel:
            continue
        data = source.read_bytes().replace(b"\r\n", b"\n")          # Git may check the snapshot out with CRLF
        if not data or not should_fetch_file(rel, len(data))[0]:
            continue
        target = repo / "files" / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        entries.append({"path": rel, "language": get_file_language(rel) or get_doc_file_label(rel) or "Unknown", "size_bytes": len(data), "sha": git_blob_sha(data)})
    manifest = {"repo": {"owner": "pallets", "name": "itsdangerous"}, "files": entries, "skipped_files": [], "fetch_timestamp": "2026-01-01T00:00:00Z"}
    (repo / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return repo
