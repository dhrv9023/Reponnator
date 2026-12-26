"""
tests/test_phase1a_metrics.py — Phase 1A: measurement and evaluation baseline.

Two groups:

1. Call-resolution metrics (``parsing/resolution_metrics.py``) — numbers are
   computed BY HAND from small fixtures and compared with what the code reports.
2. Evaluator honesty (``eval/rag_evaluator.py``) — tests proving that missing or
   wrong ground truth cannot produce a good-looking score.
"""

from __future__ import annotations

import copy
import dataclasses
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from eval.rag_evaluator import RAGEvaluator, EvalReport, find_golden_problems, resolve_golden_chunk_ids
from parsing import DependencyMap, ParsedFile, ParsedFunction, ParsedImport
from parsing.call_graph_builder import build_call_graph
from parsing.parse_orchestrator import _dict_to_manifest, parse_repository
from parsing.resolution_metrics import (
    REASONS, classify_unresolved, compute_resolution_metrics, validate_resolution_metrics,
)

EMPTY_DEP = DependencyMap(repo_owner="o", repo_name="r", edges=[], external_dependencies=[],
                          local_files=[], adjacency={}, reverse_adjacency={})


def method(qualified: str, path: str, calls: list[str]) -> ParsedFunction:
    cls, name = qualified.split(".")
    return ParsedFunction(name=name, qualified_name=qualified, file_path=path, start_line=1,
                          end_line=3, calls=calls, parent_class=cls, is_method=True)


def func(name: str, path: str, calls: list[str]) -> ParsedFunction:
    return ParsedFunction(name=name, qualified_name=name, file_path=path, start_line=1,
                          end_line=3, calls=calls)


def pfile(path: str, fns: list[ParsedFunction], imports=()) -> ParsedFile:
    return ParsedFile(file_path=path, language="Python", sha="s", size_bytes=1, total_lines=3,
                      functions=fns, imports=list(imports))


# ---------------------------------------------------------------------------
# Hand-computed fixture covering every reason  (real Python source, real parser)
# ---------------------------------------------------------------------------
#  x.py :  def main():
#              print("x")            -> builtin, skipped (not an edge)
#              step()                -> same-module def                     RESOLVED  (established)
#              twice()               -> defined in a.py AND b.py, no import  AMBIGUOUS ambiguous_name
#              orjson_loads()        -> `from orjson import orjson_loads`    UNRESOLVED external_import
#              mystery()             -> defined nowhere                       UNRESOLVED no_definition_in_repo
#              lone()                -> the only def in the repo, no import   RESOLVED  (inferred)
#              obj.run()             -> receiver of unknown type              UNRESOLVED receiver_type_unknown
#          def step(): pass
#  a.py / b.py : def twice(): pass      y.py : def lone(): pass
#
#  extracted = 7 (print, step, twice, orjson_loads, mystery, lone, obj.run)   skipped = 1 (print)
#  considered = 6      resolved = 2 (step, lone)      unresolved = 4 (1 ambiguous + 3 not)
#  rate = 2/6 = 0.3333
def _src(*lines: str) -> str:
    return chr(10).join(lines) + chr(10)


FIXTURE_SOURCES = {
    "x.py": _src(
        "from orjson import orjson_loads",
        "def main():",
        "    print('x')",
        "    step()",
        "    twice()",
        "    orjson_loads()",
        "    mystery()",
        "    lone()",
        "    obj.run()",
        "def step():",
        "    pass",
    ),
    "a.py": _src("def twice():", "    pass"),
    "b.py": _src("def twice():", "    pass"),
    "y.py": _src("def lone():", "    pass"),
}


@pytest.fixture()
def fixture_files() -> list[ParsedFile]:
    from parsing.languages.python_parser import PythonParser
    parser = PythonParser()
    return [parser.parse_file(path, src) for path, src in FIXTURE_SOURCES.items()]


