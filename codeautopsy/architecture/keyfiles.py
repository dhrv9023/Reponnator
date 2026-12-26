"""
architecture/keyfiles.py — which files make the application work, and why (deterministic, from the RepoBlueprint only).

A file gets a *role* only when the blueprint holds a fact that says so; every role keeps the evidence ids behind it.
Three things are kept apart and never merged into one number:

role         what the file does:  entry point, routing, API handler, database access, data model, external integration,
             messaging, configuration, infrastructure, "reached from an entry point"
tier         how directly the role makes the application run (1 starts or receives work ... 4 only reached by calls).
             The tier is a fixed table of roles, not a score; it never depends on size or on how many files are connected.
resolution   established (a rule over source or configuration) or inferred, taken from the evidence that backs the role

Roles that need evidence the blueprint does not hold (business logic, application state) are not assigned at all.
Connection counts are shown in the inspector but never used to rank.
"""

from __future__ import annotations

from collections import Counter, defaultdict, deque
from pathlib import Path
from typing import Any, Optional

from architecture.errors import UnknownItemError
from architecture.guide import describe_files
from architecture.support import HELPER_DIRS, Index, clean, strength
from parsing.extractors.redaction import redact_text

#: role id -> (label, tier).  The tier is fixed by what the role means, see the module docstring.
ROLES: dict[str, tuple[str, int]] = {
    "entry": ("Application entry point", 1),
    "routing": ("Routing", 1),
    "api": ("API handler", 1),
    "messaging": ("Messaging and background work", 2),
    "data_access": ("Database access", 2),
    "data_model": ("Data model", 2),
    "integration": ("External integration", 2),
    "config": ("Configuration", 3),
    "infra": ("Infrastructure and deployment", 3),
    "reached": ("Reached from an entry point", 4),
}
TIERS = {1: "Starts the application or receives requests", 2: "Works with data, queues or outside systems", 3: "Configures or deploys it", 4: "Called from an entry point"}
_ENTRY_ROLE = {"application_init": "entry", "main_module": "entry", "ui_mount": "entry", "cli_command": "entry", "worker_task": "messaging", "event_consumer": "messaging", "scheduled_task": "messaging"}
_ENTRY_SAYS = {"application_init": "starts the application", "main_module": "is a script that can be run directly", "ui_mount": "mounts the user interface", "cli_command": "defines a command-line command",
               "worker_task": "defines a queue task", "event_consumer": "handles events", "scheduled_task": "runs on a schedule"}
REACH_DEPTH = 3
MAX_ROWS = 2000


def _res(*refs) -> str:
    """established only if every backing evidence is a rule over source or configuration with strong confidence."""
    return "established" if refs and all(r.confidence >= 0.85 for r in refs) else "inferred"


