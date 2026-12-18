"""
blueprint/builder.py — connect the artifacts into one RepoBlueprint.

The builder normalises and links; it discovers nothing new about the code and fills no gaps.  No LLM, no network, no
execution, no randomness.  The stages, in order:

    components ─► files, symbols ─► inventory ─► entry points ─► data stores, external services, messaging
        ─► infrastructure ─► relationships from imports, calls and inheritance ─► completeness

External systems (data stores, external services, brokers, channels), dependencies and component roles use findings from
*application* code only: a database that only a test opens is not part of the architecture.  What was left out
for that reason is counted in ``completeness.findings``.

Merging: several findings that support the same link become ONE relationship that cites all of them, with the confidence of
the strongest.
"""

from __future__ import annotations

import hashlib
import json
import posixpath
import re
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

import config
from blueprint import models as M
from blueprint import sources as S
from blueprint.components import Boundary, component_id, find_boundaries, inside, normalize_context, owner_of
from blueprint.imports import resolve_imports
from blueprint.registry import EvidenceRegistry, confidence, rule_table, stable_id
from ingestion.file_filter import is_ignored_directory
from parsing.extractors.context import path_context
from parsing.extractors.engine import _SAME_AS
from parsing.extractors.facts import SUPPORTED_LANGUAGES
from parsing.extractors.redaction import redact_text, scrub
from parsing.symbol_resolver import Resolver, package_dirs_of
from parsing.symbols import make_symbol_id
from utils.logger import get_logger

logger = get_logger(__name__)

#: scheduling libraries are labelled "messaging" in manifests but have no broker
_SCHEDULERS = {"APScheduler", "node-cron"}
#: systems whose topics are shared by different client libraries; a Celery queue and a BullMQ queue on one Redis are not
_SHARED_SYSTEMS = {"Kafka", "RabbitMQ"}
_WRITES = {"write", "update", "delete", "schema"}
_LEVELS = {"declared_only": "declared"}
_VERIFIED_FROM = 0.85                              # weakest rule that still traced the framework (ast_typed_receiver)
_EP_TYPE = {("web_app", "frontend"): "ui_mount", "web_app": "application_init", "server": "application_init", "cli": "cli_command", "web_routes": "http_route"}
_INFRA_RELS = {"depends_on": "depends_on", "needs": "depends_on", "built_from": "built_from", "has_job": "contains", "routes_to": "connects_to", "references": "configured_by"}

#: Phase 1B evidence kinds found with patterns instead of a syntax tree
_TEXT_RULES = {"server_listen", "ui_mount", "cli_argv"}

LIMITATIONS = [
    "Static analysis only: nothing was executed, so nothing here proves what runs in production.",
    "Unresolved calls are listed per symbol with their reason. They are not relationships: their target is unknown.",
    "Call resolution follows imports and receivers for Python only. For other languages a call is matched by name within the file or an imported file, and is therefore at most inferred.",
    "Data stores and brokers describe the use of a client library by a component, not a physical server.",
    "Configured infrastructure is not evidence of a deployment.",
]


