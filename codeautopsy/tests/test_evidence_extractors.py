"""
tests/test_evidence_extractors.py — Phase 2: repository evidence extraction.

Everything runs through the production pipeline (``parse_repository`` on a synthetic repository in a pytest
temp folder).  Labelled repositories: evidence_fixtures.py (development set, with traps) and evidence_heldout.py
(written and labelled before the extractors first ran on it).
"""

from __future__ import annotations

import json

import pytest

import config
from ingestion.file_filter import get_doc_file_label, get_file_language, should_fetch_file
from parsing.extractors.base import Extractor
from parsing.extractors.context import RepoContext
from parsing.extractors.databases import classify_sql
from parsing.extractors.engine import extract_evidence
from parsing.extractors.http_clients import host_scope
from parsing.extractors.models import CATEGORIES, EVIDENCE_SCHEMA_VERSION, OBSERVATIONS, RESOLUTIONS
from parsing.extractors.policy import CONFIDENCE
from parsing.extractors.redaction import MASK, redact_text, safe_url, scrub
from parsing.extractors.registry import EXTRACTORS
from parsing.extractors.yaml_reader import YamlError, load_all
from parsing.parse_orchestrator import EVIDENCE_FILENAME, parse_repository
from tests import evidence_fixtures as fx
from tests import evidence_heldout as held
from tests.repo_fixtures import build_repo, parse, precision_recall

_CACHE: dict[str, dict] = {}


def evidence(tmp_path_factory, name: str, files: dict) -> dict:
    """Evidence document of a fixture repository (parsed once per session)."""
    if name not in _CACHE:
        out = parse(tmp_path_factory.mktemp(name), files)
        doc = json.loads((out["repo"] / "parsed" / EVIDENCE_FILENAME).read_text(encoding="utf-8"))
        doc["_parse"] = out
        _CACHE[name] = doc
    return _CACHE[name]


@pytest.fixture()
def ev(tmp_path_factory):
    return lambda name: evidence(tmp_path_factory, name, fx.LABELLED[name][0])


def small(tmp_path, files: dict) -> dict:
    out = parse(tmp_path, files)
    return json.loads((out["repo"] / "parsed" / EVIDENCE_FILENAME).read_text(encoding="utf-8"))


def one(doc, cat, **where) -> dict:
    """The single finding matching subtype/name/file/attribute filters."""
    hits = [f for f in doc["findings"][cat]
            if all((f.get(k) if k in ("subtype", "name", "technology") else f["source"]["file"] if k == "file" else f["attributes"].get(k)) == v for k, v in where.items())]
    assert len(hits) == 1, f"{cat} {where}: {len(hits)} hits: {[h['name'] for h in hits]}"
    return hits[0]


def rels(doc, type_, source=None):
    return [r for r in doc["relationships"] if r["type"] == type_ and (source is None or r["source"] == source)]


# ===========================================================================
# Labelled precision / recall
# ===========================================================================

@pytest.mark.parametrize("name", list(fx.LABELLED))
def test_labelled_precision_and_recall(ev, name):
    _, expected, key, cat, subtypes = fx.LABELLED[name]
    found = {key(f) for f in ev(name)["findings"][cat] if subtypes is None or f["subtype"] in subtypes}
    p, r = precision_recall(found, expected)
    assert not found - expected, f"false positives (precision {p:.2f}): {sorted(map(str, found - expected))}"
    assert not expected - found, f"missed (recall {r:.2f}): {sorted(map(str, expected - found))}"


@pytest.mark.parametrize("name", list(held.EXPECTED))
def test_heldout_precision_and_recall(tmp_path_factory, name):
    doc = evidence(tmp_path_factory, "heldout", held.FILES)
    _, _, key, cat, subtypes = fx.LABELLED[name]
    found = {key(f) for f in doc["findings"][cat] if subtypes is None or f["subtype"] in subtypes}
    expected = held.EXPECTED[name] - {t for c, t in held.KNOWN_MISSES if c == name}
    assert found == expected


