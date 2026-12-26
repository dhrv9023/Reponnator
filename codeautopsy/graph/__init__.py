"""
graph/__init__.py — ``KnowledgeGraph``: in-memory call graph used by RAG retrieval.

Loads ``parsed/call_graph.json`` (written by ``parsing/call_graph_builder.py``) into a
NetworkX ``DiGraph`` so neighbour lookups are an in-memory BFS instead of repeated
ChromaDB round-trips.  Neighbour lookup is an adjacency problem; the vector store is
built for similarity search, which is why the graph lives here.

What the graph is — and is not
    * Nodes: functions (qualified names).  Edges: *resolved* static call relations.
    * Static name-based analysis, NOT an execution graph; unresolved calls are not
      edges (they are counted in ``unresolved_edge_count``).
    * The file layout is understood in exactly one place:
      ``graph/call_graph_schema.normalize_call_graph``.  Do not parse call_graph.json
      keys here — that drift is what once produced empty graphs.

Used by: ``rag/retriever.py`` (graph expansion).  See the Engineering Academy,
"Phase 0", for the full walkthrough.

Usage:
    from graph import KnowledgeGraph
    kg = KnowledgeGraph("pallets__itsdangerous")
    neighbors = kg.get_neighbors("Signer.sign", depth=2)
"""

import json
import logging
from pathlib import Path
from typing import Optional

from graph.call_graph_schema import normalize_call_graph

logger = logging.getLogger(__name__)

try:
    import networkx as nx
    _NX_AVAILABLE = True
except ImportError:
    _NX_AVAILABLE = False
    logger.warning(
        "networkx not installed — KnowledgeGraph will fall back to "
        "dict-based traversal. Run: pip install networkx"
    )


def nearest_first(name: str, depth: int, callees, callers) -> list[str]:
    """
    What `name` calls and what calls it, up to `depth` steps in the same direction, the nearest first.

    Callers of this keep only the first few names, so the order decides which code the model sees. It must
    not come from a set: that order changes with every start of Python.
    """
    out: list[str] = []
    seen = {name}
    levels = [([name], callees, {name}), ([name], callers, {name})]
    for _ in range(depth):
        following = []
        for level, step, visited in levels:
            found = []
            for node in level:
                for other in step(node):
                    if other not in visited:
                        visited.add(other)
                        found.append(other)
                        if other not in seen:
                            seen.add(other)
                            out.append(other)
            following.append((found, step, visited))
        levels = following
    return out


