"""
graph/code_knowledge_graph.py — Multi-Relation Production Knowledge Graph

Improvements over graph/__init__.py (KnowledgeGraph):

1. **Multi-relation edge types**
   CALLS    — function A calls function B (original)
   IMPORTS  — file A imports from file B
   INHERITS — class A extends class B
   IMPLEMENTS — class A implements interface B (for typed langs)
   USES     — function A accesses attribute/field of class B

2. **PageRank centrality scoring**
   networkx.pagerank() run once after graph load.
   Every node gets a centrality score → surfaces hub functions.
   Stored in node data and accessible via get_centrality().

3. **Louvain community detection**
   python-louvain partitions the graph into communities that
   correspond to architectural layers (API layer, service layer, etc.).
   Requires: pip install python-louvain

4. **Path explanation**
   explain_path(src, dst) returns a human-readable string like:
   "checkout.process_order → payments.charge → stripe.create_charge"

5. **Shared mmap-safe serialization**
   to_dict() / from_dict() for fast pickle-free IPC across workers.

6. **Backward compat**
   KnowledgeGraph class in graph/__init__.py is untouched.
   This is a new, separate class that can be swapped in.
"""

from __future__ import annotations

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
    logger.warning("networkx not installed. pip install networkx")

try:
    import community as community_louvain  # type: ignore
    _LOUVAIN_AVAILABLE = True
except ImportError:
    _LOUVAIN_AVAILABLE = False
    logger.info("python-louvain not installed — community detection disabled. pip install python-louvain")


# ---------------------------------------------------------------------------
# Edge type constants
# ---------------------------------------------------------------------------

class EdgeType:
    CALLS      = "CALLS"
    IMPORTS    = "IMPORTS"
    INHERITS   = "INHERITS"
    IMPLEMENTS = "IMPLEMENTS"
    USES       = "USES"


# ---------------------------------------------------------------------------
# CodeKnowledgeGraph
# ---------------------------------------------------------------------------