def test_traps_produce_nothing(ev):
    """Files that only LOOK like evidence: no finding of that category may come from them."""
    for name, cat, files in (("routes", "api_route", {"fa/traps.py", "ts/fake.controller.ts", "sp/BillingClient.java"}),
                             ("databases", "database", {"py/import_only.py", "py/traps.py"}),
                             ("external_http", "external_http", {"py/import_only.py", "py/traps.py", "web/shadow.js"}),
                             ("messaging", "messaging", {"traps/aio.py"})):
        hits = [(f["source"]["file"], f["name"]) for f in ev(name)["findings"][cat] if f["source"]["file"] in files]
        assert hits == [], name


# ===========================================================================
# Document contract
# ===========================================================================

def test_document_shape_is_complete_even_for_an_empty_repository(tmp_path):
    doc = small(tmp_path, {"a.py": "x = 1\n"})
    assert doc["schema_version"] == EVIDENCE_SCHEMA_VERSION
    assert list(doc["findings"]) == list(CATEGORIES) and all(doc["findings"][c] == [] for c in CATEGORIES)
    assert doc["relationships"] == []
    assert doc["repository"]["commit_sha"] is None and doc["repository"]["snapshot_id"]      # commit not recorded by ingestion: null, not invented
    assert {e["name"] for e in doc["extractors"]} == {x.name for x in EXTRACTORS}
    assert any(w["kind"] == "no_infrastructure_files" for w in doc["warnings"])


def test_every_finding_follows_the_contract(ev):
    for name in fx.LABELLED:
        doc = ev(name)
        symbols = {s["symbol_id"] for s in doc["_parse"]["call_graph"]["symbols"]}
        files = {p.relative_to(doc["_parse"]["repo"] / "files").as_posix() for p in (doc["_parse"]["repo"] / "files").rglob("*") if p.is_file()}
        ids = [f["id"] for fs in doc["findings"].values() for f in fs]
        assert len(ids) == len(set(ids)), "finding ids must be unique"
        for cat, fs in doc["findings"].items():
            for f in fs:
                assert f["category"] == cat and f["observation"] in OBSERVATIONS and f["resolution"] in RESOLUTIONS
                assert f["confidence"] == CONFIDENCE[f["rule"]][0], "confidence is a lookup of the named rule"
                s = f["source"]
                assert s["file"] in files and 1 <= s["start_line"] <= s["end_line"]
                assert s["symbol_id"] is None or s["symbol_id"] in symbols, "symbol ids must be real Phase 1B ids"
                assert f["evidence"] and all(len(e["snippet_hash"]) == 16 for e in f["evidence"])
        known = set(ids) | symbols
        for r in doc["relationships"]:
            assert r["source"] in known and (r["target"] in known if r["target"] else r["resolution"] == "unresolved")
            assert r["evidence"] and set(r["evidence"]) <= set(ids)


def test_output_is_deterministic(tmp_path):
    files = {**fx.ROUTES, **fx.INFRA}
    docs = [small(tmp_path / str(i), files) for i in (1, 2)]
    for d in docs:
        d.pop("run")                                            # the only place allowed to vary
    assert json.dumps(docs[0], sort_keys=True) == json.dumps(docs[1], sort_keys=True)


def test_ids_survive_unrelated_edits_above_the_evidence(tmp_path):
    src = "import requests\ndef f():\n    return requests.get('https://a.example.com/x')\n"
    a = small(tmp_path / "a", {"m.py": src})["findings"]["external_http"][0]
    b = small(tmp_path / "b", {"m.py": "# comment\n\n" + src})["findings"]["external_http"][0]
    assert a["id"] == b["id"] and a["source"]["start_line"] + 2 == b["source"]["start_line"]


def test_identical_calls_get_distinct_ids(tmp_path):
    doc = small(tmp_path, {"m.py": "import requests\ndef f():\n    requests.get('https://a.example.com')\n    requests.get('https://a.example.com')\n"})
    fs = doc["findings"]["external_http"]
    assert len(fs) == 2 and fs[0]["id"] != fs[1]["id"]


# ===========================================================================
# Failure isolation, caching, limits
# ===========================================================================

def _ctx_args(files):
    from parsing.languages.python_parser import PythonParser
    return [PythonParser().parse_file(p, s) for p, s in files.items()], files.get, list(files)


