"""
The user journey through the API: submit, analyse, index, story, overview views, evidence, source, Q&A, reload.

Only the GitHub download is replaced (the repository is already on disk, which is the real "cached" path). Parsing,
indexing, the blueprint, the story facts and retrieval are real. No model is configured, so the story and Q&A
exercise what a user without a key gets.
"""

import asyncio

import pytest
from fastapi.testclient import TestClient

import config
from api.main import app
from api.routers import qa, repos
from api.services import job_manager
from rag import llm_client
from tests.blueprint_fixtures import MONOREPO, make_repo

NAME = "journey"


@pytest.fixture(scope="module")
def api():
    folder = make_repo(config.DATA_DIR, {**MONOREPO, "README.md": "# Journey\n\nA React front end and a Flask API.\n"}, name=NAME)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(repos.github_client, "GitHubClient", lambda token=None: None)

        def no_model(self):
            raise llm_client.LLMError("no model configured")

        mp.setattr(llm_client.LLMClient, "__init__", no_model)
        qa._get_pipeline.cache_clear()
        with TestClient(app) as client:
            yield client, folder.name
        qa._get_pipeline.cache_clear()
        qa._get_retriever.cache_clear()


def run(client, path, body):
    """Start a job and return its final state (the test client runs background tasks before returning)."""
    started = client.post(path, json=body)
    assert started.status_code == 202, started.text
    return client.get(f"/api/jobs/{started.json()['job_id']}").json()


def test_invalid_submissions_are_explained(api):
    client, _ = api
    r = client.post("/api/repos/ingest", json={"github_url": "https://example.com/not/github"})
    assert r.status_code == 422 and "GitHub" in r.json()["message"]
    assert client.get("/api/repos/nobody__nothing").status_code == 404
    assert client.post("/api/qa", json={"repo_key": "nobody__nothing", "question": "hi"}).status_code == 409


def test_the_whole_journey(api):
    client, key = api
    owner, name = key.split("__")

    assert run(client, "/api/repos/ingest", {"github_url": f"https://github.com/{owner}/{name}"})["status"] == "complete"
    assert client.post("/api/qa", json={"repo_key": key, "question": "hi"}).status_code == 409        # not indexed yet
    assert run(client, "/api/parse", {"repo_key": key})["status"] == "complete"
    assert run(client, "/api/chunk", {"repo_key": key})["status"] == "complete"

    story_job = run(client, "/api/story", {"repo_key": key})
    assert story_job["status"] == "failed" and "facts-only" in story_job["error"]                   # never reported as a narrative
    story = client.get(f"/api/story/{key}").json()
    assert story["available"] and story["story"]["status"] == "facts_only"

    detail = client.get(f"/api/repos/{key}").json()
    assert {"ingest", "parse", "chunk", "story"} <= set(detail["phases_complete"])
    assert key in [r["repo_key"] for r in client.get("/api/repos").json()["repos"]]

    views = {v: client.get(f"/api/architecture/{key}", params={"view": v}).json() for v in ("components", "context", "flow", "deployment")}
    components = views["components"]
    assert components["nodes"] and components["meta"]["snapshot"]["commit_sha"]
    node = next(n for n in components["nodes"] if n["evidence_ids"])
    evidence = components["evidence"][node["evidence_ids"][0]]
    source = client.get(f"/api/architecture/{key}/source", params={"evidence": evidence["id"]}).json()
    assert source["lines"] and source["source"]["file"] == evidence["source"]["file"]
    assert components["meta"]["snapshot"]["commit_sha"] in source["source"]["url"]

    answer = client.post("/api/qa", json={"repo_key": key, "question": "How is an order created?"}).json()
    assert answer["mode"] == "evidence_only" and answer["confidence"] == "low" and answer["citations"]
    for citation in answer["citations"]:
        assert (config.DATA_DIR / key / "files" / citation["filename"]).is_file()                   # only this repository
        assert citation["snippet"] and components["meta"]["snapshot"]["commit_sha"] in citation["source_url"]

    again = client.get(f"/api/architecture/{key}", params={"view": "components"}).json()            # a page reload
    assert [n["id"] for n in again["nodes"]] == [n["id"] for n in components["nodes"]]


def test_a_job_cut_off_by_a_restart_does_not_block_the_repository(api):
    client, key = api

    async def abandon():
        job_id = await job_manager.create_job("parse", key)
        await job_manager.start_job(job_id)
        return job_id

    job_id = asyncio.run(abandon())
    assert client.post("/api/parse", json={"repo_key": key}).status_code == 409
    asyncio.run(job_manager.fail_interrupted_jobs())
    job = client.get(f"/api/jobs/{job_id}").json()
    assert job["status"] == "failed" and "restarted" in job["error"]
    assert run(client, "/api/parse", {"repo_key": key})["status"] == "complete"
