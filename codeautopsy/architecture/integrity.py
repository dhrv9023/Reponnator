"""
architecture/integrity.py — a view must not say anything its blueprint does not say.

Runs on every view before it is returned.  It re-derives its answers from the blueprint and uses none of the helpers that
built the view.
"""

from __future__ import annotations

from collections import Counter
from typing import Optional

from architecture.errors import ViewIntegrityError
from architecture.models import View
from blueprint.models import RepoBlueprint


def check(view: View, bp: RepoBlueprint) -> list[str]:
    """Problems of ``view`` (empty = sound)."""
    bad: list[str] = []
    nodes = {n.id: n for n in view.nodes}
    relationships = {r.id: r for r in bp.relationships}
    symbols = {s.id for s in bp.symbols}
    files = {f.path for f in bp.inventory.files} | {e.file for e in bp.evidence.values() if e.file}
    prefix = f"{bp.snapshot.url}/blob/{bp.snapshot.commit_sha}/" if bp.snapshot.pinned else None
    for what, ids in (("node", [n.id for n in view.nodes]), ("edge", [e.id for e in view.edges])):
        bad += [f"duplicate {what} {i}" for i, n in Counter(ids).items() if n > 1]

    def evidence(owner: str, ids: list[str], total: Optional[int] = None) -> None:
        bad.extend(f"{owner}: evidence {i} does not exist" for i in ids if i not in bp.evidence)
        if total is not None and (not ids or total != len(ids)):
            bad.append(f"{owner}: no evidence, or a wrong count")

    def places(owner: str, links) -> None:
        for x in links:
            if x.file not in files:
                bad.append(f"{owner}: file {x.file} is not part of the snapshot")
            if x.url is not None and (prefix is None or not x.url.startswith(prefix)):
                bad.append(f"{owner}: a link that does not name the verified commit")

    for n in view.nodes:
        evidence(f"node {n.id}", n.evidence_ids, n.evidence_total)
        places(f"node {n.id}", [*n.sources, *(s.source for s in n.symbols)])
        if n.parent is not None and (n.parent not in nodes or not nodes[n.parent].is_group):
            bad.append(f"node {n.id}: its parent {n.parent} is not a visible group")
        bad.extend(f"node {n.id}: symbol {s.id} does not exist" for s in n.symbols if s.id not in symbols)
    for e in view.edges:
        evidence(f"edge {e.id}", e.evidence_ids, e.evidence_total)
        if e.source not in nodes or e.target not in nodes:
            bad.append(f"edge {e.id}: an end is not visible")
        states = {p.resolution for p in e.parts}
        if e.resolution != ("mixed" if len(states) == 2 else next(iter(states))):
            bad.append(f"edge {e.id}: {e.resolution} does not follow from its parts")
        for i in e.relationship_ids:
            r = relationships.get(i)
            if r is None:
                bad.append(f"edge {e.id}: relationship {i} does not exist")
            elif r.resolution in ("ambiguous", "unresolved"):
                bad.append(f"edge {e.id}: drawn from the {r.resolution} relationship {i}")
            elif r.resolution == "inferred" and e.resolution == "established":
                bad.append(f"edge {e.id}: hides that {i} is inferred")
    for u in view.uncertainties:
        evidence(f"uncertainty {u.title}", u.evidence_ids)
        places(f"uncertainty {u.title}", u.sources)
        if u.node is not None and u.node not in nodes:
            bad.append(f"uncertainty {u.title}: node {u.node} is not visible")
    if view.meta.snapshot.pinned != bp.snapshot.pinned or view.meta.snapshot.commit_sha != bp.snapshot.commit_sha or (not bp.snapshot.pinned and not view.meta.snapshot.warning):
        bad.append("the snapshot is misreported")
    return bad


def require_sound(view: View, bp: RepoBlueprint) -> View:
    """Return ``view`` or raise :class:`ViewIntegrityError`."""
    issues = check(view, bp)
    if issues:
        raise ViewIntegrityError(issues)
    return view
