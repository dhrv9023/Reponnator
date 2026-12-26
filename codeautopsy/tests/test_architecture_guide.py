"""'What is where' guide: every sentence comes from the analysis, never from a model."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent.resolve()))

import architecture as A                                                    # noqa: E402
from architecture.guide import build_guide                                  # noqa: E402
from parsing.parse_orchestrator import parse_repository                     # noqa: E402
from tests.architecture_fixtures import MONOREPO, SIMPLE                    # noqa: E402
from tests.blueprint_fixtures import make_repo                              # noqa: E402


@pytest.fixture(scope="module")
def guides(tmp_path_factory):
    out = {}
    for name, files in (("simple", SIMPLE), ("mono", MONOREPO)):
        folder = make_repo(tmp_path_factory.mktemp(name), files)
        assert parse_repository(folder, force_reparse=True).blueprint_summary["status"] != "failed"
        out[name] = (A.load_index(folder), build_guide(A.load_index(folder)))
    return out


def test_every_listed_file_exists_in_the_analysis(guides):
    for ix, g in guides.values():
        assert g["parts"]
        for p in g["parts"]:
            for f in p["files"]:
                assert f["path"] in ix.files and f["what"]


def test_guide_is_json_serialisable_and_deterministic(guides):
    ix, g = guides["simple"]
    assert json.loads(json.dumps(g)) == build_guide(ix)


def test_files_without_read_symbols_say_so_instead_of_guessing(guides):
    for _, g in guides.values():
        for p in g["parts"]:
            for f in p["files"]:
                if f["symbols"] == 0 and f["entries"] == 0:
                    assert "No functions, classes or entry points" in f["what"] or "Talks to" in f["what"]