def test_a_crashing_extractor_keeps_its_partial_findings_and_everyone_elses():
    class Bad(Extractor):
        name = "bad"

        def extract(self):
            self.add(self.ctx.finding("database", "connection", "before crash", None, "m.py", 1, 1, "initialized", "ast_import_resolved"))
            raise RuntimeError("password=hunter2")

    doc = extract_evidence(*_ctx_args({"m.py": "import requests\nrequests.get('https://a.example.com')\n"}), extractors=[Bad, *EXTRACTORS])
    assert next(e for e in doc["extractors"] if e["name"] == "bad")["status"] == "failed"
    assert [f["name"] for f in doc["findings"]["database"]] == ["before crash"] and len(doc["findings"]["external_http"]) == 1
    assert doc["metrics"]["extractor_errors"] == 1
    assert "hunter2" not in json.dumps(doc)                     # exception text may contain repository content


def test_malformed_files_become_warnings(ev):
    infra = {(w["kind"], w["file"]) for w in ev("infrastructure")["warnings"]}
    assert {("malformed_config", ".github/workflows/broken.yml"), ("malformed_config", "broken/Dockerfile"), ("helm_template_skipped", "deploy/template.yaml")} <= infra
    man = {(w["kind"], w["file"]) for w in ev("manifests")["warnings"]}
    assert {("malformed_manifest", "bad/package.json"), ("dynamic_manifest", "dyn/setup.py")} <= man


def test_cached_parse_without_current_evidence_is_redone(tmp_path):
    out = parse(tmp_path, {"m.py": "x = 1\n"})
    path = out["repo"] / "parsed" / EVIDENCE_FILENAME
    path.unlink()                                               # a parse made before Phase 2
    parse_repository(out["repo"])
    assert path.exists()
    path.write_text(json.dumps({"schema_version": 999}), encoding="utf-8")
    parse_repository(out["repo"])
    assert json.loads(path.read_text(encoding="utf-8"))["schema_version"] == EVIDENCE_SCHEMA_VERSION


def test_manifest_carries_the_evidence_summary(ev):
    m = ev("routes")["_parse"]["manifest"]
    assert m.evidence_summary["findings_by_category"]["api_route"] > 30 and m.errors == []


def test_yaml_alias_bomb_is_stopped():
    bomb = "a: &a [x,x,x,x,x,x,x,x,x]\n" + "".join(f"{chr(98 + i)}: &{chr(98 + i)} [{','.join(['*' + chr(97 + i)] * 9)}]\n" for i in range(8))
    with pytest.raises(YamlError, match="nodes"):
        load_all(bomb)


def test_yaml_tags_never_construct_objects():
    doc = load_all("x: !!python/object/apply:os.system ['echo hi']\n")[0]
    assert doc.get("x").strings() == ["echo hi"]


def test_pom_with_entities_is_refused(tmp_path):
    doc = small(tmp_path, {"pom.xml": '<!DOCTYPE x [<!ENTITY a "aaaa">]><project><dependencies/></project>\n', "a.py": "x=1\n"})
    assert any(w["kind"] == "malformed_manifest" and "DOCTYPE" in w["detail"] for w in doc["warnings"])


def test_repository_code_is_never_executed(tmp_path):
    marker = tmp_path / "executed.txt"
    evil = f"open({str(marker)!r}, 'w').write('x')\n"
    small(tmp_path / "r", {"setup.py": evil + "from setuptools import setup\nsetup(install_requires=['six'])\n", "conftest.py": evil, "app.py": evil})
    assert not marker.exists()


# ===========================================================================
# Secrets
# ===========================================================================

