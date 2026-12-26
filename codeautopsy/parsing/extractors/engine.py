"""
parsing/extractors/engine.py — runs the extractors and assembles ``repository_evidence.json``.

Guarantees
----------
* **Isolation** — an extractor that raises is marked ``failed``; what it had found so far is kept and every
  other extractor still runs.
* **Determinism** — the same files give byte-identical output except for the ``run`` object (timestamp, timings).
* **Complete shape** — every category is present, empty ones as ``[]``.
* **Scrubbing** — every name and attribute passes through redaction.scrub as a last line of defence.
"""

from __future__ import annotations

import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import PurePosixPath
from typing import Callable, Iterable, Optional

from parsing import ParsedFile
from parsing.extractors.base import Extractor, Link
from parsing.extractors.context import RepoContext
from parsing.extractors.infrastructure import is_compose, is_dockerfile, is_gitlab_ci, is_workflow
from parsing.extractors.manifests import IMPORT_NAME, norm_py
from parsing.extractors.models import CATEGORIES, EVIDENCE_SCHEMA_VERSION, Finding, Relationship, assign_ids, relationship_id, sort_key, to_dict
from parsing.extractors.policy import CONFIDENCE, confidence
from parsing.extractors.redaction import redact_text, scrub
from parsing.extractors.registry import EXTRACTORS
from utils.logger import get_logger

logger = get_logger(__name__)

MAX_FINDINGS_PER_EXTRACTOR = 20_000

#: technologies reported by source extractors under another name than the package label in manifests.KNOWN
_SAME_AS = {"Redis client": {"redis-py", "Redis Pub/Sub"}, "Spring MVC": {"Spring"}, "Spring WebFlux": {"Spring", "WebClient"}, "Spring Data JPA": {"Spring Data JPA", "JPA"},
            "aiohttp": {"aiohttp"}, "FastAPI": {"FastAPI", "FastAPI BackgroundTasks"}, "sqlx": {"sqlx"}}


def extract_evidence(
    parsed_files: list[ParsedFile],
    read: Callable[[str], Optional[str]],
    inventory: list[str],
    owner: str = "",
    name: str = "",
    commit_sha: Optional[str] = None,
    snapshot_id: Optional[str] = None,
    extractors: Optional[list[type[Extractor]]] = None,
    package_dirs: Iterable[str] = (),
) -> dict:
    """Run all extractors over one repository snapshot.

    Args:
        parsed_files: Phase 1B parser output (symbols and Python imports are reused, nothing is re-derived).
        read:         ``path -> text`` for an ingested file; returns None when unreadable.
        inventory:    every ingested path, including configuration files the parsers never see.
        commit_sha:   the pinned commit of the snapshot; None for unpinned and pre-Phase-3 ingestions.
        snapshot_id:  fingerprint of all (path, blob sha) pairs; identifies the snapshot without a commit.
        extractors:   override for tests; defaults to the registry.
        package_dirs: Python packages known from the Git tree (``symbol_resolver.package_dirs_of``).

    Returns:
        The JSON-serialisable evidence document (see project-records/EVIDENCE.md).
    """
    t0 = time.perf_counter()
    ctx = RepoContext(parsed_files, read, inventory, package_dirs)
    t1 = time.perf_counter()
    ctx.load_sources()
    timings = {"symbol_index": t1 - t0, "source_walk": time.perf_counter() - t1}

    findings: list[Finding] = []
    links: list[Link] = []
    reports = []
    for cls in extractors if extractors is not None else EXTRACTORS:
        ex, start, status = cls(ctx), time.perf_counter(), "ok"
        try:
            ex.extract()
        except Exception as exc:                                   # noqa: BLE001 — isolation is the point
            status = "failed"
            logger.exception("Extractor %s failed; keeping its %d finding(s) so far.", cls.name, len(ex.findings))
            ctx.warn("extractor_failed", "", f"{cls.name}: {type(exc).__name__}")
        if len(ex.findings) > MAX_FINDINGS_PER_EXTRACTOR:
            ctx.warn("finding_limit", "", f"{cls.name}: {len(ex.findings)} findings, kept the first {MAX_FINDINGS_PER_EXTRACTOR}")
            ex.findings = ex.findings[:MAX_FINDINGS_PER_EXTRACTOR]
        timings[cls.name] = time.perf_counter() - start
        findings += ex.findings
        links += ex.links
        reports.append({"name": cls.name, "version": cls.version, "status": status, "findings": len(ex.findings), "files_inspected": len(ex.files_inspected)})

    for f in findings:
        f.name = redact_text(f.name)
        f.attributes = scrub(f.attributes)
    assign_ids(findings)
    _usage(ctx, findings)
    rels = _relationships(findings, links)
    findings.sort(key=sort_key)

    if not any(is_dockerfile(p) or is_compose(p) or is_workflow(p) or is_gitlab_ci(p) for p in inventory):
        ctx.warn("no_infrastructure_files", "", "no Docker/Compose/CI file in the ingested inventory: the repository has none, or it was ingested before Phase 2 (re-ingest to find out)")

    grouped = {c: [to_dict(f) for f in findings if f.category == c] for c in CATEGORIES}
    doc = {
        "schema_version": EVIDENCE_SCHEMA_VERSION,
        "repository": {"owner": owner, "name": name, "commit_sha": commit_sha, "snapshot_id": snapshot_id},
        "run": {"generated_at": datetime.now(timezone.utc).isoformat(), "duration_ms": {k: round(v * 1000, 1) for k, v in timings.items()},
                "total_ms": round((time.perf_counter() - t0) * 1000, 1)},
        "extractors": reports,
        "findings": grouped,
        "relationships": [to_dict(r) for r in rels],
        "metrics": _metrics(ctx, findings, rels, reports),
        "coverage": [{"extractor": cls.name, **row} for cls in (extractors if extractors is not None else EXTRACTORS) for row in cls.coverage],
        "confidence_rules": {k: {"value": v, "meaning": d} for k, (v, d) in CONFIDENCE.items()},
        "warnings": sorted(ctx.warnings, key=lambda w: (w["kind"], w["file"], w["detail"])),
    }
    logger.info("Evidence: %s; %d relationships; %d warnings (%.0f ms).", {c: len(v) for c, v in grouped.items()}, len(rels), len(doc["warnings"]), doc["run"]["total_ms"])
    return doc