class Roles:
    """All roles of all files of one blueprint, plus the file-to-file relationships behind the inspector."""

    def __init__(self, ix: Index):
        self.ix = ix
        bp = ix.bp
        self.sym_file = {s.id: s.file for s in bp.symbols}
        self.by_file: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
        self.out: dict[str, Counter] = defaultdict(Counter)     # file -> (other file, type, resolution) -> count
        self.inc: dict[str, Counter] = defaultdict(Counter)
        self.systems: dict[str, set[str]] = defaultdict(set)    # file -> labels of data stores / services it works with
        self._signals()
        self._edges()
        self._reach()

    # -- roles ---------------------------------------------------------------------------------------------------------------------
    def add(self, path: Optional[str], role: str, why: str, evidence_ids: list[str], resolution: Optional[str] = None) -> None:
        ix = self.ix
        if path not in ix.files or ix.files[path].context == "test":
            return
        ids = [e for e in dict.fromkeys(evidence_ids) if e in ix.bp.evidence]
        res = resolution or _res(*(ix.bp.evidence[e] for e in ids))
        slot = self.by_file[path].setdefault(role, {"role": role, "label": ROLES[role][0], "tier": ROLES[role][1], "why": [], "evidence_ids": [], "resolution": res})
        if why and why not in slot["why"] and len(slot["why"]) < 4:
            slot["why"].append(why)
        slot["evidence_ids"] = list(dict.fromkeys([*slot["evidence_ids"], *ids]))[:30]
        if res == "inferred":
            slot["resolution"] = "inferred"

    def _signals(self) -> None:
        ix, bp = self.ix, self.ix.bp
        by_route: dict[str, list] = defaultdict(list)
        for e in bp.entry_points:
            if e.context == "test":
                continue
            if e.type == "http_route":
                if e.verification == "verified":
                    by_route[e.file].append(e)
            else:
                role = _ENTRY_ROLE.get(e.type)
                if role:
                    self.add(e.file, role, f"Line {e.line} {_ENTRY_SAYS.get(e.type, e.type)}", e.evidence_ids, "established" if e.verification == "verified" else "inferred")
        for path, eps in by_route.items():
            shown = ", ".join((e.route.method or "ANY") + " " + (e.route.path or e.name) for e in eps[:2] if e.route)
            self.add(path, "api", f"Handles {len(eps)} HTTP route{'s' if len(eps) != 1 else ''}" + (f" ({shown}{'…' if len(eps) > 2 else ''})" if shown else ""), [i for e in eps for i in e.evidence_ids], "established")
        for r in ix.by_type.get("mounts", []):
            if r.source.kind == "file" and r.target is not None and r.target.kind == "file":
                self.add(r.source.id, "routing", f"Mounts the routes of {r.target.id}", r.evidence_ids, "established" if r.resolution == "established" else "inferred")
        for ds in bp.data_stores:
            label = ds.databases[0] if ds.databases else ds.client
            ops = ", ".join(sorted(ds.operations)) if ds.operations else "operations"
            for ev in ds.usage.operation:
                ref = bp.evidence.get(ev)
                if ref and ref.file:
                    self.add(ref.file, "data_access", f"{ops} on {label}", [ev]); self.systems[ref.file].add(label)
            for ev in ds.usage.initialized:
                ref = bp.evidence.get(ev)
                if ref and ref.file:
                    self.add(ref.file, "data_access", f"Opens the {label} connection", [ev]); self.systems[ref.file].add(label)
            for ev in ds.usage.definition:
                ref = bp.evidence.get(ev)
                if ref and ref.file:
                    self.add(ref.file, "data_model", f"Defines models or tables used with {ds.client}", [ev])
        for sv in bp.external_services:
            if sv.scope == "internal":
                continue
            label = sv.known_service or sv.host or sv.name
            for sid in sv.calling_symbols:
                f = self.sym_file.get(sid)
                self.add(f, "integration", f"Sends requests to {label}" if sv.scope == "external" else "Sends requests to a destination the code does not name", sv.evidence_ids)
                if f and sv.scope == "external":
                    self.systems[f].add(label)
        for b in bp.brokers:
            for ev in (*b.usage.operation, *b.usage.initialized):
                ref = bp.evidence.get(ev)
                if ref and ref.file:
                    self.add(ref.file, "messaging", f"Uses {b.client}" + (f" ({', '.join(b.systems)})" if b.systems else ""), [ev]); self.systems[ref.file].add(b.client)
        for ch in bp.channels:
            for side, verb in ((ch.producers, "Publishes to"), (ch.consumers, "Consumes from")):
                for x in side:
                    self.add(self.sym_file.get(x, x), "messaging", f"{verb} {ch.name or 'a channel the code does not name'}", ch.evidence_ids)
        for i in bp.infrastructure:
            self.add(i.file, "infra", f"Configures {i.kind.replace('_', ' ')} {clean(i.name, 60)}" + (f" ({i.technology})" if i.technology else "") + "; configured, not observed running", i.evidence_ids, "established")
        manifests: dict[str, list[str]] = defaultdict(list)
        for d in bp.inventory.dependencies:
            for ev in d.evidence_ids:
                ref = bp.evidence.get(ev)
                if ref and ref.file and ref.provenance == "manifest":
                    manifests[ref.file].append(ev)
        for path, evs in manifests.items():
            if path in ix.files and ix.files[path].context != "test":
                self.add(path, "config", f"Declares {len(set(evs))} package dependenc{'y' if len(set(evs)) == 1 else 'ies'}", evs[:30], "established")

    # -- file-to-file relationships ---------------------------------------------------------------------------------------------
    def _edges(self) -> None:
        ix = self.ix
        for t in ("imports", "calls", "inherits", "mounts"):
            for r in ix.by_type.get(t, []):
                if r.target is None:
                    continue
                a, b = ix.file_of(r.source), ix.file_of(r.target)
                if a and b and a != b and a in ix.files and b in ix.files:
                    res = "established" if r.resolution == "established" else "inferred"
                    self.out[a][(b, t, res)] += 1
                    self.inc[b][(a, t, res)] += 1

    def _reach(self) -> None:
        """Files called (through established `calls` only, at most REACH_DEPTH steps) from the handler of an application entry point."""
        ix = self.ix
        calls: dict[str, list] = defaultdict(list)
        for r in ix.by_type.get("calls", []):
            if r.target is not None and r.resolution == "established" and r.source.kind == "symbol" and r.target.kind == "symbol":
                calls[r.source.id].append(r)
        seen: dict[str, tuple[int, str, list[str]]] = {}
        for e in ix.bp.entry_points:
            if e.context == "test" or not e.handler_symbol or e.handler_resolution != "established" or (e.type == "http_route" and e.verification != "verified"):
                continue
            queue, depth = deque([(e.handler_symbol, 0)]), {e.handler_symbol: 0}
            while queue:
                s, d = queue.popleft()
                if d >= REACH_DEPTH:
                    continue
                for r in calls.get(s, []):
                    t = r.target.id
                    if t in depth or t not in self.sym_file:
                        continue
                    depth[t] = d + 1
                    queue.append((t, d + 1))
                    f = self.sym_file[t]
                    if f != e.file and (f not in seen or seen[f][0] > d + 1):
                        seen[f] = (d + 1, e.file, r.evidence_ids)
        for f, (d, via, evs) in seen.items():
            if f in ix.files and ix.files[f].context == "application":
                self.add(f, "reached", f"Called from {via}, {d} call step{'s' if d != 1 else ''} away (established calls only)", evs, "established")


