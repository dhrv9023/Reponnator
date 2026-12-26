"""
parsing/parse_orchestrator.py — Phase 2 Main Orchestration

Ties together all parsers, builders, and detectors into a single
pipeline that takes a Phase 1 repo folder and produces a complete
parsed/ output directory.

This is the Phase 2 equivalent of ingestion/file_fetcher.py.
"""

from __future__ import annotations

import dataclasses
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import config
from blueprint import BLUEPRINT_PATH, blueprint_status, build_and_save, is_current
from blueprint.errors import BlueprintError
from parsing import PARSER_SCHEMA_VERSION, ParsedFile, ParseManifest, save_json, load_json
from parsing.call_graph_builder import build_call_graph
from parsing.dependency_builder import build_dependency_map
from parsing.extractors.engine import extract_evidence
from parsing.extractors.models import EVIDENCE_SCHEMA_VERSION
from parsing.entry_point_finder import find_entry_points, parse_project_scripts
from parsing.parser_registry import get_parser_for_language
from parsing.pattern_detector import detect_patterns
from parsing.resolution_metrics import compute_resolution_metrics
from parsing.symbol_resolver import package_dirs_of
from ingestion.snapshot import content_fingerprint, snapshot_of_manifest
from utils.logger import get_logger

logger = get_logger(__name__)

EVIDENCE_FILENAME = "repository_evidence.json"


