"""
api/routers/parse.py — Code parsing endpoints (Phase 2)
"""

import asyncio
import logging
import json
from pathlib import Path
from fastapi import APIRouter, BackgroundTasks, status

from api.models import ParseRequest, JobResponse, ParseResponse
from api.services import job_manager
from api.middleware import RepoNotFoundError, PhaseNotCompleteError, JobAlreadyRunningError
from api.repo_paths import repo_folder

import sys
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from config import DATA_DIR, PARSED_DIR_NAME, PARSE_MANIFEST_FILENAME
from parsing import parse_orchestrator

logger = logging.getLogger(__name__)
router = APIRouter()


async def run_parse_job(job_id: str, repo_key: str, force: bool):
    """Background task to run Phase 2 parsing."""
    try:
        await job_manager.start_job(job_id)
        await job_manager.update_progress(job_id, 10, "Starting parse")
        
        folder = DATA_DIR / repo_key      # validated by the endpoint that queued this job
        
        # Run parse
        # Blocking work runs in a thread so the event loop keeps serving job polls.
        manifest = await asyncio.to_thread(
            parse_orchestrator.parse_repository,
            repo_folder=folder,
            force_reparse=force,
        )
        
        blueprint = manifest.blueprint_summary
        if blueprint.get("status") == "failed":
            await job_manager.mark_failed(job_id, f"Files were parsed, but the RepoBlueprint could not be built: {blueprint.get('error')}")
            return

        step = "Complete" if blueprint.get("status") == "complete" else f"Complete (partial blueprint: {'; '.join(blueprint.get('reasons', []))[:200]})"
        await job_manager.update_progress(job_id, 100, step)
        await job_manager.mark_complete(job_id)
        
        logger.info(f"Parse complete: {repo_key}")
        
    except Exception as e:
        logger.exception(f"Parse failed: {e}")
        await job_manager.mark_failed(job_id, str(e))


@router.post("", response_model=JobResponse, status_code=status.HTTP_202_ACCEPTED)
async def parse_repo(request: ParseRequest, background_tasks: BackgroundTasks):
    """Trigger Phase 2 - Parse a repository."""
    folder = repo_folder(request.repo_key, DATA_DIR)
    
    # Check Phase 1 complete
    if not (folder / "manifest.json").exists():
        raise RepoNotFoundError(request.repo_key)
    
    job_id, is_new = await job_manager.claim_job("parse", request.repo_key)
    if not is_new:
        raise JobAlreadyRunningError("parse", request.repo_key, job_id)
    
    # Start background task
    background_tasks.add_task(run_parse_job, job_id, request.repo_key, request.force)
    
    return JobResponse(job_id=job_id, status="queued", repo_key=request.repo_key)


@router.get("/{repo_key}", response_model=ParseResponse)
async def get_parse_output(repo_key: str):
    """Get Phase 2 parse output."""
    folder = repo_folder(repo_key, DATA_DIR)
    manifest_path = folder / PARSED_DIR_NAME / PARSE_MANIFEST_FILENAME
    
    if not manifest_path.exists():
        raise PhaseNotCompleteError("parse", "parse")
    
    with open(manifest_path, 'r') as f:
        manifest = json.load(f)
    
    # Load patterns
    patterns_path = folder / PARSED_DIR_NAME / "patterns.json"
    patterns = []
    if patterns_path.exists():
        with open(patterns_path, 'r') as f:
            patterns_data = json.load(f)
            if isinstance(patterns_data, list):
                patterns = patterns_data
            elif isinstance(patterns_data, dict):
                patterns = patterns_data.get("detected_patterns", [])
    patterns = [p.get("pattern", "") if isinstance(p, dict) else str(p) for p in patterns]
    
    # Load entry points
    entry_points_path = folder / PARSED_DIR_NAME / "entry_points.json"
    entry_points = []
    if entry_points_path.exists():
        with open(entry_points_path, 'r') as f:
            ep_data = json.load(f)
            if isinstance(ep_data, list) and ep_data:
                entry_points = [ep.get("file_path", "") for ep in ep_data[:3]]
    
    return ParseResponse(
        repo_key=repo_key,
        total_functions=manifest.get('total_functions_extracted', 0),
        total_classes=manifest.get('total_classes_extracted', 0),
        call_edges=manifest.get('total_call_edges', 0),
        detected_patterns=patterns,
        entry_points=entry_points,
        parse_duration_seconds=manifest.get('parse_duration_seconds', 0),
        files_parsed=manifest.get('total_files_parsed', 0),
        files_failed=manifest.get('total_files_failed', 0)
    )
