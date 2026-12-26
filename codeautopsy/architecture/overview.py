"""
architecture/overview.py — the Overview page: how a repository is built, from the RepoBlueprint only (no model, no new analysis).

Sections: introduction, technology signature, system structure, core files preview, observations.  Every item carries the
evidence ids behind it.  A technology is shown only when the blueprint holds evidence for it, together with how far that
evidence goes: declared in a manifest, imported in code, initialized, or used in an observed operation.  Declared is never
presented as used, and configured infrastructure is never presented as running.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Optional

from architecture import keyfiles
from architecture.guide import _kind_of
from architecture.support import Index, clean, plural, strength
from parsing.extractors.redaction import redact_text

STATUS = {
    "declared": ("Declared only", 1, "Named in a manifest such as package.json or requirements.txt. Nothing shows the code uses it."),
    "imported": ("Imported in code", 2, "Some source file imports it. An import does not prove the code runs."),
    "initialized": ("Initialized", 3, "The code creates a client, application or connection from it."),
    "operation": ("Used in an operation", 4, "The code performs an observed operation with it, such as a query or a request."),
    "unknown": ("Level not established", 0, "The analysis found it but could not say how far the code uses it."),
    "configured": ("Configured, not observed running", 1, "A configuration file describes it. Nothing shows that it runs."),
    "files": ("Source files", 4, "Counted from the file extensions of the ingested files."),
}
CATEGORY_ORDER = ["Language", "Runtime", "Frontend framework", "Backend framework", "Application server", "Database", "Storage", "Messaging", "External service", "HTTP client", "Infrastructure", "Build tool", "Testing", "Other"]
_KIND_CATEGORY = {"web_framework": "Backend framework", "ui_framework": "Frontend framework", "database": "Database", "build_tool": "Build tool", "testing": "Testing", "language": "Language",
                  "http_client": "HTTP client", "messaging": "Messaging", "server": "Application server", "storage": "Storage", "library": "Other"}
_TRAIT_WORDS = {"http_api": "an HTTP API", "ui": "a user interface", "worker": "background workers", "cli": "a command-line interface", "containerized": "a container build"}
_ENTRY_WORDS = {"http_route": ("HTTP route", "HTTP routes"), "application_init": ("application start", "application starts"), "ui_mount": ("user-interface mount", "user-interface mounts"), "cli_command": ("command", "commands"),
                "main_module": ("runnable script", "runnable scripts"), "worker_task": ("queue task", "queue tasks"), "event_consumer": ("event consumer", "event consumers"), "scheduled_task": ("scheduled task", "scheduled tasks")}


def _entries(counter: Counter, limit: int = 3) -> str:
    return ", ".join(f"{n} {_ENTRY_WORDS.get(k, (k, k))[n != 1]}" for k, n in counter.most_common(limit))


def _where(ix: Index, ids, limit: int = 3) -> list[dict[str, Any]]:
    out, seen = [], set()
    for e in ids:
        ref = ix.bp.evidence.get(e)
        if ref and ref.file and (ref.file, ref.start_line) not in seen and len(out) < limit:
            seen.add((ref.file, ref.start_line))
            out.append(ix.link(ref.file, ref.start_line, ref.end_line).model_dump())
    return out


def _tech(ix: Index, name: str, category: str, level: str, ids, note: Optional[str] = None, version: Optional[str] = None) -> dict[str, Any]:
    label, rank, meaning = STATUS[level]
    ids = [e for e in dict.fromkeys(ids) if e in ix.bp.evidence]
    conf = max((ix.bp.evidence[e].confidence for e in ids), default=1.0)
    return {"name": clean(name, 80), "version": version, "category": category, "level": level, "status": label, "rank": rank, "meaning": meaning, "note": note, "where": _where(ix, ids),
            "evidence_ids": ids[:12], "evidence_total": len(ids), "strength": strength(conf)}


def technologies(ix: Index) -> dict[str, Any]:
    bp = ix.bp
    techs: dict[str, dict[str, Any]] = {}

    def put(t: dict[str, Any]) -> None:
        key = t["name"].lower()
        old = techs.get(key)
        if old is None or t["rank"] > old["rank"] or (t["rank"] == old["rank"] and len(t["evidence_ids"]) > len(old["evidence_ids"])):
            if old is not None and old["note"] and not t["note"]:
                t["note"] = old["note"]
            techs[key] = t

    for lang, n in sorted(bp.inventory.languages.items(), key=lambda kv: (-kv[1], kv[0])):
        t = _tech(ix, lang, "Language", "files", [], f"{plural(n, 'source file')}")
        t["strength"] = "Counted from file extensions"
        put(t)
    for rt in bp.inventory.runtimes:
        put(_tech(ix, str(rt.get("name", "runtime")), "Runtime", "declared", rt.get("evidence_ids", []), version=rt.get("version")))
    for fw in bp.inventory.frameworks:
        put(_tech(ix, fw.name, _KIND_CATEGORY.get(fw.kind, "Other"), fw.usage_level, fw.evidence_ids))
    for ds in bp.data_stores:
        ev = [*ds.usage.operation, *ds.usage.initialized, *ds.usage.declared]
        engines = ds.databases
        if engines:
            for eng in engines:
                put(_tech(ix, eng, "Database", ds.usage_level, ev, f"Through {ds.client}"))
        else:
            put(_tech(ix, ds.client, "Database", ds.usage_level, ev, "The database engine is chosen at run time or not named in the code" + (f"; {ds.unidentified_connections} connections could not be identified" if ds.unidentified_connections else "")))
    for b in bp.brokers:
        ev = [*b.usage.operation, *b.usage.initialized, *b.usage.declared]
        for sys_ in b.systems or [b.client]:
            put(_tech(ix, sys_, "Messaging", b.usage_level, ev, f"Through {b.client}" if sys_ != b.client else None))
    for sv in bp.external_services:
        if sv.scope == "external":
            put(_tech(ix, sv.known_service or sv.host or sv.name, "External service", "operation", sv.evidence_ids, "Requests are sent to it from: " + ", ".join(sv.clients[:3]) if sv.clients else None))
    known = [x.lower() for ds in bp.data_stores for x in (ds.client, *ds.databases)] + [x.lower() for b in bp.brokers for x in (b.client, *b.systems)]

    def covered(d) -> bool:
        n, t = d.name.lower(), (d.technology or "").lower()
        return any(k and (n in k or k in n or (t and (t in k or k in t))) for k in known)

    others = []
    for d in bp.inventory.dependencies:
        if d.technology and covered(d):
            for t in techs.values():
                if t["category"] in ("Database", "Messaging") and (d.name.lower() in t["name"].lower() or (t["note"] or "").lower().find(d.name.lower()) >= 0):
                    t["evidence_ids"] = list(dict.fromkeys([*t["evidence_ids"], *d.evidence_ids]))[:12]; t["where"] = _where(ix, t["evidence_ids"])
        elif d.technology:
            cat = _KIND_CATEGORY.get(d.kind or "", "Other")
            if cat == "Language" and d.technology in bp.inventory.languages:
                continue                                                    # already shown, with a stronger source (files)
            put(_tech(ix, d.technology, cat, d.usage_level, d.evidence_ids, version=d.version, note=f"Package {d.name}" if d.name.lower() != d.technology.lower() else None))
        else:
            others.append({"name": clean(d.name, 60), "level": d.usage_level, "status": STATUS[d.usage_level][0]})
    for inf in bp.infrastructure:
        name = inf.technology or inf.kind.replace("_", " ")
        put(_tech(ix, name, "Infrastructure", "configured", inf.evidence_ids, None))
    items = sorted(techs.values(), key=lambda t: (CATEGORY_ORDER.index(t["category"]) if t["category"] in CATEGORY_ORDER else 99, -t["rank"], t["name"].lower()))
    return {"items": items, "other_dependencies": sorted(others, key=lambda o: (o["level"] != "imported", o["name"].lower()))[:120], "other_dependencies_total": len(others),
            "rules": "A technology appears only with evidence. Declared, imported, initialized and used are different findings and are never merged."}


def _intro(ix: Index, techs: list[dict[str, Any]]) -> dict[str, Any]:
    bp = ix.bp
    files = list(ix.files.values())
    src = [f for f in files if f.kind == "source" and f.context != "test"]
    tests = [f for f in files if f.context == "test"]
    traits = {t.name for c in bp.components for t in c.traits}
    langs = sorted(bp.inventory.languages.items(), key=lambda kv: (-kv[1], kv[0]))
    eps = Counter(e.type for e in bp.entry_points if e.context != "test" and (e.verification == "verified" or e.type != "http_route"))
    used_data = [t["name"] for t in techs if t["category"] in ("Database", "Messaging") and t["level"] in ("initialized", "operation")]
    ext = [t["name"] for t in techs if t["category"] == "External service"]
    sentences = []
    if langs and src:
        top = [(l, n) for l, n in langs if l != "Shell" or len(langs) == 1][:2] or langs[:1]
        sentences.append(f"{plural(len(src), 'application source file')}, mainly " + " and ".join(l for l, n in top) + (f"; {plural(len(tests), 'test file')} are counted separately" if tests else "") + ".")
    words = [_TRAIT_WORDS[t] for t in ("ui", "http_api", "worker", "cli", "containerized") if t in traits]
    if words:
        sentences.append("It contains " + ", ".join(words) + ".")
    if eps:
        sentences.append("Execution is found to start from " + _entries(eps) + ".")
    else:
        sentences.append("The analysis found no entry points (no routes, commands or start-up code), which is usual for a library.")
    if used_data:
        sentences.append("The code works with " + ", ".join(used_data[:4]) + ".")
    if ext:
        sentences.append("It sends requests to " + ", ".join(ext[:3]) + ".")
    summary = " ".join(sentences)
    comp = bp.completeness
    return {
        "repo": f"{bp.snapshot.owner}/{bp.snapshot.name}", "summary": summary, "commit_sha": bp.snapshot.commit_sha, "pinned": bp.snapshot.pinned, "url": bp.snapshot.url,
        "languages": [{"name": l, "files": n} for l, n in langs], "counts": {"application_source": len(src), "tests": len(tests), "other": sum(1 for f in files if f.kind != "source"), "symbols": len(bp.symbols), "entry_points": sum(eps.values())},
        "readme": None, "status": comp.status, "status_reasons": comp.reasons[:6], "warning": bp.snapshot.warning if hasattr(bp.snapshot, "warning") else None,
        "summary_note": "Assembled from counts and detections in the analysis. It is not a description written by a model.",
    }


def _structure(ix: Index, rl: keyfiles.Roles, rows: list[dict[str, Any]]) -> dict[str, Any]:
    bp = ix.bp
    by_comp: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        by_comp[r["component_id"]].append(r)
    deps: dict[str, dict[str, str]] = defaultdict(dict)
    for r in ix.by_type.get("depends_on", []):
        if r.source.kind == "component" and r.target is not None and r.target.kind == "component":
            deps[r.source.id][r.target.id] = "established" if r.resolution == "established" else "inferred"
    systems: dict[str, set[str]] = defaultdict(set)
    for path, labels in rl.systems.items():
        systems[ix.files[path].component_id] |= labels
    nodes = []

    def walk(cid: str, depth: int) -> None:
        c = ix.components[cid]
        src = [p for p in c.file_paths if p in ix.files and ix.files[p].kind == "source" and ix.files[p].context != "test"]
        mine = by_comp.get(cid, [])
        if depth > 0 and not src and not mine and not ix.children.get(cid):
            return
        key = [r for r in mine if r["tier"] <= 3][:3]
        nodes.append({
            "id": c.id, "name": clean(c.name, 60), "path": c.path, "depth": depth, "kind": _kind_of(c, len(ix.children.get(c.id, []))), "type": c.type, "responsibility": c.responsibility,
            "traits": [t.name for t in c.traits], "files": len(src), "symbols": c.symbol_count,
            "key_files": [{"path": r["path"], "role": r["roles"][0]["label"]} for r in key], "systems": sorted(systems.get(cid, set()))[:6],
            "depends_on": [{"id": t, "name": clean(ix.components[t].name, 60), "resolution": res} for t, res in deps.get(cid, {}).items() if t in ix.components][:8],
            "why": f"Boundary rule: {c.boundary_rule}. Type rule: {c.classification_rule}.", "evidence_ids": c.evidence_ids[:12], "strength": strength(c.confidence), "resolution": "established" if c.confidence >= 0.85 else "inferred",
            "warnings": c.warnings[:3], "link": ix.link(c.path).model_dump() if c.path != "." else None,
        })
        for ch in sorted(ix.children.get(cid, []), key=lambda i: ix.components[i].path):
            if depth < 2:
                walk(ch, depth + 1)

    roots = [c.id for c in bp.components if c.parent_id is None]
    for r in sorted(roots):
        walk(r, 0)
    shown = nodes[:30]
    return {"nodes": shown, "omitted": max(0, len(nodes) - len(shown)), "total_components": len(bp.components),
            "note": "A component is a directory or project the analysis found to hold code. Relationships are import-level dependencies between components."}


def _observations(ix: Index, intro: dict[str, Any], techs: dict[str, Any], structure: dict[str, Any]) -> list[dict[str, Any]]:
    bp = ix.bp
    out: list[dict[str, Any]] = []

    def add(oid: str, title: str, detail: str, ids=(), tab: str = "files") -> None:
        out.append({"id": oid, "title": title, "detail": detail, "evidence_ids": [e for e in dict.fromkeys(ids) if e in bp.evidence][:8], "tab": tab})

    eps = [e for e in bp.entry_points if e.context != "test" and (e.verification == "verified" or e.type != "http_route")]
    kinds = Counter(e.type for e in eps)
    if len(eps) > 1:
        add("entries", f"{plural(len(eps), 'entry point')} of {plural(len(kinds), 'kind')}", _entries(kinds, 8) + ". There is no single place where the application starts.", [i for e in eps[:4] for i in e.evidence_ids], "flow")
    for ds in bp.data_stores:
        if ds.usage_level in ("operation", "initialized"):
            eng = ", ".join(ds.databases) or "an engine the code does not name"
            tg = f" Tables or models named in code: {', '.join(ds.targets[:5])}." if ds.targets else ""
            ops = f" Observed operations: {', '.join(f'{k} {v}' for k, v in sorted(ds.operations.items()))}." if ds.operations else ""
            add(f"db:{ds.id}", f"Database access through {ds.client}", f"Engine: {eng}.{ops}{tg}", [*ds.usage.operation, *ds.usage.initialized], "files")
        elif ds.usage_level == "declared":
            add(f"dbd:{ds.id}", f"{ds.client} is declared but nothing uses it", "It appears in a manifest. No import, connection or operation was found.", ds.usage.declared, "files")
    decl = [d for d in bp.inventory.dependencies if d.usage_level == "declared"]
    if len(decl) >= 3:
        add("declared", f"{len(decl)} {'dependency' if len(decl) == 1 else 'dependencies'} declared but never imported", "Listed in manifests with no import in the analysed source. They may be build tools, plugins or loaded at run time.", [i for d in decl[:4] for i in d.evidence_ids], "overview")
    ext = [s for s in bp.external_services if s.scope == "external"]
    for s in ext[:3]:
        add(f"ext:{s.id}", f"Sends requests to {s.known_service or s.host or s.name}", f"Request sites: {len(s.calling_symbols)}. Methods: {', '.join(s.methods) or 'not known'}." + (f" Address read from {', '.join(s.env_vars[:2])}." if s.env_vars else ""), s.evidence_ids, "explorer")
    unk = [s for s in bp.external_services if s.scope == "unknown"]
    if unk:
        n = sum(len(s.calling_symbols) for s in unk)
        add("unknown", f"{plural(n, 'request site')} with a destination the code does not name", "The address is computed or comes from configuration, so the analysis cannot say where these requests go.", [i for s in unk[:3] for i in s.evidence_ids], "explorer")
    ui_c = next((c for c in bp.components if any(t.name == "ui" for t in c.traits)), None)
    api_c = next((c for c in bp.components if any(t.name == "http_api" for t in c.traits)), None)
    if ui_c and api_c:
        same = ui_c.id == api_c.id
        add("boundary", "A user interface and an HTTP API are both present", (f"Both are in {ui_c.name}." if same else f"{ui_c.name} holds the user interface and {api_c.name} serves the HTTP API.") + " Which request reaches which route is inferred from matching paths, not observed.", [t.evidence_ids[0] for t in (*ui_c.traits, *api_c.traits)][:2], "explorer")
    if bp.infrastructure:
        kinds_i = Counter(i.technology or i.kind for i in bp.infrastructure)
        add("infra", f"Infrastructure is configured: {', '.join(f'{k} ({n})' for k, n in kinds_i.most_common(3))}", "These are configuration files. The analysis does not show that anything is deployed or running.", [i for x in bp.infrastructure[:3] for i in x.evidence_ids], "files")
    res = bp.completeness.relationships_by_resolution
    unr = res.get("unresolved", 0) + res.get("ambiguous", 0)
    if unr:
        add("unresolved", f"{plural(unr, 'relationship')} could not be resolved", f"{res.get('unresolved', 0)} unresolved and {res.get('ambiguous', 0)} ambiguous. They are not drawn as arrows; the Dependency Explorer lists them.", [], "explorer")
    if intro["status"] == "partial":
        add("partial", "The analysis is incomplete", " ".join(intro["status_reasons"][:3]) or "Some stages did not finish.", [], "overview")
    bad = _unparsed(ix)
    if bad:
        add("unparsed", f"{plural(len(bad), 'source file')} could not be parsed", f"No symbols, calls or roles are known for them, so they may be missing from every page: {', '.join(bad[:4])}{'…' if len(bad) > 4 else ''}.", [], "files")
    if intro["counts"]["tests"]:
        add("tests", f"{plural(intro['counts']['tests'], 'test file')} found", "Test files are not listed among the key files; they are counted here.", [], "files")
    return out


_README = re.compile(r"^readme(\.(md|markdown|rst|txt))?$", re.I)
_NOT_PROSE = re.compile(r"^(\s*$|\s*[#=\-~`>|*+]|\s*!?\[|\s*<|\s*\d+\.\s|\s*(https?:)?//)")


def readme_statement(ix: Index, folder: Optional[Path]) -> Optional[dict[str, Any]]:
    """The first prose paragraph of the top-level README, quoted: the only description of what the product is for that the repository itself gives.

    Quoted verbatim (redacted, shortened), never paraphrased.  Badges, headings, lists, code and HTML are skipped; none found means none shown.
    """
    if folder is None:
        return None
    name = next((p for p in sorted(ix.files) if "/" not in p and _README.match(p)), None)
    if name is None:
        return None
    root = (folder / "files").resolve()
    target = (root / name).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        return None
    para: list[str] = []
    fenced = False
    for line in target.read_text(encoding="utf-8", errors="replace").split("\n")[:200]:
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
            continue
        if fenced:
            continue
        if _NOT_PROSE.match(line):
            if para:
                break
            continue
        para.append(line.strip())
        if sum(len(x) for x in para) > 600:
            break
    text = clean(redact_text(" ".join(para)), 320)
    return {"text": text, "source": ix.link(name, 1).model_dump()} if len(text) >= 25 else None


def _unparsed(ix: Index) -> list[str]:
    return [f.path for f in ix.files.values() if f.kind == "source" and f.context != "test" and f.parse_status in ("failed", "missing")]


def build_overview(ix: Index, folder: Optional[Path] = None) -> dict[str, Any]:
    memo = "overview" if folder is None else f"overview:{folder}"
    if memo in ix.memo:
        return ix.memo[memo]                    # type: ignore[return-value]
    rl = keyfiles._roles(ix)
    rows = keyfiles.rows(ix)
    techs = technologies(ix)
    intro = _intro(ix, techs["items"])
    structure = _structure(ix, rl, rows)
    preview, per_role = [], Counter()
    for r in rows:
        role = r["roles"][0]["role"]
        if r["tier"] <= 3 and per_role[role] < 3 and len(preview) < 8:
            per_role[role] += 1
            preview.append({k: r[k] for k in ("path", "language", "what", "why", "tier", "resolution", "strength", "link")} | {"role": r["roles"][0]["label"]})
    intro["readme"] = readme_statement(ix, folder)
    out = {"intro": intro, "technologies": techs, "structure": structure, "core_files": {"preview": preview, "total": len(rows)}, "observations": _observations(ix, intro, techs, structure)}
    ix.memo[memo] = out
    return out
