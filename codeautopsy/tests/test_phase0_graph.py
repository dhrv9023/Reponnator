"""
tests/test_phase0_graph.py — Phase 0 regression tests (graph infrastructure).

Bug being guarded against
-------------------------
``parsing/call_graph_builder.py`` writes ``call_graph.json`` with ``nodes`` (list),
``adjacency`` and ``edges[].caller_qualified/callee_resolved/is_resolved``.  The
graph loaders used to read ``functions`` and ``edges[].caller/callee`` and so built
EMPTY graphs, and the agent tools called ``.get()`` / ``.keys()`` on the ``nodes``
list.  These tests make the *real writer* produce the fixture (writer → file →
reader round trip), so a future change to either side that breaks the contract
fails here instead of silently producing an empty graph.
"""

from __future__ import annotations

import dataclasses
import json
import random
import types
from pathlib import Path

import pytest

from graph import KnowledgeGraph
from graph.call_graph_schema import normalize_call_graph
from graph.code_knowledge_graph import CodeKnowledgeGraph
from parsing import DependencyMap, ParsedFile, ParsedFunction
from parsing.call_graph_builder import build_call_graph


# ---------------------------------------------------------------------------
# Fixture: a tiny repo whose call graph we can compute by hand
# ---------------------------------------------------------------------------
#
#   app.py        main        -> load_config, validate, json_loads, print
#   config.py     load_config -> read_file
#   io_utils.py   read_file
#   service.py    handler     -> load_config, validate
#   a.py / b.py   validate    (same bare name twice => ambiguous, never guessed)
#
# Expected RESOLVED edges (3):   main->load_config, load_config->read_file,
#                                handler->load_config  (bare cross-file names: 'inferred' basis)
# Expected UNRESOLVED (3):       main->validate (ambiguous), main->json_loads
#                                (external), handler->validate (ambiguous)
# `print` is a Python builtin and is skipped by the builder entirely.

def _fn(name: str, path: str, calls: list[str]) -> ParsedFunction:
    """A module-level function.  (Until Phase 1B these had to be methods: the builder could not
    resolve cross-file calls to module-level functions — see test_module_level_function_resolves_across_files.)"""
    return ParsedFunction(name=name, qualified_name=name, file_path=path, start_line=1, end_line=5, calls=calls)


def _file(path: str, *fns: ParsedFunction) -> ParsedFile:
    return ParsedFile(
        file_path=path, language="Python", sha="x", size_bytes=1,
        total_lines=5, functions=list(fns),
    )


@pytest.fixture()
def parsed_files() -> list[ParsedFile]:
    return [
        _file("app.py", _fn("main", "app.py", ["load_config", "validate", "json_loads", "print"])),
        _file("config.py", _fn("load_config", "config.py", ["read_file"])),
        _file("io_utils.py", _fn("read_file", "io_utils.py", [])),
        _file("service.py", _fn("handler", "service.py", ["load_config", "validate"])),
        _file("a.py", _fn("validate", "a.py", [])),
        _file("b.py", _fn("validate", "b.py", [])),
    ]


@pytest.fixture()
def call_graph_dict(parsed_files) -> dict:
    """The dict exactly as parse_orchestrator would json-dump it."""
    dep_map = DependencyMap(repo_owner="o", repo_name="r", edges=[], external_dependencies=[],
                            local_files=[], adjacency={}, reverse_adjacency={})
    cg = build_call_graph(parsed_files, dep_map, "o", "r")
    return json.loads(json.dumps(dataclasses.asdict(cg)))


@pytest.fixture()
def data_dir(tmp_path: Path, call_graph_dict: dict) -> Path:
    parsed = tmp_path / "o__r" / "parsed"
    parsed.mkdir(parents=True)
    (parsed / "call_graph.json").write_text(json.dumps(call_graph_dict), encoding="utf-8")
    return tmp_path


def test_fixture_matches_hand_computed_expectation(call_graph_dict):
    """Guards the fixture itself: if the builder changes, this says so first."""
    g = normalize_call_graph(call_graph_dict)
    assert {(a, b) for a, b, _ in g.edges} == {
        ("main", "load_config"), ("load_config", "read_file"),
        ("handler", "load_config"),
    }
    assert g.unresolved_edges == 3
    assert isinstance(call_graph_dict["nodes"], list)          # the shape that broke the agent