def _roles(ix: Index) -> Roles:
    if "roles" not in ix.memo:
        ix.memo["roles"] = Roles(ix)
    return ix.memo["roles"]                     # type: ignore[return-value]


def rows(ix: Index) -> list[dict[str, Any]]:
    """Every file with at least one role, most direct role first.  Order: tier, number of evidenced roles, path."""
    if "rows" in ix.memo:
        return ix.memo["rows"]                  # type: ignore[return-value]
    rl = _roles(ix)
    described = describe_files(ix)
    out = []
    for path, roles in rl.by_file.items():
        f = ix.files[path]
        rs = sorted(roles.values(), key=lambda r: (r["tier"], r["role"]))
        tier = rs[0]["tier"]
        comp = ix.components[f.component_id]
        res = "established" if any(r["resolution"] == "established" for r in rs) else "inferred"
        conf = max((ix.bp.evidence[e].confidence for r in rs for e in r["evidence_ids"][:1]), default=0.0)
        out.append({
            "path": path, "language": f.language, "component": comp.name, "component_id": comp.id, "kind": f.kind,
            "tier": tier, "tier_label": TIERS[tier], "is_script": bool(HELPER_DIRS.search(path)), "resolution": res, "strength": strength(conf, res),
            "what": clean(described.get(path, {}).get("what") or "Configuration or manifest file; the analysis reads no code from it.", 300),
            "why": clean(" ".join(rs[0]["why"][:1]), 220),
            "roles": [{"role": r["role"], "label": r["label"], "why": [clean(w, 220) for w in r["why"]], "resolution": r["resolution"], "evidence_ids": r["evidence_ids"][:12], "evidence_total": len(r["evidence_ids"])} for r in rs],
            "symbols": described.get(path, {}).get("symbols", 0), "link": ix.link(path).model_dump(),
        })
    # order: tier, then application code before helper scripts, then more evidenced roles, then path.  No size, no connection counts.
    out.sort(key=lambda r: (r["tier"], r["is_script"], -len(r["roles"]), r["path"]))
    ix.memo["rows"] = out
    return out


def unroled(ix: Index) -> list[dict[str, Any]]:
    """Application source files with no evidenced role.  Listed only on request: 'no role' is not 'unimportant', it means the analysis holds no evidence either way."""
    if "unroled" in ix.memo:
        return ix.memo["unroled"]               # type: ignore[return-value]
    described, have = describe_files(ix), set(_roles(ix).by_file)
    out = []
    for path, f in ix.files.items():
        if f.kind == "source" and f.context == "application" and path not in have:
            d = described.get(path, {})
            comp = ix.components[f.component_id]
            out.append({"path": path, "language": f.language, "component": comp.name, "component_id": comp.id, "kind": f.kind, "tier": 5, "tier_label": "No role established", "is_script": bool(HELPER_DIRS.search(path)),
                        "resolution": "established", "strength": "Defined symbols read from the file", "what": clean(d.get("what", "No functions, classes or entry points were read from this file."), 300),
                        "why": "No entry point, route, data access, integration or other role is evidenced for this file.", "roles": [], "symbols": d.get("symbols", 0), "link": ix.link(path).model_dump()})
    out.sort(key=lambda r: (r["is_script"], -r["symbols"], r["path"]))
    ix.memo["unroled"] = out
    return out


def test_rows(ix: Index) -> list[dict[str, Any]]:
    """Test files, listed only on request.  They get no role: a test is evidence about behaviour, not part of how the application runs."""
    if "tests" in ix.memo:
        return ix.memo["tests"]                 # type: ignore[return-value]
    described = describe_files(ix)
    out = []
    for path, f in sorted(ix.files.items()):
        if f.context == "test" and f.kind == "source":
            comp = ix.components[f.component_id]
            out.append({"path": path, "language": f.language, "component": comp.name, "component_id": comp.id, "kind": f.kind, "tier": 6, "tier_label": "Tests", "is_script": False, "resolution": "established",
                        "strength": "Defined symbols read from the file", "what": clean(described.get(path, {}).get("what", "No functions, classes or entry points were read from this file."), 300),
                        "why": "A test file. Tests are listed for navigation; they are not ranked.", "roles": [], "symbols": described.get(path, {}).get("symbols", 0), "link": ix.link(path).model_dump()})
    ix.memo["tests"] = out
    return out


