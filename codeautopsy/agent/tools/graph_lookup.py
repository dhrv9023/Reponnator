"""
agent/tools/graph_lookup.py — call-graph lookup helpers for the traversal agent.

Works on the *parsed JSON dict* of ``call_graph.json`` (not a NetworkX graph).
Format notes (see graph/call_graph_schema.py for the full contract):
``nodes`` is a LIST of qualified names, ``adjacency`` / ``reverse_adjacency`` map a
function to resolved callees / callers.  Earlier versions assumed ``nodes`` was a
dict and crashed on real data.

Naming: the package ``agent.tools`` deliberately does not export a function called
``graph_lookup`` — that shadowed this module.  Use ``lookup_relationships`` (alias
``graph_lookup`` below, for existing ``from agent.tools.graph_lookup import
graph_lookup`` imports).
"""

from typing import Literal

from graph.call_graph_schema import normalize_call_graph


def lookup_relationships(
    qualified_name: str,
    call_graph_data: dict,
    lookup_type: Literal["calls", "called_by", "both"] = "both"
) -> dict:
    """
    Looks up call relationships for a function from the Phase 2 call graph.
    
    Args:
        qualified_name: e.g., "UserService.get_user"
        call_graph_data: Full call_graph.json loaded into memory
        lookup_type: "calls", "called_by", or "both"
    
    Returns:
        Dict with:
        {
            "calls": ["func1", "func2", ...],
            "called_by": ["func3", "func4", ...]
        }
    """
    result = {"calls": [], "called_by": []}
    
    # Get adjacency maps from call graph
    adjacency = call_graph_data.get("adjacency", {})
    reverse_adjacency = call_graph_data.get("reverse_adjacency", {})
    
    # Look up calls (what this function calls)
    if lookup_type in ["calls", "both"]:
        calls = adjacency.get(qualified_name, [])
        # Filter out external (unresolved) calls
        result["calls"] = [c for c in calls if not c.startswith("?.")]
    
    # Look up called_by (what calls this function)
    if lookup_type in ["called_by", "both"]:
        called_by = reverse_adjacency.get(qualified_name, [])
        # Filter out external calls
        result["called_by"] = [c for c in called_by if not c.startswith("?.")]
    
    return result


def get_node_from_call_graph(qualified_name: str, call_graph_data: dict) -> dict:
    """
    Return the node record for ``qualified_name``, or ``{}`` if it is unknown.

    ``call_graph.json`` stores ``nodes`` as a *list of names* (no per-node
    metadata), so for the real format this returns ``{"qualified_name": name}``
    when the function exists.  A dict-shaped ``nodes`` (legacy / hand-made
    fixtures) is returned as stored.  Callers (``agent/nodes/fetch_node.py``)
    use the result only as a fallback for file/language metadata, so an
    almost-empty dict is a valid answer.

    Args:
        qualified_name: Function qualified name.
        call_graph_data: Parsed call_graph.json.
    """
    nodes = call_graph_data.get("nodes", [])
    if isinstance(nodes, dict):
        return nodes.get(qualified_name, {})
    if qualified_name in nodes:
        return {"qualified_name": qualified_name}
    return {}


def get_all_functions(call_graph_data: dict) -> list[str]:
    """
    Return every function qualified name in the call graph.

    Works for both ``nodes`` shapes (list of names, or dict keyed by name).
    """
    return list(normalize_call_graph(call_graph_data).nodes)


def get_hub_nodes(call_graph_data: dict, threshold: int = 5) -> list[tuple[str, int]]:
    """
    Return hub functions: those with at least ``threshold`` distinct callers.

    In-degree is computed from *resolved* edges only (an unresolved call has no
    target node to credit), so the numbers are a lower bound on true popularity.

    Args:
        call_graph_data: Parsed call_graph.json.
        threshold: Minimum number of callers to count as a hub.

    Returns:
        ``(qualified_name, caller_count)`` tuples, most-called first.
    """
    reverse = normalize_call_graph(call_graph_data).reverse_adjacency
    hubs = [(name, len(callers)) for name, callers in reverse.items() if len(callers) >= threshold]
    hubs.sort(key=lambda x: (-x[1], x[0]))
    return hubs


# Backwards-compatible name used by agent nodes (`from agent.tools.graph_lookup
# import graph_lookup`).  The package __init__ deliberately does NOT re-export it
# under this name any more, because that shadowed this submodule.
graph_lookup = lookup_relationships


# Test function
if __name__ == "__main__":
    import json
    from pathlib import Path
    
    print("Testing graph_lookup...")
    print("=" * 60)
    
    # Load test call graph
    test_call_graph_path = Path(__file__).parent.parent.parent / "data" / "repos" / "pallets__itsdangerous" / "parsed" / "call_graph.json"
    
    if not test_call_graph_path.exists():
        print("✗ Test call graph not found. Run Phase 2 first on pallets/itsdangerous")
        exit(1)
    
    with open(test_call_graph_path, "r") as f:
        call_graph_data = json.load(f)
    
    print(f"Loaded call graph with {len(call_graph_data.get('nodes', {}))} nodes")
    print()
    
    # Test graph_lookup
    test_functions = [
        "Signer.sign",
        "TimestampSigner.unsign",
        "URLSafeSerializer"
    ]
    
    for qualified_name in test_functions:
        print(f"Looking up: {qualified_name}")
        result = graph_lookup(qualified_name, call_graph_data, "both")
        print(f"  Calls: {result['calls'][:3]}{'...' if len(result['calls']) > 3 else ''}")
        print(f"  Called by: {result['called_by'][:3]}{'...' if len(result['called_by']) > 3 else ''}")
        print()
    
    # Test hub nodes
    print("Hub nodes (called by >= 5 others):")
    hubs = get_hub_nodes(call_graph_data, threshold=3)
    for qualified_name, count in hubs[:5]:
        print(f"  {qualified_name}: called by {count} functions")
    
    print("\n✓ graph_lookup tests complete!")
