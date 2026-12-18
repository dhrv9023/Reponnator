"""
parsing/extractors/policy.py — deterministic confidence rules.

Every finding names the rule that applied; the number is only a lookup of that rule, so two
findings with the same kind of evidence always get the same confidence, and a reader can ask
"why 0.6?" and get a sentence.  The values are an ordering chosen by hand, not calibrated
probabilities: 0.95 vs 0.6 means "stronger kind of evidence", not "95 % of these are right".
"""

from __future__ import annotations

CONFIDENCE: dict[str, tuple[float, str]] = {
    # --- source code -------------------------------------------------------------------------
    "ast_import_resolved": (0.95, "syntax observed, and the callee was traced through this file's imports/constructors to the library"),
    "ast_annotation":      (0.95, "a framework annotation/decorator whose import was found in the same file"),
    "ast_typed_receiver":  (0.85, "syntax observed; the receiver's library type comes from a declared parameter/field type"),
    "ast_partial":         (0.80, "library call certain, but a key field (URL, SQL, channel ...) is computed at run time"),
    "ast_shape_only":      (0.60, "the call has the framework's shape in a file importing that framework, but the receiver was not traced"),
    # --- configuration / manifests --------------------------------------------------------------
    "config_parsed":       (0.95, "read from a parsed configuration file: it IS configured; says nothing about being deployed"),
    "config_text":         (0.75, "read from a configuration file with a line-based (non-grammar) reader"),
    "manifest_parsed":     (0.95, "declared in a parsed package manifest: it IS declared; says nothing about being used"),
    "manifest_text":       (0.80, "declared in a manifest read with patterns (build.gradle, setup.py)"),
    # --- relationships ----------------------------------------------------------------------------
    "rel_symbol":          (0.95, "both ends were resolved to definitions through imports/scopes"),
    "rel_config":          (0.95, "the link is written explicitly in one configuration file"),
    "rel_same_literal":    (0.70, "producer and consumer use the same technology and the same literal channel name (inferred)"),
    "rel_unresolved":      (0.30, "a reference exists but its target could not be established"),
}


def confidence(rule: str) -> float:
    return CONFIDENCE[rule][0]