# ---------------------------------------------------------------------------
# normalize_call_graph
# ---------------------------------------------------------------------------

def test_normalize_real_format_counts(call_graph_dict):
    g = normalize_call_graph(call_graph_dict)
    assert len(g.edges) == 3
    assert g.unresolved_edges == 3
    assert set(g.nodes) >= {"main", "load_config", "read_file", "handler"}
    assert g.adjacency["main"] == ["load_config"]
    assert sorted(g.reverse_adjacency["load_config"]) == ["handler", "main"]


def test_unresolved_edge_with_stray_callee_is_not_an_edge():
    data = {"nodes": ["a", "b"], "edges": [
        {"caller_qualified": "a", "callee_resolved": "b", "is_resolved": False},
    ]}
    g = normalize_call_graph(data)
    assert g.edges == [] and g.unresolved_edges == 1


def test_duplicate_call_sites_collapse_to_one_edge():
    e = {"caller_qualified": "a", "callee_resolved": "b", "is_resolved": True}
    g = normalize_call_graph({"nodes": ["a", "b"], "edges": [e, dict(e), dict(e)]})
    assert len(g.edges) == 1


def test_legacy_format_still_supported():
    data = {"functions": [{"qualified_name": "x", "is_entry_point": True}, {"qualified_name": "y"}],
            "edges": [{"caller": "x", "callee": "y"}]}
    g = normalize_call_graph(data)
    assert g.nodes == ["x", "y"] and [(a, b) for a, b, _ in g.edges] == [("x", "y")]
    assert g.node_meta["x"]["is_entry_point"] is True


def test_nodes_as_dict_still_supported():
    g = normalize_call_graph({"nodes": {"a": {"file_path": "a.py"}, "b": {}}, "edges": []})
    assert g.nodes == ["a", "b"] and g.node_meta["a"]["file_path"] == "a.py"


def test_adjacency_fallback_when_edges_missing():
    g = normalize_call_graph({"nodes": ["a", "b"], "adjacency": {"a": ["b"]}})
    assert [(a, b) for a, b, _ in g.edges] == [("a", "b")]


@pytest.mark.parametrize("bad", [None, [], "text", 3, {"nodes": 5, "edges": "x"},
                                 {"edges": [None, 5, {"caller_qualified": None}]}])
def test_malformed_input_yields_empty_graph_not_exception(bad):
    g = normalize_call_graph(bad)
    assert g.edges == []


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_edge_count_equals_independently_computed_unique_pairs(seed):
    """Anti-hardcoding: the expected number is derived from the input, not a constant."""
    rng = random.Random(seed)
    names = [f"f{i}" for i in range(40)]
    pairs = [(rng.choice(names), rng.choice(names)) for _ in range(150)]
    edges = [{"caller_qualified": a, "callee_resolved": b, "is_resolved": True} for a, b in pairs]
    g = normalize_call_graph({"nodes": names, "edges": edges})
    assert len(g.edges) == len(set(pairs))


# ---------------------------------------------------------------------------
# KnowledgeGraph / CodeKnowledgeGraph loaders (the original P0 bug)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("cls", [KnowledgeGraph, CodeKnowledgeGraph])
def test_loader_builds_nonempty_graph_from_real_writer_output(cls, data_dir, call_graph_dict):
    kg = cls("o__r", data_dir=str(data_dir))
    assert kg.node_count == len(set(call_graph_dict["nodes"])) > 0
    assert kg.edge_count == 3                       # resolved edges only
    assert kg.unresolved_edge_count == 3            # reported, not silently dropped


@pytest.mark.parametrize("cls", [KnowledgeGraph, CodeKnowledgeGraph])
def test_loader_relationships_match_the_input(cls, data_dir):
    kg = cls("o__r", data_dir=str(data_dir))
    assert kg.get_callees("main") == ["load_config"]
    assert sorted(kg.get_callers("load_config")) == ["handler", "main"]
    assert kg.get_callees("read_file") == []
    # ambiguous / external targets must not appear as nodes with edges
    assert kg.get_callers("validate") == [] and kg.get_callers("validate") == []
    assert sorted(kg.get_neighbors("load_config", depth=1)) == ["handler", "main", "read_file"]


def test_loader_missing_file_degrades_to_empty_graph(tmp_path):
    kg = KnowledgeGraph("nope__nope", data_dir=str(tmp_path))
    assert kg.node_count == 0 and kg.edge_count == 0


