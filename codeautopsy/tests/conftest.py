"""
tests/conftest.py — every test runs against throwaway data, and cannot touch the real data by accident.

1. Before anything imports ``config``, CODEAUTOPSY_DATA_ROOT is pointed at a new temporary folder.  Repositories, the job
   database, ChromaDB and the embedding cache all derive from it (see config.DATA_ROOT).
2. A Python audit hook refuses, *before it happens*, any write, rename, delete, directory change or SQLite connection inside
   the real data folder (config.REAL_DATA_ROOT).  The refused operation raises PermissionError; reading stays allowed.
3. A refused write fails the session even if the code under test swallowed the exception.
4. ChromaDB writes through native code, which audit hooks cannot see, so opening a store there is refused separately.
5. The answer cache is moved into the temporary folder, and the LLM API keys are blanked so a developer's ``.env``
   (``load_dotenv`` never overrides an existing variable) cannot turn a test into a live, billed call.
6. The temporary folder is removed afterwards.

No test reads an ingested repository: ``itsdangerous_repo`` builds one from a snapshot kept in tests/fixtures.
"""

import os
import shutil
import sys
import tempfile
from pathlib import Path

_TEST_ROOT = Path(tempfile.mkdtemp(prefix="codeautopsy-tests-")).resolve()
_REAL = (Path(__file__).parent.parent / "data").resolve()
if "config" in sys.modules:
    raise RuntimeError("config was imported before tests/conftest.py could isolate the data folder")
os.environ["CODEAUTOPSY_DATA_ROOT"] = str(_TEST_ROOT)
os.environ.setdefault("CODEAUTOPSY_TESTING", "1")
os.environ["CACHE_DIR"] = str(_TEST_ROOT / "cache")
os.environ["ALLOWED_HOSTS"] = "localhost,127.0.0.1,[::1],testserver"      # the name Starlette's TestClient sends
for _key in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GROQ_API_KEY"):
    os.environ[_key] = ""

sys.path.insert(0, str(Path(__file__).parent.parent.resolve()))

import pytest  # noqa: E402

collect_ignore = ["fixtures"]          # vendored repository snapshots are input data, not tests of this project

BLOCKED: list[str] = []
#: Folders nothing may write to.  The real data folder, plus decoys that tests/test_isolation.py adds to prove the guard
#: works without ever aiming a write at real data.
PROTECTED: list[str] = [os.path.normcase(str(_REAL))]
_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC
_WRITE_EVENTS = {"os.remove", "os.rename", "os.replace", "os.mkdir", "os.rmdir", "os.truncate", "os.chmod", "os.utime", "shutil.rmtree", "shutil.move", "shutil.copyfile", "shutil.copytree", "os.symlink", "os.link"}


def is_real_data(path) -> bool:
    """True if ``path`` lies in a protected folder (normally: the real data folder)."""
    if isinstance(path, int) or path is None:
        return False
    try:
        text = os.fsdecode(path)
    except TypeError:
        return False
    if text.startswith("file:"):                                  # SQLite URI
        text = text[5:].split("?", 1)[0]
    if text in ("", ":memory:"):
        return False
    full = os.path.normcase(os.path.abspath(text))
    return any(full == root or full.startswith(root + os.sep) for root in PROTECTED)


def _guard(event: str, args: tuple) -> None:
    if event == "open":
        path, mode, flags = args
        writing = (mode is not None and any(c in mode for c in "wax+")) or (mode is None and flags & _WRITE_FLAGS)
        targets = [path] if writing else []
    elif event == "sqlite3.connect":
        targets = [] if "mode=ro" in os.fsdecode(args[0]) else [args[0]]
    elif event in _WRITE_EVENTS:
        # a copy only writes its destination; a move also removes its source
        targets = [a for a in (args[1:2] if event in ("shutil.copyfile", "shutil.copytree") else args[:2]) if isinstance(a, (str, bytes, os.PathLike))]
    else:
        return
    for t in targets:
        if is_real_data(t):
            BLOCKED.append(f"{event} {os.fsdecode(t)}")
            raise PermissionError(f"test isolation: {event} on a protected folder was refused: {os.fsdecode(t)}")


sys.addaudithook(_guard)

from chunking import vector_store as _vector_store  # noqa: E402
from utils.tls import use_system_trust_store  # noqa: E402

_open_chroma = _vector_store._get_or_create_chroma_client


def _guarded_chroma(db_path: str):
    if is_real_data(db_path):
        BLOCKED.append(f"chromadb.open {db_path}")
        raise PermissionError(f"test isolation: opening a vector store on a protected folder was refused: {db_path}")
    return _open_chroma(db_path)


_vector_store._get_or_create_chroma_client = _guarded_chroma

# Same TLS setup as main.py / api/main.py, so model downloads work behind
# HTTPS-inspecting antivirus or proxies.
use_system_trust_store()


@pytest.fixture
def itsdangerous_repo():
    """pallets/itsdangerous, freshly written into the temporary data folder from the snapshot in tests/fixtures."""
    import config
    from tests.itsdangerous_fixture import make_itsdangerous

    shutil.rmtree(config.DATA_DIR / "pallets__itsdangerous", ignore_errors=True)
    return make_itsdangerous(config.DATA_DIR)


def pytest_sessionfinish(session, exitstatus):
    if BLOCKED:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
    shutil.rmtree(_TEST_ROOT, ignore_errors=True)


def pytest_terminal_summary(terminalreporter):
    import config
    terminalreporter.write_line(f"test data folder: {config.DATA_ROOT} (removed); writes to the real data folder refused: {len(BLOCKED)}")
    for b in BLOCKED[:20]:
        terminalreporter.write_line(f"  REFUSED {b}", red=True)
