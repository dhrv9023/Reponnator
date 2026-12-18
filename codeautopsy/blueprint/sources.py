"""
blueprint/sources.py — load the artifacts the blueprint is built from, and check that they belong together.

The builder never looks at a partly valid input: every artifact is ``ok`` or it is not used.  Besides
"does it exist", two questions are asked:

* **Right version?**  ``schema_version`` must be the one this code understands.
* **Same repository content?**  ``repository_evidence.json`` carries a fingerprint of the files it was made from;
  ``call_graph.json`` may only name files of the manifest.  Otherwise an old artifact next to new files would
  produce confident nonsense.

``manifest.json``, ``parse_manifest.json`` and ``call_graph.json`` are required (no files, no versions or no symbols
means no blueprint).  Without the others a blueprint is built and marked ``partial``.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
from pathlib import Path
from typing import Any, Optional

from blueprint.errors import BlueprintSourceError
from blueprint.models import SourceArtifact
from ingestion.snapshot import SNAPSHOT_SCHEMA_VERSION, Snapshot, content_fingerprint, snapshot_of_manifest
from parsing import (PARSER_SCHEMA_VERSION, ParsedCallSite, ParsedClass, ParsedFile, ParsedFunction, ParsedImport,
                     ParsedParameter)
from parsing.extractors.models import EVIDENCE_SCHEMA_VERSION

MANIFEST = "manifest.json"
PARSE_MANIFEST = "parsed/parse_manifest.json"
CALL_GRAPH = "parsed/call_graph.json"
IMPORTS = "parsed/dependency_map.json"
ENTRY_POINTS = "parsed/entry_points.json"
EVIDENCE = "parsed/repository_evidence.json"
PARSED_FILES = "parsed/files"

_PRODUCER = {MANIFEST: "ingestion", PARSE_MANIFEST: "parser", CALL_GRAPH: "symbol resolution (Phase 1B)", IMPORTS: "import graph",
             ENTRY_POINTS: "entry-point detection (Phase 1B)", EVIDENCE: "evidence extractors (Phase 2)", PARSED_FILES: "parser"}
_REQUIRED = {MANIFEST, PARSE_MANIFEST, CALL_GRAPH}
CALL_GRAPH_SCHEMA = 2


@dataclasses.dataclass
class Sources:
    """The usable inputs.  Attributes of unusable optional artifacts are empty; ``artifacts`` says why."""

    repo_folder: Path
    snapshot: Snapshot
    fingerprint: str
    manifest: dict
    parse_manifest: dict
    call_graph: dict
    imports: dict
    entry_points: list[dict]
    evidence: dict
    parsed: dict[str, ParsedFile]                # path -> record (functions without bodies)
    artifacts: dict[str, SourceArtifact]

    def ok(self, name: str) -> bool:
        return self.artifacts[name].status == "ok"

    def read(self, path: str) -> Optional[str]:
        """Text of an ingested file."""
        try:
            return (self.repo_folder / "files" / path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None


def _stable(name: str, data: Any) -> Any:
    """The part of an artifact that depends only on the repository content and the analyzer (no times, no counters of stars)."""
    if name == MANIFEST:
        return {k: data.get(k) for k in ("files", "skipped_files")}
    drop = {PARSE_MANIFEST: {"parse_timestamp", "parse_duration_seconds", "errors", "blueprint_summary"}, EVIDENCE: {"run"}}.get(name, set())
    return {k: v for k, v in data.items() if k not in drop} if isinstance(data, dict) else data


def digest(name: str, data: Any) -> str:
    return hashlib.sha256(json.dumps(_stable(name, data), sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def _load_json(folder: Path, name: str) -> tuple[Any, SourceArtifact]:
    art = SourceArtifact(name=name, status="ok", required=name in _REQUIRED, producer=_PRODUCER[name])
    try:
        data = json.loads((folder / name).read_text(encoding="utf-8"))
        if not isinstance(data, list if name == ENTRY_POINTS else dict):
            raise ValueError("unexpected top-level type")
        art.digest = digest(name, data)
    except FileNotFoundError:
        art.status, data = "missing", None
    except (OSError, ValueError) as exc:
        art.status, art.detail, data = "unreadable", type(exc).__name__, None
    return data, art


def _version(art: SourceArtifact, found: Any, expected: int) -> None:
    art.schema_version = found if isinstance(found, int) else None
    if art.status == "ok" and found != expected:
        art.status, art.detail = "incompatible", f"schema version {found}, this builder reads {expected}; re-parse the repository"


def current_digests(repo_folder: Path) -> dict[str, Optional[str]]:
    """Digest of every artifact as it is on disk now.  Cheap staleness check: parser records are not read."""
    return {name: _load_json(repo_folder, name)[1].digest for name in (MANIFEST, PARSE_MANIFEST, CALL_GRAPH, IMPORTS, ENTRY_POINTS, EVIDENCE)}


def load_sources(repo_folder: Path) -> Sources:
    """Read and check every input artifact.

    Raises:
        BlueprintSourceError: a required artifact is missing, unreadable or incompatible.
    """
    data: dict[str, Any] = {}
    arts: dict[str, SourceArtifact] = {}
    for name in (MANIFEST, PARSE_MANIFEST, CALL_GRAPH, IMPORTS, ENTRY_POINTS, EVIDENCE):
        data[name], arts[name] = _load_json(repo_folder, name)

    _version(arts[PARSE_MANIFEST], (data[PARSE_MANIFEST] or {}).get("schema_version", 0), PARSER_SCHEMA_VERSION)
    _version(arts[CALL_GRAPH], (data[CALL_GRAPH] or {}).get("schema_version", 1), CALL_GRAPH_SCHEMA)
    _version(arts[EVIDENCE], (data[EVIDENCE] or {}).get("schema_version"), EVIDENCE_SCHEMA_VERSION)
    for name in (IMPORTS, ENTRY_POINTS):                # written by the parser run and versioned with it
        arts[name].schema_version = arts[PARSE_MANIFEST].schema_version

    snapshot, fingerprint = None, ""
    if arts[MANIFEST].status == "ok":
        try:
            snapshot, fingerprint = snapshot_of_manifest(data[MANIFEST]), content_fingerprint(data[MANIFEST])
            arts[MANIFEST].schema_version = SNAPSHOT_SCHEMA_VERSION if snapshot.status != "legacy_unpinned" else None
        except ValueError as exc:
            arts[MANIFEST].status, arts[MANIFEST].detail = "incompatible", str(exc).splitlines()[0]
        known = {f.get("path") for f in data[MANIFEST].get("files", [])}
        if arts[CALL_GRAPH].status == "ok" and any(s["file_path"] not in known for s in data[CALL_GRAPH].get("symbols", [])):
            arts[CALL_GRAPH].status, arts[CALL_GRAPH].detail = "incompatible", "names files that are not in manifest.json; re-parse the repository"
        if arts[EVIDENCE].status == "ok" and snapshot is not None:
            made_from = data[EVIDENCE].get("repository", {})
            if made_from.get("snapshot_id") != fingerprint or made_from.get("commit_sha") != snapshot.commit_sha:
                arts[EVIDENCE].status, arts[EVIDENCE].detail = "incompatible", "made from other repository content; re-parse the repository"

    bad = [a for a in arts.values() if a.required and a.status != "ok"]
    if bad:
        raise BlueprintSourceError("; ".join(f"{a.name}: {a.status}" + (f" ({a.detail})" if a.detail else "") for a in bad))

    usable = {n: data[n] if arts[n].status == "ok" else ([] if n == ENTRY_POINTS else {}) for n in arts}
    parsed, arts[PARSED_FILES] = _load_parsed(repo_folder, usable[MANIFEST], arts[PARSE_MANIFEST].schema_version)
    return Sources(repo_folder=repo_folder, snapshot=snapshot, fingerprint=fingerprint, manifest=usable[MANIFEST], parse_manifest=usable[PARSE_MANIFEST],
                   call_graph=usable[CALL_GRAPH], imports=usable[IMPORTS], entry_points=usable[ENTRY_POINTS], evidence=usable[EVIDENCE], parsed=parsed, artifacts=arts)


# ---------------------------------------------------------------------------
# parsed/files/<blob sha>.json
# ---------------------------------------------------------------------------

def _mk(cls, d: dict):
    names = {f.name for f in dataclasses.fields(cls)}
    return cls(**{k: v for k, v in d.items() if k in names})


def _parsed_file(d: dict) -> ParsedFile:
    fns = []
    for f in d.get("functions", []):
        f = {**f, "full_body": "", "body_preview": ""}              # the blueprint stores and needs no source text
        f["parameters"] = [_mk(ParsedParameter, x) for x in f.get("parameters", [])]
        f["call_sites"] = [_mk(ParsedCallSite, x) for x in f.get("call_sites", [])]
        fns.append(_mk(ParsedFunction, f))
    return _mk(ParsedFile, {**d, "functions": fns, "classes": [_mk(ParsedClass, c) for c in d.get("classes", [])],
                            "imports": [_mk(ParsedImport, i) for i in d.get("imports", [])],
                            "module_call_sites": [_mk(ParsedCallSite, x) for x in d.get("module_call_sites", [])]})


def _relocate(pf: ParsedFile, path: str) -> ParsedFile:
    r = dataclasses.replace
    return r(pf, file_path=path, functions=[r(f, file_path=path) for f in pf.functions], classes=[r(c, file_path=path) for c in pf.classes],
             imports=[r(i, file_path=path) for i in pf.imports])


def _load_parsed(repo_folder: Path, manifest: dict, version: Optional[int]) -> tuple[dict[str, ParsedFile], SourceArtifact]:
    """Parser records by path.

    The parser names records by blob SHA, so files with identical content overwrite each other and only the last
    path survives.  Same blob + same language means same syntax, so the surviving record is reused for its twins.
    """
    import config

    art = SourceArtifact(name=PARSED_FILES, status="ok", required=False, schema_version=version, producer=_PRODUCER[PARSED_FILES])
    folder = repo_folder / PARSED_FILES
    if not folder.is_dir():
        art.status = "missing"
        return {}, art
    by_path: dict[str, ParsedFile] = {}
    by_blob: dict[tuple[str, str], ParsedFile] = {}
    bad = 0
    for p in sorted(folder.glob("*.json")):
        try:
            pf = _parsed_file(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError, KeyError):
            bad += 1
            continue
        by_path[pf.file_path] = pf
        by_blob[(pf.sha, pf.language)] = pf
    wanted = [e for e in manifest.get("files", []) if e.get("language") in config.SUPPORTED_EXTENSIONS]
    out: dict[str, ParsedFile] = {}
    for e in wanted:
        pf = by_path.get(e["path"])
        if pf is not None and pf.sha == e.get("sha", ""):
            out[e["path"]] = pf
        elif e.get("sha") and (e["sha"], e["language"]) in by_blob:
            out[e["path"]] = _relocate(by_blob[(e["sha"], e["language"])], e["path"])
    if bad:
        art.detail = f"{bad} unreadable record(s)"
    return dict(sorted(out.items())), art
