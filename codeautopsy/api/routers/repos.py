"""
api/routers/repos.py — Repository management endpoints (Phase 1)

Endpoints:
- POST /api/repos/ingest - Trigger Phase 1 ingestion
- GET /api/repos - List all repositories
- GET /api/repos/{repo_key} - Get repository details
- GET /api/repos/{repo_key}/source - Lines of one ingested file, secrets masked
- DELETE /api/repos/{repo_key} - Delete repository
"""

import asyncio
import logging
import json
import shutil
from pathlib import Path
from fastapi import APIRouter, BackgroundTasks, Depends, Query, status
from datetime import datetime

from api.models import IngestRequest, JobResponse, RepoListResponse, RepoDetailResponse, RepoSummary, SourceWindow
from api.services import job_manager
from api.middleware import RepoNotFoundError, JobAlreadyRunningError
from api.auth import require_admin
from api.middleware.error_handler import CodeAutopsyAPIError
from api.repo_paths import repo_folder
from api.source_window import read_window
from utils.logger import release_log_files_under

# Import Phase 1 modules
import sys
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from config import DATA_DIR
from ingestion import url_parser, github_client, file_fetcher, storage

logger = logging.getLogger(__name__)
router = APIRouter()


def _stored_version_matches(folder: Path, branch: str | None, ref_path: str | None) -> bool:
    """True when this repository is on disk at the branch or commit that was asked for."""
    try:
        return storage.holds_version(storage.load_manifest(folder), branch, ref_path)
    except (OSError, ValueError):
        return False


async def run_ingest_job(job_id: str, github_url: str, branch: str, force: bool):
    """Background task to run Phase 1 ingestion."""
    try:
        await job_manager.start_job(job_id)
        await job_manager.update_progress(job_id, 5, "Parsing GitHub URL")
        
        # Parse URL
        parsed = url_parser.parse_github_url(github_url)
        owner = parsed.owner
        repo_name = parsed.repo_name
        ref_path = None if branch else parsed.ref_path
        
        await job_manager.update_progress(job_id, 10, "Initializing GitHub client")
        
        # Initialize GitHub client
        from dotenv import load_dotenv
        import os
        load_dotenv(Path(__file__).parent.parent.parent / ".env")
        token = os.getenv("GITHUB_TOKEN")
        client = await asyncio.to_thread(github_client.GitHubClient, token=token)
        
        # Check if already cached and force is False
        repo_key = f"{owner}__{repo_name}"
        repo_folder = DATA_DIR / repo_key
        cached = await asyncio.to_thread(_stored_version_matches, repo_folder, branch, ref_path)
        if cached and not force:
            logger.info(f"Repository {owner}/{repo_name} already fetched on disk. Skipping GitHub fetch.")
            await job_manager.update_progress(job_id, 15, "Using cached files")
        else:
            # The files are about to be replaced; a stage that reads them now would mix two versions
            if await job_manager.active_job(repo_key, other_than=job_id):
                raise RuntimeError("Another stage is still running for this repository. Try again when it has finished.")
            await job_manager.update_progress(job_id, 15, "Fetching repository")
            
            # Blocking work runs in a thread so the event loop keeps serving job polls.
            result = await asyncio.to_thread(
                file_fetcher.fetch_repository,
                github_client=client,
                owner=owner,
                repo_name=repo_name,
                branch=branch,
                ref_path=ref_path,
            )

            await job_manager.update_progress(job_id, 90, "Saving to disk")

            # Save results
            repo_folder = await asyncio.to_thread(storage.save_fetch_result, result, DATA_DIR)

        # Phase 1 only: the client triggers parse / chunk / diagram / story as
        # separate jobs (see codeautopsy-web IngestionConsole), so running them
        # here too did every phase — and the LLM story call — twice.
        await job_manager.update_progress(job_id, 100, "Ingestion complete")
        await job_manager.mark_complete(job_id)

        logger.info(f"Ingestion complete: {owner}/{repo_name}")
        
    except Exception as e:
        logger.exception(f"Ingestion failed: {e}")
        await job_manager.mark_failed(job_id, str(e))


@router.post("/ingest", response_model=JobResponse, status_code=status.HTTP_202_ACCEPTED)
async def ingest_repo(request: IngestRequest, background_tasks: BackgroundTasks):
    """
    Trigger Phase 1 - Ingest a GitHub repository.
    
    Returns immediately with a job_id. Poll /api/jobs/{job_id} for status.
    """
    # Parse URL to get repo_key
    try:
        parsed = url_parser.parse_github_url(request.github_url)
        repo_key = f"{parsed.owner}__{parsed.repo_name}"
    except Exception as e:
        # a plain ValueError would reach the generic handler and tell the user nothing
        raise CodeAutopsyAPIError(f"Invalid GitHub URL: {e}", status.HTTP_422_UNPROCESSABLE_ENTITY)
    
    job_id, is_new = await job_manager.claim_job("ingest", repo_key)
    if not is_new:
        raise JobAlreadyRunningError("ingest", repo_key, job_id)
    
    # Start background task
    background_tasks.add_task(
        run_ingest_job,
        job_id,
        request.github_url,
        request.branch,
        request.force
    )
    
    return JobResponse(
        job_id=job_id,
        status="queued",
        repo_key=repo_key
    )