class KnowledgeGraph:
    """
    In-memory directed call graph for a single repository.

    Built once from Phase 2's call_graph.json; traversal queries are pure
    in-memory BFS (O(V+E)).  (Speed claims such as "<1 ms" are unmeasured.)

    Attributes:
        repo_key: "owner__repo" string
        node_count: number of functions in the graph
        edge_count: number of *resolved* call edges
        unresolved_edge_count: call sites the parser could not resolve
            (not represented as edges; useful to judge how complete the graph is)

    Degrades gracefully: a missing call_graph.json gives an empty graph, and a
    missing networkx falls back to dict-based traversal with identical results.
    """

    def __init__(self, repo_key: str, data_dir: str = "data/repos"):
        """
        Load and build the knowledge graph.

        Args:
            repo_key: Repository key, e.g. "pallets__itsdangerous"
            data_dir: Base data directory containing repo folders
        """
        self.repo_key = repo_key
        self._data_dir = Path(data_dir)
        self._adj: dict[str, dict] = {}       # fallback if networkx absent
        self._nodes: dict[str, dict] = {}     # node metadata
        self.unresolved_edge_count = 0        # call sites the parser could not resolve

        if _NX_AVAILABLE:
            self.G: Optional["nx.DiGraph"] = nx.DiGraph()
        else:
            self.G = None

        self._load()

    # ------------------------------------------------------------------
    # Internal loading
    # ------------------------------------------------------------------

    def _load(self):
        """Load call_graph.json and populate the graph."""
        call_graph_path = (
            self._data_dir / self.repo_key / "parsed" / "call_graph.json"
        )

        if not call_graph_path.exists():
            # Graceful degradation — graph stays empty
            logger.warning(
                f"call_graph.json not found at {call_graph_path}. "
                "Graph features disabled until Phase 2 is complete."
            )
            return

        with open(call_graph_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        # The reader-side schema lives in graph/call_graph_schema.py so every
        # consumer agrees with what parsing/call_graph_builder.py writes.
        graph = normalize_call_graph(data)
        self.unresolved_edge_count = graph.unresolved_edges

        for name in graph.nodes:
            meta = graph.node_meta.get(name, {})
            self._nodes[name] = meta
            if self.G is not None:
                self.G.add_node(name, **meta)
            else:
                self._adj.setdefault(name, {"out": [], "in": []})

        for caller, callee, attrs in graph.edges:
            if self.G is not None:
                self.G.add_edge(caller, callee, **attrs)
            else:
                self._adj[caller]["out"].append(callee)
                self._adj[callee]["in"].append(caller)

        node_count = self.G.number_of_nodes() if self.G else len(self._nodes)
        edge_count = self.G.number_of_edges() if self.G else sum(
            len(v["out"]) for v in self._adj.values()
        )
        logger.info(
            f"KnowledgeGraph loaded for {self.repo_key}: "
            f"{node_count} nodes, {edge_count} edges"
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @property
    def node_count(self) -> int:
        if self.G is not None:
            return self.G.number_of_nodes()
        return len(self._nodes)

    @property
    def edge_count(self) -> int:
        if self.G is not None:
            return self.G.number_of_edges()
        return sum(len(v["out"]) for v in self._adj.values())

    def has_node(self, name: str) -> bool:
        """Return True if a function/class exists in the graph."""
        if self.G is not None:
            return self.G.has_node(name)
        return name in self._nodes

    def get_node_data(self, name: str) -> dict:
        """Return metadata for a node (function/class)."""
        if self.G is not None and self.G.has_node(name):
            return dict(self.G.nodes[name])
        return dict(self._nodes.get(name, {}))

    def get_callees(self, name: str) -> list[str]:
        """Return functions that `name` calls (outgoing edges)."""
        if self.G is not None:
            return list(self.G.successors(name)) if self.G.has_node(name) else []
        return list(self._adj.get(name, {}).get("out", []))

    def get_callers(self, name: str) -> list[str]:
        """Return functions that call `name` (incoming edges)."""
        if self.G is not None:
            return list(self.G.predecessors(name)) if self.G.has_node(name) else []
        return list(self._adj.get(name, {}).get("in", []))

    def get_neighbors(self, name: str, depth: int = 2) -> list[str]:
        """
        Return all nodes reachable from `name` within `depth` hops
        (both directions — callers + callees).

        This is the primary replacement for the slow ChromaDB loop in
        retriever.retrieve_by_graph().

        Args:
            name: Qualified function/class name
            depth: BFS depth limit (default 2)

        Returns:
            List of qualified names (excluding `name` itself), nearest first
        """
        return nearest_first(name, depth, self.get_callees, self.get_callers)

    def get_entry_points(self) -> list[str]:
        """Return all functions marked as entry points."""
        if self.G is not None:
            return [
                n for n, d in self.G.nodes(data=True)
                if d.get("is_entry_point")
            ]
        return [
            name for name, data in self._nodes.items()
            if data.get("is_entry_point")
        ]

    def get_shortest_path(self, src: str, dst: str) -> list[str]:
        """
        Return the shortest call path from `src` to `dst`.

        Returns [] if no path exists or networkx is unavailable.
        """
        if self.G is None:
            return []
        try:
            return nx.shortest_path(self.G, src, dst)
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            return []

    def get_all_nodes(self) -> list[str]:
        """Return all qualified names in the graph."""
        if self.G is not None:
            return list(self.G.nodes())
        return list(self._nodes.keys())

    def summary(self) -> dict:
        """Return a brief summary dict (useful for API endpoints)."""
        return {
            "repo_key": self.repo_key,
            "node_count": self.node_count,
            "edge_count": self.edge_count,
            "entry_points": self.get_entry_points(),
            "networkx_available": _NX_AVAILABLE,
        }
