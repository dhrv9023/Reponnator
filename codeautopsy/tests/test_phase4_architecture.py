"""
tests/test_phase4_architecture.py — Phase 4: architecture views, their evidence and their API.

(``test_phase4.py`` is an older file about RAG; it has nothing to do with this phase.)
Everything runs on synthetic repositories below ``tmp_path``.  Expected diagrams are in architecture_fixtures.py.
"""

from __future__ import annotations

import ast
import copy
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent.resolve()))

import architecture as A                                                             # noqa: E402
from architecture.errors import ArchitectureError, UnknownItemError, ViewIntegrityError  # noqa: E402
from architecture.integrity import check, require_sound                              # noqa: E402
from architecture.support import Canvas, Index, clean, strength                      # noqa: E402
from blueprint import load_blueprint                                                 # noqa: E402
from blueprint.registry import stable_id                                             # noqa: E402
from parsing.parse_orchestrator import parse_repository                              # noqa: E402
from tests.architecture_fixtures import ASYNC, DEPLOY, GOLDEN_VIEWS, HOSTILE_NAMES, LIBRARY, MESSY, MONOREPO, SHOP, SIMPLE  # noqa: E402
from tests.blueprint_fixtures import COMMIT, SECRETS, make_repo                       # noqa: E402

ROOT = Path(__file__).parent.parent


@pytest.fixture(scope="module")
def repo(tmp_path_factory):
    """``repo(files, **kw)`` -> (folder, index); each repository is analysed once per module."""
    done: dict = {}

    def get(files: dict[str, str], **kw):
        key = (json.dumps(files, sort_keys=True), json.dumps(kw))
        if key not in done:
            folder = make_repo(tmp_path_factory.mktemp("r"), files, **kw)
            assert parse_repository(folder, force_reparse=True).blueprint_summary["status"] != "failed"
            done[key] = folder, A.load_index(folder)
        return done[key]
    return get


def entry_id(ix: Index, label: str) -> str:
    return next(o.id for o in A.build_view(ix, "flow").entries if o.label == label)


def normalize(v: A.View) -> dict:
    """Nodes and arrows with readable names.  Independent of the builders: uses only the finished view."""
    def name(n):
        if n.id.startswith("entry:"):
            return "entry:" + n.label
        if n.id.startswith("infra:"):
            return f"{n.kind} {n.label}" if v.meta.view == "deployment" else f"cfg {n.label}"
        return f"{n.kind} {n.label}" if n.id.startswith(("cfg:", "src:")) else n.id
    names = {n.id: name(n) for n in v.nodes}
    return {"nodes": {names[n.id] for n in v.nodes if not n.is_group}, "groups": {names[n.id] for n in v.nodes if n.is_group}, "edges": {(names[e.source], names[e.target], tuple(e.types), e.resolution) for e in v.edges}}


def node(v: A.View, id: str):
    return next(n for n in v.nodes if n.id == id)


def edge(v: A.View, s: str, t: str):
    return next(e for e in v.edges if (e.source, e.target) == (s, t))


# ===========================================================================
# Expected diagrams
# ===========================================================================

class TestGoldenViews:
    def _view(self, repo, name):
        files, args, _ = GOLDEN_VIEWS[name]
        _, ix = repo(files)
        args = dict(args)
        if "entry" in args:
            args["entry"] = entry_id(ix, args["entry"])
        return ix, A.build_view(ix, **args)

    @pytest.mark.parametrize("name", GOLDEN_VIEWS)
    def test_every_node_and_arrow(self, name, repo):
        _, view = self._view(repo, name)
        got, want = normalize(view), GOLDEN_VIEWS[name][2]
        for key in want:
            assert got[key] == want[key], key

    def test_precision_recall_and_evidence_coverage(self, repo, capsys):
        counts = {"nodes": [0, 0, 0], "edges": [0, 0, 0]}
        states = total = covered = 0
        for name, (_, _, want) in GOLDEN_VIEWS.items():
            _, v = self._view(repo, name)
            got = normalize(v)
            for key, c in counts.items():
                c[0] += len(got[key] & want[key])
                c[1] += len(got[key])
                c[2] += len(want[key])
            states += sum(e[3] == next(w[3] for w in want["edges"] if w[:2] == e[:2]) for e in got["edges"])
            total += len(v.nodes) + len(v.edges)
            covered += sum(bool(x.evidence_ids) for x in [*v.nodes, *v.edges])
        with capsys.disabled():
            print(f"\nviews: nodes P {counts['nodes'][0]}/{counts['nodes'][1]} R {counts['nodes'][0]}/{counts['nodes'][2]}; edges P {counts['edges'][0]}/{counts['edges'][1]} R {counts['edges'][0]}/{counts['edges'][2]}; states {states}/{counts['edges'][1]}; evidence {covered}/{total}")
        assert all(c[0] == c[1] == c[2] for c in counts.values()) and states == counts["edges"][1] and covered == total

    def test_component_view_is_the_default(self, repo):
        assert A.build_view(repo(SHOP)[1]).meta.view == "components"

    def test_nothing_is_called_a_service_because_of_its_folder(self, repo):
        _, ix = repo({"auth/a.py": "def login():\n    return 1\n", "payments/b.py": "def login():\n    return 2\n"})
        v = A.build_view(ix)
        assert {n.kind for n in v.nodes} == {"unknown", "module group"} and v.edges == []          # the equal function name links nothing
        assert any(u.title == "Component type not established" for u in v.uncertainties)

    def test_no_invented_actors(self, repo):
        for files in (SIMPLE, ASYNC, MONOREPO, DEPLOY):
            v = A.build_view(repo(files)[1], "context")
            text = " ".join(f"{n.label} {n.kind} {n.sub}" for n in v.nodes).lower()
            assert not re.search(r"\b(user|customer|browser|admin|client app)\b", text), text

    def test_unused_declared_database_is_mentioned_but_not_drawn(self, repo):
        v = A.build_view(repo(SIMPLE)[1])
        assert [n.label for n in v.nodes if n.category == "data"] == ["SQLite"] and any("psycopg2 (declared)" in o for o in v.meta.omitted)