@pytest.fixture()
def metrics(fixture_files):
    return compute_resolution_metrics(fixture_files, build_call_graph(fixture_files, EMPTY_DEP))


def test_counts_match_hand_computation(metrics):
    assert metrics["total_calls_extracted"] == 7
    assert metrics["builtin_calls_skipped"] == 1
    assert metrics["call_edges_considered"] == 6
    assert metrics["resolved"] == 2
    assert metrics["unresolved"] == 4
    assert metrics["resolution_rate"] == pytest.approx(2 / 6, abs=1e-3)
    assert metrics["status_counts"] == {"resolved": 2, "ambiguous": 1, "unresolved": 3}
    assert metrics["resolved_by_basis"] == {"established": 1, "inferred": 1, "legacy": 0}


def test_each_unresolved_reason_is_attributed_correctly(metrics):
    reasons = metrics["unresolved_by_reason"]
    assert {k: v for k, v in reasons.items() if v} == {
        "ambiguous_name": 1, "external_import": 1, "no_definition_in_repo": 1, "receiver_type_unknown": 1,
    }
    assert set(reasons) == set(REASONS)


def test_metrics_are_internally_consistent(metrics):
    assert metrics["consistent"] is True and metrics["problems"] == []


def test_resolved_matches_the_graph_file_independently(fixture_files, metrics):
    """Metrics must agree with what a reader of call_graph.json sees (Phase 0 contract)."""
    from graph.call_graph_schema import normalize_call_graph
    cg = json.loads(json.dumps(dataclasses.asdict(build_call_graph(fixture_files, EMPTY_DEP))))
    g = normalize_call_graph(cg)
    assert len(g.edges) == metrics["resolved"]
    assert g.unresolved_edges == metrics["unresolved"]
    assert g.ambiguous_edges == metrics["status_counts"]["ambiguous"]


def test_by_language_sums_to_considered(metrics):
    assert sum(v["calls"] for v in metrics["by_language"].values()) == metrics["call_edges_considered"]


def test_no_calls_gives_none_rate_not_zero_or_one():
    files = [pfile("x.py", [method("X.a", "x.py", [])])]
    m = compute_resolution_metrics(files, build_call_graph(files, EMPTY_DEP))
    assert m["call_edges_considered"] == 0 and m["resolution_rate"] is None and m["consistent"]


def test_all_builtins_means_no_edges_and_none_rate():
    files = [pfile("x.py", [method("X.a", "x.py", ["print", "len"])])]
    m = compute_resolution_metrics(files, build_call_graph(files, EMPTY_DEP))
    assert (m["total_calls_extracted"], m["builtin_calls_skipped"], m["call_edges_considered"]) == (2, 2, 0)
    assert m["resolution_rate"] is None


@pytest.mark.parametrize("name,defs,ext,expected", [
    ("f", {"f": {("a", "f"), ("b", "f")}}, {}, "ambiguous_name"),
    ("f", {"f": {("a", "f")}}, {}, "unique_definition_not_linked"),
    ("f", {}, {"x.py": {"f"}}, "external_import"),
    ("f", {}, {}, "no_definition_in_repo"),
    ("a.f", {}, {}, "unknown"),
    ("", {}, {}, "unknown"),
])
def test_classifier_table(name, defs, ext, expected):
    assert classify_unresolved(name, "x.py", defs, ext) == expected


# --- validation actually detects corruption ---------------------------------

