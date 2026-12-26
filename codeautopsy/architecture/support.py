"""
architecture/support.py — evidence, labels, source links and the canvas every view builder draws on.

``Index`` answers questions about a blueprint.  ``Canvas`` collects nodes and edges; it is the only place that creates
edges, so the rules about evidence and resolution are enforced once:

* an edge comes from blueprint relationships that name a target; ambiguous and unresolved ones are refused;
* facts between the same two visible nodes are merged into one edge whose ``parts`` keep type, resolution and rule;
* an edge is ``established`` / ``mixed`` / ``inferred`` by what it is made of.  Ten inferred facts stay inferred.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Iterable, Optional
from urllib.parse import quote

from architecture import models as V
from architecture.errors import ArchitectureError
from blueprint.models import Component, EntityRef, RepoBlueprint, Relationship
from blueprint.registry import stable_id

_GITHUB = re.compile(r"^https://github\.com/[A-Za-z0-9][\w.-]*/[\w.-]+$")
#: control characters, line separators and bidirectional overrides (which can make a label read as something else)
_INVISIBLE = re.compile(r"[\x00-\x1f\x7f-\x9f​-‏ -‮⁠-⁩﻿]+")

REASONS = {
    "receiver_type_unknown": "the type of the object it is called on is not known statically",
    "no_definition_in_repo": "no definition with this name is visible in the repository",
    "dynamic_call": "the function to call is computed at run time",
    "method_not_found": "the class is known, but this method is not defined in the repository (inherited from a library, or added at run time)",
    "import_unresolved": "the import it comes from could not be followed",
    "name_only": "a definition with the same name exists, but in a file this code does not import",
}


def clean(text: str, limit: int = 160) -> str:
    """Make repository text safe to show as one line: no control characters, no direction overrides, bounded length.

    Escaping is left to the renderer (React creates text nodes); HTML or Mermaid syntax stays visible as plain characters.
    """
    text = _INVISIBLE.sub(" ", text).strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def strength(confidence: float, resolution: str = "established") -> str:
    """Evidence strength in words.  Confidence is a hand-chosen order of evidence kinds, not a probability."""
    if resolution == "inferred":
        return "Supported inference"
    return "Strong source evidence" if confidence >= 0.85 else "Partial source evidence" if confidence >= 0.5 else "Weak evidence"


#: Directories of helper scripts and examples: they are application code only in a weak sense.  Used to order files and to choose a first flow example.
HELPER_DIRS = re.compile(r"(^|/)(scripts?|tools?|bin|examples?)(/|$)", re.I)


class Index:
    """Lookups over one blueprint."""

    def __init__(self, bp: RepoBlueprint, findings: Optional[dict[str, list[dict]]] = None):
        self.bp = bp
        self.memo: dict[str, object] = {}          # derived pages (key files, overview), valid as long as this Index lives; a new blueprint builds a new Index
        self.findings = findings or {}          # Phase 2 findings by category, only if their digest matches the blueprint (registry.load_index)
        self.components = {c.id: c for c in bp.components}
        self.children: dict[str, list[str]] = defaultdict(list)
        for c in bp.components:
            if c.parent_id:
                self.children[c.parent_id].append(c.id)
        self.files = {f.path: f for f in bp.inventory.files}
        self.symbols = {s.id: s for s in bp.symbols}
        self.entries = {e.id: e for e in bp.entry_points}
        self.stores = {d.id: d for d in bp.data_stores}
        self.services = {s.id: s for s in bp.external_services}
        self.brokers = {b.id: b for b in bp.brokers}
        self.channels = {c.id: c for c in bp.channels}
        self.infra = {i.id: i for i in bp.infrastructure}
        self.artifacts = {s.name: s for s in bp.sources}
        self.by_type: dict[str, list[Relationship]] = defaultdict(list)
        self.degree: Counter = Counter()                        # relationships per symbol and per file
        self.touching: dict[str, list[str]] = defaultdict(list)  # symbol -> evidence of its relationships
        for r in bp.relationships:
            self.by_type[r.type].append(r)
            for ref in (r.source, r.target):
                if ref is not None and ref.kind in ("symbol", "file"):
                    self.degree[ref.id] += 1
                    if ref.kind == "symbol":
                        self.touching[ref.id] += r.evidence_ids

    def evidence_findings(self, category: str) -> list[dict]:
        """Phase 2 findings of one category: details the blueprint does not copy (the path of each HTTP request).

        Every finding id is also a blueprint evidence id, so anything drawn from it stays traceable.  Empty when the evidence
        file was missing or did not match the digest the blueprint recorded.
        """
        return [f for f in self.findings.get(category, []) if f.get("id") in self.bp.evidence]

    def chain(self, component_id: str) -> list[str]:
        """Root first, ``component_id`` last."""
        out: list[str] = []
        cur: Optional[str] = component_id
        while cur:
            out.append(cur)
            cur = self.components[cur].parent_id
        return out[::-1]

    def project(self, component_id: str) -> str:
        """The nearest enclosing project (or the repository root)."""
        return next(c for c in reversed(self.chain(component_id)) if self.components[c].boundary != "directory")

    def file_of(self, ref: EntityRef) -> Optional[str]:
        return self.symbols[ref.id].file if ref.kind == "symbol" else ref.id if ref.kind == "file" else None

    def is_application(self, path: Optional[str]) -> bool:
        return path is not None and self.files[path].context == "application"

    def link(self, file: str, start: Optional[int] = None, end: Optional[int] = None) -> V.SourceLink:
        """Location of a piece of source.  Only a pinned snapshot gets a URL, and it points at the commit."""
        snap, url = self.bp.snapshot, None
        if snap.pinned and file in self.files and _GITHUB.match(snap.url):
            lines = f"#L{start}" + (f"-L{end}" if end and end != start else "") if start else ""
            url = f"{snap.url}/blob/{snap.commit_sha}/{quote(file)}{lines}"
        return V.SourceLink(file=file, start_line=start, end_line=end, url=url)

    def evidence(self, evidence_id: str) -> V.Evidence:
        """An evidence reference joined with its artifact, its rule and its source link."""
        ref = self.bp.evidence[evidence_id]
        artifact, rule = self.artifacts[ref.artifact], self.bp.confidence_rules.get(ref.rule)
        return V.Evidence(id=ref.id, artifact=ref.artifact, producer=artifact.producer, schema_version=artifact.schema_version, record_id=clean(ref.record_id, 300), rule=ref.rule, meaning=rule["meaning"] if rule else None, provenance=ref.provenance,
                          confidence=ref.confidence, strength=strength(ref.confidence), source=self.link(ref.file, ref.start_line, ref.end_line) if ref.file else None)

    def symbol_refs(self, ids: Iterable[str]) -> list[V.SymbolRef]:
        """Symbols, the most connected first."""
        found = sorted((self.symbols[i] for i in ids), key=lambda s: (-self.degree[s.id], s.file, s.start_line, s.id))
        return [V.SymbolRef(id=s.id, name=clean(s.qualified_name), kind=s.kind, source=self.link(s.file, s.start_line, s.end_line), links=self.degree[s.id]) for s in found]

    def meaning(self, rule: str) -> str:
        if rule in DERIVED_RULES:
            return DERIVED_RULES[rule]
        return (self.bp.confidence_rules.get(rule) or {}).get("meaning", rule.replace("_", " "))


#: rules of facts that views derive from blueprint evidence (not blueprint relationships)
DERIVED_RULES = {
    "api_route_match": "inferred: method and every path segment of a request inside the system match exactly one route of this repository; the code cannot show which server answers",
}

_VERBS = {"calls_api": "calls API", 
    "imports": "imports", "depends_on": "depends on", "calls": "calls", "inherits": "extends", "reads_from": "reads", "writes_to": "writes", "connects_to": "connects", "calls_external": "requests", "publishes_to": "publishes", "consumes_from": "consumes",
    "enqueues": "enqueues", "schedules": "schedules", "serves_route": "handled by", "starts": "starts", "delivers_to": "delivers to", "mounts": "mounts", "configured_by": "configured by", "built_from": "built from", "contains": "contains",
}


class Canvas:
    """Nodes and edges under construction."""

    def __init__(self, ix: Index):
        self.ix = ix
        self.nodes: dict[str, V.Node] = {}
        self.edges: dict[tuple[str, str], dict] = {}
        self.uncertainties: list[V.Uncertainty] = []
        self.omitted: list[str] = []
        self.warnings: list[str] = []

    def node(self, id: str, label: str, kind: str, category: str, evidence: Iterable[str], confidence: float, resolution: str = "established", facts: Iterable[tuple[str, object]] = (), **kw) -> V.Node:
        """Add a node.  Empty facts are dropped; all text is cleaned here."""
        if id in self.nodes:
            raise ArchitectureError(f"node {id} was added twice")
        ids = sorted(set(evidence))
        n = V.Node(id=id, label=clean(label), sub=clean(kw.pop("sub", "")), kind=kind, category=category, confidence=confidence, resolution=resolution, strength=strength(confidence, resolution), evidence_ids=ids, evidence_total=len(ids),
                   provenance=sorted({self.ix.bp.evidence[i].provenance for i in ids if i in self.ix.bp.evidence}), facts=[V.Fact(label=k, value=clean(str(v), 400)) for k, v in facts if v not in (None, "", [], {}, 0)], **kw)
        self.nodes[id] = n
        return n

    def connect(self, source: str, target: str, type_: str, resolution: str, rule: str, confidence: float, evidence: Iterable[str], relationship: Optional[str] = None, line: Optional[int] = None) -> None:
        """Add one fact to the edge between two visible nodes."""
        if resolution not in ("established", "inferred"):
            raise ArchitectureError(f"a {resolution} reference cannot be drawn as an edge")
        if source == target:
            return
        e = self.edges.setdefault((source, target), {"parts": Counter(), "evidence": set(), "relationships": set(), "confidence": 0.0, "lines": set()})
        e["parts"][(type_, resolution, rule)] += 1
        e["evidence"].update(evidence)
        e["confidence"] = max(e["confidence"], confidence)
        if relationship:
            e["relationships"].add(relationship)
        if line:
            e["lines"].add(line)

    def relation(self, source: str, target: str, r: Relationship, line: Optional[int] = None) -> None:
        """Add a blueprint relationship."""
        self.connect(source, target, r.type, r.resolution, r.rule, r.confidence, r.evidence_ids, r.id, line)

    def finish(self, meta: V.Meta, **kw) -> V.View:
        """Freeze the canvas into a view.  Everything is sorted, so the same input gives the same output."""
        edges = []
        for (s, t), e in sorted(self.edges.items()):
            states = {state for _, state, _ in e["parts"]}
            resolution = "mixed" if len(states) == 2 else states.pop()
            by_type: Counter = Counter()
            for (type_, _, _), n in e["parts"].items():
                by_type[type_] += n
            label = " · ".join(_VERBS.get(type_, type_) + (f" {n}" if n > 1 else "") for type_, n in sorted(by_type.items(), key=lambda x: (-x[1], x[0]))[:3])
            edges.append(V.Edge(id=stable_id("edge", s, t), source=s, target=t, label=label, types=sorted(by_type), resolution=resolution, confidence=e["confidence"], strength=strength(e["confidence"], resolution),
                                parts=[V.Part(type=type_, resolution=state, rule=rule, meaning=self.ix.meaning(rule), count=n) for (type_, state, rule), n in sorted(e["parts"].items())],
                                relationship_ids=sorted(e["relationships"]), relationships_total=len(e["relationships"]), evidence_ids=sorted(e["evidence"]), evidence_total=len(e["evidence"]), line=min(e["lines"], default=None)))
        meta.node_count, meta.edge_count = sum(not n.is_group for n in self.nodes.values()), len(edges)
        meta.omitted, meta.warnings = self.omitted, meta.warnings + self.warnings
        order = ["ambiguous", "unresolved", "unknown", "library"]
        self.uncertainties.sort(key=lambda u: (order.index(u.kind), u.title, u.detail))
        return V.View(meta=meta, nodes=sorted(self.nodes.values(), key=lambda n: n.id), edges=edges, uncertainties=self.uncertainties, uncertainties_total=len(self.uncertainties), **kw)


def base_meta(ix: Index, view: str, title: str, statement: str) -> V.Meta:
    bp, snap = ix.bp, ix.bp.snapshot
    warning = None
    if not snap.pinned:
        cause = "This repository was ingested before commits were recorded." if snap.status == "legacy_unpinned" else "The commit could not be resolved during ingestion."
        warning = f"{cause} The evidence cannot be tied to a commit, so there are no GitHub links. Ingest the repository again to get them."
    return V.Meta(owner=clean(snap.owner), name=clean(snap.name), snapshot=V.SnapshotInfo(status=snap.status, pinned=snap.pinned, commit_sha=snap.commit_sha, url=snap.url, warning=warning), blueprint_schema=bp.schema_version, blueprint_hash=bp.content_hash,
                  blueprint_status=bp.completeness.status, view=view, title=title, statement=statement, warnings=[f"The analysis is incomplete: {clean(r, 300)}" for r in bp.completeness.reasons], omitted=[], node_count=0, edge_count=0)


# ---------------------------------------------------------------------------
# Nodes that several views share
# ---------------------------------------------------------------------------

#: relationship types that end at a system
TO_SYSTEM = ("reads_from", "writes_to", "connects_to", "calls_external", "publishes_to", "consumes_from")
SATELLITE_LIMIT = 8          # more systems of one kind than this are drawn as one expandable node
GROUP_LIMIT = 60             # and at most this many of them when it is expanded


def component_node(cv: Canvas, c: Component, id: Optional[str] = None, **kw) -> V.Node:
    """A blueprint component, described by everything at and below it."""
    ix = cv.ix
    below = {x for x in ix.components if c.id in ix.chain(x)}
    files = sorted((f.path for f in ix.bp.inventory.files if f.component_id in below and f.context == "application" and f.kind == "source"), key=lambda p: (-ix.degree[p], p))
    syms = [s.id for s in ix.bp.symbols if s.component_id in below and ix.is_application(s.file)]
    routes = sum(e.component_id in below and e.route is not None and e.verification == "verified" for e in ix.bp.entry_points)
    evidence = [*c.evidence_ids, *(i for t in c.traits for i in t.evidence_ids)] + ([c.responsibility_evidence_id] if c.responsibility_evidence_id else [])
    type_ = c.type.replace("_", " ")
    facts = [("Directory", c.path), ("Type", type_), ("Why it is a component", ix.meaning(c.boundary_rule)), ("Why it has this type", ix.meaning(c.classification_rule)), ("Observed roles", ", ".join(t.name.replace("_", " ") for t in c.traits)),
             ("Languages", ", ".join(f"{k} ({v})" for k, v in c.languages.items())), ("HTTP routes", routes)]
    return cv.node(id or c.id, c.name, type_, "component", evidence, c.confidence, resolution="inferred" if c.classification_rule in ("packaged_without_entry", "console_script_only") else "established", facts=facts,
                   description=clean(c.responsibility, 300) if c.responsibility else None, warnings=[clean(w, 300) for w in c.warnings], sub=f"{type_} · {plural(len(files), 'file')}", sources=[ix.link(p) for p in files], sources_total=len(files),
                   symbols=ix.symbol_refs(syms), symbols_total=len(syms), attributes={"component_id": c.id, "traits": [t.name for t in c.traits]}, **kw)


class Satellites:
    """Data stores, external systems and queues around the components.

    Only systems whose use was observed in application code get a node.  A client that is merely declared or imported is
    reported in words.  More than ``SATELLITE_LIMIT`` of one kind are drawn as one node until it is expanded, with all
    their arrows: nothing is dropped.
    """

    KINDS = {"data": "Data stores", "messaging": "Queues and brokers", "external": "External services", "internal_endpoint": "Internal endpoints", "unknown_destination": "Unknown destinations"}

    def __init__(self, cv: Canvas, expanded: set[str]):
        self.cv, self.expanded, ix = cv, expanded, cv.ix
        self.kind_of: dict[str, str] = {}
        for x, kind in [*((d, "data") for d in ix.stores.values()), *((b, "messaging") for b in ix.brokers.values())]:
            if x.usage_level in ("initialized", "operation"):
                self.kind_of[x.id] = kind
        self.kind_of |= {c: "messaging" for c in ix.channels}
        self.kind_of |= {s.id: {"external": "external", "internal": "internal_endpoint"}.get(s.scope, "unknown_destination") for s in ix.services.values()}
        self.members = {k: sorted((i for i, kk in self.kind_of.items() if kk == k), key=lambda i: (-len(self.evidence_of(i)), i)) for k in self.KINDS}

    def note_unused(self) -> None:
        ix = self.cv.ix
        unused = sorted({f"{clean(x.client)} ({x.usage_level})" for x in [*ix.stores.values(), *ix.brokers.values()] if x.id not in self.kind_of})
        if unused:
            self.cv.omitted.append(f"Not drawn, because no use was found in application code: {', '.join(unused)}.")

    def evidence_of(self, i: str) -> list[str]:
        ix = self.cv.ix
        if i in ix.stores or i in ix.brokers:
            u = (ix.stores.get(i) or ix.brokers[i]).usage
            return [*u.operation, *u.initialized, *u.definition, *u.declared]
        return (ix.services.get(i) or ix.channels[i]).evidence_ids

    def name(self, i: str) -> str:
        ix = self.cv.ix
        if i in ix.stores or i in ix.brokers:
            return clean((ix.stores.get(i) or ix.brokers[i]).client)
        return clean(ix.services[i].name if i in ix.services else ix.channels[i].name or "unnamed queue")

    def place(self, i: str) -> Optional[str]:
        """Visible node for a system; None for one that is not drawn."""
        kind = self.kind_of.get(i)
        if kind is None or len(self.members[kind]) <= SATELLITE_LIMIT:
            return i if kind else None
        if f"all:{kind}" not in self.expanded:
            return f"all:{kind}"
        return i if i in self.members[kind][:GROUP_LIMIT] else f"rest:{kind}"

    def draw(self) -> None:
        """Create a node for every place."""
        self.note_unused()
        for kind, title in self.KINDS.items():
            members, parent = self.members[kind], None
            if len(members) > SATELLITE_LIMIT:
                opened, ids = f"all:{kind}" in self.expanded, [e for i in members for e in self.evidence_of(i)]
                best = max(self.cv.ix.bp.evidence[e].confidence for e in ids)
                self.cv.node(f"all:{kind}", title, "group of systems", kind if opened else "collapsed", ids, best, sub=f"{len(members)} {title.lower()}", is_group=opened, expandable=True, contains=[self.name(i) for i in members], attributes={"of": kind})
                if not opened:
                    self.cv.omitted.append(f"{len(members)} {title.lower()} share one node. Expand it to see them.")
                    continue
                parent, rest = f"all:{kind}", members[GROUP_LIMIT:]
                if rest:
                    self.cv.node(f"rest:{kind}", f"{len(rest)} more", "group of systems", "collapsed", [e for i in rest for e in self.evidence_of(i)], best, parent=parent, sub="least used", contains=[self.name(i) for i in rest], attributes={"of": kind})
                    self.cv.omitted.append(f"{len(rest)} rarely used {title.lower()} share one node; its details list them.")
            for i in members[:GROUP_LIMIT]:
                self.system(i, parent)

    def system(self, i: str, parent: Optional[str] = None) -> None:
        """Node of one system."""
        cv, ix, ids = self.cv, self.cv.ix, self.evidence_of(i)
        kind = self.kind_of.get(i, "data" if i in ix.stores else "messaging")
        best = max(ix.bp.evidence[e].confidence for e in ids)
        where = sorted({(r.file, r.start_line, r.end_line) for e in ids if (r := ix.bp.evidence[e]).file}, key=lambda t: (t[0], t[1] or 0))
        common = {"parent": parent, "sources": [ix.link(*w) for w in where], "sources_total": len(where)}
        if i in ix.stores:
            d = ix.stores[i]
            cv.node(i, " / ".join(d.databases) or d.client, "data store", kind, ids, best, sub=f"via {d.client}" if d.databases else "database not identified", **common,
                    warnings=[f"{plural(d.unidentified_connections, 'connection')} chosen at run time: this list may be incomplete."] if d.unidentified_connections else [],
                    facts=[("Client library", d.client), ("Databases", ", ".join(d.databases) or "not known: chosen at run time"), ("Observed use", d.usage_level), ("Operations in code", ", ".join(f"{k} ×{v}" for k, v in d.operations.items())),
                           ("Tables, collections, models", ", ".join(d.targets)), ("Used by", ix.components[d.component_id].name), ("Meaning", "The use of a client library, not a running server.")])
        elif i in ix.brokers:
            b = ix.brokers[i]
            cv.node(i, " / ".join(b.systems) or b.client, "message broker client", kind, ids, best, sub=f"via {b.client}", facts=[("Client library", b.client), ("Broker", ", ".join(b.systems) or "not known: configured at run time"), ("Observed use", b.usage_level)], **common)
        elif i in ix.channels:
            c = ix.channels[i]
            cv.node(i, c.name or "unnamed queue", "queue or topic", kind, ids, best, sub=c.system, **common, facts=[("System", c.system), ("Kind", c.kind), ("Producers", len(c.producers)), ("Consumers", len(c.consumers)),
                    ("Link", "producers and consumers use the same literal name (inferred)" if c.link == "inferred" else "only one side was found, or the code does not name the channel")])
        else:
            s = ix.services[i]
            cv.node(i, s.name, {"external": "external HTTP service", "internal": "internal endpoint"}.get(s.scope, "destination not known"), kind, ids, best, sub=s.known_service or ", ".join(s.clients), **common,
                    facts=[("Address", ", ".join(s.base_urls)), ("HTTP methods", ", ".join(s.methods)), ("Client libraries", ", ".join(s.clients)), ("Environment variables", ", ".join(s.env_vars)), ("Calling functions", len(s.calling_symbols)),
                           ("Scope", {"external": "a public host that is written in the code", "internal": "local, private, or the same origin", "unknown": "the host is computed at run time"}[s.scope])])
