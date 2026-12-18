"""
blueprint/registry.py — ids, confidence rules and the evidence registry.

Phase 2 findings already have ids (``ev_...``) and keep them.  Facts from the other artifacts (a call edge, an import
statement, an entry-point record, the existence of a manifest) get a ``be_...`` id, which is a hash of *which record of
which artifact* it is.  The registry is the only place that creates references, so an id that a relationship cites
always exists and always says truthfully which stage observed it.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Optional

from blueprint import sources as S
from blueprint.models import EvidenceRef
from parsing.extractors.policy import CONFIDENCE as EVIDENCE_RULES

#: Hand-chosen ordering of evidence strength, like Phase 2's policy.  NOT probabilities.
RULES: dict[str, tuple[float, str]] = {
    # components: boundary
    "repository_root":        (1.00, "the repository itself"),
    "package_manifest":       (0.95, "the directory has its own package manifest (package.json, pyproject.toml, go.mod ...)"),
    "compose_build_context":  (0.95, "a Compose file builds an image from this directory"),
    "requirements_file":      (0.80, "the directory has its own requirements.txt"),
    "dockerfile_directory":   (0.80, "the directory has its own Dockerfile"),
    "language_package":       (0.95, "the language defines this directory as a package (Python __init__.py, Go, Java)"),
    "source_directory":       (0.80, "a directory that directly contains source files; a grouping, not a claim about architecture"),
    # components: type
    "contains_only_components": (0.95, "contains other projects and has no runtime role and no packaged source code of its own"),
    "single_trait":           (0.90, "exactly one kind of runtime role was observed"),
    "several_traits":         (0.90, "more than one runtime role was observed in one project"),
    "started_program":        (0.80, "something starts execution, but no specific role was observed"),
    "packaged_without_entry": (0.70, "has a package manifest and nothing that starts execution (inferred)"),
    "console_script_only":    (0.70, "the only role observed is a command line; it may still be a library with a helper command"),
    "not_classified":         (0.30, "evidence does not support any type"),
    # entry points (Phase 1B records have a level, not a number)
    "entry_high":             (0.90, "Phase 1B level high: the evidence itself starts execution"),
    "entry_medium":           (0.60, "Phase 1B level medium: related to starting the program, does not start it"),
    "entry_low":              (0.30, "Phase 1B level low: a hint, or located in tests/examples/docs"),
    # relationships from structural artifacts
    "call_established":       (0.95, "a language-level fact: same module, explicit import, self.method, Class.method"),
    "call_inferred":          (0.60, "a heuristic resolved the callee (Phase 1B basis inferred), e.g. the variable was assigned from one constructor"),
    "call_same_file_name":    (0.60, "non-Python: the only definition of that name in the same file; the receiver of the call was not checked"),
    "call_imported_name":     (0.60, "the only definition of that name in the repository, in a file or package the caller can see"),
    "call_ambiguous":         (0.30, "several definitions match; none was chosen"),
    "import_exact":           (0.95, "the import path names this file under the language's own rules"),
    "import_ambiguous":       (0.30, "the import path fits several files"),
    "aggregated_imports":     (0.95, "at least one file of the component imports a file of the other"),
    "base_class_resolved":    (0.95, "the base class name was followed through scope and imports to its definition"),
    "directory_nesting":      (1.00, "one component's directory lies inside the other's"),
}


def rule_table() -> dict[str, dict[str, Any]]:
    """All rules a blueprint can cite: Phase 2's and the ones above."""
    return {k: {"value": v, "meaning": m} for k, (v, m) in sorted({**EVIDENCE_RULES, **RULES}.items())}


def confidence(rule: str) -> float:
    return (RULES.get(rule) or EVIDENCE_RULES[rule])[0]


def stable_id(prefix: str, *parts: Any) -> str:
    """Same parts, same id, in every run and on every machine."""
    return f"{prefix}_{hashlib.sha256(json.dumps(parts, ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()[:16]}"


class EvidenceRegistry:
    """Creates and holds every :class:`EvidenceRef` of one blueprint."""

    def __init__(self) -> None:
        self.refs: dict[str, EvidenceRef] = {}

    def finding(self, f: dict) -> str:
        """Register a Phase 2 finding under its own id."""
        src = f["source"]
        self.refs[f["id"]] = EvidenceRef(id=f["id"], artifact=S.EVIDENCE, record_id=f["id"], file=src["file"], start_line=src["start_line"], end_line=src["end_line"],
                                         rule=f["rule"], provenance=f["provenance"], confidence=f["confidence"])
        return f["id"]

    def structural(self, artifact: str, record_id: str, rule: str, provenance: str, conf: float, file: Optional[str] = None, line: Optional[int] = None, end: Optional[int] = None) -> str:
        """Register a record of any other artifact and return its ``be_`` id.  Registering it twice is harmless."""
        rid = stable_id("be", artifact, record_id)
        if rid not in self.refs:
            self.refs[rid] = EvidenceRef(id=rid, artifact=artifact, record_id=record_id, file=file, start_line=line or None, end_line=(end or line) or None, rule=rule, provenance=provenance, confidence=conf)
        return rid

    def path(self, path: str) -> str:
        """The fact that a file exists in the snapshot."""
        return self.structural(S.MANIFEST, f"path:{path}", "file_exists", "file_inventory", 1.0, file=path)