def parse_repository(
    repo_folder: Path,
    force_reparse: bool = False,
) -> ParseManifest:
    """
    Run the full Phase 2 parse pipeline on a previously-fetched repository.

    Reads Phase 1 output from ``repo_folder/manifest.json`` and
    ``repo_folder/files/``, writes all parsed output to
    ``repo_folder/parsed/``.

    Args:
        repo_folder:   Path to the Phase 1 repo folder
                       (e.g. ``data/repos/pallets__flask``).
        force_reparse: If True, re-parse even if parsed/ already exists.

    Returns:
        A :class:`~parsing.ParseManifest` summary of the parse run.

    Raises:
        FileNotFoundError: If Phase 1 output (manifest.json) is missing.
        ValueError:        If manifest.json is malformed.
    """
    start_time = time.monotonic()

    # -----------------------------------------------------------------------
    # Load Phase 1 manifest
    # -----------------------------------------------------------------------
    manifest_path = repo_folder / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(
            f"Phase 1 output not found at {manifest_path}.\n"
            "Run:  python main.py ingest <repo-url>"
        )

    try:
        phase1 = load_json(manifest_path)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Malformed manifest.json at {manifest_path}: {exc}") from exc

    owner     = phase1.get("repo", {}).get("owner", "unknown")
    repo_name = phase1.get("repo", {}).get("name", "unknown")
    files_dir = repo_folder / "files"
    snapshot  = snapshot_of_manifest(phase1)
    package_dirs = package_dirs_of(phase1)

    logger.info("Starting parse of %s/%s @ %s", owner, repo_name, snapshot.commit_sha or snapshot.status)

    # -----------------------------------------------------------------------
    # Cache check
    # -----------------------------------------------------------------------
    parsed_dir          = repo_folder / config.PARSED_DIR_NAME
    parse_manifest_path = parsed_dir / config.PARSE_MANIFEST_FILENAME

    if parse_manifest_path.exists() and not force_reparse:
        cached = load_json(parse_manifest_path)
        cached_version = cached.get("schema_version", 0)
        # no blueprint_summary: parsed before Phase 3, when empty __init__.py files were invisible to import resolution
        if cached_version == PARSER_SCHEMA_VERSION and "blueprint_summary" in cached and _evidence_is_current(parsed_dir):
            logger.info(
                "Repository already parsed (schema v%s). Use --force to reparse. "
                "Loading cached parse manifest.", cached_version,
            )
            manifest = _dict_to_manifest(cached)
            if manifest.blueprint_summary.get("status") == "failed" or not is_current(repo_folder):
                _build_blueprint(repo_folder, manifest)          # the parse is fine, only the last stage is missing or outdated
            return manifest
        # An artifact written by a different parser schema must never be silently reused:
        # its call_graph.json / entry_points.json have a different meaning.
        logger.warning(
            "Cached parse output for %s/%s (schema v%s, parser writes v%s) is outdated or has no current "
            "repository_evidence.json; re-parsing.",
            owner, repo_name, cached_version, PARSER_SCHEMA_VERSION,
        )

    # -----------------------------------------------------------------------
    # Set up output directories
    # -----------------------------------------------------------------------
    (parsed_dir / "files").mkdir(parents=True, exist_ok=True)
    (repo_folder / BLUEPRINT_PATH).unlink(missing_ok=True)      # it described the artifacts that are about to be replaced

    # -----------------------------------------------------------------------
    # Parse every file
    # -----------------------------------------------------------------------
    # Phase 1 also stores READMEs / manifests (language "Markdown", "TOML", …).
    # They must not reach get_parser_for_language(): unknown labels fall back to
    # the regex GenericParser, which would invent "functions" from prose and
    # leak them into chunking and RAG.
    file_entries     = [
        e for e in phase1.get("files", [])
        if e.get("language") in config.SUPPORTED_EXTENSIONS
    ]
    total            = len(file_entries)
    written_shas: set[str] = set()
    parsed_files:    list[ParsedFile] = []
    errors:          list[str]        = []
    total_functions  = 0
    total_classes    = 0
    total_imports    = 0

    logger.info("Starting parse of %s/%s (%d files)", owner, repo_name, total)

    for idx, entry in enumerate(file_entries, start=1):
        file_path = entry.get("path", "")
        language  = entry.get("language", "Unknown")
        sha       = entry.get("sha", "")

        if idx == 1 or idx % 25 == 0 or idx == total:
            logger.info(
                "Parsed %d/%d files | %d functions | %d classes found so far",
                idx - 1, total, total_functions, total_classes,
            )

        # Read source code
        source_path = files_dir / file_path
        if not source_path.exists():
            msg = f"Source file missing on disk: {source_path}"
            logger.warning(msg)
            errors.append(msg)
            continue

        try:
            source_code = source_path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            msg = f"Cannot read {file_path}: {exc}"
            logger.error(msg)
            errors.append(msg)
            continue

        # Get parser
        parser = get_parser_for_language(language, file_path)

        # Parse
        try:
            parsed = parser.parse_file(file_path, source_code)
        except Exception as exc:
            msg = f"Critical parse failure for {file_path!r}: {exc}"
            logger.error(msg)
            errors.append(msg)
            # Create empty failed ParsedFile
            from parsing import ParsedFile as PF
            parsed = PF(
                file_path=file_path, language=language, sha=sha,
                size_bytes=entry.get("size_bytes", 0),
                total_lines=0, parse_errors=[msg], parse_success=False,
            )

        # Stamp SHA from manifest (parsers set it to "")
        parsed.sha = sha

        parsed_files.append(parsed)
        total_functions += len(parsed.functions)
        total_classes   += len(parsed.classes)
        total_imports   += len(parsed.imports)

        # Save per-file JSON (named by SHA for cache-key compatibility)
        # Files with identical content share a SHA: each needs a record of its own, or only the last path is indexed.
        file_key  = sha if sha and sha not in written_shas else f"{sha or 'nosha'}_{idx}"
        written_shas.add(sha)
        out_path  = parsed_dir / "files" / f"{file_key}.json"
        try:
            save_json(dataclasses.asdict(parsed), out_path)
        except OSError as exc:
            logger.error("Cannot write parsed file %s: %s", out_path, exc)

    logger.info(
        "Parsed %d/%d files | %d functions | %d classes found so far",
        total, total, total_functions, total_classes,
    )

    # -----------------------------------------------------------------------
    # Build dependency map
    # -----------------------------------------------------------------------
    logger.info("Building dependency map…")
    dep_map = build_dependency_map(parsed_files, owner, repo_name)
    save_json(dataclasses.asdict(dep_map), parsed_dir / "dependency_map.json")

    # -----------------------------------------------------------------------
    # Build call graph
    # -----------------------------------------------------------------------
    logger.info("Building call graph…")
    call_graph = build_call_graph(parsed_files, dep_map, owner, repo_name, package_dirs)
    save_json(dataclasses.asdict(call_graph), parsed_dir / "call_graph.json")

    # -----------------------------------------------------------------------
    # Measure call resolution (Phase 1A) — measurement only, never changes the graph
    # -----------------------------------------------------------------------
    resolution_metrics = compute_resolution_metrics(parsed_files, call_graph)
    if not resolution_metrics["consistent"]:
        # Do not present untrustworthy numbers as fact: log loudly and record it
        # in the manifest's error list next to the other parse problems.
        for problem in resolution_metrics["problems"]:
            logger.error("Resolution metrics inconsistent: %s", problem)
            errors.append(f"resolution_metrics: {problem}")
    logger.info(
        "Call resolution: %s of %d calls resolved (rate=%s); unresolved by reason: %s",
        resolution_metrics["resolved"], resolution_metrics["call_edges_considered"],
        resolution_metrics["resolution_rate"], resolution_metrics["unresolved_by_reason"],
    )

    # -----------------------------------------------------------------------
    # Find entry points
    # -----------------------------------------------------------------------
    logger.info("Finding entry points…")
    def _read_source(path: str) -> Optional[str]:
        try:
            return (files_dir / path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None

    metadata_names = {"pyproject.toml", "setup.cfg", "setup.py"}
    project_texts = {
        e["path"]: t for e in phase1.get("files", [])
        if Path(e.get("path", "")).name.lower() in metadata_names
        and (t := _read_source(e["path"])) is not None
    }
    project_scripts = parse_project_scripts(project_texts)
    entry_points = find_entry_points(
        parsed_files, dep_map, source_reader=_read_source, project_scripts=project_scripts,
        package_dirs=package_dirs,
    )
    save_json(entry_points, parsed_dir / "entry_points.json")

    # -----------------------------------------------------------------------
    # Detect architectural patterns
    # -----------------------------------------------------------------------
    logger.info("Detecting architectural patterns…")
    # All ingested paths, docs included — the library detector looks for
    # pyproject.toml / package.json.
    repo_all_paths = [f.get("path", "") for f in phase1.get("files", [])]
    patterns = detect_patterns(parsed_files, dep_map, repo_all_paths)
    save_json(patterns, parsed_dir / "patterns.json")

    # -----------------------------------------------------------------------
    # Extract repository evidence (Phase 2): routes, databases, HTTP, queues, infra, manifests
    # -----------------------------------------------------------------------
    logger.info("Extracting repository evidence…")
    evidence_summary: dict = {}
    (parsed_dir / EVIDENCE_FILENAME).unlink(missing_ok=True)      # never leave a previous run's evidence next to new parse output
    try:
        evidence = extract_evidence(
            parsed_files, _read_source, [p for p in repo_all_paths if p], owner, repo_name,
            commit_sha=snapshot.commit_sha, snapshot_id=content_fingerprint(phase1), package_dirs=package_dirs,
        )
        save_json(evidence, parsed_dir / EVIDENCE_FILENAME)
        evidence_summary = evidence["metrics"]
        errors.extend(f"evidence extractor {r['name']} {r['status']}" for r in evidence["extractors"] if r["status"] != "ok")
    except Exception as exc:  # noqa: BLE001 — the parse itself succeeded; report, do not lose it
        logger.exception("Evidence extraction failed")
        errors.append(f"evidence extraction failed: {type(exc).__name__}")

    # -----------------------------------------------------------------------
    # Build and save ParseManifest
    # -----------------------------------------------------------------------
    duration      = time.monotonic() - start_time
    failed_count  = sum(1 for pf in parsed_files if not pf.parse_success)
    ep_files      = [ep["file_path"] for ep in entry_points if ep["confidence"] == "high"]
    detected_pats = [p["pattern"] for p in patterns if p["confidence"] >= 0.40]

    manifest = ParseManifest(
        codeautopsy_version=config.CODEAUTOPSY_VERSION,
        parse_timestamp=datetime.now(timezone.utc).isoformat(),
        repo_owner=owner,
        repo_name=repo_name,
        total_files_parsed=len(parsed_files),
        total_files_failed=failed_count,
        total_functions_extracted=total_functions,
        total_classes_extracted=total_classes,
        total_imports_extracted=total_imports,
        total_call_edges=len(call_graph.edges),
        total_dependency_edges=len(dep_map.edges),
        parse_duration_seconds=round(duration, 2),
        detected_patterns=detected_pats,
        entry_points=ep_files,
        errors=errors,
        resolution_metrics=resolution_metrics,
        schema_version=PARSER_SCHEMA_VERSION,
        evidence_summary=evidence_summary,
    )

    save_json(dataclasses.asdict(manifest), parse_manifest_path)

    # -----------------------------------------------------------------------
    # Build the RepoBlueprint (Phase 3) from the artifacts written above
    # -----------------------------------------------------------------------
    _build_blueprint(repo_folder, manifest)

    logger.info(
        "Parse complete: %d files | %d functions | %d classes | "
        "%d imports | %d call edges | %.1f seconds",
        len(parsed_files), total_functions, total_classes,
        total_imports, len(call_graph.edges), duration,
    )

    return manifest


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

def _build_blueprint(repo_folder: Path, manifest: ParseManifest) -> None:
    """Build ``repo_blueprint.json`` and record the outcome in the parse manifest.

    A failure does not discard the parse output, which other features use.  It is recorded as
    ``blueprint_summary.status = "failed"``; the API job and the CLI report it as an error.
    """
    (repo_folder / BLUEPRINT_PATH).unlink(missing_ok=True)
    try:
        manifest.blueprint_summary = blueprint_status(build_and_save(repo_folder))
    except Exception as exc:  # noqa: BLE001 — recorded and reported by the callers, see above
        logger.exception("RepoBlueprint could not be built")
        manifest.blueprint_summary = {"status": "failed", "error": str(exc) if isinstance(exc, BlueprintError) else type(exc).__name__}
    save_json(dataclasses.asdict(manifest), repo_folder / config.PARSED_DIR_NAME / config.PARSE_MANIFEST_FILENAME)


def _evidence_is_current(parsed_dir: Path) -> bool:
    """True if a cached parse already has evidence of the layout this code writes (parses from before Phase 2 do not)."""
    try:
        return load_json(parsed_dir / EVIDENCE_FILENAME).get("schema_version") == EVIDENCE_SCHEMA_VERSION
    except (OSError, ValueError):
        return False


def _dict_to_manifest(d: dict) -> ParseManifest:
    """Reconstruct a ParseManifest from a plain dict (loaded from JSON)."""
    return ParseManifest(
        codeautopsy_version=d.get("codeautopsy_version", ""),
        parse_timestamp=d.get("parse_timestamp", ""),
        repo_owner=d.get("repo_owner", ""),
        repo_name=d.get("repo_name", ""),
        total_files_parsed=d.get("total_files_parsed", 0),
        total_files_failed=d.get("total_files_failed", 0),
        total_functions_extracted=d.get("total_functions_extracted", 0),
        total_classes_extracted=d.get("total_classes_extracted", 0),
        total_imports_extracted=d.get("total_imports_extracted", 0),
        total_call_edges=d.get("total_call_edges", 0),
        total_dependency_edges=d.get("total_dependency_edges", 0),
        parse_duration_seconds=d.get("parse_duration_seconds", 0),
        detected_patterns=d.get("detected_patterns", []),
        entry_points=d.get("entry_points", []),
        errors=d.get("errors", []),
        resolution_metrics=d.get("resolution_metrics", {}),
        schema_version=d.get("schema_version", 0),
        evidence_summary=d.get("evidence_summary", {}),
        blueprint_summary=d.get("blueprint_summary", {}),
    )
