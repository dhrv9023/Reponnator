"""
Which web pages may use the API, and how large a request may be (api/middleware/request_origin.py, api/models/requests.py).

Reproduced against a running server first: ``Host: evil.example`` could list the analysed repositories, and a POST with a foreign
``Origin`` and no content type (no CORS preflight) reached the handler.
"""

import json

import pytest
from fastapi.testclient import TestClient

from api.main import app
from ingestion.url_parser import parse_github_url

QUESTION = json.dumps({"repo_key": "nobody__nothing", "question": "hi"})


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.mark.parametrize("host", ["evil.example", "evil.example:8000", "localhost.evil.example", "", "[::2]:8000"])
def test_an_unknown_host_name_is_refused_even_for_reading(client, host):
    r = client.get("/api/repos", headers={"Host": host})
    assert r.status_code == 403 and "repos" not in r.json()


@pytest.mark.parametrize("host", ["localhost", "localhost:8000", "127.0.0.1:8010", "LOCALHOST:80", "[::1]:8000"])
def test_the_local_names_work(client, host):
    assert client.get("/api/health", headers={"Host": host}).status_code == 200


@pytest.mark.parametrize("origin", ["https://evil.example", "null", "http://localhost:9999", "http://localhost.evil.example:5173"])
@pytest.mark.parametrize("path", ["/api/qa", "/api/repos/ingest", "/api/parse", "/api/chunk", "/api/story", "/api/diagram", "/api/help/ask"])
def test_a_foreign_page_cannot_start_work(client, path, origin):
    assert client.post(path, content=QUESTION, headers={"Origin": origin}).status_code == 403


@pytest.mark.parametrize("headers", [{}, {"Origin": "http://localhost:5173"}, {"Origin": "http://localhost", "Host": "localhost"}])
def test_the_app_scripts_and_a_same_origin_proxy_still_work(client, headers):
    assert client.post("/api/qa", content=QUESTION, headers={"Content-Type": "application/json", **headers}).status_code == 409      # reached the handler


def test_the_app_can_read_why_it_was_refused(client):
    r = client.get("/api/repos", headers={"Host": "evil.example", "Origin": "http://localhost:5173"})
    assert r.status_code == 403 and r.headers["access-control-allow-origin"] == "http://localhost:5173" and "ALLOWED_HOSTS" in r.json()["message"]


def test_a_body_that_is_not_json_is_a_422_and_is_not_echoed(client):
    r = client.post("/api/qa", content=b"\xff secret-looking text", headers={"Content-Type": "text/plain"})
    assert r.status_code == 422 and "secret-looking" not in r.text


@pytest.mark.parametrize("path, body", [("/api/qa", {"repo_key": "a__b", "question": "x" * 4001}), ("/api/repos/ingest", {"github_url": "a/" + "b" * 600}),
                                        ("/api/repos/ingest", {"github_url": "a/b", "branch": "x" * 300})])
def test_oversized_values_are_refused_and_not_echoed(client, path, body):
    r = client.post(path, json=body)
    assert r.status_code == 422 and len(r.content) < 1000


@pytest.mark.parametrize("address", ["a/..", "https://github.com/a/..", "a/."])
def test_a_folder_name_is_not_a_repository_name(address):
    with pytest.raises(ValueError):
        parse_github_url(address)
