"""
agent/tools/__init__.py — Agent Tools

Tools for the LangGraph agent to query Phase 2 and Phase 3 data.
"""

from .chunk_lookup import chunk_lookup
# NOTE: do not import the *function* ``graph_lookup`` here.  Binding that name in
# this package replaced the submodule ``agent.tools.graph_lookup`` with a function,
# so ``agent.tools.graph_lookup.get_hub_nodes`` raised AttributeError.  Use
# ``lookup_relationships`` (same function, unambiguous name) or import from the
# submodule: ``from agent.tools.graph_lookup import graph_lookup``.
from .graph_lookup import lookup_relationships

__all__ = ["chunk_lookup", "lookup_relationships"]
