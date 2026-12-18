"""
architecture/registry.py — build, cache, trim and search views.

Cache keys contain the blueprint's content hash and ``VIEW_VERSION``, so a changed repository or a changed builder is never
answered with an old view.  The cache lives in memory only: nothing is written next to the repository.
"""

from __future__ import annotations

import json
from collections import OrderedDict
from pathlib import Path
from threading import Lock
from typing import Any, Callable, Iterable, Optional, Union

from architecture import component_view, context_view, deployment_view, flow_view
from architecture import models as V
from architecture.errors import UnknownItemError
from architecture.integrity import require_sound
from architecture.support import SATELLITE_LIMIT, Canvas, Index, Satellites, clean
from blueprint import BLUEPRINT_PATH, RepoBlueprint, load_blueprint
from blueprint import sources as S
from parsing.extractors.redaction import redact_text

VIEWS = ("components", "context", "flow", "deployment")
PAGE = 8                     # evidence and sources sent with each item; the rest is fetched on demand
SYMBOLS = 25


class _Lru:
    """Small thread-safe cache."""

    def __init__(self, size: int):
        self.size, self.data, self.lock = size, OrderedDict(), Lock()

    def get(self, key: Any, make: Callable[[], Any]) -> Any:
        with self.lock:
            if key in self.data:
                self.data.move_to_end(key)
                return self.data[key]
        value = make()
        with self.lock:
            self.data[key] = value
            while len(self.data) > self.size:
                self.data.popitem(last=False)
        return value


_indexes, _views = _Lru(4), _Lru(64)


def clear_cache() -> None:
    _indexes.data.clear()
    _views.data.clear()


def load_index(repo_folder: Path) -> Index:
    """The repository's validated blueprint, kept in memory as long as none of its files changes.

    Raises:
        FileNotFoundError, BlueprintError: see ``blueprint.load_blueprint``.  There is no fallback to other artifacts.
    """
    def stamp(name: str) -> tuple:
        try:
            st = (repo_folder / name).stat()
            return st.st_mtime_ns, st.st_size
        except OSError:
            return ()
    files = (BLUEPRINT_PATH, S.MANIFEST, S.PARSE_MANIFEST, S.CALL_GRAPH, S.IMPORTS, S.ENTRY_POINTS, S.EVIDENCE)
    return _indexes.get((str(repo_folder), *map(stamp, files)), lambda: _index(repo_folder))


def _index(repo_folder: Path) -> Index:
    bp = load_blueprint(repo_folder)
    return Index(bp, _findings(repo_folder, bp))