@pytest.mark.parametrize("mutate,needle", [
    (lambda m: m.update(resolved=m["resolved"] + 1), "!= resolved"),
    (lambda m: m.update(unresolved=m["unresolved"] + 1), "unresolved"),
    (lambda m: m.update(total_calls_extracted=m["total_calls_extracted"] + 3), "total_calls_extracted"),
    (lambda m: m["unresolved_by_reason"].update(unknown=9), "sum(unresolved_by_reason)"),
    (lambda m: m.update(resolution_rate=0.99), "resolution_rate"),
    (lambda m: m["unresolved_by_reason"].update(made_up=0), "unrecognised"),
    (lambda m: m.update(resolved=-1), "non-negative"),
    (lambda m: m.pop("resolved"), "missing field"),
])
def test_validator_catches_tampered_metrics(metrics, mutate, needle):
    bad = copy.deepcopy(metrics)
    mutate(bad)
    problems = validate_resolution_metrics(bad)
    assert problems and any(needle in p for p in problems), problems


def test_validator_rejects_rate_for_empty_graph():
    m = {"total_calls_extracted": 0, "builtin_calls_skipped": 0, "call_edges_considered": 0,
         "resolved": 0, "unresolved": 0, "resolution_rate": 1.0,
         "unresolved_by_reason": {r: 0 for r in REASONS}}
    assert any("None" in p for p in validate_resolution_metrics(m))


# --- manifest + real parse run ----------------------------------------------

def test_manifest_without_metrics_loads_as_not_measured():
    old = {"repo_owner": "o", "repo_name": "r"}          # a manifest from before Phase 1A
    assert _dict_to_manifest(old).resolution_metrics == {}


def test_parse_repository_writes_resolution_metrics(tmp_path: Path):
    """End to end with the real Tree-sitter parser on a 1-file repo (hand-computed)."""
    repo = tmp_path / "o__r"
    (repo / "files").mkdir(parents=True)
    src = (
        "class Service:\n"
        "    def run(self):\n"
        "        self.step()\n"          # resolves: Service.step, same file
        "        len([])\n"              # builtin, skipped
        "        external_thing()\n"     # no definition anywhere
        "    def step(self):\n"
        "        pass\n"
    )
    (repo / "files" / "svc.py").write_text(src, encoding="utf-8")
    (repo / "manifest.json").write_text(json.dumps({
        "repo": {"owner": "o", "name": "r"},
        "files": [{"path": "svc.py", "language": "Python", "sha": "abc", "size_bytes": len(src)}],
    }), encoding="utf-8")

    manifest = parse_repository(repo, force_reparse=True)
    on_disk = json.loads((repo / "parsed" / "parse_manifest.json").read_text(encoding="utf-8"))["resolution_metrics"]

    assert on_disk == manifest.resolution_metrics
    assert on_disk["consistent"] is True
    assert on_disk["total_calls_extracted"] == 3
    assert on_disk["builtin_calls_skipped"] == 1
    assert (on_disk["resolved"], on_disk["unresolved"]) == (1, 1)
    assert on_disk["resolution_rate"] == 0.5
    assert on_disk["unresolved_by_reason"]["no_definition_in_repo"] == 1
    assert manifest.errors == []


# ---------------------------------------------------------------------------
# Evaluator honesty
# ---------------------------------------------------------------------------

class FakePipeline:
    """Stands in for RAGPipeline: returns a fixed retrieval + citations."""

    def __init__(self, chunk_ids, cited, context="Signer signs values using an HMAC key.",
                 answer="Signer signs values using an HMAC key and a salt value."):
        self._chunk_ids, self._cited, self._context, self._answer = chunk_ids, cited, context, answer

    def ask(self, question):
        return SimpleNamespace(
            answer=self._answer,
            citations=[SimpleNamespace(function_name=n) for n in self._cited],
            _primary_chunks=[SimpleNamespace(chunk_id=c) for c in self._chunk_ids],
            _context_text=self._context,
        )


@pytest.fixture()
def fast_metrics(monkeypatch):
    """Replace the model-backed metrics (NLI cross-encoder, BERTScore, RAGAS) with cheap stubs.

    Those load/download neural models; the behaviour under test here is the
    ground-truth handling, which is independent of them.  The stubs are only
    used by the tests that call ``evaluate()``.
    """
    monkeypatch.setattr(RAGEvaluator, "_faithfulness_score", staticmethod(lambda a, c: 0.9 if c else 0.0))
    monkeypatch.setattr(RAGEvaluator, "_bertscore", staticmethod(lambda h, r: 0.5 if r else 0.0))
    monkeypatch.setattr(RAGEvaluator, "_run_ragas", staticmethod(lambda q, g: {}))