# ===========================================================================
# Aggregation and expansion
# ===========================================================================

class TestComponents:
    def test_expansion_moves_the_ends_and_keeps_all_evidence(self, repo):
        _, ix = repo(SHOP)
        closed, opened = A.build_view(ix), A.build_view(ix, expanded=["cmp:shop/orders", "cmp:shop/api"])
        before = edge(closed, "cmp:shop/api", "cmp:shop/orders")
        after = edge(opened, "file:shop/api/app.py", "file:shop/orders/service.py")
        assert (before.evidence_ids, before.relationship_ids, before.parts) == (after.evidence_ids, after.relationship_ids, after.parts)
        assert node(opened, "file:shop/orders/store.py").parent == "cmp:shop/orders" and node(opened, "cmp:shop/orders").is_group

    def test_collapsing_everything_leaves_one_box_and_its_systems(self, repo):
        v = A.build_view(repo(MONOREPO)[1], expanded=["cmp:."])
        assert {n.id for n in v.nodes if n.parent == "cmp:."} == {"cmp:frontend", "cmp:backend"}

    def test_parts_keep_types_and_states_apart(self, repo):
        files = {"a/x.py": "from b.y import T, f\n\ndef go():\n    t = T()\n    t.run()\n    f()\n", "b/y.py": "class T:\n    def run(self):\n        return 1\n\ndef f():\n    return 2\n"}
        e = edge(A.build_view(repo(files)[1]), "cmp:a", "cmp:b")
        assert e.resolution == "mixed"
        assert {(p.type, p.resolution, p.count) for p in e.parts} == {("imports", "established", 1), ("calls", "established", 2), ("calls", "inferred", 1)}
        assert all(p.meaning and p.meaning != p.rule for p in e.parts)

    def test_many_inferred_facts_stay_inferred(self, repo):
        cv = Canvas(repo(SHOP)[1])
        ids = list(cv.ix.bp.evidence)[:10]
        for i in ids:
            cv.connect("a", "b", "calls", "inferred", "call_inferred", 0.6, [i])
        from architecture.support import base_meta
        e = cv.finish(base_meta(cv.ix, "components", "", "")).edges[0]
        assert (e.resolution, e.evidence_total, e.strength, e.confidence) == ("inferred", 10, "Supported inference", 0.6)

    def test_ambiguous_references_cannot_be_drawn(self, repo):
        cv = Canvas(repo(SHOP)[1])
        for state in ("ambiguous", "unresolved"):
            with pytest.raises(ArchitectureError):
                cv.connect("a", "b", "calls", state, "call_ambiguous", 0.3, [])

    def test_ambiguous_import_and_call_are_listed_with_candidates(self, repo):
        v = A.build_view(repo(MESSY)[1])
        listed = {u.title: {c.label for c in u.candidates} for u in v.uncertainties if u.kind == "ambiguous"}
        assert listed == {"An import fits several files": {"one/helpers.py", "two/helpers.py"}, "A call fits several definitions": {"one/helpers.py::load", "two/helpers.py::load"}}
        assert not [e for e in v.edges if e.target in ("cmp:one", "cmp:two")]

    def test_large_component_shows_a_rest_node_and_loses_no_dependency(self, repo):
        files = {"big/__init__.py": "X = 1\n", **{f"big/m{i:02}.py": f"from big import hub\n\ndef f{i}():\n    return hub.go()\n" for i in range(60)}, "big/hub.py": "def go():\n    return 1\n"}
        v = A.build_view(repo(files)[1], expanded=["cmp:big"])
        files_shown = [n for n in v.nodes if n.id.startswith("file:")]
        rest = node(v, "more:cmp:big")
        assert len(files_shown) == 40 and len(rest.contains) == 22 and any("22 files" in o for o in v.meta.omitted)
        into_hub = [e for e in v.edges if e.target == "file:big/hub.py"]
        assert sum(p.count for e in into_hub for p in e.parts if p.type == "imports") == 60

    def test_many_systems_share_a_node_until_opened(self, repo):
        files = {"c.py": "import requests\n\n" + "".join(f"def f{i}():\n    return requests.get('https://api{i}.example.com/x')\n\n" for i in range(70))}
        _, ix = repo(files)
        closed = A.build_view(ix, "context")
        group = node(closed, "all:external")
        assert group.expandable and len(group.contains) == 70 and edge(closed, "prj:.", "all:external").relationships_total == 70
        opened = A.build_view(ix, "context", expanded=["all:external"])
        assert node(opened, "all:external").is_group and len([n for n in opened.nodes if n.parent == "all:external"]) == 61
        assert len(node(opened, "rest:external").contains) == 10
        assert sum(e.relationships_total for e in opened.edges if e.source == "prj:.") == 70          # every link is still there

    def test_go_package_imports(self, repo):
        files = {"go.mod": "module example.com/s\n\ngo 1.22\n", "cmd/main.go": 'package main\n\nimport "example.com/s/store"\n\nfunc main() { store.Open() }\n', "store/store.go": "package store\n\nfunc Open() {}\n"}
        e = edge(A.build_view(repo(files)[1]), "cmp:cmd", "cmp:store")
        assert e.types == ["calls", "depends_on"] and e.resolution == "mixed"

    def test_unknown_expansion_ids_are_ignored(self, repo):
        v = A.build_view(repo(SHOP)[1], expanded=["cmp:nope", "<script>", "cmp:shop/api"])
        assert v.expanded == ["cmp:.", "cmp:shop/api"]


