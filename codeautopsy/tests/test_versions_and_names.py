"""
Which version of a repository is shown, what deletion removes, which files can be stored, and what the health check and the
job list say.  Everything runs without GitHub, without a model and in the temporary data folder.
"""

import asyncio
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import config
from api.main import app
from api.routers import repos
from api.services import job_manager
import api.services.model_status as model_status_module
from ingestion import storage
from ingestion.file_fetcher import FetchedFile, FetchResult
from ingestion.github_client import GitHubClient, RefNotFoundError
from ingestion.url_parser import parse_github_url

SHA = "0123456789abcdef0123456789abcdef01234567"
TOKEN = "a-test-token-of-enough-length"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("CODEAUTOPSY_ADMIN_TOKEN", TOKEN)
    return TestClient(app, raise_server_exceptions=False)


def fetched(files, name="names", branch="main", stamp="2026-01-02T03:04:05Z"):
    return FetchResult(owner="acme", repo_name=name, branch=branch, repo_metadata={"default_branch": "main"},
                       files=[FetchedFile(path=p, language="Python", content=c, size_bytes=len(c), sha=str(i)) for i, (p, c) in enumerate(files.items())],
                       skipped_files=[], language_analysis={}, total_files_in_repo=len(files), total_files_fetched=len(files), total_files_skipped=0,
                       total_bytes_fetched=0, fetch_duration_seconds=0.0, fetch_timestamp=stamp, errors=[])


# --- the version that was asked for

@pytest.mark.parametrize("address, first, whole", [
    ("https://github.com/a/b/tree/main", "main", "main"),
    ("https://github.com/a/b/tree/feature/x", "feature", "feature/x"),
    ("https://github.com/a/b/tree/feature%2Fx?tab=readme#top", "feature%2Fx", "feature/x"),
    ("https://github.com/a/b/blob/v1.2/src/m.py#L10", "v1.2", "v1.2/src/m.py"),
    ("a/b", None, None),
])
def test_the_whole_reference_is_kept(address, first, whole):
    p = parse_github_url(address)
    assert (p.branch, p.ref_path) == (first, whole)


@pytest.mark.parametrize("stored, asked, same", [
    ("main", {}, True), ("dev", {}, False), ("main", {"ref_path": "main/src"}, True), ("main", {"ref_path": "dev"}, False),
    ("feature/x", {"ref_path": "feature/x/src"}, True), ("feature/x", {"ref_path": "feature/y"}, False), ("main", {"branch": "dev"}, False),
    ("main", {"ref_path": SHA}, True), ("main", {"ref_path": SHA[:7]}, True), ("main", {"ref_path": SHA[:4]}, False), ("main", {"ref_path": "f" * 40}, False),
])
def test_a_stored_repository_is_only_used_for_the_version_it_holds(stored, asked, same):
    assert storage.holds_version({"repo": {"branch": stored, "default_branch": "main"}, "snapshot": {"commit_sha": SHA}}, **asked) is same


def test_a_manifest_from_before_the_default_branch_was_kept_still_counts():
    assert storage.holds_version({"repo": {"branch": "dev"}})


@pytest.mark.parametrize("path, branches, expected", [("feature/x/src", {"feature/x"}, "feature/x"), ("main/src/a", {"main"}, "main"), ("a/b/c", {"a/b/c"}, "a/b/c")])
def test_github_decides_where_the_branch_name_ends(monkeypatch, path, branches, expected):
    def resolve(self, repo, ref):
        if ref not in branches:
            raise RefNotFoundError(ref)
        return SHA, SHA
    monkeypatch.setattr(GitHubClient, "resolve_commit", resolve)
    gh, repo = GitHubClient.__new__(GitHubClient), SimpleNamespace(full_name="a/b")
    assert gh.resolve_ref_path(repo, path) == expected
    with pytest.raises(RefNotFoundError):
        gh.resolve_ref_path(repo, "nothing/here")


def test_a_link_to_another_branch_fetches_that_branch(monkeypatch):
    calls = []

    def fetch(github_client, owner, repo_name, branch=None, ref_path=None):
        calls.append(ref_path)
        return fetched({"m.py": f"at = {ref_path!r}\n"}, name=repo_name, branch=ref_path or "main", stamp=f"2026-01-02T03:04:0{len(calls)}Z")

    monkeypatch.setattr(repos.github_client, "GitHubClient", lambda token=None: None)
    monkeypatch.setattr(repos.file_fetcher, "fetch_repository", fetch)

    async def ingest(address):
        job, _ = await job_manager.claim_job("ingest", "acme__versions")
        await repos.run_ingest_job(job, address, None, False)
        return (await job_manager.get_job(job)).status.value

    source = config.DATA_DIR / "acme__versions" / "files" / "m.py"
    for address, fetches, text in [("acme/versions", 1, "None"), ("acme/versions", 1, "None"), ("https://github.com/acme/versions/tree/dev", 2, "'dev'"),
                                   ("https://github.com/acme/versions/tree/dev", 2, "'dev'"), ("acme/versions", 3, "None")]:
        assert asyncio.run(ingest(address)) == "complete"
        assert len(calls) == fetches and text in source.read_text(encoding="utf-8")


# --- one stage at a time on the same files

