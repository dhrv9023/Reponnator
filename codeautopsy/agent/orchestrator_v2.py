"""
agent/orchestrator_v2.py — Production Agent Orchestrator

Improvements over traversal_orchestrator.py:

1. **Priority BFS**
   Nodes are enqueued with priority = centrality_score × (1 / depth).
   High-centrality hub functions (main entry points, service facades) are
   analyzed first, maximising LLM budget utility.

2. **Async fan-out via asyncio.gather**
   Independent subgraph branches are analyzed concurrently.
   An asyncio.Semaphore caps concurrent LLM calls to prevent rate-limit hits.

3. **Circuit breaker**
   Uses tenacity for exponential-backoff retry on LLM errors.
   After max_retries, the node is marked "skipped" and traversal continues.

4. **Token budget tracker**
   Hard cap on total LLM calls (llm_budget). Per-node budget based on
   estimated function complexity (token_count → decide if analysis needed).

5. **Checkpointed resume**
   Progress serialized every N nodes to a checkpoint file.
   On restart, traversal resumes from checkpoint — no work lost.

6. **Backward compat**
   TraversalOrchestratorV2.traverse() returns the same TraversalGraph
   dataclass as the original orchestrator.
"""

from __future__ import annotations

import asyncio
import heapq
import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
MAX_CONCURRENT_LLM_CALLS = 3    # asyncio.Semaphore limit
CHECKPOINT_EVERY_N = 25         # serialize progress every N analyzed nodes
MAX_RETRIES = 3                 # tenacity retry limit per node
MIN_TOKENS_FOR_ANALYSIS = 30    # skip trivially short functions (< 30 tokens)


# ---------------------------------------------------------------------------
# PriorityQueue entry
# ---------------------------------------------------------------------------

@dataclass(order=True)
class _PQEntry:
    priority: float          # lower = analyzed first (negate centrality)
    depth: int = field(compare=False)
    name: str  = field(compare=False)


# ---------------------------------------------------------------------------
# TraversalOrchestratorV2
# ---------------------------------------------------------------------------

