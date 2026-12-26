"""
tests/test_index_consistency.py — the index describes exactly the repository that is on disk, and the API survives
the inputs that broke it.  Each test failed before the fix it covers (project-records/history/FINAL_INDEPENDENT_QA_REPORT.md).
"""

from __future__ import annotations

import hashlib
import json
import shutil

import pytest
from fastapi.testclient import TestClient

import config
from api.main import app
from api.routers import qa
from chunking import chunk_orchestrator
from chunking.vector_store import VectorStore
from ingestion.storage import _rotate_existing, _safe_destination
from parsing.parse_orchestrator import parse_repository
from tests.blueprint_fixtures import make_repo

FUNCTION = "def {name}(value):\n    '''Return a token for the value given.'''\n    limit = {limit}\n    total = value * limit\n    if total > 100:\n        raise ValueError('too big')\n    return total\n"
FLASK = "from flask import Flask\napp = Flask(__name__)\n\n@app.route('/x')\ndef x():\n    return 'ok'\n"


class _StubEmbedder:
    """Which chunks are stored does not depend on the vectors, so no model is loaded."""

    def __init__(self, *args, **kwargs):
        pass

    def embed_chunks(self, chunks, show_progress=True, cache=None):
        for c in chunks:
            c.embedding = [(b - 128) / 128 for b in (hashlib.sha256(c.content.encode()).digest() * 12)[:384]]
        return chunks


@pytest.fixture
def client():
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def index(monkeypatch):
    monkeypatch.setattr(chunk_orchestrator, "Embedder", _StubEmbedder)
    made = set()

    def build(name, files, force=False):
        made.add(name)
        folder = make_repo(config.DATA_DIR, files, name=name)
        shutil.rmtree(folder / "parsed", ignore_errors=True)       # a fetch starts from an empty folder
        parse_repository(folder, force_reparse=True)
        manifest = chunk_orchestrator.chunk_and_embed_repository(folder, force_rechunk=force)
        stored = VectorStore(config.CHROMA_DB_PATH).get_or_create_collection("acme", name).get(include=["documents"])
        rows = [json.loads(line) for line in (folder / "chunks" / "chunks.jsonl").read_text(encoding="utf-8").splitlines()]
        return folder, manifest, dict(zip(stored["ids"], stored["documents"])), rows

    yield build
    for name in made:
        VectorStore(config.CHROMA_DB_PATH).delete_collection("acme", name)
        for folder in config.DATA_DIR.glob(f"acme__{name}*"):
            shutil.rmtree(folder, ignore_errors=True)


V1 = {"auth.py": FUNCTION.format(name="login", limit=1), "old.py": FUNCTION.format(name="removed", limit=2), "keep.py": FUNCTION.format(name="keep", limit=3)}
V2 = {"auth.py": FUNCTION.format(name="login", limit=999), "keep.py": V1["keep.py"]}


def test_code_of_an_older_fetch_leaves_the_vector_store(index):
    folder, *_ = index("refetched", V1)
    _rotate_existing(folder)                                        # what fetching the repository again does
    _, _, vectors, rows = index("refetched", V2)
    assert set(vectors) == {r["chunk_id"] for r in rows}
    assert not any("removed" in text or "limit = 1\n" in text for text in vectors.values())


@pytest.mark.parametrize("files", [{**V1, "auth.py": V2["auth.py"]}, {k: V1[k] for k in ("auth.py", "keep.py")}], ids=["changed", "deleted"])
def test_an_incremental_run_describes_the_whole_repository(index, files):
    index("partial", V1)
    _, manifest, vectors, rows = index("partial", files)
    assert {r["file_path"] for r in rows} == set(files)
    assert set(vectors) == {r["chunk_id"] for r in rows} and manifest.total_chunks == len(rows)


def test_files_with_identical_content_are_all_indexed(index):
    same = FUNCTION.format(name="helper", limit=7)
    _, _, _, rows = index("twins", {"a/util.py": same, "b/util.py": same, "main.py": FUNCTION.format(name="main", limit=8)})
    assert {r["file_path"] for r in rows} == {"a/util.py", "b/util.py", "main.py"}


def test_a_repository_without_source_files_says_so_without_a_local_path(index):
    with pytest.raises(ValueError, match="no source files in a supported language") as error:
        index("nothing", {"notes.xyz": "hello\n"})
    assert str(config.DATA_ROOT) not in str(error.value)


def test_parse_output_lists_pattern_names(client):
    folder = make_repo(config.DATA_DIR, {"app.py": FLASK}, name="patterns")
    try:
        parse_repository(folder, force_reparse=True)
        response = client.get("/api/parse/acme__patterns")
        assert response.status_code == 200 and response.json()["detected_patterns"] == ["REST API"]
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def test_a_repository_name_may_contain_two_underscores(monkeypatch):
    monkeypatch.setattr(qa, "RAGPipeline", lambda owner, name: (owner, name))
    qa._get_pipeline.cache_clear()
    try:
        assert qa._get_pipeline("acme__foo__bar") == ("acme", "foo__bar")
    finally:
        qa._get_pipeline.cache_clear()


def test_a_path_with_a_nul_is_not_found(client):
    folder = make_repo(config.DATA_DIR, {"m.py": "x = 1\n"}, name="nul")
    try:
        assert client.get("/api/repos/acme__nul/source?path=%00").status_code == 404
        assert client.get("/api/repos/acme__nul/source?path=m.py").status_code == 200
    finally:
        shutil.rmtree(folder, ignore_errors=True)


@pytest.mark.parametrize("question", [" ", "\n\t ", "\u3000"])
def test_a_blank_question_is_refused_before_the_model(client, question):
    assert client.post("/api/qa", json={"repo_key": "acme__any", "question": question}).status_code == 422


@pytest.mark.parametrize("path", ["../../evil.py", "..\\..\\evil.py", "a/../../../evil.py", ".. /.. /evil.py", ".../evil.py"])
def test_a_file_is_never_saved_outside_its_repository(tmp_path, path):
    files = tmp_path / "a" / "b" / "files"
    assert _safe_destination(files, path).resolve().is_relative_to(files.resolve())