# ===========================================================================
# Flow
# ===========================================================================

class TestFlow:
    def test_hidden_calls_are_counted_and_can_be_opened(self, repo):
        _, ix = repo(SHOP)
        e, s = entry_id(ix, "POST /orders"), "sym:shop/orders/service.py::place_order"
        v = A.build_view(ix, "flow", entry=e)
        n = node(v, s)
        assert n.attributes["hidden"] == 1 and n.contains == ["shop/orders/service.py::validate"] and n.expandable
        assert any("1 more reachable function" in o for o in v.meta.omitted)
        opened = A.build_view(ix, "flow", entry=e, expanded=[s])
        assert edge(opened, s, "sym:shop/orders/service.py::validate").line == 8 and node(opened, s).attributes["hidden"] == 0

    def test_branches_are_all_shown_with_their_lines(self, repo):
        _, ix = repo(SHOP)
        v = A.build_view(ix, "flow", entry=entry_id(ix, "POST /orders"))
        source = SHOP["shop/orders/service.py"].replace("\n        ", "\n").lstrip("\n").split("\n")
        out = {e.target.split("::")[-1]: e.line for e in v.edges if e.source.endswith("place_order")}
        assert set(out) == {"Store.__init__", "Store.save", "charge"}
        assert "Store()" in source[out["Store.__init__"] - 1] and "store.save(" in source[out["Store.save"] - 1] and "charge(" in source[out["charge"] - 1]

    def test_dead_end_is_explained(self, repo):
        _, ix = repo(SHOP)
        v = A.build_view(ix, "flow", entry=entry_id(ix, "POST /orders"))
        u = next(u for u in v.uncertainties if "body.audit.track()" in u.detail)
        assert u.node == "sym:shop/orders/service.py::place_order" and "type of the object" in u.detail
        assert "body.audit.track(" in SHOP["shop/orders/service.py"].lstrip("\n").split("\n")[u.sources[0].start_line - 1]
        assert not any("track" in n.id for n in v.nodes)
        # conn.execute() is unresolved for the call graph, but known as a database operation: it is drawn, so it is no dead end
        assert not any("conn.execute" in u.detail for u in v.uncertainties)

    def test_never_claims_to_be_a_trace(self, repo):
        s = A.build_view(repo(SHOP)[1], "flow").meta.statement
        assert s.startswith("Static reconstruction based on source-code evidence.") and "not an observed execution" in s

    def test_default_entry_reaches_the_most_systems(self, repo):
        v = A.build_view(repo(SHOP)[1], "flow")
        assert next(o.label for o in v.entries if o.id == v.entry) == "POST /orders"
        assert {o.label: o.reaches for o in v.entries if o.type == "http_route"} == {"POST /orders": 2, "GET /orders": 1}

    def test_queue_connects_producer_and_worker_as_inferred(self, repo):
        files = {"p.py": "from kafka import KafkaProducer\n\np = KafkaProducer()\n\ndef send():\n    p.send('orders', b'x')\n", "cli.py": "import argparse\nfrom p import send\n\ndef main():\n    argparse.ArgumentParser().parse_args()\n    send()\n\nif __name__ == '__main__':\n    main()\n",
                 "c.py": "from kafka import KafkaConsumer\n\ndef work():\n    for m in KafkaConsumer('orders'):\n        handle(m)\n\ndef handle(m):\n    return m\n"}
        _, ix = repo(files)
        v = A.build_view(ix, "flow", entry=entry_id(ix, "cli.py"))
        e = edge(v, "chan:Kafka:orders", "sym:c.py::work")
        assert (e.types, e.resolution) == (["delivers_to"], "inferred") and "same literal channel name" in e.parts[0].meaning
        assert edge(v, "sym:p.py::send", "chan:Kafka:orders").resolution == "established"

    def test_task_queue(self, repo):
        _, ix = repo({**ASYNC, "run.py": "import argparse\nfrom web.api import request_report\n\ndef main():\n    argparse.ArgumentParser()\n    request_report(1)\n\nif __name__ == '__main__':\n    main()\n"})
        v = A.build_view(ix, "flow", entry=entry_id(ix, "run.py"))
        assert edge(v, "sym:web/api.py::request_report", "sym:worker/tasks.py::build_report").types == ["enqueues"]
        assert edge(v, "sym:worker/tasks.py::build_report", "db:.:SQLAlchemy").types == ["writes_to"]

    def test_ambiguous_call_stops_the_path(self, repo):
        _, ix = repo({**MESSY, "run.py": MESSY["run.py"] + "\n        if __name__ == '__main__':\n            main()\n"})
        v = A.build_view(ix, "flow", entry=entry_id(ix, "run.py"))
        assert [len(u.candidates) for u in v.uncertainties if u.kind == "ambiguous"] == [2]
        assert not [n for n in v.nodes if "helpers.py" in n.id]

    def test_module_level_entry_says_what_is_missing(self, repo):
        _, ix = repo(SHOP)
        v = A.build_view(ix, "flow", entry=next(o.id for o in A.build_view(ix, "flow").entries if o.type == "application_init"))
        assert [u.title for u in v.uncertainties] == ["Code outside functions"] and node(v, "file:shop/api/app.py")

    def test_candidate_entry_is_marked(self, repo):
        v = A.build_view(repo(MESSY)[1], "flow")
        assert any("only a candidate" in w for w in v.meta.warnings)

    def test_no_entry_point(self, repo):
        v = A.build_view(repo(LIBRARY)[1], "flow")
        assert v.nodes == [] and v.entry is None and "No entry point" in v.meta.warnings[0]

    def test_recursion_and_limit(self, repo):
        chain = "".join(f"def f{i}():\n    f{i + 1}()\n    f{i}()\n\n" for i in range(80))
        files = {"m.py": f"import sqlite3\n\n{chain}def f80():\n    sqlite3.connect('x').execute('SELECT * FROM t')\n\nif __name__ == '__main__':\n    f0()\n"}
        v = A.build_view(repo(files)[1], "flow")
        assert sum(n.category == "symbol" for n in v.nodes) == 45 and any("limit of 45" in o for o in v.meta.omitted)


