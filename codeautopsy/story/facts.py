"""
story/facts.py — the fact sheet: everything a story may say, built without a model (Phase 5).

Input: the validated RepoBlueprint (through architecture.Index) and the ingested files.  Output: numbered facts, each a
sentence written by this code, each resting on references that were checked here:

* ``ev_``/``be_`` — blueprint evidence; its file must be ingested and its lines must exist in that file.
* ``doc_``        — a README or manifest passage: file, line range, the redacted text and the sha256 of the exact lines.
                    story/validate.py re-reads the file and refuses the reference if the lines changed.
* ``an_``         — an analysis total from the blueprint (call resolution counts, file inventory, finding counts).

Facts have a ``kind``:

* ``documented``  — what a README or manifest says.  Never evidence that the code does it.
* ``observed``    — what static analysis found in code or configuration.  ``basis`` = ``inferred`` when it rests on an
                    inferred link (a module-level instance, a request matched to a route).
* ``discrepancy`` — a documented technology that the code does not show (or only declares).  Computed, not judged.
* ``gap``         — what the analysis could not establish.

The same blueprint always gives the same facts in the same order with the same ids.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, deque
from pathlib import Path
from typing import Iterable, Optional

from architecture.flow_view import _HOPS, _SINKS, REACH_LIMIT, label_of
from architecture.support import Index
from parsing.extractors.redaction import redact_text
from story import tech
from story.context_builder import _BADGE_ONLY_LINE, _BOILERPLATE_HEADING, _is_install_fence
from story.schema import FACTS_VERSION, Fact, FactSheet, Reference, ViewRef

README_NAMES = ("readme.md", "readme.markdown", "readme.rst", "readme.txt", "readme")
MAX_QUOTE = 420                 # characters of one documented passage
MAX_EVIDENCE_PER_FACT = 6       # references kept per fact (the first ones in id order; the rest are counted in the text)

_REASONS = {
    "receiver_type_unknown": "the type of the object is not known statically",
    "external_import": "the call goes into an imported library",
    "no_definition_in_repo": "no definition of the name exists in the repository",
    "dynamic_call": "the callee is computed at run time",
    "method_not_found": "the class has no such method in the repository",
    "ambiguous_name": "several definitions fit the name",
    "import_unresolved": "the import could not be followed",
    "class_without_init": "a class without a constructor",
    "unique_definition_not_linked": "a unique definition exists but nothing links it",
    "name_only": "the call was matched by name only and was not accepted",
}


def _where(ix: Index, cid: str) -> str:
    c = ix.components.get(cid)
    return "the repository root" if c is None or c.path == "." else c.path


def _client(name: str) -> str:
    return name if name.lower().endswith("client") else f"{name} client"


def _plural(n: int, word: str, many: Optional[str] = None) -> str:
    return f"{n} {word if n == 1 else (many or word + 's')}"


def _join(items: list[str], limit: int = 6) -> str:
    items = list(items)
    if len(items) > limit:
        return ", ".join(items[:limit]) + f" and {len(items) - limit} more"
    return ", ".join(items[:-1]) + (" and " if len(items) > 1 else "") + items[-1] if items else ""


class _Sheet:
    def __init__(self, folder: Path, ix: Index):
        self.folder, self.ix, self.bp = folder, ix, ix.bp
        self.refs: dict[str, Reference] = {}
        self.facts: list[Fact] = []
        self._lines: dict[str, Optional[list[str]]] = {}
        self._sat = None

    # --- references --------------------------------------------------------------------------------------------------------
    def lines(self, path: str) -> Optional[list[str]]:
        if path not in self._lines:
            p = self.folder / "files" / path
            try:
                ok = p.resolve().is_relative_to((self.folder / "files").resolve()) and path in self.ix.files
                self._lines[path] = p.read_text(encoding="utf-8", errors="replace").splitlines() if ok else None
            except OSError:
                self._lines[path] = None
        return self._lines[path]

    def ev(self, eid: str) -> Optional[str]:
        """A blueprint evidence reference, if its file and lines can be shown."""
        if eid in self.refs:
            return eid
        ref = self.bp.evidence.get(eid)
        if ref is None:
            return None
        if ref.file:
            lines = self.lines(ref.file)
            if lines is None and self.ix.files.get(ref.file) is None:
                return None
            if lines is not None and ref.start_line and (ref.end_line or ref.start_line) > max(len(lines), 1):
                return None
        rule = self.bp.confidence_rules.get(ref.rule) or {}
        link = self.ix.link(ref.file, ref.start_line, ref.end_line).url if ref.file else None
        self.refs[eid] = Reference(id=eid, kind="evidence", label=(rule.get("meaning") or ref.rule.replace("_", " "))[:160], file=ref.file, start_line=ref.start_line,
                                   end_line=ref.end_line, rule=ref.rule, provenance=ref.provenance, confidence=ref.confidence, source_url=link)
        return eid

    def evs(self, ids: Iterable[str], limit: int = MAX_EVIDENCE_PER_FACT) -> list[str]:
        out: list[str] = []
        for i in sorted(dict.fromkeys(ids)):
            if len(out) >= limit:
                break
            if (r := self.ev(i)) is not None:
                out.append(r)
        return out

    def doc(self, path: str, start: int, end: int) -> Optional[str]:
        lines = self.lines(path)
        if lines is None or start < 1 or end > len(lines) or end < start:
            return None
        raw = "\n".join(lines[start - 1:end])
        sha = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        rid = "doc_" + hashlib.sha256(f"{path}:{start}:{end}:{sha}".encode()).hexdigest()[:16]
        quote = redact_text(re.sub(r"\s+", " ", re.sub(r"\*\*|__|`", "", raw)).strip())
        if len(quote) > MAX_QUOTE:
            quote = quote[:MAX_QUOTE].rsplit(" ", 1)[0] + " …"
        self.refs[rid] = Reference(id=rid, kind="doc", label=f"{path} lines {start}-{end}" if end != start else f"{path} line {start}", file=path, start_line=start, end_line=end,
                                   quote=quote, quote_sha=sha, source_url=self.ix.link(path, start, end).url)
        return rid

    def an(self, key: str, label: str, detail: dict) -> str:
        rid = f"an_{key}"
        self.refs[rid] = Reference(id=rid, kind="analysis", label=label, quote=json.dumps(detail, sort_keys=True, default=str)[:1200])
        return rid

    # --- places in the architecture views ------------------------------------------------------------------------------------
    def cmp_ref(self, cid: str, label: str) -> ViewRef:
        return ViewRef(view="components", node=cid, expanded=self.ix.chain(cid)[:-1] if cid in self.ix.components else [], label=label)

    def edge_ref(self, src: str, dst: str) -> ViewRef:
        """The inferred request relationship between two components; the source component if the view does not draw it."""
        from architecture import build_view

        expanded = list(dict.fromkeys([*self.ix.chain(src)[:-1], *self.ix.chain(dst)[:-1]]))
        view = build_view(self.ix, "components", expanded or None)
        edge = next((e for e in view.edges if "calls_api" in e.types and (e.source, e.target) == (src, dst)), None)
        if edge is None:
            return self.cmp_ref(src, self.ix.components[src].path)
        return ViewRef(view="components", edge=edge.id, expanded=expanded, label=f"{self.ix.components[src].path} → {self.ix.components[dst].path}")

    def ctx_ref(self, eid: str, label: str) -> ViewRef:
        if self._sat is None:
            from architecture.support import SATELLITE_LIMIT, Canvas, Satellites
            self._sat = Satellites(Canvas(self.ix), {f"all:{k}" for k in Satellites.KINDS}), SATELLITE_LIMIT
        sat, limit = self._sat
        if eid not in sat.kind_of:
            return ViewRef(view="context", label=label)
        kind = sat.kind_of[eid]
        return ViewRef(view="context", node=sat.place(eid), expanded=[f"all:{kind}"] if len(sat.members[kind]) > limit else [], label=label)

    # --- facts -------------------------------------------------------------------------------------------------------------
    def add(self, kind: str, topic: str, sections: list[str], text: str, refs: list[Optional[str]], terms: Iterable[str] = (), entities: Iterable[str] = (),
            views: Iterable[ViewRef] = (), basis: str = "established", counts: Optional[dict] = None, names: Optional[dict] = None) -> Optional[str]:
        refs = [r for r in dict.fromkeys(refs) if r]
        if not refs:
            return None
        fid = f"F{len(self.facts) + 1:02d}"
        if text.startswith("the "):
            text = "T" + text[1:]
        found_terms = tech.mentions(text) | set(terms)
        self.facts.append(Fact(id=fid, kind=kind, basis=basis if kind == "observed" else "none" if kind == "gap" else "established", topic=topic, sections=sections,
                               text=redact_text(text), terms=sorted(found_terms), references=refs, entities=list(dict.fromkeys(entities)), views=list(views),
                               counts=dict(counts or {}), names={k: list(v) for k, v in (names or {}).items()}))
        return fid


# =================================================================================================================================
# README passages
# =================================================================================================================================

def readme_files(ix: Index) -> list[str]:
    found = [f.path for f in ix.bp.inventory.files if Path(f.path).name.lower() in README_NAMES]
    return sorted(found, key=lambda p: (p.count("/"), README_NAMES.index(Path(p).name.lower()), p))


def readme_blocks(lines: list[str]) -> list[tuple[str, int, int]]:
    """``(kind, start, end)`` with 1-based lines: ``heading``, ``prose`` or ``code``.  Boilerplate, badges, HTML and install
    commands are left out; what is left keeps its exact line numbers."""
    out: list[tuple[str, int, int]] = []
    skip_level, fence_start, fence_lang = 0, 0, ""
    para: Optional[int] = None

    def close(i: int) -> None:
        nonlocal para
        if para is not None:
            out.append(("prose", para, i))
            para = None

    for n, line in enumerate(lines, 1):
        s = line.strip()
        if s.startswith("```") or s.startswith("~~~"):
            if not fence_start:
                close(n - 1)
                fence_start, fence_lang = n, s[3:].strip()
            else:
                body = "\n".join(lines[fence_start:n - 1])
                if not skip_level and not _is_install_fence(fence_lang, body) and body.strip():
                    out.append(("code", fence_start + 1, n - 1))
                fence_start = 0
            continue
        if fence_start:
            continue
        h = re.match(r"^(#{1,6})\s+(.*)", s)
        if h:
            close(n - 1)
            level, title = len(h.group(1)), re.sub(r"[^a-z ]", "", h.group(2).lower()).strip()
            if skip_level and level > skip_level:
                continue
            skip_level = level if _BOILERPLATE_HEADING.match(title) else 0
            if not skip_level and re.search(r"\w", h.group(2)):
                out.append(("heading", n, n))
            continue
        if skip_level:
            continue
        if not s or s.startswith("|") or re.fullmatch(r"[-*_=\s]{3,}", s) or _BADGE_ONLY_LINE.match(line) or re.fullmatch(r"</?[a-zA-Z][^>]*>.*", s) and not re.search(r"[a-z]{3,}\s+[a-z]{3,}", re.sub(r"<[^>]+>", "", s)):
            close(n - 1)
            continue
        if para is None:
            para = n
    close(len(lines))
    return out


# =================================================================================================================================
# Request reach (the flow view's graph, split by resolution)
# =================================================================================================================================

class _Reach:
    def __init__(self, ix: Index):
        self.ix = ix
        self.hops: dict[str, list] = {}
        self.sinks: dict[str, list] = {}
        for t in _HOPS:
            for r in ix.by_type[t]:
                if r.target is not None:
                    self.hops.setdefault(r.source.id, []).append(r)
        for t in _SINKS:
            for r in ix.by_type[t]:
                if r.target is not None:
                    self.sinks.setdefault(r.source.id, []).append(r)

    def run(self, start: str, allow: set[str]) -> tuple[list[str], dict[str, list[str]]]:
        """Symbols reached through relationships of the allowed resolutions, and the systems they reach -> evidence."""
        seen, queue = {start: None}, deque([start])
        while queue and len(seen) < REACH_LIMIT:
            for r in self.hops.get(queue.popleft(), []):
                if r.resolution in allow and r.target.id not in seen:
                    seen[r.target.id] = None
                    queue.append(r.target.id)
        systems: dict[str, list[str]] = {}
        for s in seen:
            for r in self.sinks.get(s, []):
                if r.resolution in allow:
                    systems.setdefault(r.target.id, []).extend(r.evidence_ids)
        return list(seen), systems


# =================================================================================================================================
# The sheet
# =================================================================================================================================

def build_fact_sheet(folder: Path, ix: Index, api_matching=None) -> FactSheet:
    """All facts for one analysed repository.  ``api_matching`` is architecture.api_links.match(ix) (computed if None)."""
    from architecture import api_links

    s = _Sheet(folder, ix)
    bp = ix.bp
    snap = bp.snapshot
    repo = f"{snap.owner}/{snap.name}"
    comp = bp.completeness
    app_entries = [e for e in bp.entry_points if e.context == "application"]

    # ---------------------------------------------------------------- 01 mission: what the project says it is ---------------
    readmes = readme_files(ix)
    documented_text: list[tuple[str, str, int]] = []         # (ref, text, line) of every kept README line, for technology mentions
    if readmes:
        path = readmes[0]
        lines = s.lines(path) or []
        blocks = readme_blocks(lines)
        heading = next(((a, b) for k, a, b in blocks if k == "heading"), None)
        prose = [(a, b) for k, a, b in blocks if k == "prose"][:3]
        if heading:
            r = s.doc(path, *heading)
            s.add("documented", "mission.readme_title", ["mission"], f'The README ({path}) is titled "{s.refs[r].quote.lstrip("# ").strip()}".', [r])
        for i, (a, b) in enumerate(prose):
            r = s.doc(path, a, b)
            s.add("documented", "mission.readme", ["mission", "verdict"] if i == 0 else ["mission"], f'{s.refs[r].label} says: "{s.refs[r].quote}"', [r])
        for path2 in readmes[:3]:
            for k, a, b in readme_blocks(s.lines(path2) or []):
                for n in range(a, b + 1):
                    text = (s.lines(path2) or [""])[n - 1]
                    if tech.mentions(text):
                        documented_text.append((path2, text, n))
    else:
        s.add("gap", "mission.no_readme", ["mission", "weak_points"], "No README file was among the ingested files, so the project's own description of its purpose is not available.",
              [s.an("files", "Ingested file inventory", comp.files)])

    for f in bp.inventory.files:                              # manifest descriptions (package.json, pyproject.toml)
        name = Path(f.path).name.lower()
        if name not in ("package.json", "pyproject.toml", "setup.cfg") or f.path.count("/") > 1:
            continue
        lines = s.lines(f.path) or []
        for n, line in enumerate(lines, 1):
            m = re.match(r'^\s*"?description"?\s*[:=]\s*"(.{12,300})"\s*,?\s*$', line)
            if m:
                r = s.doc(f.path, n, n)
                s.add("documented", "mission.manifest", ["mission"], f'{f.path} describes the package as "{redact_text(m.group(1))}".', [r])
                break

    for c in sorted((c for c in bp.components if c.responsibility and c.responsibility_evidence_id), key=lambda c: (c.path.count("/"), c.path))[:4]:
        r = s.ev(c.responsibility_evidence_id)
        s.add("documented", "mission.docstring", ["mission", "characters"], f'The docstring of {c.path} says: "{c.responsibility[:300]}"', [r], terms=[c.name], entities=[c.id],
              views=[s.cmp_ref(c.id, c.path)])

    # ---------------------------------------------------------------- 02 blueprint: parts and languages ---------------------
    langs = sorted(bp.inventory.languages.items(), key=lambda kv: (-kv[1], kv[0]))
    if langs:
        s.add("observed", "blueprint.languages", ["blueprint"], f"The analysis ingested {comp.files.get('source', sum(v for _, v in langs))} source files: " + _join([f"{n} {l}" for l, n in langs]) + ".",
              [s.an("inventory", "Ingested files by language", {"languages": dict(langs), "files": comp.files})], terms=[l for l, _ in langs],
              counts={"files_total": int(comp.files.get('source', sum(v for _, v in langs))), **{f"lang:{l}": int(n) for l, n in langs}})
    roots = [c for c in bp.components if c.boundary in ("project",) or (c.parent_id and ix.components[c.parent_id].boundary == "repository_root" and c.boundary != "directory")]
    if not roots:
        roots = [c for c in bp.components if c.parent_id is None]
    for c in sorted(roots, key=lambda c: c.path)[:8]:
        traits = [t.name.replace("_", " ") for t in c.traits]
        kids = [ix.components[k].path for k in ix.children.get(c.id, [])]
        text = f"Component {c.path} is classified as {c.type.replace('_', ' ')}" + (f", with traits: {', '.join(traits)}" if traits else "") + \
               f"; it holds {_plural(c.symbol_count, 'function or class', 'functions and classes')} directly" + (f" and contains {_plural(len(kids), 'sub-component')}" if kids else "") + "."
        s.add("observed", "blueprint.component", ["blueprint", "characters"], text, s.evs([*c.evidence_ids, *[e for t in c.traits for e in t.evidence_ids]]), terms=[c.name, c.path], entities=[c.id],
              views=[s.cmp_ref(c.id, c.path)])
    for fw in sorted(bp.inventory.frameworks, key=lambda f: (tech.LEVELS.index(f.usage_level) if f.usage_level in tech.LEVELS else 0, f.name), reverse=True)[:8]:
        where = ix.components.get(fw.component_id)
        level = {"declared": "is declared as a dependency but not imported in code", "imported": "is imported", "initialized": "is initialized", "operation": "is used in code (calls observed)"}.get(fw.usage_level, f"has usage level {fw.usage_level}")
        s.add("observed", "blueprint.framework", ["blueprint", "choices"], f"Framework {fw.name} ({fw.kind.replace('_', ' ')}) {level} in {_where(ix, fw.component_id)}.", s.evs(fw.evidence_ids), terms=[fw.name],
              entities=[fw.component_id], views=[s.cmp_ref(fw.component_id, where.path if where else fw.component_id)])

    matching = api_matching if api_matching is not None else api_links.match(ix)
    if matching.links:
        pairs = Counter((ix.files[l.source_file].component_id if l.source_file in ix.files else "?", ix.entries[l.entry].component_id) for l in matching.links)
        for (src, dst), n in sorted(pairs.items()):
            a, b = ix.components.get(src), ix.components.get(dst)
            refs = s.evs([e for l in matching.links if (ix.files.get(l.source_file) and ix.files[l.source_file].component_id, ix.entries[l.entry].component_id) == (src, dst) for e in l.evidence], limit=8)
            s.add("observed", "blueprint.api_links", ["blueprint", "journey"], f"{_plural(n, 'HTTP request')} in {_where(ix, src)} {'matches exactly one route' if n == 1 else 'match exactly one route each'} in {_where(ix, dst)} by method and path. "
                  "This link is inferred: the code names an address but cannot show which server answers there.", refs, basis="inferred", entities=[src, dst],
                  views=[s.edge_ref(src, dst)] if a and b and src != dst else [ViewRef(view="context", node=None, label="Context view")])
    if matching.ambiguous or matching.unmatched:
        ids = [r for r, _ in matching.ambiguous] + list(matching.unmatched)
        s.add("gap", "blueprint.api_unlinked", ["journey", "weak_points"], f"{_plural(len(matching.ambiguous), 'internal HTTP request')} fit several routes and {_plural(len(matching.unmatched), 'request')} fit none; they are not linked to any route.",
              s.evs(ids))

    # ---------------------------------------------------------------- 03 journey: entry points and reach ---------------------
    by_type = Counter((e.type, e.verification) for e in app_entries)
    if app_entries:
        parts = [f"{n} {t.replace('_', ' ')}{'' if v == 'verified' else ' candidate'}{'s' if n != 1 else ''}" for (t, v), n in sorted(by_type.items())]
        note = " Candidates were found by pattern and not confirmed by a framework registration." if any(v == "candidate" for _, v in by_type) else ""
        s.add("observed", "journey.entries", ["journey", "blueprint"], f"Entry points in application code: {_join(parts, 8)}.{note}",
              s.evs([i for e in app_entries for i in e.evidence_ids[:1]], limit=8), views=[ViewRef(view="flow", label="Request flow")])
    routes = sorted((e for e in app_entries if e.type == "http_route" and e.verification == "verified"), key=lambda e: (label_of(e), e.id))
    reach = _Reach(ix)
    if routes:
        est, inf, none = [], [], []
        stops: Counter = Counter()
        unresolved_total = 0
        for e in routes:
            start = e.handler_symbol or e.file
            _, sys_e = reach.run(start, {"established"})
            seen_i, sys_i = reach.run(start, {"established", "inferred"})
            (est if sys_e else inf if sys_i else none).append((e, sys_e or sys_i))
            if not sys_i:
                for sid in seen_i:
                    sym = ix.symbols.get(sid)
                    if sym:
                        unresolved_total += len(sym.unresolved_calls)
                        stops.update(u.reason for u in sym.unresolved_calls)
        an = s.an("route_reach", "Reach of every verified HTTP route in the static call graph", {"routes": len(routes), "established": [label_of(e) for e, _ in est], "inferred_only": [label_of(e) for e, _ in inf],
                                                                                                    "none": [label_of(e) for e, _ in none]})
        s.add("observed", "journey.coverage", ["journey", "verdict"],
              f"Of {_plural(len(routes), 'verified HTTP route')}, {len(est)} reach a data store, queue or outside service through established calls only, {len(inf)} more reach one only through at least one inferred call, "
              f"and {len(none)} reach none in the static call graph.", [an, *s.evs([e.evidence_ids[0] for e in routes], limit=4)], views=[ViewRef(view="flow", label="Request flow")],
              counts={"routes_total": len(routes), "routes_established": len(est), "routes_inferred": len(inf), "routes_none": len(none), "routes_established_or_inferred": len(est) + len(inf)})
        if none and not unresolved_total:
            s.add("gap", "journey.stops", ["journey", "weak_points"],
                  ("The route that reaches no system" if len(none) == 1 else f"The {len(none)} routes that reach no system") + (" calls" if len(none) == 1 else " call") + " no data store, queue or outside service in the static call graph, and the functions reached hold no unresolved call. "
                  "File access and code the analysis does not model are not covered.", [an], views=[ViewRef(view="flow", label="Request flow")])
        elif none:
            top = ", ".join(f"{_REASONS.get(r, r.replace('_', ' '))} ({n})" for r, n in stops.most_common(3))
            s.add("gap", "journey.stops", ["journey", "weak_points"],
                  (f"For the route that reaches no system, tracing stops: the functions it reaches hold " if len(none) == 1 else f"For the {len(none)} routes that reach no system, tracing stops: the functions they reach hold ") +
                  _plural(unresolved_total, 'unresolved call') + (f"; most often because {top}." if top else ".") +
                  (" That route may still read or write files or call code the analysis cannot follow." if len(none) == 1 else " Those routes may still read or write files or call code the analysis cannot follow."),
                  [an], views=[ViewRef(view="flow", label="Request flow")])
        for e, systems in sorted(est, key=lambda t: (-len(t[1]), label_of(t[0])))[:3]:
            names = [_entity_name(ix, t) for t in sorted(systems)]
            s.add("observed", "journey.example", ["journey"], f"Route {label_of(e)} ({e.file}) reaches {_join(names)} through established calls.", s.evs([*e.evidence_ids[:1], *[i for t in sorted(systems) for i in systems[t][:1]]]),
                  terms=names, entities=[e.id, *systems], views=[ViewRef(view="flow", entry=e.id, node=f"entry:{e.id}", label=label_of(e))])
        for e, systems in sorted(inf, key=lambda t: (-len(t[1]), label_of(t[0])))[:2]:
            names = [_entity_name(ix, t) for t in sorted(systems)]
            s.add("observed", "journey.example", ["journey"], f"Route {label_of(e)} ({e.file}) reaches {_join(names)} only through at least one inferred call.", s.evs([*e.evidence_ids[:1], *[i for t in sorted(systems) for i in systems[t][:1]]]),
                  terms=names, entities=[e.id, *systems], views=[ViewRef(view="flow", entry=e.id, node=f"entry:{e.id}", label=label_of(e))], basis="inferred")
    else:                                   # also a repository with no entry points at all: say so
        s.add("gap", "journey.no_routes", ["journey"], "No verified HTTP route was found in application code, so no request journey can be traced from an HTTP endpoint.",
              [s.an("entities", "Entity totals", comp.entities)])
    for ch in sorted(bp.channels, key=lambda c: c.id)[:4]:
        state = "both a producer and a consumer were seen (inferred link by name)" if ch.link == "inferred" else "only one side was seen"
        s.add("observed" if ch.link == "inferred" else "gap", "journey.channel", ["journey", "characters"], f"Queue or topic {ch.name or '(name computed at run time)'} on {ch.system}: {state}.", s.evs(ch.evidence_ids),
              terms=[ch.system], entities=[ch.id], basis="inferred" if ch.link == "inferred" else "established", views=[s.ctx_ref(ch.id, ch.name or ch.system)])

    # ---------------------------------------------------------------- 04 characters: systems --------------------------------
    for d in sorted(bp.data_stores, key=lambda d: d.id):
        ops = ", ".join(f"{k} {v}" for k, v in sorted(d.operations.items())) or "none recorded"
        where = ix.components.get(d.component_id)
        engine = f"database engine {_join(d.databases)}" if d.databases else "database engine not established"
        lead = (f"{_where(ix, d.component_id)} declares the {_client(d.client)} as a dependency, but no import or call of it was found ({engine})" if d.usage_level == "declared"
                else f"{_where(ix, d.component_id)} uses the {_client(d.client)} ({engine}; usage level {d.usage_level}); operations seen in code: {ops}")
        s.add("observed", "characters.data_store", ["characters", "choices"], lead + "." +
              (f" {_plural(d.unidentified_connections, 'connection')} decide the engine at run time." if d.unidentified_connections else ""),
              s.evs([*d.usage.operation, *d.usage.initialized, *d.usage.declared, *d.usage.definition]), terms=[d.client, *d.databases], entities=[d.id, d.component_id],
              views=[s.ctx_ref(d.id, d.client)], names={"used": [d.client, *d.databases]} if d.usage_level != "declared" else {"declared_only": [d.client]})
    for sv in sorted(bp.external_services, key=lambda x: x.id):
        kind = {"external": "an outside service", "internal": "an address inside the system", "unknown": "a service whose host is not known"}[sv.scope]
        s.add("observed", "characters.service", ["characters", "choices"],
              f"Code sends HTTP requests to {sv.host or sv.name} ({kind})" + (f" with methods {', '.join(sv.methods)}" if sv.methods else "") + (f", from {_plural(len(sv.calling_symbols), 'function')}" if sv.calling_symbols else ", from module-level code") +
              (f"; credentials or addresses come from environment variables {', '.join(sv.env_vars[:4])}" if sv.env_vars else "") + ".", s.evs(sv.evidence_ids), terms=[sv.host or sv.name, *(sv.known_service and [sv.known_service] or [])],
              entities=[sv.id], views=[s.ctx_ref(sv.id, sv.host or sv.name)])
    for b in sorted(bp.brokers, key=lambda x: x.id):
        s.add("observed", "characters.broker", ["characters", "choices"], f"Messaging client {b.client}" + (f" on {_join(b.systems)}" if b.systems else " (broker system not established)") + f", usage level {b.usage_level}.",
              s.evs([*b.usage.operation, *b.usage.initialized, *b.usage.declared, *b.usage.definition]), terms=[b.client, *b.systems], entities=[b.id], views=[s.ctx_ref(b.id, b.client)],
              names={"used": [] if b.usage_level == "declared" else [b.client, *b.systems]})
    if not (bp.data_stores or bp.external_services or bp.brokers):
        s.add("observed", "characters.none", ["characters"], "The analysis found no database client, HTTP client call or messaging client in application code.",
              [s.an("findings", "Phase 2 finding totals", comp.findings)])
    busiest = sorted((c for c in bp.components if c.boundary == "directory" and c.symbol_count), key=lambda c: (-c.symbol_count, c.path))[:4]
    if busiest:
        s.add("observed", "characters.largest", ["characters"], "The directories with the most functions and classes are " + _join([f"{c.path} ({c.symbol_count})" for c in busiest]) + ".",
              s.evs([c.evidence_ids[0] for c in busiest]), terms=[c.name for c in busiest], entities=[c.id for c in busiest], views=[s.cmp_ref(c.id, c.path) for c in busiest])

    # ---------------------------------------------------------------- 05 choices: configuration and documentation -----------
    infra = Counter(i.kind for i in bp.infrastructure)
    if infra:
        s.add("observed", "choices.infrastructure", ["choices"], "Configuration files describe " + _join([f"{_plural(n, k.replace('_', ' '))}" for k, n in sorted(infra.items())]) +
              ". This is configuration only; nothing shows that it is deployed or running.", s.evs([i for x in bp.infrastructure for i in x.evidence_ids[:1]]), terms=[x.technology for x in bp.infrastructure if x.technology],
              entities=[x.id for x in bp.infrastructure], views=[ViewRef(view="deployment", label="Deployment view")])
    deps = bp.inventory.dependencies
    if deps:
        lv = Counter(d.usage_level for d in deps)
        unused = sorted(d.name for d in deps if d.usage_level == "declared")
        label = {"declared": "declared but never imported", "imported": "imported", "initialized": "initialized", "operation": "used in operations"}
        s.add("observed", "choices.dependencies", ["choices", "weak_points"], f"Manifests declare {_plural(len(deps), 'dependency', 'dependencies')}: " + _join([f"{n} {label.get(k, k)}" for k, n in sorted(lv.items())]) + "." +
              (f" Declared but never imported: {_join(unused, 8)}." if unused else ""), s.evs([i for d in deps for i in d.evidence_ids[:1]], limit=8), terms=unused[:8],
              counts={"deps_total": len(deps), "deps_declared_only": lv.get("declared", 0), "deps_imported": lv.get("imported", 0), "deps_initialized": lv.get("initialized", 0),
                      "deps_operation": lv.get("operation", 0), "deps_imported_or_more": sum(n for k, n in lv.items() if k != "declared")},
              names={"declared_only": unused, "used": sorted(d.name for d in deps if d.usage_level != "declared")})

    seen = tech.observed(bp)
    named: dict[str, list[tuple[str, str, int]]] = {}
    for path, text, n in documented_text:
        for t in tech.mentions(text):
            named.setdefault(t, []).append((path, text, n))
    agree = []
    for t in sorted(named):
        path, text, n = named[t][0]
        dref = s.doc(path, n, n)
        obs = seen.get(t)
        cat = tech.category(t)
        if obs and obs["level"] not in ("declared", "unknown"):
            agree.append((t, dref, obs))
        elif cat in tech.DISCREPANCY_CATEGORIES:
            observed_alts = sorted({x for d in bp.data_stores for x in (d.databases or [d.client])}) if cat == "data store" else []
            alt_refs = s.evs([i for d in bp.data_stores for i in d.usage.operation[:1]]) if cat == "data store" else []
            if obs:   # only declared
                text_ = f"{path} line {n} names {t}, but the code only declares it ({_join(obs['seen_as'], 3)}); no import or call of it was found."
                refs = [dref, *s.evs(obs["evidence"])]
            else:
                text_ = f"{path} line {n} names {t}, but no {t} client, dependency, configuration or framework was found in the analysed files."
                refs = [dref, s.an("findings", "Phase 2 finding totals", comp.findings)]
            if observed_alts:
                text_ += f" Data stores the code does use: {_join(observed_alts)}."
            s.add("discrepancy", "choices.discrepancy", ["choices", "weak_points"], text_, [*refs, *alt_refs], terms=[t, *observed_alts], entities=[d.id for d in bp.data_stores] if observed_alts else [])
    order = ["data store", "broker", "framework", "model provider", "protocol", "infrastructure", "language"]
    for t, dref, obs in sorted(agree, key=lambda a: (order.index(tech.category(a[0])) if tech.category(a[0]) in order else 9, a[0]))[:10]:
        path, text, n = named[t][0]
        s.add("observed", "choices.documented_and_observed", ["choices", "blueprint"], f"{path} line {n} names {t}, and the code shows it: {_join(sorted(obs['seen_as'], key=lambda x: ('(declared)' in x, x)), 3)}.", [dref, *s.evs(obs["evidence"], limit=3)] if obs["evidence"]
              else [dref, s.an("inventory", "Ingested files by language", {"languages": dict(langs), "files": comp.files})], terms=[t])

    # ---------------------------------------------------------------- 06 weak points: what is not established ----------------
    calls = comp.calls
    if calls.get("considered"):
        by = sorted((calls.get("unresolved_by_reason") or {}).items(), key=lambda kv: -kv[1])
        s.add("gap", "weak.calls", ["weak_points", "verdict"],
              f"Of {_plural(calls['considered'], 'call')} in the code, {calls.get('established', 0)} {'was' if calls.get('established', 0) == 1 else 'were'} resolved with established evidence, {calls.get('inferred', 0)} by inference and {calls.get('unresolved', 0)} stayed unresolved" +
              (" (" + ", ".join(f"{_REASONS.get(k, k.replace('_', ' '))}: {v}" for k, v in by[:3]) + ")" if by else "") + ". Unresolved calls are not drawn as relationships.",
              [s.an("calls", "Call resolution totals", calls)],
              counts={"calls_total": int(calls["considered"]), "calls_established": int(calls.get("established", 0)), "calls_inferred": int(calls.get("inferred", 0)), "calls_unresolved": int(calls.get("unresolved", 0))})
    for k, u in enumerate(bp.unknowns[:6], 1):
        s.add("gap", "weak.unknown", ["weak_points"], f"Not established ({u.kind.replace('_', ' ')}): {u.subject} — {u.detail}.", [*s.evs(u.evidence_ids), s.an(f"unknown_{k}", "Blueprint unknown", u.model_dump())])
    if comp.status == "partial":
        s.add("gap", "weak.partial", ["weak_points", "verdict"], "The analysis is partial: " + "; ".join(comp.reasons[:4]) + ".", [s.an("completeness", "Blueprint completeness", {"status": comp.status, "reasons": comp.reasons})])
    if not snap.pinned:
        s.add("gap", "weak.unpinned", ["weak_points", "verdict"], "This analysis is not pinned to a commit, so source links cannot name the exact version that was analysed.",
              [s.an("snapshot", "Snapshot", {"status": snap.status, "reason": snap.reason})])
    cand = [e for e in app_entries if e.verification == "candidate"]
    if cand:
        s.add("gap", "weak.candidates", ["weak_points"], f"{_plural(len(cand), 'entry point')} in application code {'is a candidate' if len(cand) == 1 else 'are candidates'}: found by pattern, not confirmed by a framework registration.",
              s.evs([e.evidence_ids[0] for e in cand]))
    skipped = comp.files.get("skipped", 0)
    if skipped:
        s.add("gap", "weak.skipped", ["weak_points"], f"{_plural(skipped, 'file')} of the repository {'was' if skipped == 1 else 'were'} not ingested ({', '.join(f'{k}: {v}' for k, v in sorted((comp.files.get('skipped_by_reason') or {}).items()))}); nothing in them was analysed.",
              [s.an("files", "Ingested file inventory", comp.files)])
    if comp.limitations:
        s.add("gap", "weak.static", ["weak_points", "verdict"], comp.limitations[0], [s.an("limitations", "Analysis limitations", {"limitations": comp.limitations})])

    # ---------------------------------------------------------------- 07 verdict: totals ---------------------------------------
    ent = comp.entities
    s.add("observed", "verdict.totals", ["verdict"], f"The analysed snapshot has {_plural(ent.get('components', 0), 'component')}, {_plural(ent.get('entry_points_verified', 0), 'verified entry point')}, "
          f"{_plural(ent.get('data_stores', 0), 'data store client')}, {_plural(ent.get('external_services', 0), 'outside HTTP destination')} and {_plural(ent.get('brokers', 0), 'messaging client')}; the blueprint is {comp.status}.",
          [s.an("entities", "Entity totals", ent)])

    sheet = FactSheet(facts_version=FACTS_VERSION, repo=repo, commit_sha=snap.commit_sha, pinned=snap.pinned, blueprint_hash=bp.content_hash, blueprint_status=comp.status, facts=s.facts, references=s.refs)
    sheet.digest = sheet_digest(sheet)
    return sheet


def sheet_digest(sheet: FactSheet) -> str:
    body = {"facts": [f.model_dump() for f in sheet.facts], "references": {k: v.model_dump() for k, v in sorted(sheet.references.items())}, "v": sheet.facts_version, "bp": sheet.blueprint_hash}
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def _entity_name(ix: Index, eid: str) -> str:
    if eid in ix.stores:
        d = ix.stores[eid]
        return f"{d.client}" + (f" ({_join(d.databases)})" if d.databases and d.databases != [d.client] else "")
    if eid in ix.services:
        return ix.services[eid].host or ix.services[eid].name
    if eid in ix.brokers:
        return ix.brokers[eid].client
    if eid in ix.channels:
        return ix.channels[eid].name or ix.channels[eid].system
    return eid
