"""
tests/test_phase5_links.py — Phase 5, part 3: the two request-flow gaps of Phase 4.

1. Module-level shared objects (``job_manager = JobManager()`` imported elsewhere): resolved only when every module-level
   binding is the same constructor and nothing rebinds the name; always ``inferred``.
2. Frontend requests to backend routes of the same repository (``calls_api``): method and every path segment must fit
   exactly one verified route; always ``inferred``; never matched by function or file name.

Everything runs on synthetic repositories below the isolated test data folder.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent.resolve()))

import architecture as A                                             # noqa: E402
from architecture import api_links                                   # noqa: E402
from architecture.integrity import require_sound                     # noqa: E402
from blueprint import sources as BS                                  # noqa: E402
from blueprint.errors import BlueprintVersionError                   # noqa: E402
from parsing.parse_orchestrator import parse_repository              # noqa: E402
from parsing.symbols import make_symbol_id as S                      # noqa: E402
from tests.blueprint_fixtures import MONOREPO, make_repo             # noqa: E402
from tests.repo_fixtures import edge_for, parse                      # noqa: E402

JM = """
class JobManager:
    def create_job(self, kind):
        return kind
    def get_job(self, job_id):
        return job_id

job_manager = JobManager()
"""


# ===========================================================================
# 1. Module-level shared objects
# ===========================================================================

class TestModuleInstance:
    def test_imported_instance_resolves_to_its_class_method_as_inferred(self, tmp_path):
        out = parse(tmp_path, {"jm.py": JM, "api.py": "from jm import job_manager\ndef handler():\n    return job_manager.create_job('x')\n"})
        e = edge_for(out["call_graph"], S("api.py", "", "handler"), "job_manager.create_job")
        assert e["status"] == "resolved" and e["callee_symbol"] == S("jm.py", "JobManager", "create_job")
        assert e["basis"] == "inferred" and e["evidence"] == "module_instance"

    def test_package_reexport_of_an_instance_wins_over_the_submodule_of_the_same_name(self, tmp_path):
        """The Phase 4 root cause: ``from .job_manager import job_manager`` in __init__ was read as the submodule."""
        out = parse(tmp_path, {"svc/__init__.py": "from .job_manager import job_manager\n", "svc/job_manager.py": JM,
                               "api.py": "from svc import job_manager\ndef handler(j):\n    return job_manager.get_job(j)\n"})
        e = edge_for(out["call_graph"], S("api.py", "", "handler"), "job_manager.get_job")
        assert e["callee_symbol"] == S("svc/job_manager.py", "JobManager", "get_job") and e["basis"] == "inferred"

    def test_submodule_still_wins_when_the_package_does_not_bind_the_name(self, tmp_path):
        out = parse(tmp_path, {"svc/__init__.py": "", "svc/tools.py": "def run():\n    return 1\n", "api.py": "from svc import tools\ndef handler():\n    return tools.run()\n"})
        e = edge_for(out["call_graph"], S("api.py", "", "handler"), "tools.run")
        assert e["callee_symbol"] == S("svc/tools.py", "", "run") and e["basis"] == "established"

    def test_same_file_instance(self, tmp_path):
        out = parse(tmp_path, {"m.py": JM + "\ndef handler():\n    return job_manager.get_job(1)\n"})
        e = edge_for(out["call_graph"], S("m.py", "", "handler"), "job_manager.get_job")
        assert e["callee_symbol"] == S("m.py", "JobManager", "get_job") and e["evidence"] == "module_instance"

    @pytest.mark.parametrize("module", [
        JM + "\njob_manager = dict()\n",                                       # two different constructors
        JM + "\ndef reset():\n    global job_manager\n    job_manager = object()\n",  # a function rebinds it
        JM.replace("job_manager = JobManager()", "job_manager = make()"),       # not a class of this repository
    ], ids=["conflicting", "rebound_in_function", "factory"])
    def test_no_type_when_the_binding_is_not_certain(self, tmp_path, module):
        out = parse(tmp_path, {"jm.py": "def make():\n    return 1\n" + module, "api.py": "from jm import job_manager\ndef handler():\n    return job_manager.create_job('x')\n"})
        e = edge_for(out["call_graph"], S("api.py", "", "handler"), "job_manager.create_job")
        assert e["status"] == "unresolved" and e["callee_symbol"] is None

    def test_parameter_shadowing_the_import_is_not_the_instance(self, tmp_path):
        out = parse(tmp_path, {"jm.py": JM, "api.py": "from jm import job_manager\ndef handler(job_manager):\n    return job_manager.create_job('x')\n"})
        e = edge_for(out["call_graph"], S("api.py", "", "handler"), "job_manager.create_job")
        assert e["callee_symbol"] is None

    def test_instance_of_a_library_class_is_not_resolved(self, tmp_path):
        out = parse(tmp_path, {"c.py": "import requests\nsession = requests.Session()\n", "api.py": "from c import session\ndef handler():\n    return session.get('u')\n",
                               "other.py": "class Thing:\n    def get(self, u):\n        return u\n"})
        e = edge_for(out["call_graph"], S("api.py", "", "handler"), "session.get")
        assert e["callee_symbol"] is None                     # the only `get` in the repository is not matched by name

    def test_missing_method_is_reported_not_guessed(self, tmp_path):
        out = parse(tmp_path, {"jm.py": JM, "api.py": "from jm import job_manager\ndef handler():\n    return job_manager.delete_job(1)\n"})
        e = edge_for(out["call_graph"], S("api.py", "", "handler"), "job_manager.delete_job")
        assert e["status"] == "unresolved" and e["reason"] == "method_not_found"


# ===========================================================================
# 2. Frontend requests to backend routes
# ===========================================================================

@pytest.fixture(scope="module")
def repo(tmp_path_factory):
    done: dict = {}

    def get(files: dict[str, str]):
        key = json.dumps(files, sort_keys=True)
        if key not in done:
            folder = make_repo(tmp_path_factory.mktemp("r"), files)
            assert parse_repository(folder, force_reparse=True).blueprint_summary["status"] != "failed"
            done[key] = folder, A.load_index(folder)
        return done[key]
    return get


def with_frontend(api_ts: str, backend: str = "") -> dict:
    files = dict(MONOREPO)
    files["frontend/src/api/orders.ts"] = api_ts
    if backend:
        files["backend/shop/web.py"] = backend
    return files


def api_edges(v):
    return [e for e in v.edges if "calls_api" in e.types]


class TestApiLinks:
    @pytest.mark.parametrize("request_path, route, ok", [
        ("/api/orders", "/api/orders", True),
        ("/api/orders/{}", "/api/orders/{order_id}", True),
        ("/api/orders/{}", "/api/orders/<int:order_id>", True),
        ("/api/orders/{}", "/api/orders/:id", True),
        ("/api/orders/{}", "/api/orders/recent", False),      # a computed part never matches a fixed segment
        ("/api/orders", "/api/orders/{order_id}", False),
        ("/api/orders/", "/api/orders", True),
        ("/api/order", "/api/orders", False),
    ])
    def test_path_rule(self, request_path, route, ok):
        assert api_links.path_matches(request_path, route) is ok

    def test_monorepo_request_is_linked_to_the_route_and_labelled_inferred(self, repo):
        _, ix = repo(MONOREPO)
        found = api_links.match(ix)
        assert [(l.method, l.path, l.route, l.source_file) for l in found.links] == [("GET", "/api/orders", "GET /api/orders", "frontend/src/api/orders.ts")]
        assert all(i in ix.bp.evidence for i in found.links[0].evidence)
        for view in ("components", "context"):
            v = A.build_view(ix, view)
            require_sound(v, ix.bp)
            (e,) = api_edges(v)
            assert e.resolution == "inferred" and e.parts[0].rule == api_links.RULE and "which server answers" in e.parts[0].meaning
            assert found.links[0].request in e.evidence_ids

    def test_expanded_components_link_the_two_files(self, repo):
        _, ix = repo(MONOREPO)
        v = A.build_view(ix, expanded=list(ix.components))
        assert {(e.source, e.target) for e in api_edges(v)} == {("file:frontend/src/api/orders.ts", "file:backend/shop/web.py")}

    def test_method_must_match(self, repo):
        _, ix = repo(with_frontend('export async function loadOrders() {\n  return fetch("/api/orders", { method: "DELETE" });\n}\n'))
        assert api_links.match(ix).links == [] and api_edges(A.build_view(ix)) == []
        assert any(u.title.startswith("Requests that match no route") for u in A.build_view(ix).uncertainties)

    def test_public_host_with_the_same_path_is_not_a_local_route(self, repo):
        _, ix = repo(with_frontend('export async function loadOrders() {\n  return fetch("https://api.example.com/api/orders");\n}\n'))
        assert api_links.match(ix).links == []

    def test_equal_names_without_a_request_link_nothing(self, repo):
        _, ix = repo(with_frontend("export function list_orders() {\n  return [];\n}\nexport function loadOrders() {\n  return list_orders();\n}\n"))
        assert api_edges(A.build_view(ix)) == [] and api_edges(A.build_view(ix, "context")) == []

    def test_two_fitting_routes_are_ambiguous_not_guessed(self, repo):
        backend = ('from flask import Flask\n\napp = Flask(__name__)\n\n@app.get("/api/orders/<order_id>")\ndef one(order_id):\n    return []\n\n'
                   '@app.get("/api/orders/<int:n>")\ndef two(n):\n    return []\n')
        _, ix = repo(with_frontend('export async function loadOrders(id: string) {\n  return fetch(`/api/orders/${id}`);\n}\n', backend))
        found = api_links.match(ix)
        assert found.links == [] and len(found.ambiguous) == 1 and len(found.ambiguous[0][1]) == 2
        v = A.build_view(ix)
        assert api_edges(v) == [] and any(u.kind == "ambiguous" and u.title == "A request fits several routes" for u in v.uncertainties)

    def test_changed_evidence_file_is_not_used(self, repo, tmp_path):
        folder, _ = repo(MONOREPO)
        data = json.loads((folder / BS.EVIDENCE).read_text(encoding="utf-8"))
        for f in data["findings"]["external_http"]:
            f["attributes"]["path"] = "/api/other"
        copy = tmp_path / folder.name
        import shutil
        shutil.copytree(folder, copy)
        (copy / BS.EVIDENCE).write_text(json.dumps(data), encoding="utf-8")
        with pytest.raises(BlueprintVersionError):           # the blueprint no longer matches its evidence: refused, nothing drawn
            A.load_index(copy)
        from architecture.registry import _findings
        assert _findings(copy, A.load_index(folder).bp) == {}    # and the findings reader alone also ignores the changed file
