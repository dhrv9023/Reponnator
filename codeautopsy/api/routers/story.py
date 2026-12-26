"""
api/routers/story.py — the evidence-backed story (Phase 5).

POST /api/story            start a job that builds the story from the RepoBlueprint (story/pipeline.py)
GET  /api/story/{repo_key} the stored story, and whether it still describes the current analysis

A job whose model did not answer is marked **failed**, even though a facts-only page is saved: no narrative was produced,
and the API never reports one.  GET always says whether the story is current (same blueprint, same generator versions);
an old Phase 7 narrative is reported as ``legacy`` and never returned.
"""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, status

from api.middleware import CloudConsentRequired, JobAlreadyRunningError, PhaseNotCompleteError, RepoNotFoundError
from api.repo_paths import repo_folder
from api.models import JobResponse, StoryRequest
from api.services import job_manager

sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from blueprint import BLUEPRINT_PATH, BlueprintError   # noqa: E402
from config import DATA_DIR                             # noqa: E402
from rag.provider import consent_needed             # noqa: E402
from story.pipeline import generate_story, load_envelope   # noqa: E402
from story.schema import StoryEnvelope                  # noqa: E402

logger = logging.getLogger(__name__)
router = APIRouter()



def _folder(repo_key: str) -> Path:
    folder = repo_folder(repo_key, DATA_DIR)
    if not (folder / "manifest.json").exists():
        raise RepoNotFoundError(repo_key[:100])
    return folder


async def run_story_job(job_id: str, repo_key: str, force: bool) -> None:
    loop = asyncio.get_running_loop()
    pending: list = []

    def progress(percent: int, message: str) -> None:
        pending.append(asyncio.run_coroutine_threadsafe(job_manager.update_progress(job_id, min(percent, 99), message), loop))

    try:
        await job_manager.start_job(job_id)
        try:
            story = await asyncio.to_thread(generate_story, DATA_DIR / repo_key, force, None, None, progress)
        finally:                                   # progress updates land before the final state, never after it
            await asyncio.gather(*(asyncio.wrap_future(f) for f in pending), return_exceptions=True)
        if story.status == "facts_only":
            await job_manager.mark_failed(job_id, f"The language model did not produce claims: {story.generation.error}. "
                                                  "A facts-only page was saved; no narrative was generated.")
            return
        await job_manager.update_progress(job_id, 100, f"Story {story.status}: {story.counts.get('claims', 0)} claims, {story.counts.get('rejected_layer_a', 0) + story.counts.get('rejected_layer_b', 0)} rejected")
        await job_manager.mark_complete(job_id)
    except (FileNotFoundError, BlueprintError) as exc:
        await job_manager.mark_failed(job_id, f"No usable blueprint: {type(exc).__name__}. Run the parse step again.")
    except Exception as exc:
        logger.exception("Story generation failed for %s", repo_key)
        await job_manager.mark_failed(job_id, f"Story generation failed: {type(exc).__name__}")


@router.post("", response_model=JobResponse, status_code=status.HTTP_202_ACCEPTED)
async def start_story(request: StoryRequest, background_tasks: BackgroundTasks):
    """Build the evidence-backed story.  Needs the RepoBlueprint (POST /api/parse)."""
    folder = _folder(request.repo_key)
    if not (folder / BLUEPRINT_PATH).exists():
        raise PhaseNotCompleteError("story", "parse")
    cloud = consent_needed(request.cloud_consent)
    if cloud:
        raise CloudConsentRequired(cloud)
    job_id, is_new = await job_manager.claim_job("story", request.repo_key)
    if not is_new:
        raise JobAlreadyRunningError("story", request.repo_key, job_id)
    background_tasks.add_task(run_story_job, job_id, request.repo_key, request.force)
    return JobResponse(job_id=job_id, status="queued", repo_key=request.repo_key)


@router.get("/{repo_key}", response_model=StoryEnvelope)
async def get_story(repo_key: str) -> StoryEnvelope:
    """The stored story with ``is_current`` and the reasons when it is not."""
    folder = _folder(repo_key)
    return await asyncio.to_thread(load_envelope, folder)
