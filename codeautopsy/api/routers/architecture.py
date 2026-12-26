"""
api/routers/architecture.py — architecture views (Phase 4)

Every endpoint reads the validated RepoBlueprint and nothing else.  If there is no usable blueprint the answer is a 409 that says
what to do; there is no fallback to the older call-graph diagram.

Endpoints:
- GET /api/architecture/{repo_key}           one view: ?view=components|context|flow|deployment
- GET /api/architecture/{repo_key}/evidence  all evidence of one node or edge, paged
- GET /api/architecture/{repo_key}/source    the source lines behind one evidence id, redacted
- GET /api/architecture/{repo_key}/search    components, files, symbols, entry points, systems
- GET /api/architecture/{repo_key}/brief     the repository Overview: about, stack, where to start reading, how it works
- GET /api/architecture/{repo_key}/overview  Overview page (technology signature, structure, core files preview, observations)
- GET /api/architecture/{repo_key}/key-files paged file index with roles; filter, search, sort
- GET /api/architecture/{repo_key}/file      inspector of one file of the analysis
- GET /api/architecture/{repo_key}/guide     per-part file listing (superseded by key-files; kept for existing clients)
"""

import asyncio
import logging
import sys
from pathlib import Path
from typing import Any, Literal, Optional

from fastapi import APIRouter, Query, status

from api.middleware import RepoNotFoundError
from api.repo_paths import repo_folder
from api.middleware.error_handler import CodeAutopsyAPIError

sys.path.insert(0, str(Path(__file__).parent.parent.parent))
import architecture as arch
from architecture import brief, keyfiles, overview, page_models as pages
from blueprint import BlueprintError
from config import DATA_DIR

logger = logging.getLogger(__name__)
router = APIRouter()

#: owner__repo as ingestion builds it.  No separators, so a key can never leave DATA_DIR.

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
    folder = repo_folder(repo_key, DATA_DIR)
    if not (folder / "manifest.json").exists():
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


@router.get("/{repo_key}/guide")
async def get_guide(repo_key: str):
    """What is where: each part of the repository, its files, and what each file contains (from the blueprint only)."""
    from architecture.guide import build_guide
    return await _run(repo_key, lambda ix, _: build_guide(ix))


_ROLE_PATTERN = "^(" + "|".join(keyfiles.ROLES) + ")?$"


@router.get("/{repo_key}/brief", response_model=pages.Brief)
async def get_brief(repo_key: str):
    """What the repository is, what it is built with, where to start reading and how it works.  No model is called."""
    return await _run(repo_key, lambda ix, folder: brief.build_brief(ix, folder))


@router.get("/{repo_key}/overview", response_model=pages.Overview)
async def get_overview(repo_key: str):
    """The Overview page: introduction, technology signature, system structure, core files preview, observations.

    Built from the blueprint alone; no graph is produced and no model is called.  The result is cached with the blueprint.
    """
    return await _run(repo_key, lambda ix, folder: overview.build_overview(ix, folder))


@router.get("/{repo_key}/key-files", response_model=pages.KeyFilesPage)
async def get_key_files(
    repo_key: str,
    q: str = Query(default="", max_length=120, description="Substring of the path, the one-line description or a reason"),
    role: str = Query(default="", pattern=_ROLE_PATTERN, description="One role id; empty for all"),
    sort: Literal["importance", "path", "role"] = "importance",
    offset: int = Query(default=0, ge=0, le=100000),
    limit: int = Query(default=60, ge=1, le=200),
    everything: bool = Query(default=False, description="Also list application files that have no evidenced role"),
    tests: bool = Query(default=False, description="Also list test files (they have no role and are not ranked)"),
):
    """One page of the key-file index: files with an evidenced role, most direct role first.  Facets always count the whole set."""
    return await _run(repo_key, lambda ix, _: keyfiles.key_files(ix, q, role, sort, offset, limit, everything, tests))


@router.get("/{repo_key}/file", response_model=pages.FileDetail)
async def get_file(repo_key: str, path: str = Query(min_length=1, max_length=500, description="A path that is in the analysis; anything else is a 404")):
    """Inspector of one file: roles and why, symbols, a redacted source excerpt, neighbouring files, evidence."""
    return await _run(repo_key, lambda ix, folder: keyfiles.file_detail(ix, folder, path))


@router.get("/{repo_key}/search")
async def search_architecture(repo_key: str, q: str = Query(min_length=1, max_length=200), limit: int = Query(default=20, ge=1, le=50)):
    """Search the blueprint.  Each hit says which view shows it and what to expand."""
    return await _run(repo_key, lambda ix, _: {"query": q, "hits": arch.search(ix, q, limit)})