def test_no_planted_secret_reaches_the_output(ev, tmp_path):
    planted = ["s3cretPw9", "hunter2", "sk_live_abcdefghijklmnop", "pa55", "abc123supersecret", "abc123secret", "aHVudGVyMg=="]
    for name in fx.LABELLED:
        doc = {k: v for k, v in ev(name).items() if k != "_parse"}
        text = json.dumps(doc)
        assert [s for s in planted if s in text] == [], name
    doc = small(tmp_path, {
        "a.py": "import requests\nfrom celery import Celery\napp = Celery('x', broker='amqp://u:BrokerPw1@mq//')\n"
                "def f():\n    requests.post('https://hooks.slack.com/services/T000/B000/XyZ9kLm3QpR7sTuV2wAb', headers={'Authorization': 'Bearer tok_987654321'})\n",
        ".env": "DB_PASSWORD=EnvFilePw\n",
        "docker-compose.yml": "services:\n  r:\n    image: redis\n    command: redis-server --requirepass CmdLinePw\n    environment:\n      TOKEN: YamlPw123\n"})
    text = json.dumps(doc)
    for s in ("BrokerPw1", "XyZ9kLm3QpR7sTuV2wAb", "tok_987654321", "EnvFilePw", "CmdLinePw", "YamlPw123"):
        assert s not in text, s
    assert one(doc, "infrastructure", subtype="compose_service")["attributes"]["env_names"] == ["TOKEN"]      # the NAME is evidence


@pytest.mark.parametrize("raw,gone", [
    ("postgres://u:topsecret@h/db", "topsecret"), ("AWS_SECRET_ACCESS_KEY=abcd1234", "abcd1234"), ("curl -H 'Authorization: Bearer abcdef123'", "abcdef123"),
    ("ghp_abcdefghijklmnopqrstuv", "ghp_abc"), ("--token xyz987", "xyz987"), ('password: "p w"', "p w"), ("password = 123456", "123456"), ("PIN_TOKEN=4711", "4711"),
])
def test_redact_text(raw, gone):
    out = redact_text(raw)
    assert gone not in out and MASK in out and redact_text(out) == out


@pytest.mark.parametrize("text", ["npm run build", "python -m uvicorn api.main:app --port 8000", "${DB_PASSWORD}", "actions/checkout@v4", "src/a_very_long_module_name_without_secrets/index.ts",
                                  "ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24 * 7"])
def test_redaction_leaves_ordinary_text_alone(text):
    assert redact_text(text) == text


def test_safe_url_and_scrub():
    u = safe_url("https://user:pw@api.example.com:8443/v1/x?token=abc&page=2")
    assert (u["host"], u["port"], u["path"], u["query_params"], u["has_credentials"]) == ("api.example.com", 8443, "/v1/x", ["page", "token"], True)
    assert safe_url("https://{}/v1")["host"] is None
    assert scrub({"api_key": "plain", "secret_refs": ["db-secret"], "n": 1}) == {"api_key": MASK, "secret_refs": ["db-secret"], "n": 1}


# ===========================================================================
# Routes
# ===========================================================================

def test_unmounted_router_reports_unknown_full_path(ev):
    f = next(f for f in ev("routes")["findings"]["api_route"] if f["source"]["file"] == "fa/orphan.py")
    assert f["attributes"]["mount"] == "not_found" and f["attributes"]["full_paths"] == [] and f["attributes"]["known_suffix"] == "/ghost/never-mounted"


def test_router_mounted_twice_has_both_paths(tmp_path):
    doc = small(tmp_path, {"m.py": "from fastapi import APIRouter, FastAPI\nr = APIRouter()\n@r.get('/x')\ndef x(): ...\napp = FastAPI()\n"
                                   "app.include_router(r, prefix='/v1')\napp.include_router(r, prefix='/v2')\n"})
    assert one(doc, "api_route", subtype="http_endpoint")["attributes"]["full_paths"] == ["/v1/x", "/v2/x"]


def test_runtime_prefix_is_not_guessed(tmp_path):
    doc = small(tmp_path, {"m.py": "from fastapi import APIRouter, FastAPI\nfrom cfg import P\nr = APIRouter()\n@r.get('/x')\ndef x(): ...\napp = FastAPI()\napp.include_router(r, prefix=P)\n"})
    a = one(doc, "api_route", subtype="http_endpoint")["attributes"]
    assert a["full_paths"] == [] and a["path"] == "/x"
    assert one(doc, "api_route", subtype="router_mount")["resolution"] == "partial"


