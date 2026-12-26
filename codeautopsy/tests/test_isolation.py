"""
tests/test_isolation.py — the data isolation of tests/conftest.py.

The guard is tested on a *decoy* folder that is registered as protected for the duration of the test.  No test here
aims a write at the real data folder: if the guard had a bug, a test of it must not be the thing that destroys data.
"""

import os
import shutil
import sqlite3
import sys

import pytest

import config
from tests.conftest import BLOCKED, PROTECTED, is_real_data


@pytest.fixture
def decoy(tmp_path_factory):
    """A folder the guard treats exactly like the real data folder."""
    root = tmp_path_factory.mktemp("decoy")
    (root / "repos").mkdir()
    (root / "repos" / "keep.txt").write_text("original", encoding="utf-8")
    PROTECTED.append(os.path.normcase(str(root.resolve())))
    yield root
    PROTECTED.pop()
    shutil.rmtree(root, ignore_errors=True)


def test_every_writable_path_is_temporary():
    import api.services  # noqa: F401
    job_manager_module = sys.modules["api.services.job_manager"]
    assert config.DATA_ROOT != config.REAL_DATA_ROOT.resolve()
    for p in (config.DATA_ROOT, config.DATA_DIR, config.JOBS_DB_PATH, config.CHROMA_DB_PATH, config.EMBEDDING_CACHE_PATH, job_manager_module._DB_PATH):
        assert not is_real_data(p), p
    assert is_real_data(config.REAL_DATA_ROOT / "repos" / "x" / "manifest.json")


@pytest.mark.parametrize("attempt", [
    lambda p: open(p / "repos" / "new.txt", "w"),
    lambda p: open(p / "repos" / "keep.txt", "a"),
    lambda p: os.open(p / "repos" / "new.txt", os.O_CREAT | os.O_WRONLY),
    lambda p: (p / "new_dir").mkdir(),
    lambda p: sqlite3.connect(p / "jobs.db"),
    lambda p: (p / "repos").rename(p / "moved"),
    lambda p: shutil.rmtree(p / "repos"),
    lambda p: os.remove(p / "repos" / "keep.txt"),
], ids=["write", "append", "os.open", "mkdir", "sqlite", "rename", "rmtree", "remove"])
def test_writes_to_a_protected_folder_are_refused_before_they_happen(decoy, attempt):
    before = len(BLOCKED)
    with pytest.raises(PermissionError, match="test isolation"):
        attempt(decoy)
    assert len(BLOCKED) == before + 1
    BLOCKED.pop()                       # an expected refusal must not fail the session
    assert (decoy / "repos" / "keep.txt").read_text(encoding="utf-8") == "original" and not (decoy / "jobs.db").exists() and not (decoy / "new_dir").exists()


def test_vector_store_on_a_protected_folder_is_refused(decoy):
    from chunking.vector_store import VectorStore
    before = len(BLOCKED)
    with pytest.raises(PermissionError, match="test isolation"):
        VectorStore(str(decoy / "chroma_db"))
    assert len(BLOCKED) == before + 1
    BLOCKED.pop()
    assert not (decoy / "chroma_db").exists()


def test_answer_cache_and_llm_keys_are_isolated():
    from rag import cache_layer
    assert os.path.abspath(cache_layer.CACHE_DIR).startswith(str(config.DATA_ROOT))
    assert not any(os.environ.get(k) for k in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GROQ_API_KEY"))


def test_reading_a_protected_folder_is_allowed(decoy):
    assert (decoy / "repos" / "keep.txt").read_text(encoding="utf-8") == "original"
    before = len(BLOCKED)
    sqlite3.connect(f"file:{(decoy / 'repos' / 'keep.txt').as_posix()}?mode=ro", uri=True).close()    # read-only connection
    assert len(BLOCKED) == before


def test_copying_out_of_a_protected_folder_is_allowed_and_into_it_is_not(decoy, tmp_path):
    import shutil as sh
    sh.copytree(decoy / "repos", tmp_path / "copy")
    assert (tmp_path / "copy" / "keep.txt").read_text(encoding="utf-8") == "original"
    with pytest.raises(PermissionError):
        sh.copytree(tmp_path / "copy", decoy / "repos2")
    BLOCKED.pop()


def test_the_temporary_folder_is_usable():
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    (config.DATA_DIR / "probe").write_text("ok", encoding="utf-8")
    assert (config.DATA_DIR / "probe").read_text(encoding="utf-8") == "ok"
