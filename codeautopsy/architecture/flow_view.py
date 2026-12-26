"""
architecture/flow_view.py — what code an entry point can reach, and where that knowledge ends.

This is a reconstruction from source text, not a trace.  An arrow says "this function contains a call to that one".  It does
not say the call happens: it may be inside an ``if``, an ``except`` or a loop.

What is drawn
-------------
The entry point, its handler, what the handler calls directly, and every function on a path to a data store, an external
service or a queue.  Other calls are counted on the function ("3 more") and appear when it is expanded.  Where a call could not
be resolved the path ends there, and the list of uncertainties says which call it was and why.

Order: calls of one function are sorted by the line they are written on, when the parser knows it (Python only).  That is
the order in the text, which is usually, but not necessarily, the order of execution.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict, deque
from typing import Iterable, Optional

from architecture import models as V
from architecture.errors import UnknownItemError
from architecture.support import HELPER_DIRS, REASONS, Canvas, Index, Satellites, base_meta, clean
from blueprint.models import EntryPoint, Relationship

STATEMENT = "Static reconstruction based on source-code evidence. It shows calls that are written in the code, not an observed execution: conditions, loops, exceptions and dynamic dispatch decide what really runs."
NODE_LIMIT = 45              # functions drawn before anything is expanded
DIRECT_LIMIT = 15            # calls of the handler that lead to no system
REACH_LIMIT = 3000           # functions searched

KINDS = {"http_route": "HTTP route", "cli_command": "command", "worker_task": "queue task", "event_consumer": "event consumer", "scheduled_task": "scheduled task", "application_init": "application start", "ui_mount": "user interface start", "main_module": "script"}
_HOPS = ("calls", "enqueues", "schedules")
_SINKS = ("reads_from", "writes_to", "connects_to", "calls_external", "publishes_to")


class Graph:
    """Outgoing relationships per symbol or file."""

    def __init__(self, ix: Index):
        self.ix = ix
        self.hops: dict[str, list[Relationship]] = defaultdict(list)
        self.open: dict[str, list[Relationship]] = defaultdict(list)        # ambiguous or unresolved
        self.sinks: dict[str, list[Relationship]] = defaultdict(list)
        self.consumers: dict[str, list[Relationship]] = defaultdict(list)   # queue -> who reads it, same literal name
        for t in _HOPS:
            for r in ix.by_type[t]:
                (self.open if r.target is None else self.hops)[r.source.id].append(r)
        for t in _SINKS:
            for r in ix.by_type[t]:
                if r.target is not None:
                    self.sinks[r.source.id].append(r)
        for r in ix.by_type["consumes_from"]:
            if r.target is not None and r.source.kind == "symbol" and ix.channels[r.target.id].link == "inferred":
                self.consumers[r.target.id].append(r)

    def next(self, sid: str) -> list[str]:
        """Symbols reachable in one step, through a call or through a queue."""
        out = {r.target.id for r in self.hops[sid]}
        for r in self.sinks[sid]:
            if r.type == "publishes_to":
                out |= {c.source.id for c in self.consumers[r.target.id]}
        return sorted(out - {sid})

    def reach(self, start: str) -> list[str]:
        """Breadth-first, bounded by REACH_LIMIT."""
        seen, queue = {start: None}, deque([start])
        while queue and len(seen) < REACH_LIMIT:
            for n in self.next(queue.popleft()):
                if n not in seen:
                    seen[n] = None
                    queue.append(n)
        return list(seen)

    def extent(self, start: str) -> tuple[int, int]:
        """``(systems, functions)`` that can be reached."""
        found = self.reach(start)
        return len({r.target.id for s in found for r in self.sinks[s]}), sum(s in self.ix.symbols for s in found)


def label_of(e: EntryPoint) -> str:
    return f"{e.route.method or 'ANY'} {(e.route.full_paths or [e.route.path or '?'])[0]}" if e.route else e.name


def entry_options(g: Graph) -> list[V.EntryOption]:
    """All entry points: verified ones first, then by kind and name."""
    order, memo, out = list(KINDS), {}, []
    for e in g.ix.bp.entry_points:
        start = e.handler_symbol or e.file
        if start not in memo:
            memo[start] = g.extent(start)
        out.append(V.EntryOption(id=e.id, label=clean(label_of(e)), type=e.type, file=e.file, verified=e.verification == "verified", context=e.context, reaches=memo[start][0], functions=memo[start][1]))
    return sorted(out, key=lambda o: (not o.verified, order.index(o.type), o.label, o.file, o.id))


def default_entry(options: list[V.EntryOption]) -> Optional[str]:
    """The verified entry point that reaches the most systems, then the most functions; the list order breaks ties."""
    # a helper script is a poorer first example of the application than its server or interface: it only breaks ties
    return max(options, key=lambda o: (o.verified, o.context == "application", not HELPER_DIRS.search(o.file), o.reaches, o.functions)).id if options else None


def build(ix: Index, entry: Optional[str] = None, expanded: Optional[Iterable[str]] = None) -> V.View:
    """Build the flow of one entry point.

    Args:
        entry:    entry point id; None picks the default.
        expanded: ``sym:`` nodes whose hidden calls are to be shown.

    Raises:
        UnknownItemError: there is no such entry point.
    """
    g = Graph(ix)
    options = entry_options(g)
    if entry is None:
        entry = default_entry(options)
    elif entry not in ix.entries:
        raise UnknownItemError(f"entry point {entry} does not exist in this blueprint")
    cv = Canvas(ix)
    meta = base_meta(ix, "flow", "Request and data flow", STATEMENT)
    if entry is None:
        meta.warnings.append("No entry point was found in this repository, so there is no flow to show.")
        return cv.finish(meta)

    e = ix.entries[entry]
    nid, verified = f"entry:{e.id}", e.verification == "verified"
    cv.node(nid, label_of(e), KINDS[e.type], "entry", e.evidence_ids, e.confidence, sub=KINDS[e.type] + ("" if verified else " · candidate"), sources=[ix.link(e.file, e.line)], sources_total=1,
            facts=[("File", e.file), ("Verification", "the evidence itself starts execution" if verified else "candidate: weak evidence, or test or example code"), ("Framework", e.route and e.route.framework), ("All paths", e.route and ", ".join(e.route.full_paths)), ("Schedule", e.schedule)])
    if not verified:
        meta.warnings.append("This entry point is only a candidate: its evidence does not prove that execution starts here.")
    if e.handler_symbol is None:
        _file_start(cv, g, nid, e)
        return cv.finish(meta, entries=options, entry=entry)

    start, opened = e.handler_symbol, {x.removeprefix("sym:") for x in expanded or () if x.startswith("sym:")}
    reach = g.reach(start)
    if len(reach) >= REACH_LIMIT:
        cv.warnings.append(f"More than {REACH_LIMIT} functions are reachable; the others were not searched.")
    visible, cut = _select(g, start, reach, opened)

    route = next((r for r in ix.by_type["serves_route"] if r.target and r.target.id == e.id), None)
    if route:
        cv.relation(nid, f"sym:{start}", route)
    else:
        cv.connect(nid, f"sym:{start}", "starts", "established", ix.bp.evidence[e.evidence_ids[0]].rule, e.confidence, e.evidence_ids)
    systems: set[str] = set()
    for s in visible:
        _symbol(cv, s, [n for n in g.next(s) if n not in visible], s in opened, len(_not_followed(ix, g, s)))
        _stops(cv, g, s)
        for r in g.hops[s]:
            if r.target.id in visible:
                cv.relation(f"sym:{s}", f"sym:{r.target.id}", r, _line(ix, r))
        for r in g.sinks[s]:
            systems.add(r.target.id)
            cv.relation(f"sym:{s}", r.target.id, r, _line(ix, r))
    for channel in sorted(systems & set(ix.channels)):
        for c in g.consumers[channel]:
            if c.source.id in visible:
                # two established halves that are joined only by the same literal queue name
                cv.connect(channel, f"sym:{c.source.id}", "delivers_to", "inferred", "rel_same_literal", ix.bp.confidence_rules["rel_same_literal"]["value"], c.evidence_ids, c.id)
    _systems(cv, systems)
    hidden = len(set(reach) - set(visible))
    if hidden:
        why = f"the limit of {NODE_LIMIT} functions was reached" if cut else "they lead to no data store, external service or queue"
        cv.omitted.append(f"{hidden} more reachable function(s) are not drawn: {why}. Expand a function to see its other calls.")
    return cv.finish(meta, entries=options, entry=entry, expanded=sorted(f"sym:{s}" for s in opened if s in visible))


def _select(g: Graph, start: str, reach: list[str], opened: set[str]) -> tuple[list[str], bool]:
    """Functions worth drawing, nearest first: ``(symbols, limit reached)``."""
    useful = _towards_systems(g, reach)
    visible, queue, cut, limit = {start: None}, deque([start]), False, NODE_LIMIT + len(opened) * DIRECT_LIMIT
    while queue:
        s = queue.popleft()
        following = _ordered(g, s)
        show = following if s in opened else [n for n in following if n in useful]
        if s == start and s not in opened:
            extra = [n for n in following if n not in useful][:DIRECT_LIMIT]
            show = [n for n in following if n in useful or n in extra]
        for n in show:
            if n not in visible:
                if len(visible) >= limit:
                    cut = True
                    break
                visible[n] = None
                queue.append(n)
    return list(visible), cut


def _ordered(g: Graph, s: str) -> list[str]:
    """Next symbols in the order their calls are written; unknown lines last."""
    lines: dict[str, int] = {}
    for r in g.hops[s]:
        lines[r.target.id] = min(lines.get(r.target.id, 10**9), _line(g.ix, r) or 10**9)
    return sorted(g.next(s), key=lambda n: (lines.get(n, 10**9), n))


def _towards_systems(g: Graph, reach: list[str]) -> set[str]:
    """Functions from which a system can be reached, including those that touch one themselves."""
    back: dict[str, list[str]] = defaultdict(list)
    for s in reach:
        for n in g.next(s):
            back[n].append(s)
    todo = [s for s in reach if g.sinks[s]]
    good = set(todo)
    while todo:
        for p in back[todo.pop()]:
            if p not in good:
                good.add(p)
                todo.append(p)
    return good


def _line(ix: Index, r: Relationship) -> Optional[int]:
    """Line of the first supporting call.  Only Python call sites have exact lines."""
    path = ix.file_of(r.source)
    if path is None or ix.files[path].language != "Python":
        return None
    return min((e.start_line for e in (ix.bp.evidence[i] for i in r.evidence_ids) if e.file == path and e.start_line), default=None)


def _not_followed(ix: Index, g: Graph, sid: str) -> list:
    """Unresolved calls of a function, without those that the evidence extractors identified as use of a system."""
    s, known = ix.symbols[sid], set()
    for r in g.sinks[sid]:
        for e in (ix.bp.evidence[i] for i in r.evidence_ids):
            if e.file == s.file and e.start_line:
                known.update(range(e.start_line, (e.end_line or e.start_line) + 1))
    return [c for c in s.unresolved_calls if c.line not in known]


def _symbol(cv: Canvas, sid: str, hidden: list[str], opened: bool, open_calls: int) -> None:
    ix, s = cv.ix, cv.ix.symbols[sid]
    c = ix.components[s.component_id]
    cv.node(f"sym:{sid}", s.qualified_name, s.kind, "symbol", ix.touching[sid] or s.evidence_ids or c.evidence_ids, 1.0, sub=c.name if c.path != "." else s.file, expandable=bool(hidden) or opened, sources=[ix.link(s.file, s.start_line, s.end_line)], sources_total=1,
            symbols=ix.symbol_refs([sid]), symbols_total=1, contains=[clean(h) for h in hidden], attributes={"symbol_id": sid, "hidden": len(hidden), "unresolved": open_calls},
            facts=[("File", s.file), ("Component", c.name), ("Calls not drawn", len(hidden)), ("Calls into libraries", s.library_calls), ("Calls without a known target", open_calls)])


def _stops(cv: Canvas, g: Graph, sid: str) -> None:
    """Everything this function does that could not be followed."""
    ix, s, node = cv.ix, cv.ix.symbols[sid], f"sym:{sid}"
    name = clean(s.qualified_name, 60)
    for r in g.open[sid]:
        ambiguous = r.resolution == "ambiguous"
        candidates = [V.Candidate(label=clean(c.id), source=ix.link(ix.symbols[c.id].file, ix.symbols[c.id].start_line)) for c in r.candidates if c.id in ix.symbols]
        cv.uncertainties.append(V.Uncertainty(kind="ambiguous" if ambiguous else "unresolved", title=f"Several definitions fit a call in {name}" if ambiguous else f"{name} {r.type} something unknown", detail=clean(r.explanation or "", 400), node=node, candidates=candidates,
                                              sources=[x.source for x in (ix.evidence(i) for i in r.evidence_ids) if x.source], evidence_ids=r.evidence_ids))
    groups: dict[str, list] = defaultdict(list)
    for c in _not_followed(ix, g, sid):
        groups[c.reason].append(c)
    for reason, calls in sorted(groups.items()):
        names = Counter(c.name for c in calls)
        shown = ", ".join(f"{clean(n, 60)}()" for n in list(names)[:6]) + (f" and {len(names) - 6} more" if len(names) > 6 else "")
        cv.uncertainties.append(V.Uncertainty(kind="unresolved", title=f"Not followed from {name}", detail=f"{shown}: {REASONS.get(reason, reason.replace('_', ' '))}.", node=node, count=len(calls), sources=[ix.link(s.file, c.line) for c in calls if c.line]))


def _systems(cv: Canvas, ids: set[str]) -> None:
    """System nodes as in the other views, never collapsed: one path touches few of them."""
    sat = Satellites(cv, set())
    for i in sorted(ids):
        sat.system(i)


def _file_start(cv: Canvas, g: Graph, nid: str, e: EntryPoint) -> None:
    """Entry points without a handler function: the file itself is executed."""
    ix, f = cv.ix, f"file:{e.file}"
    cv.node(f, e.file, "file", "module", e.evidence_ids, 1.0, sub="module-level code", sources=[ix.link(e.file, e.line)], sources_total=1, facts=[("Path", e.file)])
    cv.connect(nid, f, "starts", "established", ix.bp.evidence[e.evidence_ids[0]].rule, e.confidence, e.evidence_ids)
    for r in ix.by_type["mounts"]:
        if r.source.id == e.file and r.target and r.target.kind == "file":
            t = f"file:{r.target.id}"
            if t not in cv.nodes:
                cv.node(t, r.target.id, "file", "module", r.evidence_ids, 1.0, sub="mounted router", sources=[ix.link(r.target.id)], sources_total=1, facts=[("Path", r.target.id)])
            cv.relation(f, t, r, _line(ix, r))
    for r in g.sinks[e.file]:
        cv.relation(f, r.target.id, r, _line(ix, r))
    _systems(cv, {r.target.id for r in g.sinks[e.file]})
    if e.handler_resolution == "unresolved":
        cv.uncertainties.append(V.Uncertainty(kind="unresolved", title="Handler not found", detail="The entry point names a handler that could not be tied to a definition, so its flow cannot be followed.", node=nid, sources=[ix.link(e.file, e.line)], evidence_ids=e.evidence_ids))
    else:
        cv.uncertainties.append(V.Uncertainty(kind="unknown", title="Code outside functions", detail=f"This entry point runs code of {clean(e.file)} that is not in a named function. Calls made there are not part of the call graph, so only the systems and routers it uses directly are shown.", node=f, sources=[ix.link(e.file, e.line)]))
