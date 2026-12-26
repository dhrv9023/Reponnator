"""The candidate trace: where a reference is lost, and that it never runs on held-out questions."""

import json
import sys

import pytest

from eval import candidate_trace as ct
from eval import retrieval_benchmark as bench

LIMITS = {"semantic": 15, "bm25": 10}


def row(**changes):
    base = {"chunk_ids": ["a"], "semantic_returned_rank": None, "bm25_returned_rank": None, "name_lookup": False,
            "semantic_exact_rank": 40, "bm25_rank": 30, "in_union": False, "final_rank": None}
    return base | changes


@pytest.mark.parametrize("reference, stage", [
    (row(chunk_ids=[]), ct.NO_EXACT_CHUNK),
    (row(), ct.OUTSIDE_LIMITS),
    (row(bm25_rank=None), ct.NO_SHARED_TOKEN),
    (row(semantic_exact_rank=3), ct.ANN_MISS),
    (row(bm25_returned_rank=2), ct.LOST_IN_UNION),
    (row(bm25_returned_rank=2, in_union=True, final_rank=8), ct.RANKED_LOW),
    (row(semantic_returned_rank=1, in_union=True, final_rank=1), ct.FOUND),
    (row(name_lookup=True, in_union=True), ct.RANKED_LOW),
])
def test_first_stage_at_which_a_reference_is_lost(reference, stage):
    assert ct.stage(reference, LIMITS) == stage


@pytest.mark.parametrize("split", ["heldout", None])
def test_refuses_anything_but_development_questions(tmp_path, monkeypatch, split):
    dataset = tmp_path / "d.json"
    dataset.write_text(json.dumps({"questions": [{"id": "q1", "split": "dev"}, {"id": "q2", "split": split}]}), encoding="utf-8")
    monkeypatch.setattr(bench, "isolate", lambda workdir: None)
    monkeypatch.setattr(ct, "trace", lambda _: pytest.fail("held-out questions were traced"))
    monkeypatch.setattr(sys, "argv", ["x", "--dataset", str(dataset), "--workdir", str(tmp_path), "--out", str(tmp_path / "o.json")])
    with pytest.raises(SystemExit, match="development questions only.*q2"):
        ct.main()
    assert not (tmp_path / "o.json").exists()