# ===========================================================================
# Deployment
# ===========================================================================

class TestDeployment:
    def test_everything_is_configuration(self, repo):
        _, ix = repo(DEPLOY)
        for layer in ("runtime", "automation"):
            v = A.build_view(ix, "deployment", layer=layer)
            assert "not evidence that anything is deployed or running" in v.meta.statement
            for n in v.nodes:
                if n.id.startswith("infra:"):
                    assert ("Status", "configured; whether it runs is not known") in [(f.label, f.value) for f in n.facts]

    def test_layers_are_separate(self, repo):
        _, ix = repo(DEPLOY)
        assert A.build_view(ix, "deployment").layers == ["runtime", "automation"]
        assert {n.layer for n in A.build_view(ix, "deployment", layer="automation").nodes} == {"automation"}

    def test_missing_dependency_is_listed_not_drawn(self, repo):
        v = A.build_view(repo(DEPLOY)[1], "deployment")
        assert ["ghost" in u.detail for u in v.uncertainties] == [True] and not any("ghost" in n.label for n in v.nodes)

    def test_details(self, repo):
        v = A.build_view(repo(DEPLOY)[1], "deployment")
        facts = {f.label: f.value for n in v.nodes if n.label == "web" and n.kind == "Compose service" for f in n.facts}
        assert facts["Ports"] == "80:80" and facts["Build context"] == "." and facts["Networks"] == "front"

    def test_repository_without_configuration(self, repo):
        v = A.build_view(repo(SHOP)[1], "deployment")
        assert v.nodes == [] and v.layers == [] and v.meta.warnings