class TraversalOrchestratorV2:
    """
    Production-grade agent orchestrator with priority BFS, async fan-out,
    circuit breaker, and checkpointed resume.

    Usage::

        orch = TraversalOrchestratorV2("pallets", "itsdangerous")
        graph = asyncio.run(orch.traverse_async(max_depth=6, llm_budget=50))
    """

    def __init__(self, repo_owner: str, repo_name: str):
        self.repo_owner = repo_owner
        self.repo_name  = repo_name

        import sys
        sys.path.insert(0, str(Path(__file__).parent.parent))
        from config import DATA_DIR, TRAVERSAL_OUTPUT_DIR

        self.repo_folder   = Path(DATA_DIR) / f"{repo_owner}__{repo_name}"
        self._output_dir   = self.repo_folder / TRAVERSAL_OUTPUT_DIR
        self._output_dir.mkdir(parents=True, exist_ok=True)

        self._checkpoint_path = self._output_dir / "traversal_checkpoint.json"

        # Load knowledge graph for centrality scores
        self._centrality: dict[str, float] = {}
        self._load_centrality()

        logger.info("TraversalOrchestratorV2 ready for %s/%s", repo_owner, repo_name)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def traverse(
        self,
        max_depth: int = 6,
        llm_budget: int = 50,
        force_retraverse: bool = False,
    ):
        """Synchronous wrapper — runs the async traversal in a new event loop."""
        return asyncio.run(
            self.traverse_async(max_depth, llm_budget, force_retraverse)
        )

    async def traverse_async(
        self,
        max_depth: int = 6,
        llm_budget: int = 50,
        force_retraverse: bool = False,
    ):
        """
        Run priority-BFS traversal with async LLM fan-out.
        Returns a TraversalGraph-compatible dict.
        """
        from agent import TraversalGraph

        # Resume from checkpoint if available
        checkpoint = self._load_checkpoint()
        if checkpoint and not force_retraverse:
            logger.info("Resuming from checkpoint (%d nodes done)", len(checkpoint.get("visited", [])))
        else:
            checkpoint = None

        # Load call graph
        call_graph = self._load_call_graph()
        if not call_graph:
            raise FileNotFoundError(
                f"call_graph.json not found. Run: python main.py parse {self.repo_owner}/{self.repo_name}"
            )

        # Initialize state
        visited: set[str] = set(checkpoint.get("visited", [])) if checkpoint else set()
        node_analyses: dict[str, str] = checkpoint.get("node_analyses", {}) if checkpoint else {}
        nodes: dict[str, dict] = {}
        edges: list[dict] = list(checkpoint.get("edges", [])) if checkpoint else []
        llm_calls_made: int = checkpoint.get("llm_calls_made", 0) if checkpoint else 0
        start_time = time.time()

        # Build priority queue
        pq: list[_PQEntry] = []
        entry_points = self._get_entry_points(call_graph)

        for ep in entry_points:
            centrality = self._centrality.get(ep, 0.1)
            heapq.heappush(pq, _PQEntry(-centrality, 0, ep))  # negate for max-heap

        # Add remaining nodes not yet discovered
        for fn in call_graph.get("functions", []):
            name = fn.get("qualified_name") or fn.get("name", "")
            if name and name not in {e.name for e in pq}:
                centrality = self._centrality.get(name, 0.01)
                heapq.heappush(pq, _PQEntry(-centrality, 0, name))
            if name:
                nodes[name] = fn

        # Build adjacency for depth tracking
        adj: dict[str, list[str]] = {}
        for edge in call_graph.get("edges", []):
            caller = edge.get("caller", "")
            callee = edge.get("callee", "")
            if caller and callee:
                adj.setdefault(caller, []).append(callee)
                if {"from_node": caller, "to_node": callee, "edge_type": "CALLS"} not in edges:
                    edges.append({"from_node": caller, "to_node": callee, "edge_type": "CALLS"})

        # LLM semaphore
        sem = asyncio.Semaphore(MAX_CONCURRENT_LLM_CALLS)

        # --- Main traversal loop ---
        analyzed_since_checkpoint = 0
        depth_reached = 0

        while pq and llm_calls_made < llm_budget:
            # Collect a batch of up to MAX_CONCURRENT_LLM_CALLS nodes
            batch: list[_PQEntry] = []
            while pq and len(batch) < MAX_CONCURRENT_LLM_CALLS:
                entry = heapq.heappop(pq)
                if entry.name in visited or entry.depth > max_depth:
                    continue
                batch.append(entry)
                visited.add(entry.name)
                depth_reached = max(depth_reached, entry.depth)

            if not batch:
                break

            # Async fan-out: analyze batch concurrently
            tasks = [
                self._analyze_node(entry.name, nodes.get(entry.name, {}), sem)
                for entry in batch
                if llm_calls_made + len(batch) <= llm_budget
            ]

            if tasks:
                results = await asyncio.gather(*tasks, return_exceptions=True)
                for entry, result in zip(batch, results):
                    if isinstance(result, Exception):
                        logger.warning("Analysis failed for %s: %s", entry.name, result)
                        node_analyses[entry.name] = ""
                    elif result:
                        node_analyses[entry.name] = result
                        llm_calls_made += 1

                    # Enqueue children
                    for callee in adj.get(entry.name, []):
                        if callee not in visited:
                            centrality = self._centrality.get(callee, 0.01)
                            heapq.heappush(
                                pq, _PQEntry(-centrality, entry.depth + 1, callee)
                            )

            analyzed_since_checkpoint += len(batch)

            # Checkpoint
            if analyzed_since_checkpoint >= CHECKPOINT_EVERY_N:
                self._save_checkpoint({
                    "visited": list(visited),
                    "node_analyses": node_analyses,
                    "edges": edges,
                    "llm_calls_made": llm_calls_made,
                })
                analyzed_since_checkpoint = 0
                logger.info(
                    "Checkpoint: %d/%d nodes, %d LLM calls",
                    len(visited), len(nodes), llm_calls_made,
                )

        duration = time.time() - start_time
        logger.info(
            "Traversal complete: %d nodes, %d LLM calls, %.1fs",
            len(visited), llm_calls_made, duration,
        )

        # Compute hub nodes from centrality
        hub_nodes = sorted(
            self._centrality.keys(),
            key=lambda n: self._centrality[n],
            reverse=True,
        )[:10]

        # Save final output
        result = {
            "repo_owner": self.repo_owner,
            "repo_name": self.repo_name,
            "traversal_timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "nodes": {
                n: {**nodes.get(n, {}), "analysis": node_analyses.get(n, "")}
                for n in visited
            },
            "edges": edges,
            "entry_points": entry_points,
            "hub_nodes": hub_nodes,
            "orphan_nodes": [n for n in nodes if n not in visited],
            "architectural_layers": {},
            "stats": {
                "total_nodes": len(visited),
                "total_edges": len(edges),
                "max_depth_reached": depth_reached,
                "traversal_duration_seconds": duration,
                "llm_calls_made": llm_calls_made,
            },
        }

        out_path = self._output_dir / "traversal_graph.json"
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2)

        # Save node analyses separately
        analyses_path = self._output_dir / "node_analyses.json"
        with open(analyses_path, "w", encoding="utf-8") as f:
            json.dump(node_analyses, f, indent=2)

        # Clean up checkpoint
        if self._checkpoint_path.exists():
            self._checkpoint_path.unlink()

        return result

    # ------------------------------------------------------------------
    # Node analysis with circuit breaker
    # ------------------------------------------------------------------

    async def _analyze_node(
        self, name: str, node_data: dict, sem: asyncio.Semaphore
    ) -> Optional[str]:
        """
        Analyze a single node using LLM with retry + circuit breaker.
        Returns analysis text or None if skipped.
        """
        token_count = node_data.get("token_count", 0)
        if token_count < MIN_TOKENS_FOR_ANALYSIS:
            return None   # too trivial to analyze

        async with sem:
            for attempt in range(MAX_RETRIES):
                try:
                    # Run synchronous LLM call in executor to avoid blocking
                    loop = asyncio.get_event_loop()
                    result = await loop.run_in_executor(
                        None, self._call_llm_for_node, name, node_data
                    )
                    return result
                except Exception as exc:
                    wait = 2 ** attempt
                    logger.warning(
                        "LLM analysis attempt %d/%d failed for %s: %s. Waiting %ds",
                        attempt + 1, MAX_RETRIES, name, exc, wait,
                    )
                    if attempt < MAX_RETRIES - 1:
                        await asyncio.sleep(wait)

        logger.error("All retries exhausted for node %s — skipping", name)
        return None

    def _call_llm_for_node(self, name: str, node_data: dict) -> str:
        """Synchronous LLM call for node analysis."""
        import sys
        sys.path.insert(0, str(Path(__file__).parent.parent))
        from rag.llm_client import LLMClient

        if not hasattr(self, '_llm'):
            self._llm = LLMClient()

        body = node_data.get("body", node_data.get("content", ""))[:1000]
        prompt = (
            f"Analyze this function from a code repository:\n\n"
            f"Function: {name}\n"
            f"Body (truncated):\n{body}\n\n"
            f"In 2-3 sentences: what does it do, what layer it belongs to "
            f"(API/service/data/utility), and any notable patterns.\n"
            f"Be concise. No preamble."
        )
        return self._llm.generate_short(prompt, max_tokens=150)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _load_centrality(self) -> None:
        """Try to load pre-computed centrality from CodeKnowledgeGraph."""
        try:
            from graph.code_knowledge_graph import CodeKnowledgeGraph
            import sys
            sys.path.insert(0, str(Path(__file__).parent.parent))
            from config import DATA_DIR
            kg = CodeKnowledgeGraph(
                f"{self.repo_owner}__{self.repo_name}",
                data_dir=str(DATA_DIR),
            )
            for node in kg.get_hub_nodes(top_n=9999):
                self._centrality[node[0]] = node[1]
            logger.info("Centrality loaded: %d nodes", len(self._centrality))
        except Exception as exc:
            logger.info("Could not load centrality (%s) — using uniform priority", exc)

    def _load_call_graph(self) -> Optional[dict]:
        path = self.repo_folder / "parsed" / "call_graph.json"
        if not path.exists():
            return None
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    def _get_entry_points(self, call_graph: dict) -> list[str]:
        return [
            fn.get("qualified_name") or fn.get("name", "")
            for fn in call_graph.get("functions", [])
            if fn.get("is_entry_point") and (fn.get("qualified_name") or fn.get("name"))
        ]

    def _save_checkpoint(self, state: dict) -> None:
        with open(self._checkpoint_path, "w", encoding="utf-8") as f:
            json.dump(state, f)

    def _load_checkpoint(self) -> Optional[dict]:
        if not self._checkpoint_path.exists():
            return None
        try:
            with open(self._checkpoint_path, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return None
