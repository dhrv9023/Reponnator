"""
parsing/resolution_metrics.py — how much of the call graph did we actually resolve?

Phase 1A (measurement).  Nothing here changes how calls are resolved; it only
*measures* ``parsing.call_graph_builder.build_call_graph`` so that later phases
(better symbol resolution) can be shown to help with numbers, not impressions.

Vocabulary (all counts are over *calls*, where one call = one distinct callee
name inside one function, which is exactly what the parser records in
``ParsedFunction.calls``):

``total_calls_extracted``
    every entry of every ``ParsedFunction.calls`` in the repo.
``builtin_calls_skipped``
    calls the builder deliberately ignores (``print``, ``len``, ``console`` ...).
    They never become edges and are *not* counted as unresolved.
``call_edges_considered``
    ``total_calls_extracted - builtin_calls_skipped`` = number of CallEdge records.
``resolved`` / ``unresolved``
    ``is_resolved`` true / false on those edges.
``resolution_rate``
    ``resolved / call_edges_considered`` (``None`` when there are no calls — never
    0.0 or 1.0 for "nothing to measure").

Why unresolved?  A reason is only reported when it can be *established from the
parsed data*; otherwise it is ``unknown``.  The reasons are:

``ambiguous_name``
    the callee's bare name has 2+ distinct definitions in the repo and the
    builder will not guess between them.
``no_definition_in_repo``
    no function in the repo has that name.  The call may go to the standard
    library, a third-party package, or a dynamically created object — the data
    cannot tell which, so we do not say.
``external_import``
    like the above, but the name is explicitly imported from a non-local
    (stdlib / third-party) module in the calling file, so it is known external.
``unique_definition_not_linked``
    exactly ONE definition of that name exists, yet the builder left the call
    unresolved.  That is a resolver limitation (not a property of the code) and
    is the measurable fingerprint of builder defects — see Phase 1B.
``unknown``
    anything the classifier cannot place (e.g. a dotted callee name).

Phase 1B additions
------------------
Since Phase 1B the resolver records the *reason on the edge itself* (``CallEdge.reason``),
so nothing is re-derived after the fact for new graphs; ``classify_unresolved`` remains
only for graphs written by the legacy builder.  The unit of counting is now one **distinct
call expression per caller** (``self.store.save`` and ``other.save`` are two calls; the same
expression repeated is one) — the Phase 1A unit was one distinct *bare name* per caller, so
the two denominators differ slightly and ``eval/resolution_benchmark.py`` therefore also
compares the unit-free count of distinct resolved ``caller -> callee`` pairs.

Three statuses exist.  For continuity with the Phase 1A identities, ``unresolved`` here
means "not resolved" = ``ambiguous`` + ``unresolved`` proper; ``status_counts`` separates
them, and ``ambiguous_name`` is the reason attached to the ambiguous ones.
New reasons: ``receiver_type_unknown`` (``self.store.save()``: the receiver's type is not
statically known), ``dynamic_call`` (callee is a parameter or an expression),
``method_not_found`` (``self.m()`` where no known class in the hierarchy defines ``m``),
``class_without_init`` (constructor call of a class with no ``__init__`` we can see) and
``import_unresolved`` (imported from a repo module we could not locate/unambiguously match).
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Iterable

from parsing import CallGraph, ParsedFile

# Must stay in sync with call_graph_builder._ALL_BUILTINS; imported (not copied)
# so the two can never drift apart.
from parsing.legacy_call_graph import _ALL_BUILTINS   # legacy builtin-name set (used for pre-1B graphs)

REASONS = (
    "ambiguous_name",
    "no_definition_in_repo",
    "external_import",
    "unique_definition_not_linked",   # Phase 1A fingerprint of the builder defect; ~0 after Phase 1B
    "unknown",
    # --- Phase 1B ---
    "receiver_type_unknown",
    "dynamic_call",
    "method_not_found",
    "class_without_init",
    "import_unresolved",
)


def _definitions_by_name(parsed_files: Iterable[ParsedFile]) -> dict[str, set[tuple[str, str]]]:
    """bare function name -> set of DISTINCT (file_path, qualified_name) definitions.

    A *set* on purpose: the builder's own index appends a module-level function
    twice (once under ``name`` and once under ``qualified_name``, which are the
    same string), so counting its list length would call a unique function
    "ambiguous".  Distinct definitions are what ambiguity really means.
    """
    defs: dict[str, set[tuple[str, str]]] = defaultdict(set)
    for pf in parsed_files:
        for fn in pf.functions:
            defs[fn.name].add((pf.file_path, fn.qualified_name))
    return defs


def _externally_imported_names(pf: ParsedFile) -> set[str]:
    """Names this file imports from non-local modules (stdlib / third-party)."""
    names: set[str] = set()
    for imp in pf.imports:
        if imp.is_local:
            continue
        names.update(i for i in imp.imported_items if i and i != "*")
        names.update(imp.aliases.keys())
        names.update(imp.aliases.values())
    return names


def classify_unresolved(
    callee_name: str,
    caller_file: str,
    defs_by_name: dict[str, set[tuple[str, str]]],
    external_names_by_file: dict[str, set[str]],
) -> str:
    """Return the reason (one of :data:`REASONS`) a call stayed unresolved."""
    if not callee_name or "." in callee_name:
        return "unknown"                        # builder never produces dotted names for Python
    n_defs = len(defs_by_name.get(callee_name, ()))
    if n_defs >= 2:
        return "ambiguous_name"
    if n_defs == 1:
        return "unique_definition_not_linked"
    if callee_name in external_names_by_file.get(caller_file, ()):
        return "external_import"
    return "no_definition_in_repo"


def compute_resolution_metrics(parsed_files: list[ParsedFile], call_graph: CallGraph) -> dict:
    """Measure call resolution for one parse run.

    Args:
        parsed_files: the ParsedFile list the call graph was built from.
        call_graph:   the CallGraph returned by ``build_call_graph`` for them.

    Returns:
        A JSON-serialisable dict (stored under ``resolution_metrics`` in
        ``parse_manifest.json``).  Run :func:`validate_resolution_metrics` on it.
    """
    recorded = getattr(call_graph, "calls_extracted", -1) >= 0
    if recorded:        # Phase 1B graph: the builder counted its own distinct calls and skipped builtins
        total_extracted = call_graph.calls_extracted
        builtin_skipped = call_graph.builtin_calls_skipped
    else:               # legacy graph: re-derive from the parsed functions
        total_extracted = sum(len(fn.calls) for pf in parsed_files for fn in pf.functions)
        builtin_skipped = sum(
            1 for pf in parsed_files for fn in pf.functions for c in fn.calls if c in _ALL_BUILTINS
        )

    edges = call_graph.edges
    resolved = sum(1 for e in edges if e.is_resolved)
    unresolved_edges = [e for e in edges if not e.is_resolved]
    status_counts = {"resolved": resolved,
                     "ambiguous": sum(1 for e in edges if e.status == "ambiguous"),
                     "unresolved": sum(1 for e in edges if not e.is_resolved and e.status != "ambiguous")}

    defs = _definitions_by_name(parsed_files)
    external = {pf.file_path: _externally_imported_names(pf) for pf in parsed_files}
    lang_of = {pf.file_path: pf.language for pf in parsed_files}

    reasons: Counter[str] = Counter()
    by_lang: dict[str, dict[str, int]] = defaultdict(lambda: {"calls": 0, "resolved": 0, "unresolved": 0})
    for e in edges:
        bucket = by_lang[lang_of.get(e.caller_file, "unknown")]
        bucket["calls"] += 1
        bucket["resolved" if e.is_resolved else "unresolved"] += 1
    for e in unresolved_edges:
        if e.reason:        # Phase 1B: recorded by the resolver itself
            reasons[e.reason if e.reason in REASONS else "unknown"] += 1
        else:               # legacy edge: re-derive
            reasons[classify_unresolved(e.callee_name, e.caller_file, defs, external)] += 1

    by_module: dict[str, dict[str, int]] = defaultdict(lambda: {"calls": 0, "resolved": 0})
    for e in edges:
        mod = e.caller_file.rsplit("/", 1)[0] if "/" in e.caller_file else "(root)"
        by_module[mod]["calls"] += 1
        by_module[mod]["resolved"] += 1 if e.is_resolved else 0

    considered = len(edges)
    metrics = {
        "total_calls_extracted": total_extracted,
        "builtin_calls_skipped": builtin_skipped,
        "call_edges_considered": considered,
        "resolved": resolved,
        "unresolved": len(unresolved_edges),
        "resolution_rate": round(resolved / considered, 4) if considered else None,
        "unresolved_by_reason": {r: reasons.get(r, 0) for r in REASONS},
        "by_language": {k: dict(v) for k, v in sorted(by_lang.items())},
        # --- Phase 1B (absent / zero for legacy graphs) ---
        "status_counts": status_counts,
        "resolved_by_basis": {"established": sum(1 for e in edges if e.is_resolved and e.basis == "established"),
                              "inferred": sum(1 for e in edges if e.is_resolved and e.basis == "inferred"),
                              "legacy": sum(1 for e in edges if e.is_resolved and not e.basis)},
        "resolved_by_evidence": dict(sorted(Counter(e.evidence for e in edges if e.is_resolved).items())),
        "by_module": {k: dict(v) for k, v in sorted(by_module.items())},
        "distinct_resolved_pairs": len({(e.caller_symbol or e.caller_qualified, e.callee_symbol or e.callee_resolved)
                                        for e in edges if e.is_resolved}),
    }
    metrics["problems"] = validate_resolution_metrics(metrics)
    metrics["consistent"] = not metrics["problems"]
    return metrics


def validate_resolution_metrics(m: dict) -> list[str]:
    """Check the metrics against their own definitions; return a list of violations.

    An empty list means every identity holds.  A non-empty list means the numbers
    must not be trusted (and ``parse_orchestrator`` records that in ``errors``).
    """
    problems: list[str] = []
    try:
        extracted, skipped = m["total_calls_extracted"], m["builtin_calls_skipped"]
        considered, resolved, unresolved = m["call_edges_considered"], m["resolved"], m["unresolved"]
        reasons = m["unresolved_by_reason"]
    except KeyError as exc:
        return [f"missing field {exc}"]

    if any(not isinstance(x, int) or x < 0 for x in (extracted, skipped, considered, resolved, unresolved)):
        problems.append("counts must be non-negative integers")
        return problems
    if extracted != skipped + considered:
        problems.append(f"total_calls_extracted ({extracted}) != builtin_calls_skipped ({skipped}) + call_edges_considered ({considered})")
    if considered != resolved + unresolved:
        problems.append(f"call_edges_considered ({considered}) != resolved ({resolved}) + unresolved ({unresolved})")
    if sum(reasons.values()) != unresolved:
        problems.append(f"sum(unresolved_by_reason) ({sum(reasons.values())}) != unresolved ({unresolved})")
    unknown_reasons = set(reasons) - set(REASONS)
    if unknown_reasons:
        problems.append(f"unrecognised reasons: {sorted(unknown_reasons)}")
    rate = m.get("resolution_rate")
    if considered == 0:
        if rate is not None:
            problems.append("resolution_rate must be None when there are no calls")
    elif rate is None or abs(rate - resolved / considered) > 1e-3:
        problems.append(f"resolution_rate {rate} != resolved/considered {resolved / considered:.4f}")
    sc = m.get("status_counts")
    if sc is not None:
        if sc.get("resolved", 0) + sc.get("ambiguous", 0) + sc.get("unresolved", 0) != considered:
            problems.append("status_counts do not sum to call_edges_considered")
        if sc.get("resolved") != resolved:
            problems.append("status_counts.resolved != resolved")
        if sc.get("ambiguous", 0) + sc.get("unresolved", 0) != unresolved:
            problems.append("status_counts ambiguous+unresolved != unresolved")
    basis = m.get("resolved_by_basis")
    if basis is not None and sum(basis.values()) != resolved:
        problems.append("resolved_by_basis does not sum to resolved")
    lang = m.get("by_language", {})
    if lang and sum(v["calls"] for v in lang.values()) != considered:
        problems.append("by_language call total != call_edges_considered")
    return problems
