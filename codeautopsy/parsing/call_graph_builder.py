"""
parsing/call_graph_builder.py — function-level call graph with evidence-based resolution.

Phase 1B rewrite.  For every function, every call site is resolved by
``parsing.symbol_resolver.Resolver`` (imports, scopes, classes — see that module for the
rules) and recorded as one :class:`~parsing.CallEdge` per distinct call expression
(``caller`` + ``chain``, e.g. ``self.store.save``) with a status:

* ``resolved``   — one target; ``basis`` says whether that is an established language
                   fact or an inference, ``evidence`` names the rule;
* ``ambiguous``  — several candidates, none chosen (they are listed);
* ``unresolved`` — no target; ``reason`` says why.

Python builtins are skipped (not edges) and counted in ``CallGraph.builtin_calls_skipped``.

Identity.  Nodes are *symbols* (``<file>::<scope>.<name>``, see ``parsing/symbols.py``), so
two functions with the same name in different files are never merged.  The legacy
fields (``nodes`` / ``adjacency`` / ``reverse_adjacency`` / ``caller_qualified`` /
``callee_resolved``) are still written in qualified-name space for existing consumers;
that view is lossy by construction (same qualified name in two files = one node).

The previous (Phase 0/1A) algorithm lives, unchanged, in ``parsing/legacy_call_graph.py``
and is used only to reproduce the baseline measurements.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Iterable

from parsing import CallEdge, CallGraph, DependencyMap, ParsedCallSite, ParsedFile, ParsedFunction
from parsing.symbol_resolver import AMBIGUOUS, BUILTIN, RESOLVED, Resolver
from utils.logger import get_logger

logger = get_logger(__name__)


def _sites_of(fn: ParsedFunction) -> list[ParsedCallSite]:
    """The function's call sites; for parsers that only give bare names, synthesise them.

    Synthesised sites carry the function's start line (``line_exact=False``) because
    that is all such a parser knows — the old behaviour, now explicit instead of silent.
    """
    if fn.has_call_sites or fn.call_sites:
        return fn.call_sites
    return [ParsedCallSite(name=c, line=fn.start_line, chain=c, kind="direct", line_exact=False) for c in fn.calls]


def _group_key(site: ParsedCallSite) -> str:
    """Call expressions that are the same call: ``self.x.save()`` twice is one edge, ``a.save()`` is another."""
    if site.chain:
        return site.chain
    if site.name:
        return f"{site.receiver}.{site.name}"
    return f"<dynamic>@{site.line}:{site.column}"


def build_call_graph(
    parsed_files: list[ParsedFile],
    dependency_map: DependencyMap,
    repo_owner: str = "",
    repo_name: str = "",
    package_dirs: Iterable[str] = (),
) -> CallGraph:
    """
    Build the complete function-level call graph for a repository.

    Args:
        parsed_files:   All ParsedFile objects.
        dependency_map: Accepted for API compatibility with Phase 0/1A.  Import
                        resolution now uses each file's ``ParsedImport`` records and a
                        module index directly (``symbol_resolver.ModuleIndex``).
        repo_owner:     Repository owner for metadata.
        repo_name:      Repository name for metadata.
        package_dirs:   Python packages whose ``__init__.py`` is not among ``parsed_files`` (see ``package_dirs_of``).

    Returns:
        A :class:`~parsing.CallGraph` (``schema_version`` 2).  Deterministic: same input,
        same output (files are processed in sorted path order).
    """
    ordered = sorted(parsed_files, key=lambda pf: pf.file_path)
    resolver = Resolver(ordered, package_dirs)
    index = resolver.index

    edges: list[CallEdge] = []
    adjacency: dict[str, list[str]] = defaultdict(list)
    reverse_adj: dict[str, list[str]] = defaultdict(list)
    sym_adj: dict[str, list[str]] = defaultdict(list)
    calls_extracted = 0
    builtin_skipped = 0

    for pf in ordered:
        for fn in pf.functions:
            caller = index.symbol_for(fn)
            groups: dict[str, list[ParsedCallSite]] = {}
            for site in _sites_of(fn):
                groups.setdefault(_group_key(site), []).append(site)
            for sites in groups.values():
                calls_extracted += 1
                first = sites[0]
                res = resolver.resolve(pf, fn, first)
                if res.status == BUILTIN:
                    builtin_skipped += 1
                    continue
                target = res.target if res.status == RESOLVED else None
                edges.append(CallEdge(
                    caller_file=pf.file_path,
                    caller_function=fn.name,
                    caller_qualified=fn.qualified_name,
                    callee_name=first.name,
                    callee_resolved=target.qualified_name if target else None,
                    call_line=first.line,
                    is_resolved=res.status == RESOLVED,
                    caller_symbol=caller.symbol_id,
                    callee_symbol=target.symbol_id if target else None,
                    callee_chain=first.chain,
                    receiver=first.receiver,
                    status=res.status,
                    reason=res.reason,
                    basis=res.basis,
                    evidence=res.evidence,
                    candidates=list(res.candidates) if res.status == AMBIGUOUS else [],
                    sites=len(sites),
                    line_exact=first.line_exact,
                    context=first.context,
                ))
                if target is not None:
                    if target.qualified_name not in adjacency[fn.qualified_name]:
                        adjacency[fn.qualified_name].append(target.qualified_name)
                    if fn.qualified_name not in reverse_adj[target.qualified_name]:
                        reverse_adj[target.qualified_name].append(fn.qualified_name)
                    if target.symbol_id not in sym_adj[caller.symbol_id]:
                        sym_adj[caller.symbol_id].append(target.symbol_id)

    symbols = index.all_symbols()
    return CallGraph(
        repo_owner=repo_owner,
        repo_name=repo_name,
        edges=edges,
        nodes=sorted({s.qualified_name for s in symbols}),
        adjacency=dict(adjacency),
        reverse_adjacency=dict(reverse_adj),
        schema_version=2,
        symbols=[s.to_dict() for s in symbols],
        symbol_adjacency=dict(sym_adj),
        calls_extracted=calls_extracted,
        builtin_calls_skipped=builtin_skipped,
    )


def find_orphan_functions(call_graph: CallGraph) -> list[str]:
    """
    Return functions never called by any other function.

    These are potential entry points or dead code.

    Args:
        call_graph: A fully built CallGraph.

    Returns:
        List of qualified function names with zero in-edges.
    """
    called = set(call_graph.reverse_adjacency.keys())
    return [n for n in call_graph.nodes if n not in called]


def find_hub_functions(call_graph: CallGraph, top_n: int = 10) -> list[str]:
    """
    Return the functions called by the most other functions.

    These are the "core utilities" of the codebase.

    Args:
        call_graph: A fully built CallGraph.
        top_n:      How many hubs to return.

    Returns:
        List of qualified function names sorted by call count descending.
    """
    in_degree = {
        fn: len(callers)
        for fn, callers in call_graph.reverse_adjacency.items()
    }
    return [fn for fn, _ in sorted(in_degree.items(), key=lambda x: x[1], reverse=True)[:top_n]]


def get_call_depth(call_graph: CallGraph, start_function: str) -> dict[str, int]:
    """
    BFS from start_function to compute call depth of each reachable function.

    Args:
        call_graph:     A fully built CallGraph.
        start_function: Qualified name of the starting function.

    Returns:
        Dict mapping qualified name → depth from start (0-indexed).
    """
    if start_function not in call_graph.adjacency:
        return {start_function: 0} if start_function in call_graph.nodes else {}

    visited: dict[str, int] = {start_function: 0}
    queue = [start_function]

    while queue:
        current = queue.pop(0)
        depth   = visited[current]
        for callee in call_graph.adjacency.get(current, []):
            if callee not in visited:
                visited[callee] = depth + 1
                queue.append(callee)

    return visited