def _relationships(findings: list[Finding], links: list[Link]) -> list[Relationship]:
    alive = {id(f) for f in findings}
    out: dict[str, Relationship] = {}
    for ln in links:
        if any(isinstance(x, Finding) and id(x) not in alive for x in (ln.source, ln.target, *ln.because)):
            continue                                               # its finding was cut by the limit
        src = ln.source.id if isinstance(ln.source, Finding) else ln.source
        dst = ln.target.id if isinstance(ln.target, Finding) else ln.target
        r = Relationship(type=ln.type, source=src, target=dst, rule=ln.rule, confidence=confidence(ln.rule), evidence=[f.id for f in ln.because],
                         resolution="unresolved" if dst is None else "inferred" if ln.rule == "rel_same_literal" else "resolved", attributes=scrub(ln.attributes))
        r.id = relationship_id(r)
        out[r.id] = r
    return sorted(out.values(), key=lambda r: (r.type, r.source, r.target or "", r.id))


def _usage(ctx: RepoContext, findings: list[Finding]) -> None:
    """Fill ``usage`` of every declared package: how far declared -> imported -> initialized -> operation it goes.

    Only files below the manifest's directory count, so two services of a monorepo do not vouch for each other.
    ``level: "unknown"`` = this ecosystem's package names cannot be mapped to imports (Maven artifacts).
    """
    imports: dict[str, set[str]] = defaultdict(set)               # module -> files importing it
    for path, pf in ctx.files.items():
        if pf.language == "Python":
            for i in pf.imports:
                if not i.module.startswith("."):
                    imports[f"py:{i.module}"].add(path)
        elif path in ctx.facts:
            eco = {"JavaScript": "js", "TypeScript": "js", "Go": "go", "Rust": "rs"}.get(pf.language)
            for mod, _ in ctx.facts[path].imports.values():
                imports[f"{eco}:{mod}"].add(path)
    by_tech: dict[str, list[Finding]] = defaultdict(list)
    for f in findings:
        if f.category != "dependency" and f.technology and f.provenance == "ast":
            by_tech[f.technology].append(f)
    cache: dict[tuple[str, str], set[str]] = {}

    def importing(prefix: str, sep: str) -> set[str]:
        if (prefix, sep) not in cache:
            cache[(prefix, sep)] = {p for m, ps in imports.items() if m == prefix or m.startswith(prefix + sep) for p in ps}
        return cache[(prefix, sep)]

    for f in findings:
        if f.subtype != "package":
            continue
        base = str(PurePosixPath(f.source.file).parent)
        inside = (lambda p: True) if base == "." else (lambda p, b=base: p.startswith(b + "/"))
        eco, key = f.attributes["ecosystem"], f.name
        if eco == "pypi":
            files = importing("py:" + IMPORT_NAME.get(norm_py(key), norm_py(key).replace("-", "_")), ".")
        elif eco == "npm":
            files = importing("js:" + key, "/")
        elif eco == "go":
            files = importing("go:" + key, "/")
        elif eco == "cargo":
            files = importing("rs:" + key.replace("-", "_"), ".")
        else:
            files = None
        names = _SAME_AS.get(f.technology or "", {f.technology})
        seen = Counter(x.observation for t in names if t for x in by_tech.get(t, []) if inside(x.source.file))
        n = len([p for p in files if inside(p)]) if files is not None else None
        level = ("operation" if seen["operation"] else "initialized" if seen["initialized"] or seen["definition"] or seen["configured"] else
                 "imported" if n else "unknown" if n is None else "declared_only")
        f.attributes["usage"] = {"level": level, "imported_in_files": n, "initialized": seen["initialized"], "definitions": seen["definition"], "operations": seen["operation"]}


def _metrics(ctx: RepoContext, findings: list[Finding], rels: list[Relationship], reports: list[dict]) -> dict:
    config = [p for p in ctx.inventory if p not in ctx.files]
    return {
        "files_in_inventory": len(ctx.inventory),
        "source_files_analysed": len(ctx.facts),
        "source_files_unsupported_language": dict(sorted(ctx.unsupported_languages.items())),
        "non_source_files": len(config),
        "findings_total": len(findings),
        "findings_by_category": {c: sum(f.category == c for f in findings) for c in CATEGORIES},
        "findings_by_subtype": dict(sorted(Counter(f"{f.category}/{f.subtype}" for f in findings).items())),
        "findings_by_resolution": dict(sorted(Counter(f.resolution for f in findings).items())),
        "findings_by_context": dict(sorted(Counter(f.source.context for f in findings).items())),
        "findings_linked_to_symbol": sum(f.source.symbol_id is not None for f in findings),
        "relationships_total": len(rels),
        "relationships_by_type": dict(sorted(Counter(r.type for r in rels).items())),
        "relationships_by_resolution": dict(sorted(Counter(r.resolution for r in rels).items())),
        "extractor_errors": sum(r["status"] != "ok" for r in reports),
        "warnings_by_kind": dict(sorted(Counter(w["kind"] for w in ctx.warnings).items())),
    }
