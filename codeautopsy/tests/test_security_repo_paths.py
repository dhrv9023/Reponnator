"""
tests/test_security_repo_paths.py — repository keys cannot escape the repository storage, and deletion needs a token.

Regression for: ``DELETE /api/repos/%2E%2E`` (no login) started deleting the whole data root.

Every test builds its own storage under ``tmp_path`` with canary files around it and points the routers there.  A test
checks that pointing before it sends anything, so a broken fix can only destroy temporary files.
"""

from __future__ import annotations

import http.client
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import quote

import pytest
import uvicorn
from fastapi.testclient import TestClient

from api.main import app
from api.routers import architecture, chunk, diagram, parse, qa, repos, story

TOKEN = "test-admin-token-0123456789"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
ROUTERS = (repos, parse, chunk, diagram, qa, story, architecture)


def _snapshot(root: Path) -> dict[str, str]:
    """Every file and folder under ``root`` with its content."""
    return {str(p.relative_to(root)): p.read_text(encoding="utf-8") if p.is_file() else "<dir>" for p in sorted(root.rglob("*"))}


@pytest.fixture
def storage(tmp_path, monkeypatch):
    data_root = tmp_path / "data_root"
    repos_dir = data_root / "repos"
    for folder in ("acme__shop", "acme__other"):
        (repos_dir / folder / "files").mkdir(parents=True)
        (repos_dir / folder / "manifest.json").write_text("{}", encoding="utf-8")
    for canary in (tmp_path / "canary_outside.txt", data_root / "canary_data_root.txt", repos_dir / "canary_repos_root.txt"):
        canary.write_text("alive", encoding="utf-8")
    (data_root / "jobs.db").write_text("not really a database", encoding="utf-8")
    for module in ROUTERS:
        monkeypatch.setattr(module, "DATA_DIR", repos_dir)
        assert module.DATA_DIR.is_relative_to(tmp_path)      # never send a delete unless the router points at temp files
    monkeypatch.setenv("CODEAUTOPSY_ADMIN_TOKEN", TOKEN)
    return tmp_path, repos_dir


