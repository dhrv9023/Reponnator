"""The benchmark's own arithmetic and label resolution: a wrong metric would mislead every decision made from it."""

import math

import pytest

from eval import retrieval_benchmark as bench


def chunk(chunk_id, symbol, *, file="pkg/a.py", type="function", content="", parent=None):
    return {"chunk_id": chunk_id, "file_path": file, "qualified_name": symbol, "chunk_type": type, "content": content,
            "parent_function": parent, "is_subchunk": parent is not None}


def test_metrics_credit_each_reference_once_and_use_grades():
    refs = [(2, {"a1", "a2"}), (1, {"b"}), (2, set())]          # the last one was never indexed
    scores = bench.score_ranking(["x", "a1", "a2", "b"], refs)
    assert scores["recall@5"] == pytest.approx(2 / 3)
    assert scores["precision@5"] == pytest.approx(3 / 5)
    assert scores["mrr@10"] == 0.5
    dcg = 3 / math.log2(3) + 1 / math.log2(5)                   # a2 repeats a reference: no gain
    ideal = 3 / math.log2(2) + 3 / math.log2(3) + 1 / math.log2(4)
    assert scores["ndcg@5"] == pytest.approx(dcg / ideal)


def test_references_resolve_by_symbol_and_only_the_part_holding_the_anchor():
    chunks = [chunk("p1", "f.0", content="def f():", parent="f"), chunk("p2", "f.1", content="return ANSWER", parent="f"),
              chunk("other", "g", content="return ANSWER"), chunk("cls", "C", type="class_summary")]
    question = {"id": "q", "refs": [{"file": "pkg/a.py", "symbol": "f", "anchor": "ANSWER", "grade": 2}]}
    assert bench.resolve([question], chunks) == ({"q": [(2, {"p2"})]}, [])


def test_missing_chunks_are_reported_unless_declared_and_stale_declarations_are_caught():
    ref = {"file": "pyproject.toml", "symbol": None, "anchor": "python", "grade": 2}
    question = {"id": "q", "refs": [ref]}
    assert len(bench.resolve([question], [])[1]) == 1
    assert bench.resolve([{"id": "q", "refs": [ref | {"not_indexed": True}]}], [])[1] == []
    # the flag describes the index the label was written against: a later index may carry it
    summary = [chunk("m", "pyproject.toml", file="pyproject.toml", type="file_summary")]
    assert bench.resolve([{"id": "q", "refs": [ref | {"not_indexed": True}]}], summary) == ({"q": [(2, set())]}, [])


def test_source_anchor_must_exist():
    assert bench.source_location("a\n  target = 1\n", "target")[0] == 2
    with pytest.raises(ValueError):
        bench.source_location("a\n", "target")
