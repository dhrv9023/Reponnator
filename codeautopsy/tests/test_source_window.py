"""tests/test_source_window.py — the read-only source panel: only ingested files, true line numbers, no secrets."""

import pytest
from fastapi.testclient import TestClient

import config
from api.main import app
from api.source_window import CONTEXT, MAX_LINES, read_window, redact_lines
from tests.blueprint_fixtures import COMMIT, make_repo

FILES = {
    "app/main.py": "".join(f"line_{n} = {n}\n" for n in range(1, 1001)),
    "settings.py": 'DEBUG = True\nPASSWORD = "hunter2hunter2"\nTOKEN = """\nghp_abcdefghijklmnopqrstuvwxyz0123456789\n"""\nLAST = 1\n',
    "keys.py": 'K = """-----BEGIN RSA PRIVATE KEY-----\nMIIabc\ndef\n-----END RSA PRIVATE KEY-----"""\nAFTER = 2\n',
}


@pytest.fixture()
def repo(tmp_path):
    return make_repo(tmp_path, FILES)


def test_lines_match_the_file_and_the_commit(repo):
    w = read_window(repo, "app/main.py", 500, 510)
    assert w["first_line"] == 500 - CONTEXT and w["lines"][500 - w["first_line"]] == "line_500 = 500"
    assert w["commit_sha"] == COMMIT and w["source_url"] == f"https://github.com/acme/shop/blob/{COMMIT}/app/main.py"


def test_a_huge_range_is_capped_and_a_range_past_the_end_is_moved(repo):
    assert len(read_window(repo, "app/main.py", 1, 1000)["lines"]) == MAX_LINES
    w = read_window(repo, "app/main.py", 99999)
    assert w["first_line"] + len(w["lines"]) - 1 == w["total_lines"]


def test_secrets_are_masked_and_the_numbering_stays(repo):
    w = read_window(repo, "settings.py")
    text = "\n".join(w["lines"])
    assert "hunter2" not in text and "ghp_" not in text
    assert w["lines"][5] == "LAST = 1"
    w = read_window(repo, "keys.py")
    assert "MIIabc" not in "\n".join(w["lines"]) and w["lines"][4] == "AFTER = 2"


def test_masking_never_changes_the_number_of_lines():
    text = 'password = "a\nb\nc"\nx = 1\n'
    assert len(redact_lines(text)) == len(text.split("\n"))


@pytest.mark.parametrize("path", ["../manifest.json", "app/../../manifest.json", "/etc/passwd", "C:/Windows/win.ini", "app", "missing.py"])
def test_only_ingested_files_can_be_read(repo, path):
    assert read_window(repo, path) is None


def test_an_unpinned_repository_gets_no_link(tmp_path):
    w = read_window(make_repo(tmp_path, FILES, pinned=False), "app/main.py")
    assert w["commit_sha"] is None and w["source_url"] is None


def test_endpoint():
    make_repo(config.DATA_DIR, FILES, name="window")
    with TestClient(app) as client:
        r = client.get("/api/repos/acme__window/source", params={"path": "app/main.py", "start": 3, "end": 4})
        assert r.status_code == 200 and r.json()["lines"][2] == "line_3 = 3"
        bad = client.get("/api/repos/acme__window/source", params={"path": "../manifest.json"})
        assert bad.status_code == 404 and "part of the analysed repository" in bad.json()["message"]
        assert client.get("/api/repos/nobody__here/source", params={"path": "a.py"}).status_code == 404
        assert client.get("/api/repos/acme__window/source", params={"path": "app/main.py", "start": 0}).status_code == 422