def test_computed_path_keeps_the_route_with_null_path(tmp_path):
    doc = small(tmp_path, {"m.py": "from fastapi import FastAPI\napp = FastAPI()\ndef reg(p):\n    @app.get(p)\n    def h(): ...\n"})
    f = one(doc, "api_route", subtype="http_endpoint")
    assert f["attributes"]["path"] is None and f["resolution"] == "partial" and f["rule"] == "ast_partial"


def test_unknown_receiver_in_a_framework_file_is_weaker_evidence(tmp_path):
    doc = small(tmp_path, {"m.py": "import fastapi\ndef register(thing):\n    @thing.get('/x')\n    def x(): ...\n    @thing.get('key')\n    def y(): ...\n"})
    f = one(doc, "api_route")
    assert f["rule"] == "ast_shape_only" and f["confidence"] < 0.8 and f["technology"] is None


def test_receiver_traced_to_another_library_is_not_a_route(tmp_path):
    doc = small(tmp_path, {"m.py": "import fastapi\nfrom cachelib import cache\n@cache.get('/x')\ndef x(): ...\n"})
    assert doc["findings"]["api_route"] == []


def test_decorator_arguments_and_unresolved_handlers_are_kept(ev):
    doc = ev("routes")
    f = one(doc, "api_route", name="DELETE /users/:id")
    assert f["resolution"] == "unresolved" and f["attributes"]["handler"] == "missingHandler" and f["attributes"]["handler_symbol"] is None
    r = rels(doc, "handled_by", f["id"])
    assert len(r) == 1 and r[0]["target"] is None and r[0]["resolution"] == "unresolved"


def test_middleware_and_mounts_are_not_endpoints(ev):
    subs = {(f["subtype"], f["name"]) for f in ev("routes")["findings"]["api_route"] if f["source"]["file"] == "ex/server.js"}
    assert subs == {("middleware", "auth"), ("router_mount", "users"), ("http_endpoint", "GET /ping")}


def test_add_api_route_on_a_router_subclass(tmp_path):
    """The shape used by chromadb's server: a local APIRouter subclass stored on self."""
    doc = small(tmp_path, {"m.py": "import fastapi\nclass R(fastapi.APIRouter):\n    pass\nclass S:\n    def __init__(self):\n        self.router = R()\n"
                                   "        self.router.add_api_route('/v', self.version, methods=['GET'])\n    def version(self): ...\n"})
    a = one(doc, "api_route", subtype="http_endpoint")["attributes"]
    assert (a["method"], a["path"], a["handler_symbol"]) == ("GET", "/v", "m.py::S.version")


# ===========================================================================
# Databases
# ===========================================================================

def test_dependency_import_connection_and_operation_are_four_different_things(tmp_path):
    cases = {
        "declared_only": "x = 1\n",
        "imported": "import pymongo\n",
        "initialized": "import pymongo\nc = pymongo.MongoClient('mongodb://h')\n",
        "operation": "import pymongo\nc = pymongo.MongoClient('mongodb://h')\ndef f():\n    c.d.items.insert_one({})\n",
    }
    for level, src in cases.items():
        doc = small(tmp_path / level, {"requirements.txt": "pymongo\n", "m.py": src})
        dep = one(doc, "dependency", name="pymongo")
        assert dep["attributes"]["usage"]["level"] == level and dep["observation"] == "declared"
        assert len(doc["findings"]["database"]) == {"declared_only": 0, "imported": 0, "initialized": 1, "operation": 2}[level]


def test_usage_is_counted_per_service_of_a_monorepo(tmp_path):
    doc = small(tmp_path, {"a/requirements.txt": "requests\n", "a/m.py": "x = 1\n", "b/requirements.txt": "requests\n", "b/m.py": "import requests\nrequests.get('https://x.example.com')\n"})
    got = {f["source"]["file"]: f["attributes"]["usage"]["level"] for f in doc["findings"]["dependency"]}
    assert got == {"a/requirements.txt": "declared_only", "b/requirements.txt": "operation"}