def test_loader_without_networkx_matches_networkx(monkeypatch, data_dir):
    import graph
    with_nx = KnowledgeGraph("o__r", data_dir=str(data_dir))
    monkeypatch.setattr(graph, "_NX_AVAILABLE", False)
    without = KnowledgeGraph("o__r", data_dir=str(data_dir))
    assert without.G is None
    assert (without.node_count, without.edge_count) == (with_nx.node_count, with_nx.edge_count)
    assert without.get_callees("main") == ["load_config"]


def test_real_ingested_repo_graph_is_nonempty_and_matches_file(itsdangerous_repo):
    from parsing.parse_orchestrator import parse_repository

    parse_repository(itsdangerous_repo, force_reparse=True)
    _REAL = itsdangerous_repo / "parsed" / "call_graph.json"
    data = json.loads(_REAL.read_text(encoding="utf-8"))
    expected = {(e["caller_qualified"], e["callee_resolved"]) for e in data["edges"]
                if e["is_resolved"] and e["callee_resolved"]}
    kg = KnowledgeGraph("pallets__itsdangerous", data_dir=str(_REAL.parents[2]))
    assert expected, "fixture repo has no resolved edges?"
    assert kg.edge_count == len(expected)
    assert kg.node_count >= len(data["nodes"])


# ---------------------------------------------------------------------------
# Agent graph tools
# ---------------------------------------------------------------------------

def test_graph_lookup_module_is_not_shadowed_by_function():
    import agent.tools as tools
    import agent.tools.graph_lookup as gl
    assert isinstance(gl, types.ModuleType)
    assert isinstance(tools.graph_lookup, types.ModuleType)   # was a function before the fix
    assert callable(gl.graph_lookup)                          # old import path still works
    assert gl.graph_lookup is gl.lookup_relationships


def test_agent_tools_work_on_list_shaped_nodes(call_graph_dict):
    import agent.tools.graph_lookup as gl
    assert isinstance(call_graph_dict["nodes"], list)
    assert gl.get_node_from_call_graph("main", call_graph_dict) == {"qualified_name": "main"}
    assert gl.get_node_from_call_graph("ghost", call_graph_dict) == {}
    assert set(gl.get_all_functions(call_graph_dict)) == set(call_graph_dict["nodes"])
    assert gl.get_hub_nodes(call_graph_dict, threshold=2) == [("load_config", 2)]
    assert gl.get_hub_nodes(call_graph_dict, threshold=3) == []


def test_lookup_relationships_returns_resolved_neighbours(call_graph_dict):
    import agent.tools.graph_lookup as gl
    out = gl.graph_lookup("load_config", call_graph_dict, "both")
    assert out["calls"] == ["read_file"]
    assert sorted(out["called_by"]) == ["handler", "main"]


def test_agent_tools_still_accept_dict_nodes():
    import agent.tools.graph_lookup as gl
    legacy = {"nodes": {"a": {"file_path": "a.py"}}, "reverse_adjacency": {}}
    assert gl.get_node_from_call_graph("a", legacy) == {"file_path": "a.py"}


# ---------------------------------------------------------------------------
# Former known defect in the WRITER (fixed in Phase 1B; regression test kept)
# ---------------------------------------------------------------------------

# Phase 0 documented this as a strict xfail: call_graph_builder indexed module-level functions twice
# (name == qualified_name), so "exactly one definition" never held and cross-file calls to them stayed
# unresolved.  Phase 1B replaced the index; the test below is the original, unchanged assertion.
def test_module_level_function_resolves_across_files():
    caller = ParsedFunction(name="run", qualified_name="run", file_path="a.py", start_line=1,
                            end_line=2, calls=["helper"])
    callee = ParsedFunction(name="helper", qualified_name="helper", file_path="b.py", start_line=1,
                            end_line=2)
    pfs = [_file("a.py", caller), _file("b.py", callee)]
    dep = DependencyMap(repo_owner="o", repo_name="r", edges=[], external_dependencies=[],
                        local_files=[], adjacency={}, reverse_adjacency={})
    g = normalize_call_graph(json.loads(json.dumps(dataclasses.asdict(build_call_graph(pfs, dep)))))
    assert [(a, b) for a, b, _ in g.edges] == [("run", "helper")]
