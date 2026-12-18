"""
architecture/component_view.py — how the repository is divided, and which parts depend on which.

What is visible is decided by ``expanded``.  A component outside it is one box that stands for everything below it.  An
expanded component becomes a frame around its sub-components, and around its files once there are no sub-components left to
show (or its "own files" box is expanded).  Every relationship between application files is lifted to the two boxes that
contain its ends; relationships inside one box are not drawn.

Not invented: boxes are blueprint components, arrows are lifted blueprint relationships.  Test and example files take no part.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Iterable, Optional

from architecture import models as V
from architecture import api_links
from architecture.support import TO_SYSTEM, Canvas, Index, Satellites, base_meta, clean, component_node

ROOT = "cmp:."
FILE_LIMIT = 40              # files drawn for one component; the others share one node
DEFAULT_FILES = 25           # a single-component repository opens on its files if it has at most this many

STATEMENT = "Components and dependencies found in the source code. An arrow means that code on one side refers to code or a system on the other; it does not show how often or whether it runs."


class Placement:
    """Maps each application file to the visible node that contains it."""

    def __init__(self, ix: Index, expanded: set[str]):
        self.ix, self.expanded = ix, expanded | {ROOT}
        self.own: dict[str, list[str]] = {c: [] for c in ix.components}
        for f in ix.bp.inventory.files:
            if f.context == "application" and f.kind == "source":
                self.own[f.component_id].append(f.path)
        for files in self.own.values():
            files.sort(key=lambda p: (-ix.degree[p], p))
        #: components with application code at or below them
        self.alive = {a for c, files in self.own.items() if files for a in ix.chain(c)}
        self.children = {c: [x for x in ix.children[c] if x in self.alive] for c in ix.components}

    def shows_files(self, cid: str) -> bool:
        return not self.children[cid] or f"own:{cid}" in self.expanded

    def component(self, cid: str) -> str:
        """Node for something that belongs to the component as a whole: the outermost collapsed box, or its frame."""
        for c in self.ix.chain(cid):
            if c not in self.expanded:
                return c
        return cid

    def file(self, path: str) -> Optional[str]:
        """Visible node of a file; None for tests, examples and files that are not source code."""
        f = self.ix.files[path]
        if f.context != "application" or f.kind != "source":
            return None
        cid = f.component_id
        node = self.component(cid)
        if cid not in self.expanded or node != cid:
            return node
        if not self.shows_files(cid):
            return f"own:{cid}"
        return f"file:{path}" if path in self.own[cid][:FILE_LIMIT] else f"more:{cid}"

    def frames(self) -> list[str]:
        """Expanded components whose ancestors are all expanded, outermost first."""
        return sorted((c for c in self.expanded if c in self.alive and all(a in self.expanded for a in self.ix.chain(c))), key=lambda c: (len(self.ix.chain(c)), c))


def default_expansion(ix: Index) -> list[str]:
    """Open whole levels until at least two components are visible: the coarsest view that shows a structure."""
    p = Placement(ix, set())
    level, expanded = [ROOT], {ROOT}
    while True:
        boxes = [x for c in level for x in p.children[c]]
        if len(boxes) >= 2:
            return sorted(expanded)
        if not boxes:
            small = sum(len(p.own[c]) for c in level) <= DEFAULT_FILES
            return sorted(expanded if small else (expanded - set(level)) | {ROOT})
        expanded |= set(boxes)
        level = boxes


def build(ix: Index, expanded: Optional[Iterable[str]] = None) -> V.View:
    """Build the component view.  ``expanded=None`` asks for the default; unknown ids are ignored."""
    wanted = set(default_expansion(ix) if expanded is None else expanded) | {ROOT}
    wanted &= {*ix.components, *(f"own:{c}" for c in ix.components), *(f"all:{k}" for k in Satellites.KINDS)}
    p = Placement(ix, wanted)
    cv = Canvas(ix)
    sat = Satellites(cv, wanted)

    # --- boxes --------------------------------------------------------------
    for cid in p.frames():
        c = ix.components[cid]
        component_node(cv, c, is_group=True, expandable=cid != ROOT, parent=c.parent_id)
        for child in p.children[cid]:
            if child not in wanted:
                component_node(cv, ix.components[child], parent=cid, expandable=True)
        if not p.own[cid]:
            continue
        if p.shows_files(cid):
            _files(cv, p, cid)
        else:
            own = p.own[cid]
            syms = [s.id for s in ix.bp.symbols if s.file in set(own)]
            cv.node(f"own:{cid}", f"{c.name}/ files", "files of the component", "module", _evidence_in(ix, own) or c.evidence_ids, c.confidence, parent=cid, expandable=True, sub=f"{len(own)} file{'s' * (len(own) != 1)} outside sub-components",
                    sources=[ix.link(x) for x in own], sources_total=len(own), contains=[clean(x) for x in own], symbols=ix.symbol_refs(syms), symbols_total=len(syms))

    # --- arrows between boxes --------------------------------------------------
    cited: set[str] = set()
    for type_ in ("imports", "calls", "inherits", "mounts", "enqueues", "schedules"):
        for r in ix.by_type[type_]:
            a, b = ix.file_of(r.source), ix.file_of(r.target) if r.target else None
            if not ix.is_application(a):
                continue
            if type_ == "imports":
                cited.update(r.evidence_ids)
            s = p.file(a)
            if r.target is None:
                uncertain(cv, r, s)
                continue
            t = p.file(b) if b else None
            if s and t:
                cv.relation(s, t, r)
    for r in ix.by_type["depends_on"]:
        # Go imports name a package, not a file, so they exist only as dependencies between components
        if r.source.kind == "component":
            for e in r.evidence_ids:
                path = ix.bp.evidence[e].file
                if e not in cited and path in ix.files and (s := p.file(path)):
                    cv.connect(s, p.component(r.target.id), "depends_on", r.resolution, r.rule, r.confidence, [e], r.id)

    # --- requests of one project to routes of another (inferred, see api_links) ------
    api_requests(cv, lambda path: p.file(path), lambda e: p.file(ix.entries[e].file))

    # --- arrows to systems --------------------------------------------------------
    for type_ in TO_SYSTEM:
        for r in ix.by_type[type_]:
            path = ix.file_of(r.source)
            if path is None or r.target is None:
                continue
            s, t = p.file(path), sat.place(r.target.id)
            if s and t:
                cv.relation(s, t, r)
    sat.draw()
    _drop_edges_to_own_frame(cv)

    tests = sum(f.kind == "source" and f.context != "application" for f in ix.bp.inventory.files)
    if tests:
        cv.omitted.append(f"{tests} test and example file(s) and their dependencies are not part of this view.")
    unknowns(cv)
    return cv.finish(base_meta(ix, "components", "Component architecture", STATEMENT), expanded=sorted(wanted))


def _evidence_in(ix: Index, files: Iterable[str]) -> list[str]:
    """Evidence records located in these files: proof that the file exists and takes part in something."""
    wanted = set(files)
    return [i for i, e in ix.bp.evidence.items() if e.file in wanted]


def _files(cv: Canvas, p: Placement, cid: str) -> None:
    """File nodes of an expanded component."""
    ix, files, c = p.ix, p.own[cid], p.ix.components[cid]
    symbols: dict[str, list[str]] = defaultdict(list)
    for s in ix.bp.symbols:
        symbols[s.file].append(s.id)
    located: dict[str, list[str]] = defaultdict(list)
    for i, e in ix.bp.evidence.items():
        if e.file:
            located[e.file].append(i)
    for path in files[:FILE_LIMIT]:
        syms = symbols[path]
        cv.node(f"file:{path}", path if c.path == "." else path[len(c.path) + 1:], "file", "module", located[path] or c.evidence_ids, 1.0, parent=cid, sub=f"{ix.files[path].language} · {len(syms)} symbol{'s' * (len(syms) != 1)}",
                facts=[("Path", path), ("Language", ix.files[path].language), ("Git blob", ix.files[path].blob_sha)], sources=[ix.link(path)], sources_total=1, symbols=ix.symbol_refs(syms), symbols_total=len(syms))
    rest = files[FILE_LIMIT:]
    if rest:
        cv.node(f"more:{cid}", f"{len(rest)} more files", "files of the component", "collapsed", _evidence_in(ix, rest) or c.evidence_ids, c.confidence, parent=cid, sub="fewest connections", contains=[clean(x) for x in rest], sources=[ix.link(x) for x in rest], sources_total=len(rest))
        cv.omitted.append(f"{len(rest)} files of {clean(c.name)} with the fewest connections share one node; their dependencies are still drawn.")


def _drop_edges_to_own_frame(cv: Canvas) -> None:
    """An arrow from a box to the frame around it says nothing (a Go file that imports its own component's package)."""
    def inside(node: str, frame: str) -> bool:
        cur = cv.nodes[node].parent
        while cur:
            if cur == frame:
                return True
            cur = cv.nodes[cur].parent
        return False
    for s, t in list(cv.edges):
        if inside(s, t) or inside(t, s):
            del cv.edges[(s, t)]


def api_requests(cv: Canvas, place_source, place_route) -> None:
    """Arrows from code that sends an HTTP request to the route that, by method and path, alone can answer it."""
    ix = cv.ix
    found = api_links.match(ix)
    for link in found.links:
        s, t = place_source(link.source_file), place_route(link.entry)
        if s and t:
            cv.connect(s, t, "calls_api", "inferred", api_links.RULE, api_links.CONFIDENCE, link.evidence)
    for request, entries in found.ambiguous:
        f = next(x for x in ix.evidence_findings("external_http") if x["id"] == request)
        cv.uncertainties.append(V.Uncertainty(kind="ambiguous", title="A request fits several routes", detail=clean(f"{f['name']} matches {len(entries)} routes", 400), node=place_source(f["source"]["file"]),
                                              candidates=[V.Candidate(label=clean(ix.entries[e].name), source=ix.link(ix.entries[e].file, ix.entries[e].line)) for e in entries], sources=[ix.evidence(request).source], evidence_ids=[request]))
    by_node: dict = {}
    for request in found.unmatched:
        f = next(x for x in ix.evidence_findings("external_http") if x["id"] == request)
        by_node.setdefault(place_source(f["source"]["file"]), []).append(f)
    for node, fs in sorted(by_node.items(), key=lambda kv: kv[0] or ""):
        cv.uncertainties.append(V.Uncertainty(kind="unresolved", title="Requests that match no route of this repository", count=len(fs), node=node,
                                              detail=clean("; ".join(sorted({f["name"] for f in fs}))[:400], 400),
                                              sources=[ix.evidence(f["id"]).source for f in fs[:20]], evidence_ids=[f["id"] for f in fs[:100]]))


def uncertain(cv: Canvas, r, node: Optional[str]) -> None:
    """List a reference without an established target.  It never becomes an arrow."""
    ix = cv.ix
    places = [e.source for e in (ix.evidence(i) for i in r.evidence_ids) if e.source]
    candidates = [V.Candidate(label=clean(c.id), source=ix.link(ix.file_of(c)) if ix.file_of(c) else None) for c in r.candidates]
    title = {"imports": "An import fits several files", "calls": "A call fits several definitions"}.get(r.type, f"{r.type.replace('_', ' ')}: target not found")
    cv.uncertainties.append(V.Uncertainty(kind="ambiguous" if r.resolution == "ambiguous" else "unresolved", title=title, detail=clean(f"{r.source.id}: {r.explanation or ''}", 400), node=node, candidates=candidates, sources=places, evidence_ids=r.evidence_ids))


_TITLES = {
    "component_type": "Component type not established", "http_destination": "HTTP destination not known", "channel_link": "Queue with one known side", "route_handler": "Route handler not found", "file": "File not analysed",
    "unsupported_language": "Language without evidence extraction", "transaction": "Transaction without a known client", "symbol_reference": "Reference to an unknown symbol",
}


def unknowns(cv: Canvas) -> None:
    """The blueprint's own list of things it could not establish."""
    ix = cv.ix
    for u in ix.bp.unknowns:
        places = [e.source for e in (ix.evidence(i) for i in u.evidence_ids) if e.source]
        subject = (ix.components[u.subject].name if u.subject in ix.components else ix.services[u.subject].name if u.subject in ix.services else ix.channels[u.subject].name or f"unnamed {ix.channels[u.subject].system} queue" if u.subject in ix.channels
                   else ix.entries[u.subject].name if u.subject in ix.entries else u.subject)
        cv.uncertainties.append(V.Uncertainty(kind="unknown", title=_TITLES.get(u.kind, u.kind.replace("_", " ")), detail=clean(f"{subject}: {u.detail}", 400), node=u.subject if u.subject in cv.nodes else None, count=max(1, len(u.evidence_ids)), sources=places, evidence_ids=u.evidence_ids))
    calls = ix.bp.completeness.calls
    if calls.get("unresolved"):
        cv.uncertainties.append(V.Uncertainty(kind="unresolved", title="Calls without a known target", count=calls["unresolved"], detail=f"{calls['unresolved']} of {calls['considered']} calls could not be tied to a definition; most go to libraries or to objects of unknown type. "
                                              "A dependency that exists only through such a call is missing here. The request-flow view lists them per function."))