def test_server_engine_is_only_stated_when_shown(ev):
    doc = ev("databases")
    conns = {(f["source"]["file"], f["source"]["start_line"]): f["attributes"] for f in doc["findings"]["database"] if f["subtype"] == "connection"}
    first, replica = conns[("py/db.py", 4)], conns[("py/db.py", 5)]
    assert first["database"] == "PostgreSQL" and first["has_credentials"] is True
    assert replica["database"] is None and replica["env_vars"] == ["REPLICA_URL"]               # SQLAlchemy alone does not tell


def test_operations_link_symbols_to_tables_and_models(ev):
    doc = ev("databases")
    model = one(doc, "database", subtype="model", name="User", technology="SQLAlchemy")
    writes = rels(doc, "writes_to", "py/repo.py::create")
    assert len(writes) == 1
    assert [r["target"] for r in rels(doc, "uses_model", "py/repo.py::create")] == [model["id"]]
    assert rels(doc, "reads_from", "go/store.go::Store.All")


def test_client_returned_by_a_helper_is_followed(tmp_path):
    doc = small(tmp_path, {"m.py": "import sqlite3\nfrom contextlib import contextmanager\n@contextmanager\ndef conn():\n    c = sqlite3.connect('x')\n    yield c\n"
                                   "def f():\n    with conn() as c:\n        c.execute('DELETE FROM t')\n"})
    assert one(doc, "database", operation="delete")["attributes"]["target"] == "t"


def test_helper_with_disagreeing_returns_is_not_followed(tmp_path):
    doc = small(tmp_path, {"m.py": "import sqlite3\ndef conn(a):\n    if a:\n        return sqlite3.connect('x')\n    return Fake()\ndef f():\n    conn(1).execute('DELETE FROM t')\n"})
    assert [f["subtype"] for f in doc["findings"]["database"]] == ["connection"]


def test_chained_delete_is_a_delete_not_a_read(tmp_path):
    doc = small(tmp_path, {"m.py": "from sqlalchemy.orm import Session\ndef f(s: Session, X):\n    s.query(X).filter(X.a == 1).delete()\n    s.query(X).all()\n"})
    assert [f["attributes"]["operation"] for f in doc["findings"]["database"]] == ["delete", "read"]


@pytest.mark.parametrize("sql,expected", [
    ("SELECT a FROM t", ("read", ["t"])), ("insert into x.y (a) values (1)", ("write", ["x.y"])), ("  -- c\n UPDATE t SET a=1", ("update", ["t"])),
    ("WITH q AS (SELECT 1 FROM a) DELETE FROM b", ("delete", ["a", "b"])), ("CREATE TABLE IF NOT EXISTS t (a)", ("schema", ["t"])), ("hello world", (None, [])), ("", (None, [])),
])
def test_classify_sql(sql, expected):
    assert classify_sql(sql) == expected


# ===========================================================================
# HTTP
# ===========================================================================

@pytest.mark.parametrize("host,scope", [("api.stripe.com", "external"), ("localhost", "internal"), ("10.1.2.3", "internal"), ("8.8.8.8", "external"), ("redis", "internal"),
                                        ("api.default.svc.cluster.local", "internal"), (None, "unknown")])
def test_host_scope(host, scope):
    assert host_scope(host) == scope


def test_request_details(ev):
    doc = ev("external_http")
    s = one(doc, "external_http", host="api.stripe.com")
    assert s["attributes"]["service"] == "Stripe" and s["attributes"]["query_params"] == ["key"] and s["source"]["symbol_id"] == "py/calls.py::static"
    e = one(doc, "external_http", path="/pay", method="POST")
    assert e["attributes"]["env_vars"] == ["BILLING_URL"] and e["attributes"]["destination_scope"] == "unknown" and e["resolution"] == "partial"
    me = one(doc, "external_http", path="/api/me")
    assert not [r for r in rels(doc, "calls_external") if me["id"] in r["evidence"]], "same-origin calls are not external"


def test_package_module_does_not_shadow_the_library_it_is_named_after(tmp_path):
    """Regression (Phase 1B ModuleIndex): pkg/requests.py made `import requests` inside pkg look local."""
    doc = small(tmp_path, {"pkg/__init__.py": "", "pkg/requests.py": "def get(u): ...\n", "pkg/a.py": "import requests\ndef f():\n    requests.get('https://x.example.com')\n"})
    assert one(doc, "external_http")["attributes"]["host"] == "x.example.com"