def test_no_stage_starts_while_the_files_are_being_replaced():
    async def go():
        ingest, new = await job_manager.claim_job("ingest", "acme__busy")
        assert new and await job_manager.claim_job("parse", "acme__busy") == (ingest, False)
        assert (await job_manager.claim_job("parse", "acme__other"))[1]
        await job_manager.start_job(ingest)
        await job_manager.mark_complete(ingest)
        assert (await job_manager.claim_job("parse", "acme__busy"))[1]
    asyncio.run(go())


def test_files_are_not_replaced_under_a_running_stage(monkeypatch):
    storage.save_fetch_result(fetched({"m.py": "a = 1\n"}, name="indexing"), config.DATA_DIR)
    monkeypatch.setattr(repos.github_client, "GitHubClient", lambda token=None: None)
    monkeypatch.setattr(repos.file_fetcher, "fetch_repository", lambda **k: pytest.fail("fetched"))

    async def go():
        await job_manager.claim_job("chunk", "acme__indexing")
        job, _ = await job_manager.claim_job("ingest", "acme__indexing")
        await repos.run_ingest_job(job, "acme/indexing", None, True)
        return await job_manager.get_job(job)
    done = asyncio.run(go())
    assert done.status.value == "failed" and "still running" in done.error


# --- deletion

def test_deleting_removes_the_older_copies_and_nothing_else(client):
    for stamp in ("2026-01-02T03:04:05Z", "2026-01-02T03:04:05Z", "2026-01-03T03:04:05Z"):          # the first two have the same second
        storage.save_fetch_result(fetched({"m.py": "a = 1\n"}, name="gone", stamp=stamp), config.DATA_DIR)
    storage.save_fetch_result(fetched({"m.py": "a = 1\n"}, name="gone__sibling"), config.DATA_DIR)
    copies = [p.name for p in storage.older_copies(config.DATA_DIR / "acme__gone")]
    assert len(copies) == 2
    assert client.get(f"/api/repos/{copies[0]}").status_code == 404                                  # not readable as a repository of its own
    assert client.get(f"/api/repos/{copies[0]}/source", params={"path": "m.py"}).status_code == 404
    assert client.delete("/api/repos/acme__gone", headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 204
    left = {p.name for p in config.DATA_DIR.iterdir() if p.name.startswith("acme__gone")}
    assert left == {"acme__gone__sibling"}


def test_a_repository_is_not_deleted_while_it_is_analysed(client):
    storage.save_fetch_result(fetched({"m.py": "a = 1\n"}, name="working"), config.DATA_DIR)
    asyncio.run(job_manager.claim_job("parse", "acme__working"))
    assert client.delete("/api/repos/acme__working", headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 409
    assert (config.DATA_DIR / "acme__working" / "files" / "m.py").exists()


# --- names this computer cannot store

def test_a_file_that_cannot_keep_its_name_is_skipped_and_never_shows_another_file(tmp_path):
    (tmp_path / "probe").write_text("x")
    ignores_case = (tmp_path / "PROBE").exists()
    folder = storage.save_fetch_result(fetched({"A/U.py": "upper = 1\n", "a/u.py": "lower = 1\n", "ok.py": "ok = 1\n", "what?.py": "q = 1\n"}), tmp_path)
    manifest = storage.load_manifest(folder)
    listed = {f["path"] for f in manifest["files"]}
    assert listed == ({"A/U.py", "ok.py"} if ignores_case else {"A/U.py", "a/u.py", "ok.py"})
    assert "what?.py" in {s["path"] for s in manifest["skipped_files"]} and manifest["warnings"]
    assert manifest["ingestion_stats"]["total_files_fetched"] == len(listed)
    assert all((folder / "files" / p).read_text(encoding="utf-8").split(" ")[0] in {"A/U.py": "upper", "a/u.py": "lower", "ok.py": "ok"}[p] for p in listed)


# --- health and jobs

@pytest.mark.parametrize("env, tags, expected", [
    ({"LLM_PROVIDER": "ollama", "OLLAMA_MODEL": "m:3b"}, ["m:3b"], "ready"),
    ({"LLM_PROVIDER": "ollama", "OLLAMA_MODEL": "mistral"}, ["mistral:latest"], "ready"),
    ({"LLM_PROVIDER": "ollama", "OLLAMA_MODEL": "m:3b"}, ["m:7b"], "missing"),
    ({"LLM_PROVIDER": "ollama", "OLLAMA_MODEL": "m:3b"}, None, "unavailable"),
    ({"LLM_PROVIDER": "gemini", "GEMINI_API_KEY": ""}, None, "no_key"),
    ({"LLM_PROVIDER": "gemini", "GEMINI_API_KEY": "planted-test-value"}, None, "ready"),
])
def test_the_health_check_says_whether_questions_can_be_answered(client, monkeypatch, env, tags, expected):
    class Reply:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return json.dumps({"models": [{"name": t} for t in tags]}).encode()

    def urlopen(*a, **k):
        if tags is None:
            raise OSError("refused")
        return Reply()
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(model_status_module.urllib.request, "urlopen", urlopen)
    body = client.get("/api/health").json()
    assert body["status"] == "ok" and body["answers"] == expected
    assert (body["answer_help"] is None) == (expected == "ready") and "planted-test-value" not in json.dumps(body)


def test_the_job_list_refuses_an_unknown_status_and_names_a_missing_job(client):
    assert client.get("/api/jobs", params={"status": "nonsense"}).status_code == 422
    assert client.get("/api/jobs", params={"status": "failed"}).status_code == 200
    missing = client.get("/api/jobs/no-such-job")
    assert missing.status_code == 404 and "job" in missing.json()["message"] and "ingest" not in missing.json()["message"]