# ===========================================================================
# Integrity
# ===========================================================================

ALL = [SHOP, SIMPLE, ASYNC, MONOREPO, LIBRARY, MESSY, DEPLOY]


def every_view(ix: Index):
    yield A.build_view(ix)
    yield A.build_view(ix, expanded=[*ix.components, *(f"own:{c}" for c in ix.components)])
    yield A.build_view(ix, "context")
    for layer in ("runtime", "automation"):
        yield A.build_view(ix, "deployment", layer=layer)
    flow = A.build_view(ix, "flow")
    yield flow
    for o in flow.entries:
        yield A.build_view(ix, "flow", entry=o.id, expanded=[f"sym:{s}" for s in ix.symbols])


class TestIntegrity:
    @pytest.mark.parametrize("files", ALL, ids=["shop", "simple", "async", "monorepo", "library", "messy", "deploy"])
    def test_all_views_in_all_states(self, files, repo):
        """Assertions written against the stored JSON, not against architecture.integrity."""
        folder, ix = repo(files)
        bp = json.loads((folder / "parsed/repo_blueprint.json").read_text(encoding="utf-8"))
        rel = {r["id"]: r for r in bp["relationships"]}
        symbols = {s["id"] for s in bp["symbols"]}
        for v in every_view(ix):
            ids = [n.id for n in v.nodes]
            assert len(ids) == len(set(ids)) and len({e.id for e in v.edges}) == len(v.edges)
            for x in [*v.nodes, *v.edges]:
                assert x.evidence_ids and set(x.evidence_ids) <= set(bp["evidence"])
            for n in v.nodes:
                assert {s.id for s in n.symbols} <= symbols
            for e in v.edges:
                assert {e.source, e.target} <= set(ids)
                states = {rel[i]["resolution"] for i in e.relationship_ids}
                assert states <= {"established", "inferred"} and not (e.resolution == "established" and "inferred" in states)
                assert set(e.evidence_ids) >= {i for r in e.relationship_ids for i in rel[r]["evidence_ids"] if v.meta.view != "components" or "depends_on" not in e.types}
            assert check(v, ix.bp) == []

    @pytest.mark.parametrize("change,message", [
        (lambda v: v.edges[0].evidence_ids.append("ev_0000000000000000"), "does not exist"),
        (lambda v: v.nodes[0].evidence_ids.clear(), "no evidence"),
        (lambda v: setattr(v.edges[0], "target", "cmp:ghost"), "not visible"),
        (lambda v: v.nodes.append(v.nodes[0]), "duplicate node"),
        (lambda v: v.edges.append(v.edges[0]), "duplicate edge"),
        (lambda v: setattr(v.edges[0], "resolution", "inferred"), "does not follow"),
        (lambda v: v.edges[0].relationship_ids.append("br_0000000000000000"), "does not exist"),
        (lambda v: setattr(v.nodes[0].sources[0], "url", "https://github.com/acme/shop/blob/main/x.py"), "verified commit"),
        (lambda v: setattr(v.nodes[0].sources[0], "url", "https://evil.example/x"), "verified commit"),
        (lambda v: setattr(v.nodes[0].sources[0], "file", "ghost.py"), "not part of the snapshot"),
        (lambda v: setattr(v.nodes[0].symbols[0], "id", "ghost"), "symbol ghost"),
        (lambda v: setattr(next(n for n in v.nodes if n.parent), "parent", "db:.:sqlite3"), "not a visible group"),
        (lambda v: setattr(v.meta.snapshot, "commit_sha", "f" * 40), "misreported"),
    ])
    def test_damaged_views_are_refused(self, change, message, repo):
        _, ix = repo(SHOP)
        v = copy.deepcopy(A.build_view(ix))
        change(v)
        with pytest.raises(ViewIntegrityError) as err:
            require_sound(v, ix.bp)
        assert any(message in i for i in err.value.issues), err.value.issues

    def test_edge_from_an_inferred_relationship_cannot_hide_it(self, repo):
        _, ix = repo(SHOP)
        v = copy.deepcopy(A.build_view(ix, "flow", entry=entry_id(ix, "POST /orders")))
        e = next(e for e in v.edges if e.resolution == "inferred")
        e.resolution = e.parts[0].resolution = "established"
        assert any("hides that" in i for i in check(v, ix.bp))

    def test_equal_names_in_two_languages_give_no_arrow(self, repo):
        """The known false positives of call_graph.json must not reach a diagram."""
        folder, ix = repo({"web/a.ts": "export function load() {\n  console.warn('x');\n  return refresh();\n}\n", "srv/b.py": "class Ctx:\n    def warn(self, m):\n        return m\n\ndef refresh():\n    return 1\n"})
        raw = json.loads((folder / "parsed/call_graph.json").read_text(encoding="utf-8"))
        assert any(e["is_resolved"] and e["caller_file"].startswith("web/") and e["callee_symbol"].startswith("srv/") for e in raw["edges"])
        assert all(v.edges == [] for v in every_view(ix))

    def test_builders_read_nothing_but_the_blueprint(self):
        """No raw call graph, no model, no network, no file access in the view builders."""
        banned = {"graph", "diagram", "story", "rag", "agent", "requests", "httpx", "subprocess", "socket", "pathlib", "os"}
        for name in ("component_view", "context_view", "flow_view", "deployment_view", "support", "integrity"):
            for n in ast.walk(ast.parse((ROOT / "architecture" / f"{name}.py").read_text(encoding="utf-8"))):
                mods = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module or ""] if isinstance(n, ast.ImportFrom) else []
                assert not {m.split(".")[0] for m in mods} & banned, name
                assert not (isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "open"), name