def test_top_level_module_of_the_repo_still_wins(tmp_path):
    doc = small(tmp_path, {"requests.py": "def get(u): ...\n", "a.py": "import requests\ndef f():\n    requests.get('https://x.example.com')\n"})
    assert doc["findings"]["external_http"] == []


# ===========================================================================
# Messaging
# ===========================================================================

def test_task_producer_resolves_to_the_task_function(ev):
    doc = ev("messaging")
    r = rels(doc, "enqueues", "cel/api.py::signup")
    assert [(x["target"], x["resolution"]) for x in r] == [("cel/tasks.py::send_email", "resolved")]
    assert one(doc, "messaging", subtype="broker_client", technology="Celery")["attributes"]["broker"] == "Redis"


def test_same_topic_links_are_marked_inferred(ev):
    doc = ev("messaging")
    links = rels(doc, "delivers_to")
    assert links and all(r["resolution"] == "inferred" and r["rule"] == "rel_same_literal" for r in links)
    by_id = {f["id"]: f for f in doc["findings"]["messaging"]}
    for r in links:
        assert by_id[r["source"]]["attributes"]["channel"] == by_id[r["target"]]["attributes"]["channel"]


def test_background_task_is_not_a_queue(ev):
    f = one(ev("messaging"), "messaging", subtype="background_task")
    assert f["attributes"]["broker"] is None and f["attributes"]["handler_symbol"] == "web/bg.py::audit"


# ===========================================================================
# Infrastructure
# ===========================================================================

def test_dockerfile_stages(ev):
    doc = ev("infrastructure")
    build, final = (one(doc, "infrastructure", subtype="container_build", name=n) for n in ("build", "stage-1"))
    assert build["attributes"]["base_image"] == "node:${NODE}" and build["attributes"]["is_final_stage"] is False
    a = final["attributes"]
    assert a["exposed_ports"] == ["80", "443"] and a["env_names"] == ["API_TOKEN", "MODE"] and a["command"] == "nginx -g daemon off;" and a["user"] == "nginx" and "curl" in a["healthcheck"]
    assert [r["target"] for r in rels(doc, "built_from", final["id"])] == [build["id"]]


def test_compose_dependencies_and_unknown_service(ev):
    doc = ev("infrastructure")
    svc = {f["name"]: f for f in doc["findings"]["infrastructure"] if f["subtype"] == "compose_service"}
    assert svc["db"]["attributes"]["image_technology"] == "PostgreSQL" and svc["queue"]["attributes"]["image_role"] == "broker"
    assert svc["api"]["attributes"]["env_names"] == ["DATABASE_URL", "LOG_LEVEL"]                  # merge key expanded
    assert {r["target"] for r in rels(doc, "depends_on", svc["api"]["id"])} == {svc["db"]["id"], svc["queue"]["id"]}
    ghost = rels(doc, "depends_on", svc["ghost"]["id"])
    assert ghost[0]["target"] is None and ghost[0]["resolution"] == "unresolved" and ghost[0]["attributes"]["service"] == "missing"


def test_compose_service_lines_do_not_spill_into_the_next_service(tmp_path):
    doc = small(tmp_path, {"docker-compose.yml": "services:\n  a:\n    image: redis\n    ports:\n      - '1:1'\n\n  b:\n    image: nginx\n"})
    spans = {f["name"]: (f["source"]["start_line"], f["source"]["end_line"]) for f in doc["findings"]["infrastructure"]}
    assert spans == {"a": (2, 5), "b": (7, 8)}


def test_infrastructure_is_configuration_not_deployment(ev):
    assert {f["observation"] for f in ev("infrastructure")["findings"]["infrastructure"]} == {"configured"}


