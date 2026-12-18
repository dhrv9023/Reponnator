"""
architecture/context_view.py — what the application interacts with.

In the middle the projects of the repository, without their inner structure.  Around them: incoming interfaces, data
stores, queues, external services and configured third-party services.

Who calls an interface is not in the source code, so interfaces say "caller not known" instead of naming a user or a browser.
A configured service (``postgres`` in a Compose file) and a data store seen in code are separate nodes: nothing in the
repository proves that one is the other.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Iterable, Optional

from architecture import models as V
from architecture.component_view import ROOT, api_requests, uncertain, unknowns
from architecture.support import TO_SYSTEM, Canvas, Index, Satellites, base_meta, clean, component_node, plural

STATEMENT = "The technical surroundings as far as the repository shows them. Callers of an interface are not identified, and configured infrastructure is not proof of a running system."

#: entry point type -> (id part, label, what one of them is called)
_INTERFACES = {"http_route": ("http", "Incoming HTTP", "route"), "cli_command": ("cli", "Command line", "command"), "ui_mount": ("ui", "Web page interface", "mount point"), "scheduled_task": ("schedule", "Schedule", "task")}


def project_node(component_id: str) -> str:
    return f"prj:{component_id.removeprefix('cmp:')}"


def build(ix: Index, expanded: Optional[Iterable[str]] = None) -> V.View:
    """Build the context view.  Only the ``all:<kind>`` groups can be expanded."""
    wanted = set(expanded or ()) & {f"all:{k}" for k in Satellites.KINDS}
    cv = Canvas(ix)
    sat = Satellites(cv, wanted)
    used: set[str] = set()

    def project(path: Optional[str]) -> Optional[str]:
        if not ix.is_application(path):
            return None
        cid = ix.project(ix.files[path].component_id)
        used.add(cid)
        return project_node(cid)

    for type_ in ("imports", "calls", "inherits", "enqueues", "schedules"):
        for r in ix.by_type[type_]:
            s = project(ix.file_of(r.source))
            if r.target is None:
                if s and type_ in ("enqueues", "schedules"):
                    uncertain(cv, r, s)
                continue
            t = project(ix.file_of(r.target))
            if s and t:
                cv.relation(s, t, r)
    for type_ in TO_SYSTEM:
        for r in ix.by_type[type_]:
            path = ix.file_of(r.source)
            if path is None or r.target is None:
                continue
            s, t = project(path), sat.place(r.target.id)
            if s and t:
                cv.relation(s, t, r)
    api_requests(cv, project, lambda e: project(ix.entries[e].file))

    # --- incoming interfaces -----------------------------------------------------
    groups: dict[tuple[str, str], list] = defaultdict(list)
    for e in ix.bp.entry_points:
        if e.verification == "verified" and e.type in _INTERFACES:
            groups[(ix.project(e.component_id), e.type)].append(e)
    for (cid, type_), entries in sorted(groups.items()):
        used.add(cid)
        key, label, word = _INTERFACES[type_]
        nid = f"in:{key}:{cid}"
        cv.node(nid, label, "incoming interface", "interface", [i for e in entries for i in e.evidence_ids], max(e.confidence for e in entries), sub=f"{plural(len(entries), word)} · caller not known", contains=[clean(e.name) for e in entries],
                facts=[("Entry points", len(entries)), ("Caller", "cannot be identified from the source code")], sources=[ix.link(e.file, e.line) for e in entries], sources_total=len(entries), attributes={"entry_ids": [e.id for e in entries]})
        for e in entries:
            cv.connect(nid, project_node(cid), "serves_route" if e.route else "starts", "established", ix.bp.evidence[e.evidence_ids[0]].rule, e.confidence, e.evidence_ids)
    candidates = sum(e.verification == "candidate" for e in ix.bp.entry_points)
    if candidates:
        cv.omitted.append(f"{plural(candidates, 'entry-point candidate')} with weak evidence, or in tests and examples, not drawn. The request-flow view lists them.")

    # --- projects ----------------------------------------------------------------------
    used |= {c.id for c in ix.bp.components if c.boundary != "directory" and c.type != "repository" and any(ix.project(f.component_id) == c.id and f.kind == "source" and f.context == "application" for f in ix.bp.inventory.files)}
    cv.node("system", ix.bp.snapshot.name, "this repository", "component", ix.components[ROOT].evidence_ids, 1.0, is_group=True, sub="analysed source code")
    for cid in sorted(used):
        component_node(cv, ix.components[cid], id=project_node(cid), parent="system")

    # --- third-party services that a configuration file puts next to a project ------------
    built: dict[str, list] = defaultdict(list)                  # Compose service -> [(project, relationship)]
    for r in ix.by_type["configured_by"]:
        if r.source.kind == "component" and r.target and ix.infra[r.target.id].kind == "compose_service":
            built[r.target.id].append((ix.project(r.source.id), r))
    for r in ix.by_type["depends_on"]:
        if r.source.kind != "infrastructure" or r.target is None or r.target.id in built:
            continue
        dep = ix.infra[r.target.id]
        for cid, b in built.get(r.source.id, []):
            if cid not in used:
                continue
            if dep.id not in cv.nodes:
                cv.node(dep.id, dep.name, "configured service", "infrastructure", dep.evidence_ids, ix.bp.evidence[dep.evidence_ids[0]].confidence, sub=str(dep.attributes.get("image") or dep.technology or ""), sources=[ix.evidence(i).source for i in dep.evidence_ids], sources_total=len(dep.evidence_ids),
                        facts=[("Image", dep.attributes.get("image")), ("Role of the image", dep.attributes.get("image_role")), ("Configured in", dep.file), ("Running", "not known: this is configuration")])
            cv.connect(project_node(cid), dep.id, "depends_on", "established", r.rule, r.confidence, [*r.evidence_ids, *b.evidence_ids], r.id)
    sat.draw()
    unknowns(cv)
    return cv.finish(base_meta(ix, "context", "System context", STATEMENT), expanded=sorted(wanted))