# ===========================================================================
# Determinism and cache
# ===========================================================================

class TestDeterminism:
    def test_file_order_and_process_do_not_matter(self, tmp_path):
        code = ("import sys, warnings, logging; warnings.simplefilter('ignore'); logging.disable(50); from pathlib import Path; import hashlib; import architecture as A; from parsing.parse_orchestrator import parse_repository\n"
                "p = Path(sys.argv[1]); parse_repository(p, True); ix = A.load_index(p); flow = A.build_view(ix, 'flow')\n"
                "print(hashlib.sha256(''.join(A.trimmed(ix, v).model_dump_json() for v in [A.build_view(ix), A.build_view(ix, expanded=list(ix.components)), A.build_view(ix, 'context'), flow, A.build_view(ix, 'deployment')]).encode()).hexdigest())")
        seen = set()
        for i, seed in enumerate(("1", "2", "99")):
            files = {**SHOP, **DEPLOY}
            folder = make_repo(tmp_path / str(i), dict(reversed(files.items())) if i % 2 else files)
            seen.add(subprocess.run([sys.executable, "-c", code, str(folder)], cwd=ROOT, env={**os.environ, "PYTHONHASHSEED": seed}, capture_output=True, text=True, check=True).stdout.split()[-1])
        assert len(seen) == 1

    def test_edge_ids_are_stable(self, repo):
        e = edge(A.build_view(repo(SHOP)[1]), "cmp:shop/api", "cmp:shop/orders")
        assert e.id == stable_id("edge", "cmp:shop/api", "cmp:shop/orders")

    def test_cache_follows_the_repository(self, tmp_path):
        folder = make_repo(tmp_path, SHOP)
        parse_repository(folder, True)
        first = A.load_index(folder)
        assert A.load_index(folder) is first and A.build_view(first) is A.build_view(first)
        (folder / "files/shop/billing/client.py").write_text("def charge(body):\n    return body\n", encoding="utf-8")
        parse_repository(folder, True)
        second = A.load_index(folder)
        assert second is not first and not [n for n in A.build_view(second).nodes if n.category == "external"]

    def test_nothing_is_written_to_the_repository(self, repo):
        folder, ix = repo(SHOP)
        before = {p: p.stat().st_mtime_ns for p in folder.rglob("*")}
        A.clear_cache()
        list(every_view(A.load_index(folder)))
        assert {p: p.stat().st_mtime_ns for p in folder.rglob("*")} == before


# ===========================================================================
# Source links, labels, secrets
# ===========================================================================