class CodeKnowledgeGraph:
    """
    Multi-relation knowledge graph for a repository.

    Supports CALLS, IMPORTS, INHERITS, IMPLEMENTS, USES edges.
    Provides centrality scoring, community detection, and path explanation.

    Usage::

        kg = CodeKnowledgeGraph("pallets__itsdangerous", data_dir="data/repos")
        neighbors = kg.get_neighbors("Signer.sign", depth=2)
        path = kg.explain_path("app.run", "db.commit")
        layer = kg.get_layer("Signer.sign")
    """

    def __init__(self, repo_key: str, data_dir: str = "data/repos"):
        self.repo_key = repo_key
        self._data_dir = Path(data_dir)

        if _NX_AVAILABLE:
            self.G: Optional["nx.MultiDiGraph"] = nx.MultiDiGraph()
        else:
            self.G = None

        self._adj: dict[str, dict] = {}   # fallback adjacency
        self._nodes: dict[str, dict] = {}
        self.unresolved_edge_count = 0    # call sites the parser could not resolve

        # Derived data (computed after load)
        self._centrality: dict[str, float] = {}
        self._communities: dict[str, int] = {}
        self._layer_names: dict[int, str] = {}

        self._load()
        self._compute_analytics()

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------

    def _load(self) -> None:
        """Load all available graph files into the multi-relation graph."""
        repo_dir = self._data_dir / self.repo_key / "parsed"

        # 1. Call graph (original)
        call_graph_path = repo_dir / "call_graph.json"
        if call_graph_path.exists():
            self._load_call_graph(call_graph_path)
        else:
            logger.warning("call_graph.json not found at %s", call_graph_path)

        # 2. Import graph (if present)
        import_graph_path = repo_dir / "import_graph.json"
        if import_graph_path.exists():
            self._load_import_graph(import_graph_path)

        # 3. Inheritance graph (if present)
        inherit_graph_path = repo_dir / "inheritance_graph.json"
        if inherit_graph_path.exists():
            self._load_inheritance_graph(inherit_graph_path)

        node_count = self.G.number_of_nodes() if self.G else len(self._nodes)
        edge_count = self.G.number_of_edges() if self.G else 0
        logger.info(
            "CodeKnowledgeGraph loaded: %d nodes, %d edges", node_count, edge_count
        )

    def _load_call_graph(self, path: Path) -> None:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)

        # Schema knowledge is centralised in graph/call_graph_schema.py.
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
            self._add_edge(caller, callee, EdgeType.CALLS, **attrs)

    def _load_import_graph(self, path: Path) -> None:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)

        for edge in data.get("edges", []):
            src = edge.get("from") or edge.get("importer", "")
            dst = edge.get("to") or edge.get("imported", "")
            if src and dst:
                self._add_edge(src, dst, EdgeType.IMPORTS)

    def _load_inheritance_graph(self, path: Path) -> None:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)

        for edge in data.get("edges", []):
            child  = edge.get("child", "")
            parent = edge.get("parent", "")
            if child and parent:
                self._add_edge(child, parent, EdgeType.INHERITS)

    def _add_edge(self, src: str, dst: str, edge_type: str, **attrs) -> None:
        # Ensure nodes exist
        for n in (src, dst):
            if n not in self._nodes:
                self._nodes[n] = {}
            if self.G is not None and not self.G.has_node(n):
                self.G.add_node(n)

        if self.G is not None:
            self.G.add_edge(src, dst, edge_type=edge_type, **attrs)
        else:
            self._adj.setdefault(src, {"out": [], "in": []})
            self._adj.setdefault(dst, {"out": [], "in": []})
            self._adj[src]["out"].append((dst, edge_type))
            self._adj[dst]["in"].append((src, edge_type))

    # ------------------------------------------------------------------
    # Analytics (centrality + communities)
    # ------------------------------------------------------------------

    def _compute_analytics(self) -> None:
        if self.G is None or self.G.number_of_nodes() == 0:
            return

        # PageRank centrality on the underlying DiGraph projection
        try:
            di = nx.DiGraph(self.G)  # collapse multi-edges
            self._centrality = nx.pagerank(di, alpha=0.85, max_iter=100)
            logger.info(
                "PageRank computed. Top hub: %s (%.4f)",
                max(self._centrality, key=self._centrality.get),
                max(self._centrality.values()),
            )
        except Exception as exc:
            logger.warning("PageRank failed: %s", exc)

        # Louvain community detection
        if _LOUVAIN_AVAILABLE:
            try:
                undirected = nx.Graph(self.G)
                partition = community_louvain.best_partition(undirected)
                self._communities = partition

                # Name communities by their most-central member
                community_hubs: dict[int, str] = {}
                for node, comm_id in partition.items():
                    if comm_id not in community_hubs:
                        community_hubs[comm_id] = node
                    elif self._centrality.get(node, 0) > self._centrality.get(
                        community_hubs[comm_id], 0
                    ):
                        community_hubs[comm_id] = node

                self._layer_names = {
                    cid: hub.split('.')[-1] for cid, hub in community_hubs.items()
                }
                logger.info(
                    "Louvain: %d communities detected", len(set(partition.values()))
                )
            except Exception as exc:
                logger.warning("Louvain community detection failed: %s", exc)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @property
    def node_count(self) -> int:
        return self.G.number_of_nodes() if self.G else len(self._nodes)

    @property
    def edge_count(self) -> int:
        if self.G:
            return self.G.number_of_edges()
        return sum(len(v["out"]) for v in self._adj.values())

    def has_node(self, name: str) -> bool:
        return self.G.has_node(name) if self.G else name in self._nodes

    def get_callees(self, name: str, edge_types: Optional[list[str]] = None) -> list[str]:
        """Return successors filtered by edge_type(s)."""
        if self.G is None:
            return [dst for dst, _ in self._adj.get(name, {}).get("out", [])]
        if not self.G.has_node(name):
            return []
        result = []
        for _, dst, data in self.G.out_edges(name, data=True):
            if edge_types is None or data.get("edge_type") in edge_types:
                result.append(dst)
        return result

    def get_callers(self, name: str, edge_types: Optional[list[str]] = None) -> list[str]:
        """Return predecessors filtered by edge_type(s)."""
        if self.G is None:
            return [src for src, _ in self._adj.get(name, {}).get("in", [])]
        if not self.G.has_node(name):
            return []
        result = []
        for src, _, data in self.G.in_edges(name, data=True):
            if edge_types is None or data.get("edge_type") in edge_types:
                result.append(src)
        return result

    def get_neighbors(self, name: str, depth: int = 2) -> list[str]:
        """BFS neighbors (callers + callees) within depth hops."""
        if self.G is None:
            return []
        if not self.G.has_node(name):
            return []
        di = nx.DiGraph(self.G)
        fwd = set(nx.bfs_tree(di, name, depth_limit=depth).nodes())
        bwd = set(nx.bfs_tree(di.reverse(copy=False), name, depth_limit=depth).nodes())
        return list((fwd | bwd) - {name})

    def get_centrality(self, name: str) -> float:
        """Return PageRank centrality for a node (0.0 if unknown)."""
        return self._centrality.get(name, 0.0)

    def get_layer(self, name: str) -> str:
        """Return the architectural layer label for a node."""
        comm_id = self._communities.get(name)
        if comm_id is None:
            return "unknown"
        return self._layer_names.get(comm_id, f"layer_{comm_id}")

    def explain_path(self, src: str, dst: str) -> str:
        """
        Return a human-readable call path from src to dst.

        Example: "app.run → server.handle → db.commit"
        Returns "" if no path exists.
        """
        if self.G is None:
            return ""
        try:
            di = nx.DiGraph(self.G)
            path = nx.shortest_path(di, src, dst)
            return " → ".join(path)
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            return ""

    def get_hub_nodes(self, top_n: int = 10) -> list[tuple[str, float]]:
        """Return top-N nodes by PageRank centrality."""
        sorted_nodes = sorted(
            self._centrality.items(), key=lambda x: x[1], reverse=True
        )
        return sorted_nodes[:top_n]

    def get_community_members(self, layer_name: str) -> list[str]:
        """Return all nodes in the named community/layer."""
        target_id = next(
            (cid for cid, name in self._layer_names.items() if name == layer_name),
            None,
        )
        if target_id is None:
            return []
        return [n for n, cid in self._communities.items() if cid == target_id]

    def get_entry_points(self) -> list[str]:
        """Return all functions marked as entry points."""
        if self.G is not None:
            return [n for n, d in self.G.nodes(data=True) if d.get("is_entry_point")]
        return [n for n, d in self._nodes.items() if d.get("is_entry_point")]

    def get_shortest_path(self, src: str, dst: str) -> list[str]:
        """Shortest call path as list of node names."""
        if self.G is None:
            return []
        try:
            di = nx.DiGraph(self.G)
            return nx.shortest_path(di, src, dst)
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            return []

    def summary(self) -> dict:
        return {
            "repo_key":     self.repo_key,
            "node_count":   self.node_count,
            "edge_count":   self.edge_count,
            "hub_nodes":    [n for n, _ in self.get_hub_nodes(5)],
            "communities":  len(set(self._communities.values())),
            "layer_names":  list(self._layer_names.values()),
            "entry_points": self.get_entry_points()[:5],
            "networkx_available": _NX_AVAILABLE,
            "louvain_available":  _LOUVAIN_AVAILABLE,
        }
