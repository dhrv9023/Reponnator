"""tests/test_brief.py — the repository Overview: selected from evidence, silent without it.  Synthetic repositories only."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

import architecture as A
import config
from api.main import app
from architecture.brief import MAX_FILES, build_brief
from architecture.page_models import Brief
from parsing.parse_orchestrator import parse_repository
from tests.architecture_fixtures import ASYNC, LIBRARY, MESSY, MONOREPO, SHOP, SIMPLE
from tests.blueprint_fixtures import make_repo

README = """# Shop

![badge](https://x.example/b.svg)

Shop takes orders over HTTP and charges customers through a [payment provider](https://pay.example.com). It keeps every order in SQLite.

## Running
Start with `shop/api/app.py`.
"""
SCRIPTS = {
    "requirements.txt": "",
    "train.py": "import math\n\ndef run():\n    return math.pi\n\nif __name__ == '__main__':\n    run()\n",
}
REPOS = {"simple": SIMPLE, "shop": {**SHOP, "README.md": README}, "library": LIBRARY, "async": ASYNC, "monorepo": MONOREPO, "messy": MESSY, "scripts": SCRIPTS}


@pytest.fixture(scope="module")
def briefs(tmp_path_factory):
    out = {}
    for name, files in REPOS.items():
        folder = make_repo(tmp_path_factory.mktemp(name), files)
        parse_repository(folder, force_reparse=True)
        out[name] = (build_brief(A.load_index(folder), folder), folder)
    return out


def _sources(brief):
    for f in brief["files"]:
        yield f["source"]
    for s in brief["how"]["steps"]:
        yield from s["sources"]
    for t in (brief["how"]["trace"] or {"steps": []})["steps"]:
        if t["source"]:
            yield t["source"]
    for g in brief["stack"]["groups"]:
        yield from (i["source"] for i in g["items"] if i["source"])
    if brief["about"]["readme"]:
        yield brief["about"]["readme"]["source"]


def test_it_matches_the_schema_and_is_deterministic(briefs):
    for name, (brief, folder) in briefs.items():
        Brief.model_validate(brief)
        assert json.dumps(brief, sort_keys=True) == json.dumps(build_brief(A.load_index(folder), folder), sort_keys=True), name


def test_every_source_is_a_file_and_lines_that_exist(briefs):
    for name, (brief, folder) in briefs.items():
        for s in _sources(brief):
            text = (folder / "files" / s["file"]).read_text(encoding="utf-8")
            if s.get("start_line"):
                assert 1 <= s["start_line"] <= (s["end_line"] or s["start_line"]) <= text.count("\n") + 1, (name, s)


def test_important_files_are_few_unique_and_explained(briefs):
    for name, (brief, folder) in briefs.items():
        paths = [f["path"] for f in brief["files"]]
        assert len(paths) <= MAX_FILES and len(paths) == len(set(paths)), name
        assert paths or name == "messy", name                     # nothing there says what starts, so nothing is claimed
        assert all(f["role"] and f["why"] for f in brief["files"])
        assert not any(p.startswith("tests/") for p in paths)


def test_the_application_file_leads(briefs):
    assert briefs["simple"][0]["files"][0]["path"] == "app/main.py"
    assert briefs["shop"][0]["files"][0]["path"] == "shop/api/app.py"


def test_the_readme_is_quoted_without_markup(briefs):
    quote = briefs["shop"][0]["about"]["readme"]
    assert quote["text"].startswith("Shop takes orders over HTTP") and "](" not in quote["text"] and "badge" not in quote["text"]
    assert quote["source"]["file"] == "README.md" and quote["source"]["start_line"] == 5


def test_without_a_readme_nothing_is_made_up(briefs):
    about = briefs["simple"][0]["about"]
    assert about["readme"] is None and about["description"] is None and "Python" in about["code"]


def test_a_declared_package_is_not_shown_as_used(briefs):
    items = {i["name"]: i["basis"] for g in briefs["simple"][0]["stack"]["groups"] for i in g["items"]}
    items |= {i["name"]: i["basis"] for i in briefs["simple"][0]["stack"]["more"]}
    postgres = [b for n, b in items.items() if "psycopg" in n.lower() or "postgres" in n.lower()]
    assert postgres and all(b.startswith("declared") for b in postgres)


def test_the_example_path_comes_from_connected_code(briefs):
    trace = briefs["simple"][0]["how"]["trace"]
    kinds = [s["kind"] for s in trace["steps"]]
    assert kinds[0] == "route" and kinds[-1] == "store" and set(kinds[1:-1]) == {"function"}
    assert "/orders" in trace["steps"][0]["label"] and trace["verb"] == "writes to"


def test_a_path_that_depends_on_a_guessed_call_is_not_shown(briefs):
    # shop: store = Store(); store.save(body) is resolved by the variable's name only
    assert briefs["shop"][0]["how"]["trace"] is None


def test_no_path_is_shown_for_a_library_or_a_script(briefs):
    assert briefs["library"][0]["how"]["trace"] is None and briefs["scripts"][0]["how"]["trace"] is None


def test_questions_are_only_about_what_was_found(briefs):
    for name, (brief, _) in briefs.items():
        assert len(brief["questions"]) <= 4
    text = " ".join(briefs["scripts"][0]["questions"])
    assert "stored" not in text and "authentication" not in text


def test_no_secret_reaches_the_page(briefs):
    text = json.dumps(briefs["async"][0])
    assert "pw_redis_91" not in text and "pw_pg_4432" not in text and "pw_env_777" not in text


def test_endpoint():
    folder = make_repo(config.DATA_DIR, SIMPLE, name="brief")
    with TestClient(app) as client:
        assert client.get("/api/architecture/nobody__here/brief").status_code == 404
        parse_repository(folder, force_reparse=True)
        r = client.get("/api/architecture/acme__brief/brief")
        assert r.status_code == 200 and r.json()["files"][0]["path"] == "app/main.py"


def test_the_suggested_question_has_no_route_placeholder():
    from architecture.brief import _trace_question
    handler = {"label": "ping", "kind": "function", "source": {"file": "api/views.py"}}
    assert _trace_question([{"label": "GET /ping/<uuid:code>", "kind": "route"}, handler]) == "What does ping do in api/views.py?"
    assert _trace_question([{"label": "GET /search", "kind": "route"}, handler]) == "How does GET /search work?"
