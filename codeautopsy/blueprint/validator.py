"""
blueprint/validator.py — does the blueprint agree with the artifacts on disk?

Pydantic checks shapes (types, allowed values, ranges).  This module checks *references*, and it does so against the
original files — it re-reads them instead of trusting anything the builder kept in memory.  A builder bug
that invents a symbol or loses an evidence id is caught here.

Checked: every evidence id exists, and its record exists in the artifact it names; every symbol is a Phase 1B symbol with the
same lines; every file belongs to the snapshot; line ranges fit the file; every relationship end exists and has
the right kind; ids are unique; parents form a tree; counts in the completeness report match the content.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from blueprint import sources as S
from blueprint.errors import BlueprintValidationError
from blueprint.models import EntityRef, RepoBlueprint

MAX_ISSUES = 200

_FILE_OR_SYMBOL = {"file", "symbol"}
#: relationship type -> (allowed source kinds, allowed target kinds)
_ENDS: dict[str, tuple[set[str], set[str]]] = {
    "contains": ({"component", "infrastructure"}, {"component", "infrastructure"}),
    "imports": ({"file"}, {"file"}),
    "depends_on": ({"component", "infrastructure"}, {"component", "infrastructure"}),
    "calls": ({"symbol"}, {"symbol"}),
    "inherits": ({"symbol"}, {"symbol"}),
    "serves_route": ({"symbol"}, {"entry_point"}),
    "mounts": ({"file", "infrastructure"}, {"file", "infrastructure"}),
    "reads_from": (_FILE_OR_SYMBOL, {"data_store"}),
    "writes_to": (_FILE_OR_SYMBOL, {"data_store"}),
    "connects_to": (_FILE_OR_SYMBOL | {"infrastructure"}, {"data_store", "broker", "infrastructure"}),
    "calls_external": (_FILE_OR_SYMBOL, {"external_service"}),
    "publishes_to": (_FILE_OR_SYMBOL, {"channel"}),
    "consumes_from": (_FILE_OR_SYMBOL, {"channel"}),
    "enqueues": (_FILE_OR_SYMBOL, {"symbol"}),
    "schedules": (_FILE_OR_SYMBOL, {"symbol"}),
    "configured_by": ({"component", "infrastructure"}, {"infrastructure"}),
    "built_from": ({"infrastructure"}, {"infrastructure"}),
}


def validate(bp: RepoBlueprint, repo_folder: Path) -> list[str]:
    """Compare ``bp`` with the artifacts in ``repo_folder``.  Returns the problems found (empty = valid)."""
    issues: list[str] = []

    def bad(msg: str) -> None:
        if len(issues) < MAX_ISSUES:
            issues.append(msg)

    def load(name: str):
        return json.loads((repo_folder / name).read_text(encoding="utf-8"))

    manifest, graph = load(S.MANIFEST), load(S.CALL_GRAPH)
    ingested = {f["path"] for f in manifest.get("files", [])}
    snapshot_paths = ingested | {f["path"] for f in manifest.get("skipped_files", [])}
    symbols = {s["symbol_id"]: s for s in graph.get("symbols", [])}
    usable = {s.name for s in bp.sources if s.status == "ok"}
    findings = {f["id"]: f for fs in load(S.EVIDENCE)["findings"].values() for f in fs} if S.EVIDENCE in usable else {}

    line_counts: dict[str, int | None] = {}

    def lines(path: str) -> int | None:
        if path not in line_counts:
            try:
                line_counts[path] = (repo_folder / "files" / path).read_text(encoding="utf-8", errors="replace").count("\n") + 1
            except OSError:
                line_counts[path] = None                    # listed in the Git tree, but not downloaded
        return line_counts[path]

    # --- snapshot ------------------------------------------------------------
    recorded = S.snapshot_of_manifest(manifest)
    if bp.snapshot != recorded:
        bad("snapshot differs from manifest.json")
    if bp.reproducible and not recorded.pinned:
        bad("claims to be reproducible without a pinned commit")

    # --- evidence -------------------------------------------------------------
    for key, ref in bp.evidence.items():
        if key != ref.id:
            bad(f"evidence {key}: stored under another id")
        if ref.artifact not in usable:
            bad(f"evidence {key}: artifact {ref.artifact} is not a usable source")
        if ref.id.startswith("ev_") and ref.id not in findings:
            bad(f"evidence {key}: no such finding in {S.EVIDENCE}")
        if ref.file is not None:
            if ref.file not in snapshot_paths:
                bad(f"evidence {key}: file {ref.file!r} is not part of the snapshot")
            elif ref.end_line is not None and (n := lines(ref.file)) is not None and ref.end_line > n:
                bad(f"evidence {key}: line {ref.end_line} is beyond the end of {ref.file} ({n})")

    def evidence(owner: str, ids) -> None:
        for i in ids:
            if i is not None and i not in bp.evidence:
                bad(f"{owner}: unknown evidence {i}")

    # --- entities ----------------------------------------------------------------
    known: dict[str, set[str]] = {}
    for kind, items in (("component", bp.components), ("symbol", bp.symbols), ("entry_point", bp.entry_points), ("data_store", bp.data_stores),
                        ("broker", bp.brokers), ("channel", bp.channels), ("external_service", bp.external_services), ("infrastructure", bp.infrastructure)):
        ids = [x.id for x in items]
        known[kind] = set(ids)
        for i, n in Counter(ids).items():
            if n > 1:
                bad(f"{kind} {i}: duplicate id")
    known["file"] = {f.path for f in bp.inventory.files}
    if known["file"] != ingested or len(bp.inventory.files) != len(ingested):
        bad("file inventory differs from manifest.json")

    def component(owner: str, cid: str) -> None:
        if cid not in known["component"]:
            bad(f"{owner}: unknown component {cid}")

    for f in bp.inventory.files:
        component(f"file {f.path}", f.component_id)
    for s in bp.symbols:
        src = symbols.get(s.id)
        if src is None:
            bad(f"symbol {s.id}: not a Phase 1B symbol")
        elif (src["file_path"], src["start_line"], src["end_line"]) != (s.file, s.start_line, s.end_line):
            bad(f"symbol {s.id}: location differs from the call graph")
        if s.end_line < s.start_line or ((n := lines(s.file)) is not None and s.end_line > n):
            bad(f"symbol {s.id}: impossible line range {s.start_line}-{s.end_line}")
        if s.parent is not None and s.parent not in known["symbol"]:
            bad(f"symbol {s.id}: unknown parent {s.parent}")
        component(f"symbol {s.id}", s.component_id)
        evidence(f"symbol {s.id}", s.evidence_ids)
    stopped = Counter(e["caller_symbol"] for e in graph.get("edges", []) if e["status"] == "unresolved")
    for s in bp.symbols:
        if len(s.unresolved_calls) + s.library_calls < stopped[s.id]:
            bad(f"symbol {s.id}: unresolved calls are missing")
    if known["symbol"] != set(symbols):
        bad(f"symbols differ from the call graph ({len(known['symbol'])} vs {len(symbols)})")

    parents = {c.id: c.parent_id for c in bp.components}
    if [c for c in bp.components if c.parent_id is None and c.id != "cmp:."]:
        bad("a component other than the root has no parent")
    for c in bp.components:
        evidence(f"component {c.id}", [*c.evidence_ids, c.responsibility_evidence_id, *(i for t in c.traits for i in t.evidence_ids)])
        seen, cur = set(), c.id
        while cur is not None and cur not in seen:
            seen.add(cur)
            if cur not in parents:
                bad(f"component {c.id}: unknown parent {cur}")
                break
            cur = parents[cur]
        else:
            if cur is not None:
                bad(f"component {c.id}: cyclic parents")
        for p in c.file_paths:
            if p not in ingested:
                bad(f"component {c.id}: file {p!r} is not part of the snapshot")
    for d in bp.inventory.dependencies + bp.inventory.frameworks:
        component(f"{d.name}", d.component_id)
        evidence(f"{d.name}", d.evidence_ids)
    for r in bp.inventory.runtimes:
        component(r["name"], r["component_id"])
        evidence(r["name"], r["evidence_ids"])
    for e in bp.entry_points:
        component(f"entry point {e.id}", e.component_id)
        evidence(f"entry point {e.id}", e.evidence_ids)
        if e.file not in ingested:
            bad(f"entry point {e.id}: file {e.file!r} is not part of the snapshot")
        if e.handler_symbol is not None and e.handler_symbol not in known["symbol"]:
            bad(f"entry point {e.id}: unknown handler {e.handler_symbol}")
        if (e.handler_resolution == "established") != (e.handler_symbol is not None):
            bad(f"entry point {e.id}: handler and handler_resolution disagree")
    for x in bp.data_stores + bp.brokers:
        component(x.id, x.component_id)
        u = x.usage
        evidence(x.id, [*u.declared, *u.initialized, *u.operation, *u.definition])
        if not (u.declared or u.initialized or u.operation or u.definition):
            bad(f"{x.id}: no evidence at all")
        if x.usage_level == "operation" and not u.operation:
            bad(f"{x.id}: claims operations without evidence of one")
    for x in bp.external_services + bp.channels + bp.infrastructure:
        evidence(x.id, x.evidence_ids)
    for x in bp.external_services:
        if x.scope == "external" and not x.host:
            bad(f"{x.id}: external without a known host")
        for sid in x.calling_symbols:
            if sid not in known["symbol"]:
                bad(f"{x.id}: unknown caller {sid}")
    for x in bp.channels:
        for sid in x.producers + x.consumers:
            if sid not in known["symbol"] and sid not in ingested:
                bad(f"{x.id}: unknown participant {sid}")
        if x.name is None and x.link != "unresolved":
            bad(f"{x.id}: a channel without a name cannot link anything")
    for u in bp.unknowns:
        evidence(f"unknown {u.kind}", u.evidence_ids)

    # --- relationships ----------------------------------------------------------------
    def end(rel: str, ref: EntityRef, allowed: set[str]) -> None:
        if ref.kind not in allowed:
            bad(f"{rel}: a {ref.kind} cannot be at this end")
        if ref.id not in known[ref.kind]:
            bad(f"{rel}: unknown {ref.kind} {ref.id}")

    for i, n in Counter(r.id for r in bp.relationships).items():
        if n > 1:
            bad(f"relationship {i}: duplicate id")
    for r in bp.relationships:
        label = f"relationship {r.id} ({r.type})"
        sources, targets = _ENDS[r.type]
        end(label, r.source, sources)
        for t in ([r.target] if r.target else []) + r.candidates:
            end(label, t, targets)
        evidence(label, r.evidence_ids)
        if r.rule not in bp.confidence_rules:
            bad(f"{label}: unknown rule {r.rule}")

    # --- completeness -------------------------------------------------------------------
    c = bp.completeness
    if c.relationships_by_type != dict(sorted(Counter(r.type for r in bp.relationships).items())):
        bad("completeness: relationship counts by type are wrong")
    if sum(c.relationships_by_resolution.values()) != len(bp.relationships):
        bad("completeness: relationship counts by resolution are wrong")
    if c.status == "complete" and (c.reasons or c.missing_artifacts):
        bad("completeness: complete despite reasons against it")
    return issues


def require_valid(bp: RepoBlueprint, repo_folder: Path) -> None:
    """Raise :class:`BlueprintValidationError` unless :func:`validate` finds nothing."""
    issues = validate(bp, repo_folder)
    if issues:
        raise BlueprintValidationError(issues)
