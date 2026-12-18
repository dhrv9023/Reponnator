"""
tests/repo_fixtures.py — build tiny synthetic repositories on disk and run the REAL parse pipeline.

Phase 1B tests need ground truth that is known by construction, so the repositories here are
written by hand together with the exact call relationships they contain.  Everything below
the fixtures (parsing, import resolution, call resolution, entry points) is the production
code path: ``parse_repository`` over a Phase-1-shaped folder (``manifest.json`` + ``files/``).

All files are written under a pytest ``tmp_path``; nothing touches ``data/repos``.
"""

from __future__ import annotations

import hashlib
import json
import textwrap
from pathlib import Path

import config
from parsing.parse_orchestrator import parse_repository


def dedent(src: str) -> str:
    return textwrap.dedent(src).lstrip("\n")


def build_repo(root: Path, files: dict[str, str], owner: str = "t", name: str = "r") -> Path:
    """Write ``files`` (repo-relative path -> source) and a Phase-1 style manifest; return the repo folder."""
    repo = root / f"{owner}__{name}"
    entries = []
    for rel, src in files.items():
        target = repo / "files" / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(dedent(src), encoding="utf-8")
        ext = "." + rel.rsplit(".", 1)[-1] if "." in rel else ""
        lang = config.EXTENSION_TO_LANGUAGE.get(ext.lower()) or {".toml": "TOML", ".cfg": "INI"}.get(ext, "Text")
        entries.append({"path": rel, "language": lang, "sha": hashlib.sha1(rel.encode()).hexdigest(),
                        "size_bytes": len(src)})
    (repo / "manifest.json").write_text(json.dumps({"repo": {"owner": owner, "name": name}, "files": entries}),
                                        encoding="utf-8")
    return repo


def parse(root: Path, files: dict[str, str]) -> dict:
    """Parse a synthetic repo; return ``{repo, manifest, call_graph, entry_points, parsed}`` (parsed JSON dicts)."""
    repo = build_repo(root, files)
    manifest = parse_repository(repo, force_reparse=True)
    pdir = repo / "parsed"
    load = lambda n: json.loads((pdir / n).read_text(encoding="utf-8"))   # noqa: E731
    return {
        "repo": repo, "manifest": manifest, "call_graph": load("call_graph.json"),
        "entry_points": load("entry_points.json"),
        "parsed": {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (pdir / "files").glob("*.json")},
    }


def resolved_pairs(call_graph: dict, include_inferred: bool = True) -> set[tuple[str, str]]:
    """``{(caller_symbol, callee_symbol)}`` of resolved edges in a schema-2 call_graph dict."""
    return {(e["caller_symbol"], e["callee_symbol"]) for e in call_graph["edges"]
            if e["status"] == "resolved" and (include_inferred or e["basis"] == "established")}


def precision_recall(found: set, expected: set) -> tuple[float, float]:
    """Precision = correct / found; recall = correct / expected (1.0 when the denominator is empty)."""
    correct = len(found & expected)
    return (correct / len(found) if found else 1.0, correct / len(expected) if expected else 1.0)


def edge_for(call_graph: dict, caller_symbol: str, chain: str) -> dict:
    """The single edge of ``caller_symbol`` whose call expression is ``chain``."""
    hits = [e for e in call_graph["edges"] if e["caller_symbol"] == caller_symbol and e["callee_chain"] == chain]
    assert len(hits) == 1, f"{caller_symbol} {chain!r}: expected 1 edge, found {len(hits)}"
    return hits[0]