class TestSources:
    def test_pinned_links_name_the_commit_and_the_lines(self, repo):
        _, ix = repo(SHOP)
        v = A.trimmed(ix, A.build_view(ix, "flow", entry=entry_id(ix, "POST /orders")))
        e = edge(v, "sym:shop/orders/service.py::place_order", "sym:shop/billing/client.py::charge")
        assert v.evidence[e.evidence_ids[0]].source.url == f"https://github.com/acme/shop/blob/{COMMIT}/shop/orders/service.py#L{e.line}"
        assert v.meta.snapshot.commit_sha == COMMIT and v.meta.snapshot.warning is None

    def test_legacy_snapshot_has_a_warning_and_no_links(self, repo):
        _, ix = repo(SHOP, pinned=False)
        for v in every_view(ix):
            t = A.trimmed(ix, v)
            assert "Ingest the repository again" in t.meta.snapshot.warning and t.meta.snapshot.commit_sha is None and '"url":"https://github.com/acme/shop/blob' not in t.model_dump_json()

    def test_unusual_paths_are_quoted_and_foreign_urls_are_not_linked(self, repo):
        _, ix = repo({"a b#c/x?.py".replace("?", "q"): "def f():\n    return 1\n"})
        url = ix.link("a b#c/xq.py", 1, 2).url
        assert url.endswith("/a%20b%23c/xq.py#L1-L2") and unquote(url.split(COMMIT + "/")[1].split("#")[0]) == "a b#c/xq.py"
        odd = copy.deepcopy(ix.bp)
        odd.snapshot.url = "javascript:alert(1)//github.com/a/b"
        assert Index(odd).link("a b#c/xq.py").url is None

    def test_excerpt_is_limited_to_cited_lines_and_redacted(self, repo):
        folder, ix = repo({"c.py": f"import requests\n\nTOKEN = '{SECRETS[3]}'\n\ndef go():\n    return requests.get('https://u:pw_pg_4432@api.example.com/x')\n" + "# far away\n" * 50})
        ev = next(i for i, e in ix.bp.evidence.items() if e.file == "c.py" and e.start_line == 6)
        x = A.source_excerpt(ix, folder, ev)
        text = "\n".join(x["lines"])
        assert x["first_line"] == 3 and "requests.get(" in text and SECRETS[3] not in text and "pw_pg_4432" not in text and len(x["lines"]) == 7
        with pytest.raises(UnknownItemError):
            A.source_excerpt(ix, folder, "ev_0000000000000000")

    def test_excerpt_cannot_leave_the_repository(self, repo, tmp_path):
        folder, ix = repo(SHOP)
        (tmp_path / "secret.txt").write_text("outside", encoding="utf-8")
        bp = copy.deepcopy(ix.bp)
        i = next(iter(bp.evidence))
        evil = os.path.relpath(tmp_path / "secret.txt", folder / "files").replace("\\", "/")
        bp.evidence[i].file = evil
        fake = Index(bp)
        fake.files[evil] = next(iter(ix.files.values()))
        with pytest.raises(UnknownItemError):
            A.source_excerpt(fake, folder, i)


class TestLabels:
    @pytest.mark.parametrize("name", HOSTILE_NAMES, ids=range(len(HOSTILE_NAMES)))
    def test_clean(self, name):
        out = clean(name)
        assert len(out) <= 160 and not re.search(r"[\x00-\x1f\u202a-\u202e\u2066-\u2069]", out)
        if len(name) < 100 and "\n" not in name and "\u202e" not in name:
            assert out == name                          # visible characters are not altered: escaping belongs to the renderer

    def test_hostile_text_reaches_the_view_as_plain_text(self, repo):
        compose = "services:\n" + "".join(f"  {json.dumps(n)}:\n    image: {json.dumps('x/' + n[:80])}\n" for n in HOSTILE_NAMES[:-1])      # the longest one is no valid YAML key
        workflow = f"name: {json.dumps(HOSTILE_NAMES[1] + HOSTILE_NAMES[-1])}\non: [push]\njobs:\n  a:\n    runs-on: {json.dumps(HOSTILE_NAMES[2])}\n    steps: [{{run: pytest}}]\n"
        queue = "from celery import Celery\n\napp = Celery('x', broker='redis://h')\n\n@app.task(queue='\"]; click A \"javascript:alert(1)')\ndef t():\n    return 1\n"
        _, ix = repo({"docker-compose.yml": compose, ".github/workflows/x.yml": workflow, "w.py": queue})
        v = A.build_view(ix, "deployment", layer="runtime")
        labels = {n.label for n in v.nodes}
        assert "<script>alert(1)</script>" in labels and "end subgraph x" in labels and max(map(len, labels)) <= 160
        assert "<script>" in A.build_view(ix, "deployment", layer="automation").nodes[0].label
        assert any('javascript:alert(1)' in n.label for n in A.build_view(ix, "context").nodes)
        json.loads(A.trimmed(ix, v).model_dump_json())

    def test_strength_is_words_not_percent(self):
        assert [strength(0.95), strength(0.6), strength(0.3), strength(0.95, "inferred")] == ["Strong source evidence", "Partial source evidence", "Weak evidence", "Supported inference"]

    def test_no_planted_secret_in_any_view(self, repo):
        _, ix = repo(ASYNC)
        for v in every_view(ix):
            text = A.trimmed(ix, v).model_dump_json()
            assert not [s for s in SECRETS if s in text]


# ===========================================================================
# Search
# ===========================================================================

class TestSearch:
    def test_explanations_use_names_not_ids(self, repo):
        for files in ALL:
            for v in every_view(repo(files)[1]):
                assert not [u.detail for u in v.uncertainties if re.search(r"\b(svc|chan|cmp|db|ep|infra)[:_]", u.detail)]

    def test_hits_can_be_shown(self, repo):
        """Following a hit's instructions must make its node visible."""
        _, ix = repo({**SHOP, **DEPLOY})
        for q in ("orders", "Store", "place_order", "sqlite", "api.pay", "post /orders", "service.py"):
            hits = A.search(ix, q)
            assert hits, q
            for h in hits:
                v = A.build_view(ix, h["view"], expanded=h["expanded"] or None, entry=h.get("entry"))
                assert h["node"] in {n.id for n in v.nodes}, h

    def test_best_hit_first(self, repo):
        _, ix = repo(SHOP)
        assert A.search(ix, "orders")[0]["node"] == "cmp:shop/orders" and A.search(ix, "Store")[0]["symbol"] == "shop/orders/store.py::Store"
        assert A.search(ix, "   ") == [] and A.search(ix, "no such thing") == []