@pytest.fixture(scope="module")
def server():
    """A real uvicorn server, because HTTP client libraries rewrite ``..`` before sending it."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="critical", lifespan="off"))
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    deadline = time.time() + 30
    while not srv.started and time.time() < deadline:
        time.sleep(0.05)
    assert srv.started
    yield port
    srv.should_exit = True
    thread.join(timeout=30)


def _delete(port: int, raw_path: str, headers: dict) -> int:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    try:
        conn.request("DELETE", raw_path, headers=headers)
        return conn.getresponse().status
    finally:
        conn.close()


TRAVERSALS = [
    "%2E%2E", "..", "%2e%2e", ".%2E", "%2E", ".", "%252E%252E",
    "%2E%2E%2F", "..%2F..", "acme__shop%2F..%2F..", "..%5C..", "acme__shop%5C..%5C..", "%5C%5C",
    "acme__..", "acme__.", "acme__shop.", "acme__shop%20", "a..b", "acme", "__x", "acme__", "%00", "acme__shop%00",
]


@pytest.mark.parametrize("key", TRAVERSALS)
def test_traversal_delete_is_rejected_and_removes_nothing(storage, server, key):
    tmp, _ = storage
    before = _snapshot(tmp)
    status = _delete(server, f"/api/repos/{key}", AUTH)
    if status == 307:                                   # "x/" is redirected to "x"; follow it as a client would
        status = _delete(server, f"/api/repos/{key.removesuffix('%2F')}", AUTH)
    assert 400 <= status < 500, status
    assert _snapshot(tmp) == before


def test_original_attack_without_a_token(storage, server):
    tmp, _ = storage
    before = _snapshot(tmp)
    assert _delete(server, "/api/repos/%2E%2E", {}) == 401
    assert _snapshot(tmp) == before


def test_absolute_paths_are_rejected(storage, server):
    tmp, repos_dir = storage
    victim = tmp / "victim__dir"
    victim.mkdir()
    (victim / "canary.txt").write_text("alive", encoding="utf-8")
    before = _snapshot(tmp)
    for key in (str(victim), victim.as_posix(), str(repos_dir / "acme__shop")):
        status = _delete(server, f"/api/repos/{quote(key, safe='')}", AUTH)
        assert 400 <= status < 500, (key, status)
    assert _snapshot(tmp) == before


def _make_dir_link(link: Path, target: Path) -> None:
    """A symlink, or on Windows without that privilege a junction."""
    try:
        os.symlink(target, link, target_is_directory=True)
    except OSError:
        if sys.platform != "win32":
            raise
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)


@pytest.mark.parametrize("target", ["outside", "sibling", "root"])
def test_linked_repository_folder_is_rejected(storage, server, target):
    tmp, repos_dir = storage
    outside = tmp / "outside"
    outside.mkdir()
    (outside / "canary.txt").write_text("alive", encoding="utf-8")
    destination = {"outside": outside, "sibling": repos_dir / "acme__shop", "root": repos_dir.parent}[target]
    _make_dir_link(repos_dir / "evil__link", destination)
    try:
        assert _delete(server, "/api/repos/evil__link", AUTH) == 404
        assert (outside / "canary.txt").exists() and (repos_dir / "acme__shop" / "manifest.json").exists()
        assert (repos_dir.parent / "canary_data_root.txt").exists()
    finally:
        link = repos_dir / "evil__link"
        os.unlink(link) if os.path.islink(link) else os.rmdir(link)


def test_link_inside_a_repository_does_not_delete_its_target(storage, server):
    tmp, repos_dir = storage
    outside = tmp / "outside"
    outside.mkdir()
    (outside / "canary.txt").write_text("alive", encoding="utf-8")
    _make_dir_link(repos_dir / "acme__shop" / "files" / "link", outside)
    assert _delete(server, "/api/repos/acme__shop", AUTH) == 204
    assert not (repos_dir / "acme__shop").exists()
    assert (outside / "canary.txt").read_text(encoding="utf-8") == "alive"


def test_authorised_delete_removes_only_that_repository(storage, server):
    tmp, repos_dir = storage
    before = _snapshot(tmp)
    assert _delete(server, "/api/repos/acme__shop", AUTH) == 204
    gone = os.path.join("data_root", "repos", "acme__shop")
    assert _snapshot(tmp) == {k: v for k, v in before.items() if not k.startswith(gone)}
    assert _delete(server, "/api/repos/acme__shop", AUTH) == 404                # already gone
    assert _delete(server, "/api/repos/nobody__nothing", AUTH) == 404


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong-token-000000000000"}, {"Authorization": TOKEN},
                                     {"Authorization": "Basic " + TOKEN}, {"Authorization": "Bearer "}])
def test_delete_without_valid_credentials_is_401(storage, headers):
    tmp, _ = storage
    before = _snapshot(tmp)
    with TestClient(app) as c:
        r = c.delete("/api/repos/acme__shop", headers=headers)
    assert r.status_code == 401 and TOKEN not in r.text
    assert _snapshot(tmp) == before


@pytest.mark.parametrize("configured", [None, "", "short"])
def test_delete_is_disabled_until_a_token_is_configured(storage, monkeypatch, configured):
    tmp, _ = storage
    if configured is None:
        monkeypatch.delenv("CODEAUTOPSY_ADMIN_TOKEN")
    else:
        monkeypatch.setenv("CODEAUTOPSY_ADMIN_TOKEN", configured)
    before = _snapshot(tmp)
    with TestClient(app) as c:
        r = c.delete("/api/repos/acme__shop", headers={"Authorization": f"Bearer {configured or ''}"})
    assert r.status_code == 403
    assert _snapshot(tmp) == before


BAD_KEYS = ["..", "acme__..", "..__..", "C:", "a\\..\\..__b", "acme__shop."]


@pytest.mark.parametrize("key", BAD_KEYS)
def test_other_endpoints_reject_bad_keys_before_touching_files(storage, key):
    tmp, _ = storage
    before = _snapshot(tmp)
    with TestClient(app) as c:
        for path in ("/api/parse", "/api/chunk", "/api/diagram", "/api/story"):
            assert c.post(path, json={"repo_key": key}).status_code == 404, path
        assert c.post("/api/qa", json={"repo_key": key, "question": "hi"}).status_code == 404
    assert _snapshot(tmp) == before


@pytest.mark.parametrize("path", ["/api/repos/{}", "/api/parse/{}", "/api/chunk/{}", "/api/diagram/{}"])
def test_get_endpoints_cannot_read_outside_the_repository_storage(storage, server, path):
    tmp, repos_dir = storage
    (repos_dir.parent / "manifest.json").write_text(json.dumps({"secret": "outside"}), encoding="utf-8")
    conn = http.client.HTTPConnection("127.0.0.1", server, timeout=30)
    conn.request("GET", path.format("%2E%2E"))
    response = conn.getresponse()
    body = response.read().decode()
    conn.close()
    assert response.status == 404 and "outside" not in body


def test_delete_works_while_the_repo_log_handler_is_still_open(storage):
    """Ingestion leaves fetch.log open in the server process; on Windows that made delete fail half-way."""
    from utils.logger import configure_for_repo, get_logger, release_log_file

    _, repos_dir = storage
    log_file = repos_dir / "acme__shop" / "fetch.log"
    configure_for_repo(log_file.parent)
    try:
        get_logger("test.delete_open_log").info("written during ingestion")
        with TestClient(app) as c:
            r = c.delete("/api/repos/acme__shop", headers=AUTH)
        assert r.status_code == 204, r.text
        assert not log_file.parent.exists() and (repos_dir / "acme__other").is_dir()
    finally:
        release_log_file(log_file)


def test_delete_also_removes_the_vectors_and_the_cached_answers(storage):
    """Both hold code of the repository and live outside its folder."""
    from chunking.vector_store import VectorStore
    from rag.cache_layer import get_cache

    store = VectorStore()
    for name in ("shop", "other"):
        store.get_or_create_collection("acme", name).add(ids=["1"], embeddings=[[0.1] * 384], documents=["def f(): ..."])
        get_cache(f"acme__{name}").set_query("q", {"answer": "a"})
    with TestClient(app) as c:
        assert c.delete("/api/repos/acme__shop", headers=AUTH).status_code == 204
    assert not store.collection_exists("acme", "shop") and get_cache("acme__shop").get_query("q") is None
    assert store.collection_exists("acme", "other") and get_cache("acme__other").get_query("q") == {"answer": "a"}
    store.delete_collection("acme", "other")
