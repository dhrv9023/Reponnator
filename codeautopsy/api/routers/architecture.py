"""
api/routers/architecture.py — architecture views (Phase 4)

Every endpoint reads the validated RepoBlueprint and nothing else.  If there is no usable blueprint the answer is a 409 that says
what to do; there is no fallback to the older call-graph diagram.

Endpoints:
- GET /api/architecture/{repo_key}           one view: ?view=components|context|flow|deployment
- GET /api/architecture/{repo_key}/evidence  all evidence of one node or edge, paged
- GET /api/architecture/{repo_key}/source    the source lines behind one evidence id, redacted
- GET /api/architecture/{repo_key}/search    components, files, symbols, entry points, systems
"""

import asyncio
import logging
import re
import sys
from pathlib import Path
from typing import Any, Literal, Optional

from fastapi import APIRouter, Query, status

from api.middleware import RepoNotFoundError
from api.middleware.error_handler import CodeAutopsyAPIError

sys.path.insert(0, str(Path(__file__).parent.parent.parent))
import architecture as arch
from blueprint import BlueprintError
from config import DATA_DIR

logger = logging.getLogger(__name__)
router = APIRouter()

#: owner__repo as ingestion builds it.  No separators, so a key can never leave DATA_DIR.
_REPO_KEY = re.compile(r"[A-Za-z0-9-]+__(?!\.+$)[A-Za-z0-9._-]+")

ViewName = Literal["components", "context", "flow", "deployment"]


class BlueprintUnavailableError(CodeAutopsyAPIError):
    """There is no blueprint this version can use (409)."""

    def __init__(self, reason: str):
        super().__init__(message=f"{reason} Run the parse step again (POST /api/parse) to build it.", status_code=status.HTTP_409_CONFLICT)


class UnknownArchitectureItemError(CodeAutopsyAPIError):
    """Unknown entry point, node, edge or evidence id (404)."""

    def __init__(self, message: str):
        super().__init__(message=message, status_code=status.HTTP_404_NOT_FOUND)


def _folder(repo_key: str) -> Path:
    folder = DATA_DIR / repo_key
    if not _REPO_KEY.fullmatch(repo_key) or folder.resolve().parent != DATA_DIR.resolve() or not (folder / "manifest.json").exists():
        raise RepoNotFoundError(repo_key[:100])
    return folder


async def _run(repo_key: str, work) -> Any:
    """Load the blueprint and run ``work(index, folder)`` in a thread; translate errors into API errors."""
    folder = _folder(repo_key)
    try:
        return await asyncio.to_thread(lambda: work(arch.load_index(folder), folder))
    except FileNotFoundError:
        raise BlueprintUnavailableError("This repository has no architecture blueprint yet.")
    except BlueprintError as exc:
        logger.warning("Blueprint of %s is not usable: %s", repo_key, exc)
        raise BlueprintUnavailableError("The architecture blueprint of this repository is outdated or damaged.")
    except arch.UnknownItemError as exc:
        raise UnknownArchitectureItemError(str(exc))


@router.get("/{repo_key}", response_model=arch.View)
async def get_architecture(
    repo_key: str,
    view: ViewName = "components",
    expanded: Optional[list[str]] = Query(default=None, max_length=300, description="Node ids to open; leave out for the default"),
    entry: Optional[str] = Query(default=None, max_length=64, description="Flow view: entry point id"),
    layer: Optional[Literal["runtime", "automation"]] = Query(default=None, description="Deployment view"),
):
    """One architecture view with nodes, edges, evidence, uncertainties and what was left out."""
    return await _run(repo_key, lambda ix, _: arch.trimmed(ix, arch.build_view(ix, view, expanded, entry, layer)))


@router.get("/{repo_key}/evidence")
async def get_evidence(
    repo_key: str,
    item: str = Query(max_length=2000, description="Node or edge id"),
    view: ViewName = "components",
    expanded: Optional[list[str]] = Query(default=None, max_length=300),
    entry: Optional[str] = Query(default=None, max_length=64),
    layer: Optional[Literal["runtime", "automation"]] = None,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
):
    """All evidence of one node or edge of a view, strongest first."""
    return await _run(repo_key, lambda ix, _: arch.item_evidence(ix, arch.build_view(ix, view, expanded, entry, layer), item, offset, limit))


@router.get("/{repo_key}/source")
async def get_source(repo_key: str, evidence: str = Query(pattern=r"^(ev|be)_[0-9a-f]{16}$")):
    """The source lines one evidence id points at.  Secrets are redacted; paths cannot be requested."""
    return await _run(repo_key, lambda ix, folder: arch.source_excerpt(ix, folder, evidence))


@router.get("/{repo_key}/search")
async def search_architecture(repo_key: str, q: str = Query(min_length=1, max_length=200), limit: int = Query(default=20, ge=1, le=50)):
    """Search the blueprint.  Each hit says which view shows it and what to expand."""
    return await _run(repo_key, lambda ix, _: {"query": q, "hits": arch.search(ix, q, limit)})
