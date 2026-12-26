"""
architecture — diagrams as deterministic projections of the RepoBlueprint (Phase 4).

    from architecture import build_view, load_index
    view = build_view(load_index(Path("data/repos/owner__name")), "components")

``models`` is the contract with the frontend, ``support`` holds the evidence and edge rules, the four ``*_view`` modules build,
``integrity`` refuses views that contradict the blueprint, ``registry`` caches and searches.  See project-records/ARCHITECTURE_VIEWS.md.
"""

from architecture.errors import ArchitectureError, UnknownItemError, ViewIntegrityError
from architecture.models import VIEW_VERSION, View
from architecture.registry import VIEWS, build_view, clear_cache, item_evidence, load_index, search, source_excerpt, trimmed

__all__ = ["ArchitectureError", "UnknownItemError", "VIEWS", "VIEW_VERSION", "View", "ViewIntegrityError", "build_view", "clear_cache", "item_evidence", "load_index", "search", "source_excerpt", "trimmed"]