def write_golden(tmp_path: Path, rows: list[dict]) -> str:
    p = tmp_path / "golden.jsonl"
    p.write_text("# a comment line\n\n" + "\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return str(p)


def row_(**kw) -> dict:
    return row(**kw)


def row(**kw) -> dict:
    base = {"id": "q", "question": "?", "repo_owner": "o", "repo_name": "r", "reference_answer": ""}
    base.update(kw)
    return base


def test_recall_with_empty_golden_is_zero_not_one():
    assert RAGEvaluator._recall_at_k(["c1", "c2"], set(), k=5) == 0.0
    assert RAGEvaluator._recall_at_k([], set(), k=5) == 0.0


@pytest.mark.parametrize("fn,args", [
    (RAGEvaluator._citation_precision, ({"A"}, set())),
    (RAGEvaluator._citation_recall, ({"A"}, set())),
    (RAGEvaluator._citation_recall, (set(), set())),
    (RAGEvaluator._bertscore, ("some answer", "")),
    (RAGEvaluator._faithfulness_score, ("some answer", "")),
    (RAGEvaluator._faithfulness_score, ("", "some context")),
])
def test_no_ground_truth_never_scores_perfect(fn, args):
    assert fn(*args) == 0.0


def test_recall_still_works_with_real_ground_truth():
    assert RAGEvaluator._recall_at_k(["a", "b", "x"], {"a", "b"}, k=5) == 1.0
    assert RAGEvaluator._recall_at_k(["x", "y", "a"], {"a", "b"}, k=5) == 0.5
    assert RAGEvaluator._recall_at_k(["x", "y"], {"a"}, k=5) == 0.0


def test_loader_skips_comments_and_reports_bad_json_with_line_number(tmp_path):
    ev = RAGEvaluator(write_golden(tmp_path, [row(id="q1")]))
    assert [g["id"] for g in ev._golden] == ["q1"]
    bad = tmp_path / "bad.jsonl"
    bad.write_text('# c\n{"id": "ok"}\n{not json}\n', encoding="utf-8")
    with pytest.raises(ValueError, match=r"bad\.jsonl:3"):
        RAGEvaluator(str(bad))


def test_shipped_golden_file_loads_and_every_row_has_ground_truth():
    ev = RAGEvaluator(str(Path(__file__).resolve().parent.parent / "eval" / "golden.jsonl"))
    assert len(ev._golden) == 5
    for g in ev._golden:
        assert g["golden_chunk_ids"], g["id"]
        assert g["golden_functions"], g["id"]
        assert len(g["golden_chunk_ids"]) == len(set(g["golden_chunk_ids"]))


def test_all_unlabeled_questions_cannot_pass_ci(tmp_path, fast_metrics):
    ev = RAGEvaluator(write_golden(tmp_path, [row(id="a"), row(id="b")]))   # no ground truth at all
    report = ev.evaluate(pipeline=FakePipeline(["c1"], ["Signer"]))
    assert report.passed_ci is False
    assert report.n_chunk_labeled == 0 and report.n_function_labeled == 0
    assert report.avg_recall_at_5 == 0.0 and report.avg_citation_precision == 0.0
    assert any("golden_chunk_ids" in r for r in report.failure_reasons)


def test_unlabeled_questions_do_not_dilute_labeled_ones(tmp_path, fast_metrics):
    rows = [row(id="labeled", golden_chunk_ids=["c1"], golden_functions=["Signer"]), row(id="unlabeled")]
    report = RAGEvaluator(write_golden(tmp_path, rows)).evaluate(pipeline=FakePipeline(["c1"], ["Signer"]))
    assert report.total_questions == 2
    assert report.n_chunk_labeled == 1
    assert report.avg_recall_at_5 == 1.0           # averaged over the 1 labeled question only
    assert report.avg_citation_precision == 1.0


def test_wrong_retrieval_scores_zero_and_fails_ci(tmp_path, fast_metrics):
    rows = [row(golden_chunk_ids=["c1", "c2"], golden_functions=["Signer"])]
    report = RAGEvaluator(write_golden(tmp_path, rows)).evaluate(pipeline=FakePipeline(["zzz"], ["Other"]))
    assert report.avg_recall_at_5 == 0.0 and report.avg_mrr_at_10 == 0.0
    assert report.avg_citation_precision == 0.0
    assert report.passed_ci is False


def test_correct_retrieval_with_real_labels_can_pass(tmp_path, fast_metrics):
    rows = [row(golden_chunk_ids=["c1", "c2"], golden_functions=["Signer"])]
    report = RAGEvaluator(write_golden(tmp_path, rows)).evaluate(pipeline=FakePipeline(["c1", "c2"], ["Signer"]))
    assert report.avg_recall_at_5 == 1.0 and report.avg_mrr_at_10 == 1.0
    assert report.n_chunk_labeled == 1 and report.questions_skipped == 0
    assert report.passed_ci is True            # the gate CAN pass — but only with real labels and real hits


def test_skipped_questions_fail_the_gate(tmp_path, monkeypatch, fast_metrics):
    monkeypatch.setattr(RAGEvaluator, "_build_pipeline", staticmethod(lambda o, n: None))
    rows = [row(golden_chunk_ids=["c1"], golden_functions=["Signer"])]
    report = RAGEvaluator(write_golden(tmp_path, rows)).evaluate()
    assert report.passed_ci is False          # nothing was evaluated; must not look like success


def test_pipeline_exception_scores_zero(tmp_path, fast_metrics):
    class Boom:
        def ask(self, q): raise RuntimeError("down")
    rows = [row(golden_chunk_ids=["c1"], golden_functions=["Signer"])]
    report = RAGEvaluator(write_golden(tmp_path, rows)).evaluate(pipeline=Boom())
    assert report.avg_recall_at_5 == 0.0 and report.passed_ci is False


# --- ground truth itself must be verifiable ----------------------------------

CHUNKS = [
    {"chunk_id": "c1", "qualified_name": "Signer.sign", "file_path": "s.py", "start_line": "1",
     "end_line": "3", "chunk_type": "method", "subchunk_index": None},
    {"chunk_id": "c2", "qualified_name": "Signer", "file_path": "s.py", "start_line": "1",
     "end_line": "9", "chunk_type": "class_summary", "subchunk_index": None},
]


def test_golden_verifier_accepts_correct_ground_truth():
    good = [row(golden_chunk_ids=["c1"], golden_chunk_refs=["Signer.sign|s.py:1-3|method"],
                golden_functions=["Signer", "Signer.sign"])]
    assert find_golden_problems(good, CHUNKS) == []


@pytest.mark.parametrize("bad_row,needle", [
    (row(golden_chunk_ids=["nope"]), "not found"),
    (row(golden_chunk_ids=["c1"], golden_chunk_refs=["Signer.sign|s.py:1-4|method"]), "now"),
    (row(golden_chunk_ids=["c1"], golden_chunk_refs=[]), "not parallel"),
    (row(golden_functions=["Signer.make_header_signature"]), "not a chunk qualified_name"),
])
def test_golden_verifier_detects_wrong_ground_truth(bad_row, needle):
    problems = find_golden_problems([bad_row], CHUNKS)
    assert problems and any(needle in p for p in problems), problems


def test_resolve_golden_ids_uses_stable_refs_and_ignores_stale_uuids():
    row = row_(golden_chunk_ids=["stale-uuid"], golden_chunk_refs=["Signer.sign|s.py:1-3|method"])
    ids, problems = resolve_golden_chunk_ids(row, CHUNKS)
    assert ids == ["c1"] and problems == []


def test_resolve_golden_ids_reports_missing_and_ambiguous_refs():
    dup = CHUNKS + [dict(CHUNKS[0], chunk_id="c1-dup")]          # same ref twice => ambiguous
    _, p1 = resolve_golden_chunk_ids(row_(golden_chunk_refs=["nope|x.py:1-2|method"]), CHUNKS)
    _, p2 = resolve_golden_chunk_ids(row_(golden_chunk_refs=["Signer.sign|s.py:1-3|method"]), dup)
    assert p1 and "matches 0" in p1[0]
    assert p2 and "matches 2" in p2[0]


def test_evaluator_survives_rechunking_because_it_resolves_ids_from_refs(tmp_path, monkeypatch, fast_metrics):
    """Re-chunking regenerates every UUID. Stored ids go stale; retrieval of the CURRENT ids must still score."""
    monkeypatch.setattr(RAGEvaluator, "_chunk_rows_for", staticmethod(lambda o, n: CHUNKS))
    rows = [row_(golden_chunk_ids=["old-uuid-1"], golden_chunk_refs=["Signer.sign|s.py:1-3|method"],
                 golden_functions=["Signer.sign"])]
    report = RAGEvaluator(write_golden(tmp_path, rows)).evaluate(pipeline=FakePipeline(["c1"], ["Signer.sign"]))
    assert report.avg_recall_at_5 == 1.0 and report.n_chunk_labeled == 1
    # ...and retrieving only the stale id scores zero (the stale id no longer names any chunk)
    report2 = RAGEvaluator(write_golden(tmp_path, rows)).evaluate(pipeline=FakePipeline(["old-uuid-1"], ["Signer.sign"]))
    assert report2.avg_recall_at_5 == 0.0


def test_evaluator_falls_back_to_stored_ids_when_chunks_unavailable(tmp_path, monkeypatch, fast_metrics):
    monkeypatch.setattr(RAGEvaluator, "_chunk_rows_for", staticmethod(lambda o, n: None))
    rows = [row_(golden_chunk_ids=["c9"], golden_chunk_refs=["x|y.py:1-2|method"], golden_functions=["x"])]
    report = RAGEvaluator(write_golden(tmp_path, rows)).evaluate(pipeline=FakePipeline(["c9"], ["x"]))
    assert report.avg_recall_at_5 == 1.0


def test_shipped_golden_truth_resolves_against_real_chunks(itsdangerous_repo):
    """Stable check: every golden ref resolves to exactly one real chunk and every golden function exists.

    The chunks come from the real parse and chunk pipeline over the pinned snapshot in tests/fixtures.
    ``check_ids=False`` on purpose: chunk UUIDs are regenerated by every chunking run.
    """
    from chunking.chunk_orchestrator import chunk_and_embed_repository
    from parsing.parse_orchestrator import parse_repository

    parse_repository(itsdangerous_repo, force_reparse=True)
    chunk_and_embed_repository(itsdangerous_repo, force_rechunk=True)
    _CHUNKS_PATH = itsdangerous_repo / "chunks" / "chunks.jsonl"
    chunk_rows = [json.loads(l) for l in _CHUNKS_PATH.read_text(encoding="utf-8").splitlines() if l.strip()]
    golden = RAGEvaluator(str(Path(__file__).resolve().parent.parent / "eval" / "golden.jsonl"))._golden
    assert find_golden_problems(golden, chunk_rows, check_ids=False) == []
    for g in golden:
        ids, problems = resolve_golden_chunk_ids(g, chunk_rows)
        assert problems == [] and len(ids) == len(g["golden_chunk_refs"]) > 0, g["id"]