class BlueprintBuilder:
    """Builds one blueprint from one :class:`~blueprint.sources.Sources`.  Use :func:`build`."""

    def __init__(self, src: S.Sources):
        self.src = src
        self.reg = EvidenceRegistry()
        self.unknowns: list[M.Unknown] = []
        self._rels: dict[str, M.Relationship] = {}
        self.symbol_ids = {s["symbol_id"] for s in src.call_graph["symbols"]}
        self.file_meta = {f["path"]: f for f in src.manifest.get("files", [])}
        self.source_lang = {p: f["language"] for p, f in self.file_meta.items() if f.get("language") in config.SUPPORTED_EXTENSIONS}
        self.by_id: dict[str, dict] = {}
        self.excluded: Counter = Counter()
        by_cat: dict[str, list[dict]] = defaultdict(list)
        for cat, fs in sorted(src.evidence.get("findings", {}).items()):
            for f in fs:
                self.reg.finding(f)
                self.by_id[f["id"]] = f
                by_cat[cat].append(f)
        self.findings = by_cat
        self.phase2_rels: dict[str, list[dict]] = defaultdict(list)
        for r in src.evidence.get("relationships", []):
            self.phase2_rels[r["type"]].append(r)
        #: (relationship type, finding id) -> symbols Phase 2 put at the source end
        self._actors: dict[tuple[str, str], list[str]] = defaultdict(list)
        for t in ("consumes", "publishes_to", "enqueues"):
            for r in self.phase2_rels[t]:
                for ev in r["evidence"]:
                    self._actors[(t, ev)].append(r["source"])

    # ------------------------------------------------------------------ small helpers
    def app(self, category: str, *subtypes: str) -> list[dict]:
        """Findings of a category in application code; the others are counted as excluded."""
        out = []
        for f in self.findings[category]:
            if subtypes and f["subtype"] not in subtypes:
                continue
            if f["source"]["context"] == "application":
                out.append(f)
        return out

    def actor(self, f: dict, symbol: Optional[str] = None) -> M.EntityRef:
        """Who does it: the containing symbol, or the file for module-level code."""
        sid = symbol or f["source"]["symbol_id"]
        return M.EntityRef(kind="symbol", id=sid) if sid in self.symbol_ids else M.EntityRef(kind="file", id=f["source"]["file"])

    def project_of(self, path: str) -> str:
        return owner_of(path, self.projects)

    def component_of(self, path: str) -> str:
        return component_id(owner_of(path, self.boundaries))

    def unknown(self, kind: str, subject: str, detail: str, evidence: Iterable[str] = ()) -> None:
        self.unknowns.append(M.Unknown(kind=kind, subject=subject, detail=detail, evidence_ids=sorted(set(evidence))))

    def relate(self, type_: str, source: M.EntityRef, target: Optional[M.EntityRef], evidence: Iterable[str], rule: str, resolution: str = "established", conf: Optional[float] = None,
               candidates: Iterable[M.EntityRef] = (), variant: Any = None, explanation: Optional[str] = None, **attributes: Any) -> None:
        """Add a relationship, or add evidence to the one that already connects the same ends.

        ``variant`` separates links that share both ends but are different facts.  List and count attributes are merged.
        """
        conf = confidence(rule) if conf is None else conf
        cands = sorted(candidates, key=lambda c: (c.kind, c.id))
        rid = stable_id("br", type_, source.kind, source.id, target.kind if target else None, target.id if target else None, [c.id for c in cands], variant)
        old = self._rels.get(rid)
        if old is None:
            self._rels[rid] = M.Relationship(id=rid, type=type_, source=source, target=target, candidates=cands, resolution=resolution, confidence=conf, rule=rule,
                                             evidence_ids=sorted(set(evidence)), explanation=explanation, attributes=scrub(attributes))
            return
        old.evidence_ids = sorted({*old.evidence_ids, *evidence})
        if conf > old.confidence:
            old.confidence, old.rule, old.resolution, old.explanation = conf, rule, resolution, explanation
        for k, v in scrub(attributes).items():
            have = old.attributes.get(k)
            old.attributes[k] = (sorted({*have, *v}) if isinstance(v, list) and isinstance(have, list)
                                 else dict(sorted((Counter(have) + Counter(v)).items())) if isinstance(v, dict) and isinstance(have, dict) else v if have is None else have)

    # ------------------------------------------------------------------ components
    def components(self) -> None:
        tree = set(self.file_meta) | {f["path"] for f in self.src.manifest.get("skipped_files", []) if not is_ignored_directory(f["path"])}
        self.compose = self.app("infrastructure", "compose_service")
        contexts: dict[str, list[str]] = defaultdict(list)
        for f in self.compose:
            d = normalize_context(f["source"]["file"], f["attributes"]["build_context"]) if f["attributes"].get("build_context") else None
            if d is not None:
                contexts[d].append(f["id"])
        self.contexts = contexts
        self.app_sources = {p: lang for p, lang in self.source_lang.items() if path_context(p) == "application"}
        self.boundaries: dict[str, Boundary] = find_boundaries(self.app_sources, tree, contexts, self.reg)
        self.projects = [d for d, b in self.boundaries.items() if b.kind != "directory"]

    def _roles(self) -> dict[str, dict[str, list[str]]]:
        """file -> role -> evidence ids, from verified observations in application code."""
        roles: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
        for e in self.entry_points:
            if e.context != "application" or e.verification != "verified":
                continue
            role = {"http_route": "http_api", "application_init": "http_api", "ui_mount": "ui", "cli_command": "cli", "worker_task": "worker", "event_consumer": "worker"}.get(e.type, "started")
            roles[e.file][role] += e.evidence_ids
        return roles

    def classified_components(self) -> list[M.Component]:
        roles = self._roles()
        counts, owned = Counter(s.component_id for s in self.symbols), defaultdict(list)
        for p in sorted(self.file_meta):
            owned[self.component_of(p)].append(p)
        frameworks = defaultdict(list)
        for fw in self.frameworks:
            if fw.kind in ("web_framework", "ui_framework") and fw.usage_level != "declared":
                frameworks[fw.component_id].append(fw.name)
        out = []
        for d, b in self.boundaries.items():
            cid = component_id(d)
            files = [p for p in self.app_sources if (self.component_of(p) == cid if b.kind == "directory" else self.project_of(p) == d)]
            found: dict[str, list[str]] = defaultdict(list)
            for p in files:
                for role, ids in roles.get(p, {}).items():
                    found[role] += ids
            traits = [M.Trait(name=r, evidence_ids=sorted(set(found[r]))) for r in ("http_api", "ui", "worker", "cli") if found[r]]
            if b.packaged:
                traits.append(M.Trait(name="packaged", evidence_ids=b.packaged))
            boxed = sorted({*self.contexts.get(d, []), *(f["id"] for f in self.app("infrastructure", "container_build") if (posixpath.dirname(f["source"]["file"]) or ".") == d)})
            if boxed:
                traits.append(M.Trait(name="containerized", evidence_ids=boxed))
            warnings: list[str] = []
            if b.kind == "directory":
                type_, rule = b.type, b.rule
            else:
                type_, rule = self._project_type(d, files, found, b, frameworks.get(cid, []), warnings)
            text, text_ev = self._docstring(d) if b.kind == "directory" else (None, None)
            parent = None if d == "." else component_id(owner_of(posixpath.dirname(d) + "/x" if "/" in d else "x", [x for x in self.boundaries if x != d]))
            out.append(M.Component(id=cid, name=(self.src.snapshot.name if d == "." else posixpath.basename(d)), path=d, type=type_, boundary=b.kind, parent_id=parent, boundary_rule=b.rule,
                                   classification_rule=rule, confidence=confidence(rule), traits=traits, languages=dict(sorted(Counter(self.source_lang[p] for p in owned[cid] if p in self.source_lang).items())),
                                   file_paths=owned[cid], symbol_count=counts[cid], responsibility=text, responsibility_evidence_id=text_ev, evidence_ids=b.evidence, warnings=warnings))
            if type_ == "unknown":
                self.unknown("component_type", cid, warnings[0] if warnings else "no manifest, entry point or role was observed", b.evidence)
            if parent is not None:
                self.relate("contains", M.EntityRef(kind="component", id=parent), M.EntityRef(kind="component", id=cid), b.evidence, "directory_nesting")
        return out

    def _project_type(self, d: str, files: list[str], found: dict[str, list[str]], b: Boundary, frameworks: list[str], warnings: list[str]) -> tuple[str, str]:
        """Type of a project from the roles observed in it.  Order matters only where stated."""
        runtime = [r for r in ("http_api", "ui", "worker") if found[r]]
        if len(runtime) > 1:
            return "application", "several_traits"
        if runtime:
            return {"http_api": "backend", "ui": "frontend", "worker": "worker"}[runtime[0]], "single_trait"
        has_projects = any(x != d and inside(x, d) for x in self.projects)
        if has_projects and not found["cli"] and (not files or not b.packaged):
            return "repository", "contains_only_components"
        if found["cli"]:
            if b.packaged:
                warnings.append("a distributable package whose only observed role is a command line; it may mainly be a library")
                return "cli", "console_script_only"
            return "cli", "single_trait"
        if frameworks:
            warnings.append(f"uses {', '.join(sorted(frameworks))}, but no route or UI mount was found")
            return "unknown", "not_classified"
        if found["started"]:
            return "application", "started_program"
        if b.packaged and files:
            return "library", "packaged_without_entry"
        return "unknown", "not_classified"

    def _docstring(self, d: str) -> tuple[Optional[str], Optional[str]]:
        """First paragraph of the package docstring: what the authors say the package is for, quoted and redacted."""
        pf = self.src.parsed.get(f"{d}/__init__.py")
        doc = (pf.module_docstring or "").strip().strip("\"'").strip() if pf else ""
        if not doc:
            return None, None
        doc = re.sub(r"^[\w./-]+\.py\s*(?:[—–:-]+\s*)?", "", doc).strip()       # "pkg/__init__.py — " header: a file name, not a purpose
        first = re.sub(r"\s+", " ", doc.split("\n\n")[0])
        return (redact_text(first[:300]), self.reg.structural(S.PARSED_FILES, f"docstring:{d}/__init__.py", "module_docstring", "ast", 1.0, file=f"{d}/__init__.py", line=1)) if first else (None, None)

    # ------------------------------------------------------------------ files, symbols, dependencies
    def files_and_symbols(self) -> None:
        self.files = []
        for p, f in sorted(self.file_meta.items()):
            pf = self.src.parsed.get(p)
            status = "not_applicable" if p not in self.source_lang else "missing" if pf is None else "parsed" if pf.parse_success else "failed"
            self.files.append(M.FileEntry(path=p, language=f.get("language", "Unknown"), kind="source" if p in self.source_lang else "other", context=path_context(p), blob_sha=f.get("sha", ""),
                                          size_bytes=f.get("size_bytes", 0), parse_status=status, component_id=self.component_of(p)))
        located = defaultdict(list)
        for f in self.by_id.values():
            sid = f["source"]["symbol_id"]
            if sid in self.symbol_ids:
                located[sid].append(f["id"])
            elif sid is not None:
                self.unknown("symbol_reference", sid, "a finding names a symbol that the call graph does not contain", [f["id"]])
        self.symbols = []
        for s in sorted(self.src.call_graph["symbols"], key=lambda s: (s["file_path"], s["start_line"], s["symbol_id"])):
            parent = f"{s['file_path']}::{s['scope']}" if s["scope"] else None
            self.symbols.append(M.Symbol(id=s["symbol_id"], qualified_name=s["qualified_name"], name=s["name"], kind=s["kind"], file=s["file_path"], start_line=s["start_line"], end_line=s["end_line"],
                                         parent=parent if parent in self.symbol_ids else None, component_id=self.component_of(s["file_path"]), evidence_ids=sorted(located[s["symbol_id"]])))

    def dependencies(self) -> None:
        self.deps: list[M.Dependency] = []
        self.runtimes = []
        self._packages = []                                     # (project dir, manifest dir, finding)
        fw: dict[tuple[str, str], M.Framework] = {}
        routes = defaultdict(list)
        for f in self.app("api_route"):
            routes[(component_id(self.project_of(f["source"]["file"])), f["technology"])].append(f["id"])
        for f in self.app("dependency"):
            a, proj = f["attributes"], self.project_of(f["source"]["file"])
            cid = component_id(proj)
            if f["subtype"] == "runtime":
                self.runtimes.append({"name": f["name"], "version": a.get("version"), "component_id": cid, "evidence_ids": [f["id"]]})
            if f["subtype"] != "package":
                continue
            usage = a.get("usage") or {}
            level = _LEVELS.get(usage.get("level"), usage.get("level") or "unknown")
            self.deps.append(M.Dependency(name=f["name"], ecosystem=a["ecosystem"], version=a.get("version"), scope=a["scope"], technology=f["technology"], kind=a.get("kind"), usage_level=level,
                                          imported_in_files=usage.get("imported_in_files"), component_id=cid, evidence_ids=[f["id"]]))
            self._packages.append((proj, posixpath.dirname(f["source"]["file"]) or ".", f))
            if a.get("kind") in ("web_framework", "ui_framework", "ai_framework"):
                seen = [i for t in _SAME_AS.get(f["technology"], {f["technology"]}) for i in routes.pop((cid, t), [])]
                self._framework(fw, f["technology"], a["kind"], level, cid, [f["id"], *seen])
        for (cid, tech), ids in routes.items():                 # used in code, but no manifest of this project declares it
            if tech:
                self._framework(fw, tech, "web_framework", "initialized", cid, ids)
        self.deps.sort(key=lambda d: (d.component_id, d.ecosystem, d.name, d.scope, d.evidence_ids))
        self.runtimes.sort(key=lambda r: (r["component_id"], r["name"], r["evidence_ids"]))
        self.frameworks = sorted(fw.values(), key=lambda x: (x.component_id, x.name))

    @staticmethod
    def _framework(fw: dict, name: str, kind: str, level: str, cid: str, ids: list[str]) -> None:
        order = ["unknown", "declared", "imported", "initialized", "operation"]
        old = fw.get((cid, name))
        best = max([level] + ([old.usage_level] if old else []), key=order.index)
        fw[(cid, name)] = M.Framework(name=name, kind=kind, usage_level=best, component_id=cid, evidence_ids=sorted({*ids, *(old.evidence_ids if old else [])}))

    # ------------------------------------------------------------------ entry points
    def entry(self, type_: str, name: str, file: str, line: int, conf: float, evidence: list[str], handler: Optional[str], unresolved: bool, verified: bool, key: str, **extra: Any) -> M.EntryPoint:
        handler = handler if handler in self.symbol_ids else None
        ep = M.EntryPoint(id=stable_id("ep", type_, file, key), type=type_, name=name, file=file, line=line, component_id=self.component_of(file), handler_symbol=handler,
                          handler_resolution="established" if handler else "unresolved" if unresolved else "no_symbol", verification="verified" if verified and path_context(file) == "application" else "candidate",
                          context=path_context(file), confidence=conf, evidence_ids=sorted(set(evidence)), **extra)
        self.entry_points.append(ep)
        return ep

    def find_entry_points(self) -> None:
        self.entry_points: list[M.EntryPoint] = []
        self.merged_candidates = 0
        handled = {r["source"]: r for r in self.phase2_rels["handled_by"]}
        route_files = set()
        for f in (f for f in self.findings["api_route"] if f["subtype"] == "http_endpoint"):
            a, s, rel = f["attributes"], f["source"], handled.get(f["id"])
            target, named = (rel or {}).get("target"), a.get("handler") not in (None, "<inline>")
            ep = self.entry("http_route", f["name"], s["file"], s["start_line"], f["confidence"], [f["id"]], target, named, f["confidence"] >= _VERIFIED_FROM, f["id"],
                            route=M.RouteInfo(method=a.get("method"), path=a.get("path"), full_paths=a.get("full_paths") or [], framework=f["technology"]))
            route_files.add(s["file"])
            if ep.handler_symbol:
                self.relate("serves_route", M.EntityRef(kind="symbol", id=ep.handler_symbol), M.EntityRef(kind="entry_point", id=ep.id), [f["id"]], rel["rule"])
            elif named:
                self.unknown("route_handler", ep.id, f"handler {a['handler']!r} of {f['name']} could not be tied to a definition", [f["id"]])
        for f in self.findings["messaging"]:
            type_ = {"task": "worker_task", "consumer": "event_consumer", "scheduled_task": "scheduled_task"}.get(f["subtype"])
            if type_ is None:
                continue
            s, a = f["source"], f["attributes"]
            handler = a.get("handler_symbol") or next(iter(self._actors.get(("consumes", f["id"]), [])), None) or s["symbol_id"]
            self.entry(type_, f["name"], s["file"], s["start_line"], f["confidence"], [f["id"]], handler, handler is None, f["confidence"] >= _VERIFIED_FROM, f["id"], schedule=a.get("trigger"))
        for c in self.src.entry_points:
            if c["entry_type"] == "web_routes" and c["file_path"] in route_files:
                self.merged_candidates += 1                    # the same routes, described more precisely by Phase 2
                continue
            rule = f"entry_{c['confidence']}"
            ids = [self.reg.structural(S.ENTRY_POINTS, f"{c['file_path']}|{e['kind']}#{i}", e["kind"], "text" if e["kind"] in _TEXT_RULES else "ast", confidence(rule), file=c["file_path"], line=e["line"]) for i, e in enumerate(c["evidence"])]
            type_ = _EP_TYPE.get((c["entry_type"], c["mechanism"])) or _EP_TYPE.get(c["entry_type"], "main_module")
            self.entry(type_, c["file_path"], c["file_path"], max(1, c["evidence"][0]["line"]), confidence(rule), ids, c["symbol"], False, c["confidence"] == "high", "phase1b")
        self.entry_points.sort(key=lambda e: (e.file, e.line, e.type, e.name, e.id))

    # ------------------------------------------------------------------ data stores
    def _declared(self, kind: str, groups: dict[tuple[str, str], dict], new) -> None:
        """Attach declared packages to the clients seen in code; a package nobody uses gets an entry that says ``declared``."""
        for proj, base, f in self._packages:
            tech = f["technology"]
            if f["attributes"].get("kind") != kind or tech in _SCHEDULERS:
                continue
            names = _SAME_AS.get(tech, {tech}) | {tech}
            match = [k for k in groups if k[1] in names and (k[0] == proj or inside(k[0], base)) and groups[k]["code"]]
            for k in match or [(proj, tech)]:
                g = groups.setdefault(k, new())
                g["usage"].declared.append(f["id"])
                if not g["code"] and (f["attributes"].get("usage") or {}).get("level") not in (None, "declared_only", "unknown"):
                    g["imported"] = True

    @staticmethod
    def _level(g: dict) -> str:
        u = g["usage"]
        return "operation" if u.operation else "initialized" if u.initialized or u.definition else "imported" if g["imported"] else "declared"

    def _usage_entity(self, g: dict) -> dict:
        u = g["usage"]
        for k in ("declared", "initialized", "operation", "definition"):
            setattr(u, k, sorted(set(getattr(u, k))))
        ids = u.operation or u.initialized or u.definition or u.declared
        return {"usage_level": self._level(g), "usage": u, "confidence": max(self.reg.refs[i].confidence for i in ids)}

    def data(self) -> None:
        new = lambda: {"usage": M.ClientUsage(), "code": False, "imported": False, "engines": set(), "unidentified": 0, "ops": Counter(), "targets": set()}   # noqa: E731
        groups: dict[tuple[str, str], dict] = {}
        transactions = []
        for f in self.app("database"):
            if f["subtype"] == "transaction":
                transactions.append(f)
                continue
            a = f["attributes"]
            g = groups.setdefault((self.project_of(f["source"]["file"]), f["technology"]), new())
            g["code"] = True
            getattr(g["usage"], {"operation": "operation", "initialized": "initialized"}.get(f["observation"], "definition")).append(f["id"])
            if a.get("database"):
                g["engines"].add(a["database"])
            elif f["subtype"] == "connection":
                g["unidentified"] += 1
            if f["subtype"] == "operation":
                g["ops"][a["operation"]] += 1
            g["targets"].update(a.get("tables") or [x for x in (a.get("target"), f["name"] if f["subtype"] == "model" else None) if x][:1])
        for f in transactions:
            key = (self.project_of(f["source"]["file"]), f["technology"])
            if key in groups:
                groups[key]["usage"].operation.append(f["id"])
                groups[key]["ops"]["transaction"] += 1
            else:
                self.unknown("transaction", f["name"], f"{f['technology']} transaction without an identifiable database client", [f["id"]])
        self._declared("database", groups, new)
        self.data_stores = []
        for (proj, tech), g in sorted(groups.items()):
            self.data_stores.append(M.DataStore(id=f"db:{proj}:{tech}", client=tech, databases=sorted(g["engines"]), unidentified_connections=g["unidentified"], component_id=component_id(proj), operations=dict(sorted(g["ops"].items())),
                                                targets=sorted(g["targets"]), **self._usage_entity(g)))
        for f in self.app("database", "operation", "transaction", "connection"):
            proj, a = self.project_of(f["source"]["file"]), f["attributes"]
            if (proj, f["technology"]) not in groups:
                continue
            op = a.get("operation")
            type_ = "reads_from" if op == "read" else "writes_to" if op in _WRITES else "connects_to"
            extra = {"operations": {op: 1}} if op else {}
            targets = a.get("tables") or ([a["target"]] if a.get("target") else [])
            self.relate(type_, self.actor(f), M.EntityRef(kind="data_store", id=f"db:{proj}:{f['technology']}"), [f["id"]], f["rule"], conf=f["confidence"], **extra, **({"targets": targets} if targets else {}))

    # ------------------------------------------------------------------ external HTTP
    def http(self) -> None:
        local_names = {f["name"] for f in self.compose} | {f["attributes"]["resource"] for f in self.app("infrastructure", "k8s_resource") if f["attributes"].get("kind") == "Service"}
        groups: dict[str, dict] = {}
        for f in self.app("external_http"):
            a, proj = f["attributes"], self.project_of(f["source"]["file"])
            host, env = a.get("host"), a.get("env_vars") or []
            if f["subtype"] == "client" and not host and not env:
                continue                                        # creating a client says nothing about a destination
            if host:
                key, name = f"svc:{host}", host
                scope = "internal" if host in local_names else a["destination_scope"]
            elif a["destination_scope"] == "same_origin":
                key, name, scope = f"svc:same-origin:{proj}", "same origin (relative URL)", "internal"
            elif env:
                key, name, scope = f"svc:env:{proj}:{','.join(env)}", f"address from {', '.join(env)}", "unknown"
            else:
                key, name, scope = f"svc:?:{proj}:{f['technology']}", f"unknown destination ({f['technology']})", "unknown"
            g = groups.setdefault(key, {"name": name, "host": host, "scope": scope, "ids": [], "urls": set(), "known": None, "dynamic": [], "env": set(), "clients": set(), "methods": set(), "callers": set()})
            g["ids"].append(f["id"])
            g["env"].update(env)
            g["clients"].add(f["technology"])
            g["known"] = g["known"] or a.get("service")
            if a.get("method"):
                g["methods"].add(a["method"])
            if host and (m := re.match(r"([a-z][\w+.-]*://[^/?#]+)", a.get("url") or "")):
                g["urls"].add(redact_text(m.group(1)))
            who = self.actor(f)
            if who.kind == "symbol":
                g["callers"].add(who.id)
            if f["subtype"] != "client":
                self.relate("calls_external", who, M.EntityRef(kind="external_service", id=key), [f["id"]], f["rule"], conf=f["confidence"], **({"methods": [a["method"]]} if a.get("method") else {}))
                if not host and a["destination_scope"] != "same_origin":
                    g["dynamic"].append(f["id"])
        for k, g in groups.items():
            if g["dynamic"]:
                self.unknown("http_destination", k, f"{len(g['dynamic'])} request(s) to a host that is computed at run time", g["dynamic"])
        self.external = [M.ExternalService(id=k, name=g["name"], host=g["host"], scope=g["scope"], base_urls=sorted(g["urls"]), known_service=g["known"], env_vars=sorted(g["env"]), clients=sorted(g["clients"]),
                                           methods=sorted(g["methods"]), calling_symbols=sorted(g["callers"]), confidence=max(self.reg.refs[i].confidence for i in g["ids"]), evidence_ids=sorted(g["ids"]))
                         for k, g in sorted(groups.items())]

    # ------------------------------------------------------------------ messaging
    def messaging(self) -> None:
        new = lambda: {"usage": M.ClientUsage(), "code": False, "imported": False, "systems": set()}   # noqa: E731
        brokers: dict[tuple[str, str], dict] = {}
        channels: dict[str, dict] = {}
        for f in self.app("messaging", "broker_client", "producer", "consumer", "task"):
            a, proj, tech = f["attributes"], self.project_of(f["source"]["file"]), f["technology"]
            b = brokers.setdefault((proj, tech), new())
            b["code"] = True
            getattr(b["usage"], {"operation": "operation", "initialized": "initialized"}.get(f["observation"], "definition")).append(f["id"])
            if a.get("broker"):
                b["systems"].add(a["broker"])
            if f["subtype"] == "broker_client":
                self.relate("connects_to", self.actor(f), M.EntityRef(kind="broker", id=f"broker:{proj}:{tech}"), [f["id"]], f["rule"], conf=f["confidence"])
                continue
            system, name = a["broker"] if a.get("broker") in _SHARED_SYSTEMS else tech, a.get("channel")
            key = f"chan:{system}:{name}" if name else f"chan:{system}:?{proj}"
            c = channels.setdefault(key, {"name": name, "system": system, "kind": None, "producers": set(), "consumers": set(), "ids": []})
            c["ids"].append(f["id"])
            c["kind"] = c["kind"] or a.get("messaging_kind")
            side, rels, type_ = ("producers", ("publishes_to", "enqueues"), "publishes_to") if f["subtype"] == "producer" else ("consumers", ("consumes",), "consumes_from")
            actors = sorted({s for t in rels for s in self._actors.get((t, f["id"]), []) if s in self.symbol_ids}) or [None]
            for sid in actors:
                who = self.actor(f, sid)
                c[side].add(who.id)
                self.relate(type_, who, M.EntityRef(kind="channel", id=key), [f["id"]], f["rule"], conf=f["confidence"])
        self._declared("messaging", brokers, new)
        self.brokers = [M.Broker(id=f"broker:{p}:{t}", client=t, systems=sorted(g["systems"]), component_id=component_id(p), **self._usage_entity(g)) for (p, t), g in sorted(brokers.items())]
        self.channels = []
        for key, c in sorted(channels.items()):
            linked = bool(c["name"] and c["producers"] and c["consumers"])
            self.channels.append(M.Channel(id=key, name=c["name"], system=c["system"], kind=c["kind"], producers=sorted(c["producers"]), consumers=sorted(c["consumers"]), link="inferred" if linked else "unresolved", evidence_ids=sorted(c["ids"])))
            if not linked:
                why = "the code does not name the queue or topic" if not c["name"] else "no consumer was found in this repository" if c["producers"] else "no producer was found in this repository"
                self.unknown("channel_link", key, why, c["ids"])
        for t in ("enqueues", "schedules"):
            for r in self.phase2_rels[t]:
                f = self.by_id[r["evidence"][0]]
                if f["source"]["context"] != "application":
                    continue
                target = M.EntityRef(kind="symbol", id=r["target"]) if r["target"] in self.symbol_ids else None
                task = r["attributes"].get("task")
                self.relate(t, self.actor(f), target, r["evidence"], r["rule"] if target else "rel_unresolved", "established" if target else "unresolved", variant=None if target else f["id"],
                            explanation=None if target else f"the target {task or ''} could not be tied to a definition".replace("  ", " "), **({"in_process": True} if r["attributes"].get("in_process") else {}))

    # ------------------------------------------------------------------ infrastructure
    def infra(self) -> None:
        self.infrastructure = []
        ref = lambda f: M.EntityRef(kind="infrastructure", id=f"infra:{f['id']}")   # noqa: E731
        fs = self.findings["infrastructure"]
        for f in fs:
            self.infrastructure.append(M.Infrastructure(id=f"infra:{f['id']}", kind=f["subtype"], name=f["name"], technology=f["technology"], file=f["source"]["file"], context=f["source"]["context"],
                                                        attributes=scrub({k: v for k, v in sorted(f["attributes"].items()) if v not in (None, [], {})}), evidence_ids=[f["id"]]))
        self.infrastructure.sort(key=lambda i: (i.kind, i.file, i.name, i.id))
        for old, new in _INFRA_RELS.items():
            for r in self.phase2_rels[old]:
                if r["source"] not in self.by_id:
                    continue
                target = ref(self.by_id[r["target"]]) if r["target"] in self.by_id else None
                name = next((str(v) for k, v in r["attributes"].items() if k in ("service", "job", "resource", "stage") and v), "")
                self.relate(new, ref(self.by_id[r["source"]]), target, r["evidence"], r["rule"], "established" if target else "unresolved", variant=[old, None if target else name],
                            explanation=None if target else f"names {name!r}, which no configuration file of the repository defines")
        services = {(f["source"]["file"], f["name"]): f for f in fs if f["subtype"] == "compose_service"}
        for f in fs:
            if f["subtype"] in ("compose_volume", "compose_network"):
                for s in f["attributes"].get("used_by") or []:
                    if (svc := services.get((f["source"]["file"], s))) is not None:
                        self.relate("mounts" if f["subtype"] == "compose_volume" else "connects_to", ref(svc), ref(f), [svc["id"], f["id"]], "rel_config")
        builds = {f["source"]["file"]: f for f in fs if f["subtype"] == "container_build" and f["attributes"].get("is_final_stage")}
        for f in services.values():
            ctx = f["attributes"].get("build_context")
            d = normalize_context(f["source"]["file"], ctx) if ctx else None
            if d is None:
                continue
            dockerfile = posixpath.normpath(posixpath.join(d, f["attributes"].get("dockerfile") or "Dockerfile"))
            if dockerfile in builds:
                self.relate("built_from", ref(f), ref(builds[dockerfile]), [f["id"], builds[dockerfile]["id"]], "rel_config")
            if d in self.boundaries and f["source"]["context"] == "application":
                self.relate("configured_by", M.EntityRef(kind="component", id=component_id(d)), ref(f), [f["id"]], "rel_config")
        for path, f in builds.items():
            d = posixpath.dirname(path) or "."
            if d in self.projects and f["source"]["context"] == "application":
                self.relate("configured_by", M.EntityRef(kind="component", id=component_id(d)), ref(f), [f["id"]], f["rule"], conf=f["confidence"])

    # ------------------------------------------------------------------ code structure
    def structure(self) -> None:
        file_ref = lambda p: M.EntityRef(kind="file", id=p)   # noqa: E731
        sym_ref = lambda s: M.EntityRef(kind="symbol", id=s)   # noqa: E731
        facts, self.rejected_imports = resolve_imports(self.src)
        visible: dict[str, set[str]] = defaultdict(set)         # file -> files whose definitions it can name
        dirs: dict[str, set[str]] = defaultdict(set)
        for p in self.source_lang:
            dirs[posixpath.dirname(p)].add(p)
        for fact in facts:
            if not fact.ambiguous:
                visible[fact.from_file].update(fact.targets, {p for p in dirs[fact.package_dir] if self.source_lang[p] == "Go"} if fact.package_dir is not None else ())
        for p, lang in self.source_lang.items():
            if lang in ("Go", "Java"):                          # the files of one package see each other without an import
                visible[p] |= {q for q in dirs[posixpath.dirname(p)] if self.source_lang[q] == lang}
        self.import_counts = Counter(f.status for f in facts)
        for fact in facts:
            if fact.status in ("external", "unresolved"):
                continue
            ev = self.reg.structural(S.IMPORTS, fact.record_id, "import_statement", "ast", 0.95, file=fact.from_file, line=fact.line)
            if fact.ambiguous:
                self.relate("imports", file_ref(fact.from_file), None, [ev], "import_ambiguous", "ambiguous", candidates=[file_ref(t) for t in fact.targets],
                            explanation=f"{fact.module!r} fits {len(fact.targets)} files")
                continue
            for t in fact.targets:
                self.relate("imports", file_ref(fact.from_file), file_ref(t), [ev], "import_exact")
            if path_context(fact.from_file) == "application":
                mine = self.component_of(fact.from_file)
                for other in {self.component_of(t) for t in fact.targets if path_context(t) == "application"} | ({self.component_of(f"{fact.package_dir}/x" if fact.package_dir else "x")} if fact.package_dir is not None else set()):
                    if other != mine:
                        self.relate("depends_on", M.EntityRef(kind="component", id=mine), M.EntityRef(kind="component", id=other), [ev], "aggregated_imports")
        # --- router mounts between files
        for f in (f for f in self.findings["api_route"] if f["subtype"] == "router_mount"):
            t = f["attributes"].get("mounted_defined_in")
            if t in self.file_meta and t != f["source"]["file"]:
                self.relate("mounts", file_ref(f["source"]["file"]), file_ref(t), [f["id"]], f["rule"], conf=f["confidence"], **({"paths": [f["attributes"]["path"]]} if f["attributes"].get("path") else {}))
        # --- calls
        self.calls: Counter = Counter()
        by_symbol = {s.id: s for s in self.symbols}

        def stopped(e: dict, reason: str) -> None:
            if (s := by_symbol.get(e["caller_symbol"])) is None:
                return
            if reason == "external_import":
                s.library_calls += 1
            else:
                s.unresolved_calls.append(M.UnresolvedCall(name=e["callee_chain"] or e["callee_name"], reason=reason, line=e["call_line"] if e["line_exact"] and e["call_line"] else None))

        seen: Counter = Counter()
        for e in self.src.call_graph["edges"]:
            kind = e["basis"] if e["status"] == "resolved" else e["status"]
            rule, cands = f"call_{kind}", sorted({c for c in e["candidates"] if c in self.symbol_ids})
            if "repo_wide" in e["evidence"]:
                # Phase 1B's last resort: equal names anywhere, even across languages.  Not a relationship unless the
                # caller can actually see the definition.
                seen_files = visible[e["caller_file"]] | {e["caller_file"]}
                cands = [c for c in cands if c.split("::")[0] in seen_files]
                if (e["callee_symbol"] or "").split("::")[0] not in seen_files if e["status"] == "resolved" else len(cands) < 2:
                    self.calls["name_only_rejected"] += 1
                    stopped(e, "name_only")
                    continue
                rule = "call_imported_name" if e["status"] == "resolved" else rule
            elif kind == "established" and self.source_lang.get(e["caller_file"]) != "Python":
                kind, rule = "inferred", "call_same_file_name"
            self.calls[kind] += 1
            base = f"{e['caller_symbol']}|{e['callee_chain'] or e['callee_name']}"
            record = f"{base}#{seen[base]}"
            seen[base] += 1
            if e["status"] == "unresolved":
                stopped(e, e["reason"] or "unknown")
            if e["status"] == "unresolved" or e["caller_symbol"] not in self.symbol_ids:
                continue
            if (e["callee_symbol"] not in self.symbol_ids) if e["status"] == "resolved" else len(cands) < 2:
                continue
            ev = self.reg.structural(S.CALL_GRAPH, record, e["evidence"] or "call_resolution", "static_resolution", confidence(rule), file=e["caller_file"], line=e["call_line"])
            if e["status"] == "resolved":
                self.relate("calls", sym_ref(e["caller_symbol"]), sym_ref(e["callee_symbol"]), [ev], rule, kind)
            else:
                self.relate("calls", sym_ref(e["caller_symbol"]), None, [ev], rule, "ambiguous", candidates=[sym_ref(c) for c in cands], explanation=f"{e['callee_name']!r} has several definitions")
        for s in self.symbols:
            s.unresolved_calls.sort(key=lambda c: (c.line or 0, c.name, c.reason))
        # --- inheritance
        resolver = Resolver(list(self.src.parsed.values()), package_dirs_of(self.src.manifest))
        for path, pf in self.src.parsed.items():
            for c in pf.classes:
                sid = make_symbol_id(path, "", c.name)
                for base in dict.fromkeys(c.base_classes):
                    hit = resolver.resolve_class_ref(path, base)
                    target = make_symbol_id(hit[0], "", hit[1]) if hit else None
                    if target in self.symbol_ids and sid in self.symbol_ids and target != sid:
                        ev = self.reg.structural(S.PARSED_FILES, f"base:{sid}<{base}", "class_definition", "ast", confidence("base_class_resolved"), file=path, line=c.start_line, end=c.end_line)
                        self.relate("inherits", sym_ref(sid), sym_ref(target), [ev], "base_class_resolved")

    # ------------------------------------------------------------------ completeness
    def completeness(self, rels: list[M.Relationship], components: list[M.Component]) -> M.Completeness:
        src, m = self.src, self.src.manifest
        skipped = m.get("skipped_files", [])
        reasons: list[str] = []
        warnings: list[str] = []
        why: Counter = Counter()
        for f in skipped:
            r = f.get("reason", "")
            why["empty file" if not f.get("size_bytes") and r.startswith("content fetch") else "not downloaded (binary, undecodable or API error)" if r.startswith("content fetch") else r.split(":")[0]] += 1
        status = Counter(f.parse_status for f in self.files)
        missing = [a.name for a in src.artifacts.values() if a.status != "ok"]
        reasons += [f"{a.name} is {a.status}" + (f": {a.detail}" if a.detail else "") for a in src.artifacts.values() if a.status != "ok"]
        stages = [M.Stage(name="ingestion", status="partial" if m.get("errors") or src.snapshot.tree_truncated or why["total size limit reached"] else "ok", detail=src.snapshot.status)]
        if m.get("errors"):
            reasons.append(f"{len(m['errors'])} file(s) could not be downloaded")
        if src.snapshot.tree_truncated:
            reasons.append("GitHub truncated the file tree")
        if why["total size limit reached"]:
            reasons.append(f"{why['total size limit reached']} file(s) were dropped by the total size limit")
        broken = status["failed"] + status["missing"]
        stages.append(M.Stage(name="parsing", status="partial" if broken else "ok", version=f"schema {src.artifacts[S.PARSE_MANIFEST].schema_version}", detail=f"{status['parsed']} of {status['parsed'] + broken} source files"))
        if broken:
            reasons.append(f"{broken} source file(s) could not be parsed")
            for f in self.files:
                if f.parse_status in ("failed", "missing"):
                    self.unknown("file", f.path, f"parsing: {f.parse_status}")
        for name, art in (("symbol and call graph", S.CALL_GRAPH), ("import graph", S.IMPORTS), ("entry points", S.ENTRY_POINTS), ("evidence extraction", S.EVIDENCE)):
            a = src.artifacts[art]
            stages.append(M.Stage(name=name, status="ok" if a.status == "ok" else "missing" if a.status == "missing" else "failed", detail=a.detail))
        for x in src.evidence.get("extractors", []):
            ok = x["status"] == "ok"
            stages.append(M.Stage(name=f"extractor: {x['name']}", status="ok" if ok else "failed", version=x["version"], detail=f"{x['findings']} findings"))
            if not ok:
                reasons.append(f"extractor {x['name']} failed; its findings are incomplete")
        if not src.snapshot.pinned:
            warnings.append(f"Snapshot is {src.snapshot.status}: {src.snapshot.reason or 'no commit SHA'}. Evidence cannot be tied to a commit.")
        for kind, n in sorted((src.evidence.get("metrics", {}).get("warnings_by_kind") or {}).items()):
            warnings.append(f"evidence extraction: {kind} ({n})")
        unsupported = Counter(self.source_lang[p] for p, pf in src.parsed.items() if src.ok(S.EVIDENCE) and self.source_lang[p] not in SUPPORTED_LANGUAGES)
        limitations = [*LIMITATIONS, *(f"{lang}: {n} file(s) were parsed for symbols only; there is no route, database, HTTP or messaging extraction for this language." for lang, n in sorted(unsupported.items()))]
        for lang, n in sorted(unsupported.items()):
            self.unknown("unsupported_language", lang, f"{n} source file(s) without evidence extraction")
        if self.calls["name_only_rejected"]:
            warnings.append(f"call graph: {self.calls['name_only_rejected']} call(s) matched to a definition only because the names are equal are not used")
        if self.rejected_imports:
            warnings.append(f"import graph: {self.rejected_imports} target(s) that were matched by file name only are not used")
        ext = Counter(posixpath.splitext(f["path"])[1] or "(none)" for f in skipped if f.get("reason", "").startswith("unsupported extension"))
        outside = Counter(c for c, fs in self.findings.items() for f in fs if f["source"]["context"] != "application")
        return M.Completeness(
            status="partial" if reasons else "complete", reasons=reasons, stages=stages, missing_artifacts=missing,
            files={"discovered": m.get("ingestion_stats", {}).get("total_files_in_repo", len(self.files) + len(skipped)), "ingested": len(self.files), "skipped": len(skipped), "skipped_by_reason": dict(sorted(why.items())),
                   "unsupported_extensions": dict(sorted(ext.items())), "source": len(self.source_lang), "parsed": status["parsed"], "parse_failed": status["failed"], "parse_missing": status["missing"], "without_evidence_extraction": dict(sorted(unsupported.items()))},
            calls={"considered": sum(self.calls.values()), **{k: self.calls[k] for k in ("established", "inferred", "ambiguous", "unresolved", "name_only_rejected")}, "unresolved_by_reason": dict(sorted(Counter(e["reason"] for e in src.call_graph["edges"] if e["status"] == "unresolved").items()))},
            imports={k: self.import_counts[k] for k in ("established", "ambiguous", "unresolved", "external")} | {"rejected_name_guesses": self.rejected_imports},
            entities={"components": len(components), "files": len(self.files), "symbols": len(self.symbols), "entry_points": len(self.entry_points), "entry_points_verified": sum(e.verification == "verified" for e in self.entry_points),
                      "api_routes": sum(e.route is not None for e in self.entry_points), "data_stores": len(self.data_stores), "external_services": len(self.external), "brokers": len(self.brokers), "channels": len(self.channels),
                      "infrastructure": len(self.infrastructure), "dependencies": len(self.deps), "evidence": len(self.reg.refs), "unknowns": len(self.unknowns)},
            findings={**{c: len(self.findings[c]) for c in sorted(self.findings)}, "outside_application_code": sum(outside.values()), "entry_candidates_merged_into_routes": self.merged_candidates},
            relationships_by_type=dict(sorted(Counter(r.type for r in rels).items())), relationships_by_resolution=dict(sorted(Counter(r.resolution for r in rels).items())),
            limitations=limitations, warnings=warnings,
        )

    # ------------------------------------------------------------------ assembly
    def build(self) -> M.RepoBlueprint:
        start = time.perf_counter()
        self.components()
        self.find_entry_points()
        self.files_and_symbols()
        self.dependencies()
        self.data()
        self.http()
        self.messaging()
        self.infra()
        self.structure()
        components = self.classified_components()
        rels = sorted(self._rels.values(), key=lambda r: (r.type, r.source.kind, r.source.id, r.target.id if r.target else "", r.id))
        report = self.completeness(rels, components)
        self.unknowns.sort(key=lambda u: (u.kind, u.subject, u.detail, u.evidence_ids))
        report.entities["unknowns"] = len(self.unknowns)
        arts = self.src.artifacts
        versions = {"codeautopsy": config.CODEAUTOPSY_VERSION, "blueprint_schema": str(M.BLUEPRINT_SCHEMA_VERSION), "parser_schema": str(arts[S.PARSE_MANIFEST].schema_version), "evidence_schema": str(arts[S.EVIDENCE].schema_version)}
        versions |= {f"extractor:{x['name']}": x["version"] for x in self.src.evidence.get("extractors", [])}
        bp = M.RepoBlueprint(
            generation=M.Generation(generated_at=datetime.now(timezone.utc).isoformat(), duration_ms=0), snapshot=self.src.snapshot, content_fingerprint=self.src.fingerprint, reproducible=self.src.snapshot.pinned,
            analyzer_versions=versions, sources=sorted(arts.values(), key=lambda a: a.name), completeness=report,
            inventory=M.Inventory(languages=dict(sorted(Counter(self.source_lang.values()).items())), frameworks=self.frameworks, runtimes=self.runtimes, dependencies=self.deps, files=self.files),
            components=components, entry_points=self.entry_points, data_stores=self.data_stores, external_services=self.external, brokers=self.brokers, channels=self.channels, infrastructure=self.infrastructure,
            symbols=self.symbols, relationships=rels, unknowns=self.unknowns, coverage=self.src.evidence.get("coverage", []), confidence_rules=rule_table(), evidence=dict(sorted(self.reg.refs.items())),
        )
        bp.content_hash = content_hash(bp)
        bp.generation.duration_ms = round((time.perf_counter() - start) * 1000, 1)
        return bp


def content_hash(bp: M.RepoBlueprint) -> str:
    """Identity of the blueprint's content.

    Left out: when it was generated, when the repository was ingested, under which name the commit was requested
    (``main`` and the SHA itself lead to the same content), and the digests of the input files, which detect stale
    blueprints but depend on record order.
    """
    data = bp.model_dump(mode="json", exclude={"generation": True, "content_hash": True, "snapshot": {"ingested_at", "requested_ref", "default_branch"}, "sources": {"__all__": {"digest"}}})
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def build(repo_folder: Path) -> M.RepoBlueprint:
    """Build the blueprint of a parsed repository in memory.  Does not validate references and writes nothing.

    Raises:
        BlueprintSourceError: a required artifact cannot be used.
    """
    return BlueprintBuilder(S.load_sources(repo_folder)).build()