# ===========================================================================
# API
# ===========================================================================

class TestApi:
    @pytest.fixture
    def api(self, tmp_path, monkeypatch):
        from fastapi.testclient import TestClient
        from api.main import app
        from api.routers import architecture as router
        data = tmp_path / "data"
        data.mkdir()
        parse_repository(make_repo(data, SHOP), True)
        (tmp_path / "outside__x").mkdir()
        (tmp_path / "outside__x/manifest.json").write_text("{}", encoding="utf-8")
        monkeypatch.setattr(router, "DATA_DIR", data)
        A.clear_cache()
        return TestClient(app, raise_server_exceptions=False), data

    def test_views(self, api):
        client, _ = api
        r = client.get("/api/architecture/acme__shop")
        body = r.json()
        assert r.status_code == 200 and body["meta"]["view"] == "components" and body["meta"]["snapshot"]["commit_sha"] == COMMIT
        assert {i for x in body["nodes"] + body["edges"] for i in x["evidence_ids"]} <= set(body["evidence"])
        for view in ("context", "flow", "deployment"):
            assert client.get("/api/architecture/acme__shop", params={"view": view}).json()["meta"]["view"] == view
        opened = client.get("/api/architecture/acme__shop", params={"expanded": ["cmp:.", "cmp:shop/orders"]}).json()
        assert "file:shop/orders/store.py" in {n["id"] for n in opened["nodes"]}

    def test_evidence_pages_cover_everything(self, api):
        client, data = api
        view = client.get("/api/architecture/acme__shop", params={"view": "context"}).json()
        n = next(n for n in view["nodes"] if n["evidence_total"] > 2)
        ids, total = [], None
        while total is None or len(ids) < total:
            page = client.get("/api/architecture/acme__shop/evidence", params={"view": "context", "item": n["id"], "offset": len(ids), "limit": 2}).json()
            total = page["total"]
            ids += [e["id"] for e in page["evidence"]]
        assert total == n["evidence_total"] == len(set(ids))

    def test_source_and_search(self, api):
        client, _ = api
        ev = next(iter(client.get("/api/architecture/acme__shop").json()["evidence"]))
        assert client.get("/api/architecture/acme__shop/source", params={"evidence": ev}).json()["lines"]
        assert client.get("/api/architecture/acme__shop/search", params={"q": "store"}).json()["hits"]

    @pytest.mark.parametrize("path,params,status", [
        ("acme__shop", {"view": "story"}, 422), ("acme__shop", {"view": "flow", "entry": "ep_nope"}, 404), ("acme__shop/evidence", {"item": "nope"}, 404), ("acme__shop/source", {"evidence": "../../etc/passwd"}, 422),
        ("acme__shop/source", {"evidence": "ev_0000000000000000"}, 404), ("acme__nothing", {}, 404), ("..%2Foutside__x", {}, 404), ("outside__x", {}, 404), ("acme__..", {}, 404), ("a..b", {}, 404), ("acme__shop/search", {"q": ""}, 422),
    ])
    def test_bad_requests(self, api, path, params, status):
        r = api[0].get(f"/api/architecture/{path}", params=params)
        assert r.status_code == status, r.text

    @pytest.mark.parametrize("damage", ["missing", "old schema", "stale", "broken"])
    def test_unusable_blueprint_is_an_actionable_error_not_a_fallback(self, api, damage):
        client, data = api
        p = data / "acme__shop/parsed/repo_blueprint.json"
        if damage == "missing":
            p.unlink()
        elif damage == "old schema":
            p.write_text(json.dumps({**json.loads(p.read_text(encoding="utf-8")), "schema_version": 1}), encoding="utf-8")
        elif damage == "stale":
            (data / "acme__shop/parsed/entry_points.json").write_text("[]", encoding="utf-8")
        else:
            p.write_text("{", encoding="utf-8")
        r = client.get("/api/architecture/acme__shop")
        assert r.status_code == 409 and "parse step again" in r.json()["message"] and str(data) not in r.text
        assert not p.exists() or damage != "missing"

    def test_old_diagram_endpoint_still_exists(self, api):
        paths = {r.path for r in api[0].app.routes}
        assert {"/api/diagram/{repo_key}", "/api/diagram", "/api/architecture/{repo_key}"} <= paths

    def test_stored_blueprint_stays_loadable(self, api):
        assert load_blueprint(api[1] / "acme__shop").schema_version == 2
