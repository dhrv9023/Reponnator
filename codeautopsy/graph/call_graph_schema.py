"""
graph/call_graph_schema.py — the one place that understands call_graph.json.

Why this module exists
----------------------
``parsing/call_graph_builder.py`` writes ``call_graph.json``; three different
consumers (``KnowledgeGraph``, ``CodeKnowledgeGraph`` and the agent's
``graph_lookup`` tool) read it.  Each consumer used to carry its own guess of
the file layout, and the guesses disagreed with the writer — so the loaders
produced empty graphs.  This module is the single reader-side data contract.

The format the writer actually produces (``parsing.CallGraph`` dataclass)::

    {
      "nodes":             ["Signer.sign", "helper", ...],      # list[str]
      "adjacency":         {"Signer.sign": ["helper"], ...},    # resolved edges only
      "reverse_adjacency": {"helper": ["Signer.sign"], ...},
      "edges": [                                               # ALL call sites
        {"caller_qualified": "Signer.sign", "callee_name": "helper",
         "callee_resolved": "helper" | null, "is_resolved": true|false, ...}
      ]
    }

An *unresolved* edge (``is_resolved == false``) means the parser saw a call
but could not tell which function it targets (e.g. a call into a library).
It has no node to point at, so it is never added as a graph edge — it is only
counted, so callers can report how much of the graph is missing.

A legacy layout (``functions`` list + ``caller`` / ``callee`` edge keys) is
still accepted so old fixtures and any externally produced files keep working.

Schema versions (Phase 1B)
--------------------------
``schema_version`` is absent in files written before Phase 1B (treated as **1**).  Version
**2** adds ``symbols`` / ``symbol_adjacency`` and per-edge ``caller_symbol``,
``callee_symbol``, ``status`` (resolved | ambiguous | unresolved), ``reason``, ``basis``,
``evidence`` and ``candidates``; every version-1 field keeps its meaning, so existing
readers work on both.  A file with a version this code does not know raises
:class:`UnsupportedSchemaVersion` instead of being half-understood.

Identity: by default graph nodes are *qualified names* (the pre-1B space, where the same
name in two files is one node).  ``normalize_call_graph(data, identity="symbol")`` uses the
collision-free file-qualified symbol ids of version 2 instead.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

#: Highest ``call_graph.json`` layout this reader understands.
SUPPORTED_SCHEMA_VERSION = 2


class UnsupportedSchemaVersion(ValueError):
    """call_graph.json declares a layout newer than this reader knows."""


@dataclass
class NormalizedCallGraph:
    """Reader-side view of ``call_graph.json`` independent of the file layout.

    Attributes:
        nodes:        Every function's qualified name (stable order, no duplicates).
        node_meta:    Optional per-node metadata (only the legacy layout has any).
        edges:        De-duplicated resolved ``(caller, callee, attrs)`` triples.
        unresolved_edges: Number of call sites that could not be resolved.
    """

    nodes: list[str] = field(default_factory=list)
    node_meta: dict[str, dict] = field(default_factory=dict)
    edges: list[tuple[str, str, dict]] = field(default_factory=list)
    unresolved_edges: int = 0
    ambiguous_edges: int = 0        # subset of unresolved_edges whose status is "ambiguous"
    schema_version: int = 1

    @property
    def adjacency(self) -> dict[str, list[str]]:
        """caller -> [callee, ...] built from the resolved edges."""
        adj: dict[str, list[str]] = {}
        for caller, callee, _ in self.edges:
            adj.setdefault(caller, []).append(callee)
        return adj

    @property
    def reverse_adjacency(self) -> dict[str, list[str]]:
        """callee -> [caller, ...] built from the resolved edges."""
        rev: dict[str, list[str]] = {}
        for caller, callee, _ in self.edges:
            rev.setdefault(callee, []).append(caller)
        return rev


def _as_str_list(value: Any) -> list[str]:
    return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []


def normalize_call_graph(data: Any, identity: str = "qualified") -> NormalizedCallGraph:
    """Convert a loaded ``call_graph.json`` dict into a :class:`NormalizedCallGraph`.

    Accepts the real writer format, the legacy ``functions``/``caller``/``callee``
    format, and ``nodes`` given as either a list of names or a dict keyed by name.
    Malformed input (not a dict, wrong types) yields an empty graph rather than
    raising, because the callers treat "no graph" as a degraded-but-valid state.

    Args:
        data: The parsed JSON object.
        identity: ``"qualified"`` (default, backwards compatible) or ``"symbol"`` (schema
            version 2 only: nodes are ``<file>::<scope>.<name>`` ids).

    Raises:
        UnsupportedSchemaVersion: ``schema_version`` is newer than :data:`SUPPORTED_SCHEMA_VERSION`.
        ValueError: ``identity="symbol"`` on a version-1 file (it has no symbol ids).

    Returns:
        A normalised graph.  Edge endpoints are always registered as nodes, so
        ``edges`` never references a name missing from ``nodes``.
    """
    result = NormalizedCallGraph()
    if not isinstance(data, dict):
        return result
    version = data.get("schema_version", 1)
    if not isinstance(version, int) or version < 1 or version > SUPPORTED_SCHEMA_VERSION:
        raise UnsupportedSchemaVersion(
            f"call_graph.json schema_version={version!r}; this reader supports 1..{SUPPORTED_SCHEMA_VERSION}")
    result.schema_version = version
    if identity not in ("qualified", "symbol"):
        raise ValueError(f"identity must be 'qualified' or 'symbol', got {identity!r}")
    if identity == "symbol" and version < 2:
        raise ValueError("identity='symbol' needs schema_version >= 2 (file-qualified symbol ids)")
    sym_mode = identity == "symbol"

    seen_nodes: set[str] = set()

    def add_node(name: str, meta: dict | None = None) -> None:
        if name not in seen_nodes:
            seen_nodes.add(name)
            result.nodes.append(name)
        if meta:
            result.node_meta.setdefault(name, meta)

    # --- nodes: list[str] (real), dict[name -> meta], or legacy "functions" ---
    raw_nodes = data.get("nodes")
    if sym_mode:
        raw_nodes = [x.get("symbol_id") for x in data.get("symbols", []) if isinstance(x, dict)]
        for x in data.get("symbols", []):
            if isinstance(x, dict) and x.get("symbol_id"):
                result.node_meta[x["symbol_id"]] = x
    if isinstance(raw_nodes, dict):
        for name, meta in raw_nodes.items():
            add_node(name, meta if isinstance(meta, dict) else None)
    else:
        for name in _as_str_list(raw_nodes):
            add_node(name)
    for fn in data.get("functions", []) if isinstance(data.get("functions"), list) else []:
        if isinstance(fn, dict):
            name = fn.get("qualified_name") or fn.get("name")
            if name:
                add_node(name, fn)

    # --- edges ------------------------------------------------------------
    seen_edges: set[tuple[str, str]] = set()

    def add_edge(caller: str, callee: str, attrs: dict) -> None:
        key = (caller, callee)
        if key in seen_edges:
            return
        seen_edges.add(key)
        add_node(caller)
        add_node(callee)
        result.edges.append((caller, callee, attrs))

    raw_edges = data.get("edges")
    for edge in raw_edges if isinstance(raw_edges, list) else []:
        if not isinstance(edge, dict):
            continue
        if "caller_qualified" in edge or "callee_resolved" in edge:
            # Real writer format. Honour is_resolved: a stray callee_resolved
            # on an unresolved edge must not create a graph edge.
            caller = (edge.get("caller_symbol") if sym_mode else edge.get("caller_qualified")) or ""
            callee = (edge.get("callee_symbol") if sym_mode else edge.get("callee_resolved")) or ""
            if edge.get("is_resolved") and caller and callee:
                add_edge(caller, callee, {
                    "caller_file": edge.get("caller_file"),
                    "call_line": edge.get("call_line"),
                })
            else:
                result.unresolved_edges += 1
                if edge.get("status") == "ambiguous":
                    result.ambiguous_edges += 1
        else:
            # Legacy layout.
            caller, callee = edge.get("caller") or "", edge.get("callee") or ""
            if caller and callee:
                add_edge(caller, callee, {
                    k: v for k, v in edge.items() if k not in ("caller", "callee")
                })

    # --- adjacency fallback: only when the edge list gave nothing -----------
    adj_key = "symbol_adjacency" if sym_mode else "adjacency"
    if not result.edges and isinstance(data.get(adj_key), dict):
        for caller, callees in data[adj_key].items():
            for callee in _as_str_list(callees):
                add_edge(caller, callee, {})

    return result


def iter_edge_pairs(graph: NormalizedCallGraph) -> Iterable[tuple[str, str]]:
    """Yield ``(caller, callee)`` pairs — convenience for tests and metrics."""
    for caller, callee, _ in graph.edges:
        yield caller, callee