@router.get("", response_model=RepoListResponse)
async def list_repos():
    """
    List all ingested repositories.
    """
    repos = storage.list_fetched_repos(DATA_DIR)
    
    repo_summaries = []
    for repo in repos:
        # The folder name is the repository key every other endpoint uses
        repo_folder = Path(repo['repo_folder'])
        repo_key = repo_folder.name
        owner, _, name = repo_key.partition("__")
        if not name or not repo.get('fetch_timestamp'):
            continue   # not a repository folder; one odd entry must not break the list
        
        # Check which phases are complete
        phases_complete = ["ingest"]
        
        if (repo_folder / "parsed" / "parse_manifest.json").exists():
            phases_complete.append("parse")
        if (repo_folder / "chunks" / "chunk_manifest.json").exists():
            phases_complete.append("chunk")
        if (repo_folder / "diagram" / "mermaid_diagram.mmd").exists():
            phases_complete.append("diagram")
        if (repo_folder / "story" / "evidence_story.json").exists():
            phases_complete.append("story")
        
        repo_summaries.append(RepoSummary(
            repo_key=repo_key,
            owner=owner,
            name=name,
            total_files=repo['total_files_fetched'],
            primary_language=repo.get('primary_language', 'Unknown'),
            ingested_at=datetime.fromisoformat(repo['fetch_timestamp'].replace('Z', '+00:00')),
            phases_complete=phases_complete
        ))
    
    return RepoListResponse(repos=repo_summaries)


@router.get("/{repo_key}", response_model=RepoDetailResponse)
async def get_repo(repo_key: str):
    """
    Get detailed metadata for a repository.
    """
    # Find repo folder
    folder = repo_folder(repo_key, DATA_DIR)
    manifest_path = folder / "manifest.json"
    
    if not manifest_path.exists():
        raise RepoNotFoundError(repo_key)
    
    # Load manifest
    with open(manifest_path, 'r') as f:
        manifest = json.load(f)
    
    # Check which phases are complete
    phases_complete = ["ingest"]
    if (folder / "parsed" / "parse_manifest.json").exists():
        phases_complete.append("parse")
    if (folder / "chunks" / "chunk_manifest.json").exists():
        phases_complete.append("chunk")
    if (folder / "diagram" / "mermaid_diagram.mmd").exists():
        phases_complete.append("diagram")
    if (folder / "story" / "evidence_story.json").exists():
        phases_complete.append("story")
    
    return RepoDetailResponse(
        repo_key=repo_key,
        owner=manifest.get('repo_owner') or manifest.get('repo', {}).get('owner', repo_key.split('__')[0]),
        name=manifest.get('repo_name') or manifest.get('repo', {}).get('name', repo_key.split('__')[-1]),
        branch=manifest.get('branch') or manifest.get('repo', {}).get('branch', 'main'),
        total_files=manifest.get('total_files_fetched') or manifest.get('ingestion_stats', {}).get('total_files_fetched', 0),
        total_bytes=manifest.get('total_bytes_fetched') or manifest.get('ingestion_stats', {}).get('total_bytes_fetched', 0),
        primary_language=manifest.get('language_analysis', {}).get('primary_language', 'Unknown'),
        languages={
            lang: info if isinstance(info, (int, float)) else info.get('percentage', 0)
            for lang, info in manifest.get('language_analysis', {}).get('languages', {}).items()
        },
        ingested_at=datetime.fromisoformat(manifest['fetch_timestamp'].replace('Z', '+00:00')),
        phases_complete=phases_complete
    )


@router.get("/{repo_key}/source", response_model=SourceWindow)
async def get_source(
    repo_key: str,
    path: str = Query(min_length=1, max_length=500, description="A file listed in the manifest; anything else is a 404"),
    start: int = Query(default=1, ge=1, description="First line of interest"),
    end: int | None = Query(default=None, ge=1, description="Last line of interest"),
):
    """The lines around a citation or a file reference, read from the ingested files of the analysed commit."""
    folder = repo_folder(repo_key, DATA_DIR)
    if not (folder / "manifest.json").exists():
        raise RepoNotFoundError(repo_key)
    window = await asyncio.to_thread(read_window, folder, path, start, end)
    if window is None:
        raise CodeAutopsyAPIError("This file is not part of the analysed repository.", status.HTTP_404_NOT_FOUND)
    return window


def _forget(repo_key: str) -> None:
    """What is kept outside the repository's folder and holds its code: the vectors with their text, and cached answers."""
    from chunking.vector_store import VectorStore
    from rag.cache_layer import get_cache

    owner, name = repo_key.split("__", 1)
    store = VectorStore()
    if store.collection_exists(owner, name):
        store.delete_collection(owner, name)
    get_cache(repo_key).invalidate_repo()


@router.delete("/{repo_key}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(require_admin)])
async def delete_repo(repo_key: str):
    """
    Delete a repository and all its generated data.  Needs ``Authorization: Bearer $CODEAUTOPSY_ADMIN_TOKEN``.
    """
    folder = repo_folder(repo_key, DATA_DIR)

    if not folder.is_dir():
        raise RepoNotFoundError(repo_key)

    if await job_manager.active_job(repo_key):
        raise CodeAutopsyAPIError("This repository is being analysed. Delete it when that has finished.", status.HTTP_409_CONFLICT)

    # Delete the folder and what earlier fetches left behind
    for path in [*storage.older_copies(folder), folder]:
        release_log_files_under(path)   # ingestion leaves fetch.log open
        await asyncio.to_thread(shutil.rmtree, path)
    await asyncio.to_thread(_forget, repo_key)

    logger.info(f"Deleted repository: {repo_key}")

    return None