def key_files(ix: Index, q: str = "", role: str = "", sort: str = "importance", offset: int = 0, limit: int = 60, everything: bool = False, tests: bool = False) -> dict[str, Any]:
    """Page of the file index.  ``facets`` always count the whole set, so the role filter shows what each choice would give."""
    allrows = rows(ix)
    facets = Counter(r["role"] for row in allrows for r in row["roles"])
    sel = [*allrows, *unroled(ix)] if everything else allrows
    if tests:
        sel = [*sel, *test_rows(ix)]
    if role:
        sel = [r for r in sel if any(x["role"] == role for x in r["roles"])]
    needle = q.strip().lower()
    if needle:
        sel = [r for r in sel if needle in r["path"].lower() or needle in r["what"].lower() or any(needle in w.lower() for x in r["roles"] for w in x["why"])]
    if sort == "path":
        sel = sorted(sel, key=lambda r: r["path"])
    elif sort == "role":
        sel = sorted(sel, key=lambda r: (r["roles"][0]["label"] if r["roles"] else "~", r["path"]))
    return {"total": len(allrows), "matched": len(sel), "without_role": len(unroled(ix)), "offset": offset, "files": sel[offset: offset + limit],
            "facets": [{"role": k, "label": ROLES[k][0], "tier": ROLES[k][1], "count": facets[k]} for k in ROLES if facets[k]], "tiers": TIERS, "test_files": len(test_rows(ix)),
            "not_assigned": "Business logic and application state are not assigned as roles: the analysis holds no evidence that identifies them. Files are never ranked by size or by how many other files they touch."}


def file_detail(ix: Index, folder: Path, path: str) -> dict[str, Any]:
    """The inspector of one file: why it matters, symbols, source excerpt, neighbours, evidence.  Only blueprint paths can be asked for."""
    if path not in ix.files:
        raise UnknownItemError(f"there is no file {clean(path, 80)!r} in this analysis")
    rl = _roles(ix)
    row = next((r for r in (*rows(ix), *unroled(ix), *test_rows(ix)) if r["path"] == path), None)
    f = ix.files[path]
    syms = sorted((s for s in ix.bp.symbols if s.file == path), key=lambda s: (s.start_line, s.id))
    top = [s for s in syms if s.parent is None][:30]

    def neighbours(counter: Counter) -> list[dict[str, Any]]:
        agg: dict[str, dict[str, Any]] = {}
        for (other, typ, res), n in counter.items():
            a = agg.setdefault(other, {"path": other, "types": {}, "established": 0, "inferred": 0})
            a["types"][typ] = a["types"].get(typ, 0) + n
            a[res] += n
        return sorted(agg.values(), key=lambda a: (-(a["established"] + a["inferred"]), a["path"]))[:12]

    evs = list(dict.fromkeys(e for r in (row["roles"] if row else []) for e in r["evidence_ids"]))[:12]
    anchor = next((ix.bp.evidence[e].start_line for e in evs if ix.bp.evidence[e].file == path and ix.bp.evidence[e].start_line), None) or (top[0].start_line if top else 1)
    outgoing, incoming = neighbours(rl.out.get(path, Counter())), neighbours(rl.inc.get(path, Counter()))
    return {
        "path": path, "language": f.language, "context": f.context, "kind": f.kind, "link": ix.link(path).model_dump(), "row": row,
        "symbols": [{"name": clean(s.qualified_name, 80), "kind": s.kind, "source": ix.link(path, s.start_line, s.end_line).model_dump()} for s in top], "symbols_total": len(syms),
        "excerpt": _excerpt(ix, folder, path, anchor), "outgoing": outgoing, "incoming": incoming, "systems": sorted(rl.systems.get(path, set()))[:10],
        "related": list(dict.fromkeys(a["path"] for a in [*outgoing, *incoming]))[:8],
        "evidence": [ix.evidence(e).model_dump() for e in evs], "not_a_role": "The number of neighbours is shown for orientation; it is not used to decide which files are listed or how they are ordered.",
    }


def _excerpt(ix: Index, folder: Path, path: str, anchor: int, window: int = 40) -> Optional[dict[str, Any]]:
    root = (folder / "files").resolve()
    target = (root / path).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        return None
    lines = target.read_text(encoding="utf-8", errors="replace").split("\n")
    first = max(1, anchor - 3)
    last = min(len(lines), first + window - 1)
    return {"first_line": first, "lines": redact_text("\n".join(x[:400] for x in lines[first - 1:last])).split("\n"), "total_lines": len(lines), "truncated": last < len(lines)}
