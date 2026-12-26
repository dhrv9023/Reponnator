"""Held-out questions used in development never count as held-out again. No models, no retrieval."""

import copy
import json
import sys
from pathlib import Path

import pytest

from eval import dataset_audit, fixtures, heldout
from eval import retrieval_benchmark as bench
from eval.label_review import main as label_review

MEALIE = json.loads((Path(__file__).parents[1] / "eval/datasets/mealie.json").read_text(encoding="utf-8"))
REF = {"file": "a.py", "symbol": "f", "anchor": "def f", "line": 1, "grade": 2, "reason": "r"}


def question(qid, split, refs=(REF,), text=None):
    return {"id": qid, "category": "c", "split": split, "question": text or f"{qid}?", "expected": "x", "refs": list(refs)}


def mealie(*questions):
    return {"version": "mealie-next", "repository": {"owner": "mealie-recipes", "name": "mealie"}, "questions": list(questions)}


def test_the_mealie_fixtures_are_kept_but_are_not_held_out():
    ids = {q["id"] for q in MEALIE["questions"]}
    held = fixtures.independent_heldout(MEALIE)
    assert {"m36", "m38"} <= ids and set(fixtures.fixtures(MEALIE)) == {"m36", "m38"}
    assert not {"m36", "m38"} & {q["id"] for q in held}
    assert (len(held), sum(bool(q["refs"]) for q in held)) == (22, 20)
    assert [q["id"] for q in bench.split_questions(MEALIE, "heldout")] == [q["id"] for q in held]
    audit = dataset_audit.overlap(MEALIE)
    assert audit["heldout_answerable"] == 20 and audit["fixtures"] == ["m36", "m38"]
    assert not {"m36", "m38"} & {i for kind in ("symbols", "files") for i in audit[f"heldout_sharing_{kind}"]}


def test_a_new_dataset_version_cannot_put_a_fixture_back():
    data = mealie(question("m36", "heldout"), question("m99", "heldout"))
    assert [q["id"] for q in bench.split_questions(data, "heldout")] == ["m99"]


def test_evidence_shared_with_a_fixture_counts_as_shared_with_development():
    questions = [question("m36", "heldout"), question("m99", "heldout")]
    assert heldout.shared_evidence(questions, {"m36"}) == ["m99"]
    questions[1]["question"] = "M36?"
    assert "question" in heldout.overlap_problems(questions, {"m36"})[0]
    assert "no held-out questions" in heldout.overlap_problems(questions[:1], {"m36"})[0]


def test_every_fixture_needs_its_own_answerable_replacement(monkeypatch):
    data = mealie(question("m36", "heldout"), question("m38", "heldout"), question("n1", "heldout"),
                  question("n2", "heldout", refs=()), question("d", "dev"))
    assert len(fixtures.replacement_problems(data)) == 2
    for first, second, left in (("n1", "n1", 1), ("m38", "d", 2), ("n1", "n2", 1), ("n1", "missing", 1)):
        monkeypatch.setitem(fixtures.FIXTURES[("mealie-recipes", "mealie")], "m36", {"reason": "r", "replaced_by": first})
        monkeypatch.setitem(fixtures.FIXTURES[("mealie-recipes", "mealie")], "m38", {"reason": "r", "replaced_by": second})
        assert len(fixtures.replacement_problems(data)) == left, (first, second)


def test_the_freeze_gate_names_unreplaced_fixtures(monkeypatch, tmp_path):
    monkeypatch.setattr(heldout, "identity", lambda dataset, checkout: ({}, []))
    problems = heldout.blockers(MEALIE, tmp_path, tmp_path / "d.json", frozen_required=False)
    assert [p.split()[0] for p in problems if "fixture" in p] == ["m36", "m38"]


def test_an_existing_review_file_is_never_overwritten(monkeypatch, tmp_path):
    out = tmp_path / "REVIEW.md"
    out.write_text("Verdict: Approved\n", encoding="utf-8")
    dataset = tmp_path / "d.json"
    dataset.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["x", "package", "--dataset", str(dataset), "--out", str(out)])
    with pytest.raises(SystemExit, match="exists"):
        label_review()
    assert out.read_text(encoding="utf-8") == "Verdict: Approved\n"
