"""Overview, Key Files and file inspector: deterministic, evidence-backed, safe.  Runs on synthetic repositories only."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent.resolve()))

import architecture as A                                                    # noqa: E402
from architecture import keyfiles as K, overview as O                       # noqa: E402
from architecture.errors import UnknownItemError                            # noqa: E402
from parsing.parse_orchestrator import parse_repository                     # noqa: E402
from tests.architecture_fixtures import ASYNC, DEPLOY, LIBRARY, SHOP, SIMPLE  # noqa: E402
from tests.blueprint_fixtures import make_repo                              # noqa: E402

REPOS = {"simple": SIMPLE, "shop": SHOP, "library": LIBRARY, "async": ASYNC, "deploy": DEPLOY}


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = {}
    for name, files in REPOS.items():
        folder = make_repo(tmp_path_factory.mktemp(name), files)
        assert parse_repository(folder, force_reparse=True).blueprint_summary["status"] != "failed"
        out[name] = (A.load_index(folder), folder)
    return out


def test_everything_is_json_and_deterministic(built):
    for ix, folder in built.values():
        a = json.dumps(O.build_overview(ix), sort_keys=True)
        assert a == json.dumps(O.build_overview(ix), sort_keys=True)
        json.dumps(K.key_files(ix))
        for r in K.rows(ix)[:5]:
            json.dumps(K.file_detail(ix, folder, r["path"]))


def test_every_cited_evidence_id_exists_and_roles_have_a_reason(built):
    for ix, _ in built.values():
        for r in K.rows(ix):
            assert r["roles"] and r["why"] and r["resolution"] in ("established", "inferred")
            for role in r["roles"]:
                assert role["why"]
                assert all(e in ix.bp.evidence for e in role["evidence_ids"])
        o = O.build_overview(ix)
        for t in o["technologies"]["items"]:
            assert all(e in ix.bp.evidence for e in t["evidence_ids"])
            assert t["evidence_ids"] or t["category"] == "Language"      # nothing is shown without evidence, except languages counted from files
        for ob in o["observations"]:
            assert all(e in ix.bp.evidence for e in ob["evidence_ids"])


def test_declared_is_never_shown_as_used(built):
    for ix, _ in built.values():
        by_name = {d.technology: d.usage_level for d in ix.bp.inventory.dependencies if d.technology}
        for t in O.build_overview(ix)["technologies"]["items"]:
            if t["name"] in by_name and by_name[t["name"]] == "declared" and t["category"] not in ("Database", "Messaging"):
                assert t["level"] == "declared" and t["status"] == "Declared only"


def test_ranking_uses_tiers_not_size_or_connections(built):
    for ix, _ in built.values():
        rows = K.rows(ix)
        assert [r["tier"] for r in rows] == sorted(r["tier"] for r in rows)
        for r in rows:
            assert r["tier"] == min(x_tier for x_tier in (K.ROLES[x["role"]][1] for x in r["roles"]))
        # the order is a pure function of (tier, script, number of roles, path): changing connection counts must not change it
        ix.degree.clear()
        ix._rows = None
        again = K.rows(ix)
        assert [r["path"] for r in again] == [r["path"] for r in rows]


def test_tests_are_not_listed_and_library_has_no_invented_roles(built):
    for ix, _ in built.values():
        assert all(ix.files[r["path"]].context != "test" for r in K.rows(ix))
    ix, _ = built["library"]
    page = K.key_files(ix, everything=True)
    assert page["without_role"] >= 0 and "Business logic" in page["not_assigned"]
    assert not any(r["role"] in ("entry", "api") for r in (x for row in K.rows(ix) for x in row["roles"]))


def test_search_filter_and_paging(built):
    ix, _ = built["shop"]
    everything = K.key_files(ix, limit=200)
    assert everything["matched"] == everything["total"]
    first = everything["files"][0]
    hit = K.key_files(ix, q=first["path"].split("/")[-1])
    assert any(f["path"] == first["path"] for f in hit["files"])
    roles = {f["role"] for f in everything["facets"]}
    for role in roles:
        got = K.key_files(ix, role=role, limit=200)
        assert got["matched"] == next(f["count"] for f in everything["facets"] if f["role"] == role)
    assert K.key_files(ix, q="zzz-no-such-thing")["matched"] == 0
    assert len(K.key_files(ix, limit=1)["files"]) <= 1


def test_file_inspector_refuses_paths_the_analysis_does_not_hold(built):
    ix, folder = built["simple"]
    for bad in ("../../etc/passwd", "/etc/passwd", "..\\x", "not/in/analysis.py"):
        with pytest.raises(UnknownItemError):
            K.file_detail(ix, folder, bad)


def test_overview_sections_are_present_and_honest_for_a_library(built):
    ix, _ = built["library"]
    o = O.build_overview(ix)
    assert set(o) == {"intro", "technologies", "structure", "core_files", "observations"}
    assert "no entry points" in o["intro"]["summary"] or o["intro"]["counts"]["entry_points"] > 0
    assert "not a description written by a model" in o["intro"]["summary_note"]


def test_infrastructure_is_configured_not_running(built):
    ix, _ = built["deploy"]
    infra = [t for t in O.build_overview(ix)["technologies"]["items"] if t["category"] == "Infrastructure"]
    assert infra and all(t["status"].startswith("Configured, not observed running") for t in infra)
    for r in K.rows(ix):
        for role in r["roles"]:
            if role["role"] == "infra":
                assert all("not observed running" in w for w in role["why"])


def test_builder_output_matches_the_published_models_exactly(built):
    """extra=forbid: a field added to a builder without being documented in page_models fails here."""
    from architecture import page_models as P
    for ix, folder in built.values():
        P.Overview.model_validate(O.build_overview(ix))
        page = K.key_files(ix, everything=True, limit=200)
        P.KeyFilesPage.model_validate(page)
        for row in page["files"][:6]:
            P.FileDetail.model_validate(K.file_detail(ix, folder, row["path"]))


def test_derived_pages_are_memoised_per_index_and_rebuilt_with_a_new_one(built):
    ix, folder = built["shop"]
    assert O.build_overview(ix) is O.build_overview(ix) and K.rows(ix) is K.rows(ix)
    A.clear_cache()
    fresh = A.load_index(folder)
    assert fresh is not ix and "rows" not in fresh.memo


def test_http_contract_validates_role_and_paths(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    import api.routers.architecture as R
    from api.main import app
    folder = make_repo(tmp_path / "owner__repo", SIMPLE)
    assert parse_repository(folder, force_reparse=True).blueprint_summary["status"] != "failed"
    monkeypatch.setattr(R, "_folder", lambda key: folder)
    c = TestClient(app)
    assert c.get("/api/architecture/x__y/key-files?role=wizard").status_code == 422
    assert c.get("/api/architecture/x__y/key-files?limit=500").status_code == 422
    assert c.get("/api/architecture/x__y/file?path=../../etc/passwd").status_code == 404
    ok = c.get("/api/architecture/x__y/overview")
    assert ok.status_code == 200 and ok.json()["intro"]["summary"]
    assert c.get("/api/architecture/x__y/key-files?everything=true").json()["total"] >= 0


@pytest.mark.parametrize("files", [{"README.md": "# nothing here\n"}, {"notes.txt": "x\n", "data/a.json": "{}\n"}])
def test_repositories_without_code_give_an_honest_empty_page(tmp_path, files):
    from architecture import page_models as P
    folder = make_repo(tmp_path / "r", files)
    summary = parse_repository(folder, force_reparse=True).blueprint_summary
    if summary["status"] == "failed":
        pytest.skip("the analysis refuses a repository without code; nothing to present")
    ix = A.load_index(folder)
    o = O.build_overview(ix)
    P.Overview.model_validate(o)
    assert o["core_files"]["preview"] == [] and o["intro"]["counts"]["entry_points"] == 0
    page = K.key_files(ix)
    assert page["files"] == [] and page["matched"] == 0


def test_readme_is_quoted_not_paraphrased(tmp_path):
    from architecture import page_models as P
    readme = "# Shop\n\n[![build](https://x/y.svg)](https://x)\n\n```\ncode block\n```\n\nShop is a small store front for selling tea online.\nIt has a cart.\n\n## Install\n"
    folder = make_repo(tmp_path / "r", {**SIMPLE, "README.md": readme})
    assert parse_repository(folder, force_reparse=True).blueprint_summary["status"] != "failed"
    ix = A.load_index(folder)
    quote = O.build_overview(ix, folder)["intro"]["readme"]
    assert quote and quote["text"] == "Shop is a small store front for selling tea online. It has a cart."
    assert quote["source"]["file"] == "README.md"
    P.Overview.model_validate(O.build_overview(ix, folder))
    assert O.build_overview(ix)["intro"]["readme"] is None          # no folder: nothing is read


def test_readme_without_prose_gives_no_quote(tmp_path):
    folder = make_repo(tmp_path / "r", {**SIMPLE, "README.md": "# T\n\n![badge](x.svg)\n\n- a\n- b\n"})
    parse_repository(folder, force_reparse=True)
    assert O.build_overview(A.load_index(folder), folder)["intro"]["readme"] is None


def test_tests_are_listed_only_on_request_and_have_no_role(built):
    ix, _ = built["shop"]
    base, with_tests = K.key_files(ix, limit=200), K.key_files(ix, tests=True, limit=200)
    assert with_tests["matched"] == base["matched"] + base["test_files"]
    assert all(f["roles"] == [] and f["tier_label"] == "Tests" for f in with_tests["files"] if ix.files[f["path"]].context == "test")


def test_a_repository_with_thousands_of_files_stays_fast(tmp_path):
    import time
    files = {f"pkg{i % 40}/mod{i}.py": f"def f{i}():\n    return {i}\n\nclass C{i}:\n    def m(self):\n        return f{i}()\n" for i in range(2500)}
    files["pkg0/app.py"] = "from flask import Flask\napp = Flask(__name__)\n\n@app.route('/x')\ndef x():\n    return 'x'\n"
    folder = make_repo(tmp_path / "big", files)
    assert parse_repository(folder, force_reparse=True).blueprint_summary["status"] != "failed"
    ix = A.load_index(folder)
    t = time.perf_counter()
    o = O.build_overview(ix, folder)
    K.key_files(ix, q="mod1", limit=60); K.key_files(ix, everything=True, limit=60); K.file_detail(ix, folder, "pkg0/app.py")
    assert time.perf_counter() - t < 5
    assert o["structure"]["omitted"] >= 0 and len(o["structure"]["nodes"]) <= 30 and len(O.build_overview(ix, folder)["technologies"]["other_dependencies"]) <= 120
    assert len(K.key_files(ix, everything=True, limit=200)["files"]) <= 200