def _findings(repo_folder: Path, bp: RepoBlueprint) -> dict[str, list[dict]]:
    """Phase 2 findings, only from the evidence file whose digest the blueprint recorded (else none)."""
    recorded = next((s.digest for s in bp.sources if s.name == S.EVIDENCE and s.status == "ok"), None)
    if not recorded:
        return {}
    try:
        data = json.loads((repo_folder / S.EVIDENCE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or S.digest(S.EVIDENCE, data) != recorded:
        return {}
    findings = data.get("findings")
    return findings if isinstance(findings, dict) else {}


def build_view(source: Union[Index, RepoBlueprint], view: str = "components", expanded: Optional[Iterable[str]] = None, entry: Optional[str] = None, layer: Optional[str] = None) -> V.View:
    """Build one complete view, all evidence included, and check it against the blueprint.

    Raises:
        UnknownItemError:   unknown view or entry point.
        ViewIntegrityError: the result contradicts the blueprint (a bug in a builder).
    """
    if view not in VIEWS:
        raise UnknownItemError(f"unknown view {view!r}; use one of {', '.join(VIEWS)}")
    ix = source if isinstance(source, Index) else Index(source)
    opened = None if expanded is None else tuple(sorted(set(expanded)))

    def make() -> V.View:
        built = {"components": lambda: component_view.build(ix, opened), "context": lambda: context_view.build(ix, opened), "flow": lambda: flow_view.build(ix, entry, opened), "deployment": lambda: deployment_view.build(ix, layer)}[view]()
        return require_sound(built, ix.bp)
    return _views.get((ix.bp.content_hash, V.VIEW_VERSION, view, opened, entry, layer), make)


def _strongest(ix: Index, ids: Iterable[str]) -> list[str]:
    return sorted(ids, key=lambda i: (-ix.bp.evidence[i].confidence, i))


def trimmed(ix: Index, view: V.View) -> V.View:
    """The view as it is sent to the browser: long lists cut to a page, with the evidence of that page attached.

    Totals stay, so a reader sees that there is more; :func:`item_evidence` returns it.
    """
    v = view.model_copy(update={
        "nodes": [n.model_copy(update={"evidence_ids": _strongest(ix, n.evidence_ids)[:PAGE], "sources": n.sources[:PAGE], "symbols": n.symbols[:SYMBOLS], "contains": n.contains[:200]}) for n in view.nodes],
        "edges": [e.model_copy(update={"evidence_ids": _strongest(ix, e.evidence_ids)[:PAGE], "relationship_ids": e.relationship_ids[:PAGE]}) for e in view.edges],
        "uncertainties": [u.model_copy(update={"evidence_ids": u.evidence_ids[:5], "sources": u.sources[:5], "candidates": u.candidates[:10]}) for u in view.uncertainties[:300]],
    })
    ids = {i for x in [*v.nodes, *v.edges, *v.uncertainties] for i in x.evidence_ids}
    return v.model_copy(update={"evidence": {i: ix.evidence(i) for i in sorted(ids)}})


def item_evidence(ix: Index, view: V.View, item: str, offset: int = 0, limit: int = 100) -> dict[str, Any]:
    """One page of the evidence of a node or an edge, strongest first."""
    x = next((x for x in [*view.nodes, *view.edges] if x.id == item), None)
    if x is None:
        raise UnknownItemError(f"{item!r} is not part of this view")
    return {"item": item, "total": len(x.evidence_ids), "offset": offset, "evidence": [ix.evidence(i) for i in _strongest(ix, x.evidence_ids)[offset:offset + limit]]}


def source_excerpt(ix: Index, repo_folder: Path, evidence_id: str, context: int = 3, limit: int = 60) -> dict[str, Any]:
    """The lines one evidence record points at, with a little context, redacted.

    Only a location the blueprint already cites can be read: callers pass an evidence id, never a path.
    """
    ref = ix.bp.evidence.get(evidence_id)
    if ref is None or ref.file not in ix.files:
        raise UnknownItemError(f"there is no source text for evidence {evidence_id!r}")
    root = (repo_folder / "files").resolve()
    path = (root / ref.file).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise UnknownItemError(f"the source file of {evidence_id!r} is not stored")
    lines = path.read_text(encoding="utf-8", errors="replace").split("\n")
    start, end = ref.start_line or 1, ref.end_line or ref.start_line or 1
    first = max(1, start - context)
    last = min(len(lines), end + context, first + limit - 1)
    text = redact_text("\n".join(line[:400] for line in lines[first - 1:last]))
    return {"evidence_id": evidence_id, "source": ix.link(ref.file, ref.start_line, ref.end_line), "first_line": first, "lines": text.split("\n"), "truncated": last < end}


def search(ix: Index, query: str, limit: int = 20) -> list[dict[str, Any]]:
    """Find components, files, symbols, entry points and systems, including ones that are collapsed at the moment.

    Each hit says how to show it: which view, what to expand, which node to select.
    """
    q = query.strip().lower()
    if not q:
        return []
    hits: list[tuple[tuple, dict[str, Any]]] = []

    def add(rank: int, name: str, kind: str, where: str, view: str, node: str, expanded: Iterable[str] = (), **extra) -> None:
        low = name.lower()
        if q in low:
            last = low.replace("/", ".").split(".")[-1]
            quality = 0 if low == q else 1 if low.startswith(q) else 2 if last.startswith(q) else 3
            hits.append(((quality, rank, len(name), name, node), {"label": clean(name), "kind": kind, "where": clean(where), "view": view, "node": node, "expanded": list(expanded), **extra}))

    place = component_view.Placement(ix, set())
    top = {c: set(files[:component_view.FILE_LIMIT]) for c, files in place.own.items()}

    def reveal(path: str) -> tuple[str, list[str]]:
        cid = ix.files[path].component_id
        return f"file:{path}" if path in top[cid] else f"more:{cid}", [*ix.chain(cid), *([f"own:{cid}"] if place.children[cid] else [])]

    for c in ix.bp.components:
        if c.id in place.alive:
            add(0, c.name, "component", c.path, "components", c.id, ix.chain(c.id)[:-1])
    sat = Satellites(Canvas(ix), {f"all:{k}" for k in Satellites.KINDS})
    for i, kind in sat.kind_of.items():
        add(0, sat.name(i), {"data": "data store", "messaging": "queue or broker", "external": "external service", "internal_endpoint": "internal endpoint"}.get(kind, "unknown destination"), "", "context", sat.place(i), [f"all:{kind}"] if len(sat.members[kind]) > SATELLITE_LIMIT else [])
    for e in ix.bp.entry_points:
        add(1, flow_view.label_of(e), "entry point", e.file, "flow", f"entry:{e.id}", entry=e.id)
    for f in ix.bp.inventory.files:
        if f.context == "application" and f.kind == "source":
            add(2, f.path, "file", ix.components[f.component_id].name, "components", *reveal(f.path))
    for s in ix.bp.symbols:
        if ix.is_application(s.file):
            add(3, s.qualified_name, s.kind, f"{s.file}:{s.start_line}", "components", *reveal(s.file), symbol=s.id)
    hits.sort(key=lambda h: h[0])
    return [h for _, h in hits[:limit]]