def test_github_actions(ev):
    doc = ev("infrastructure")
    wf, t, d = (one(doc, "infrastructure", file=".github/workflows/ci.yml", name=n) for n in ("CI", "test", "deploy"))
    assert wf["attributes"]["triggers"] == ["pull_request", "push"] and wf["attributes"]["branches"] == ["main"]
    assert t["attributes"]["purposes"] == ["test"] and t["attributes"]["service_containers"] == {"pg": "postgres:16"}
    assert "deploy" in d["attributes"]["purposes"] and d["attributes"]["environment"] == "production" and d["attributes"]["secret_refs"] == ["AWS_KEY"]
    assert [r["target"] for r in rels(doc, "needs", d["id"])] == [t["id"]]


def test_kubernetes_links(ev):
    doc = ev("infrastructure")
    dep, svc, sec, ing = (one(doc, "infrastructure", name=n, subtype="k8s_resource") for n in ("Deployment/api", "Service/api", "Secret/api-secret", "Ingress/web"))
    assert sec["attributes"]["key_count"] == 1 and "password" not in json.dumps(sec)
    assert [r["target"] for r in rels(doc, "routes_to", svc["id"])] == [dep["id"]] and [r["target"] for r in rels(doc, "routes_to", ing["id"])] == [svc["id"]]
    refs = {(r["attributes"]["resource"], r["resolution"]) for r in rels(doc, "references", dep["id"])}
    assert refs == {("api-secret", "resolved"), ("absent", "unresolved")}


# ===========================================================================
# Manifests
# ===========================================================================

def test_manifest_details(ev):
    doc = ev("manifests")
    assert one(doc, "dependency", name="express")["attributes"]["usage"]["level"] == "initialized"     # express() + a route
    assert one(doc, "dependency", name="axios")["attributes"]["usage"]["level"] == "declared_only"
    assert one(doc, "dependency", name="org.postgresql:postgresql")["attributes"]["usage"]["level"] == "unknown"
    assert {(f["name"], f["attributes"]["version"]) for f in doc["findings"]["dependency"] if f["subtype"] == "runtime"} == {
        ("python", ">=3.11"), ("python", "^3.11"), ("node", ">=20"), ("go", "1.22"), ("java", "21")}
    assert one(doc, "dependency", name="uvicorn")["source"]["start_line"] == 2


# ===========================================================================
# Ingestion allow-list
# ===========================================================================

@pytest.mark.parametrize("path,label", [
    ("Dockerfile", "Dockerfile"), ("api/Dockerfile.prod", "Dockerfile"), ("docker-compose.yml", "YAML"), ("docker-compose.override.yaml", "YAML"), ("compose.yaml", "YAML"),
    (".github/workflows/ci.yml", "YAML"), (".gitlab-ci.yml", "YAML"), ("k8s/app.yaml", "YAML"), ("requirements-dev.txt", "Text"), ("requirements/base.txt", "Text"),
])
def test_infrastructure_files_are_fetched_but_are_not_code(path, label):
    assert should_fetch_file(path, 100) == (True, "ok") and get_doc_file_label(path) == label
    assert get_file_language(path) is None and label not in config.SUPPORTED_EXTENSIONS


@pytest.mark.parametrize("path", ["locales/en.yml", "data/big.yaml", ".env", "config/secrets.yml", "notes.txt", "node_modules/x/Dockerfile", "terraform/main.tf"])
def test_other_files_stay_out(path):
    assert should_fetch_file(path, 100)[0] is False


def test_config_files_never_reach_the_code_parsers(ev):
    parsed = {d["file_path"] for d in ev("infrastructure")["_parse"]["parsed"].values()}
    assert parsed == set()


# ===========================================================================
# Documentation of coverage
# ===========================================================================

def test_every_extractor_declares_what_it_does_not_support():
    for cls in EXTRACTORS:
        assert cls.coverage and cls.version
        assert any(row["unsupported"] for row in cls.coverage), cls.name


def test_context_does_not_choose_between_conflicting_assignments():
    files = {"m.py": "import requests, httpx\ndef f(a):\n    c = requests.Session()\n    if a:\n        c = httpx.Client()\n    c.get('https://x.example.com')\n"}
    pfs, read, inv = _ctx_args(files)
    ctx = RepoContext(pfs, read, inv)
    ctx.load_sources()
    call = next(c for c in ctx.facts["m.py"].calls if c.chain == "c.get")
    assert ctx.origin(ctx.receiver(call), "m.py") is None
