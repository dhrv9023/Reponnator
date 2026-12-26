"""The review package, the record of a human's verdicts, and the gate on held-out labels."""

import copy
import json
from pathlib import Path

import pytest

from eval.heldout import overlap_problems, shared_evidence
from eval.label_review import is_reviewed, package, read_verdicts, record, review_problems, symbol_range

SOURCE = "import os\n\n\nclass A:\n    @staticmethod\n    def f():\n        return os.sep\n"
REF = {"file": "a.py", "symbol": "A.f", "anchor": "def f", "line": 6, "grade": 2, "reason": "definition"}
DATASET = {"version": "t-1", "repository": {"owner": "o", "name": "n", "tag": "v1", "commit": "abc"},
           "review": {"status": "pending_human_review"},
           "questions": [{"id": "q1", "category": "c", "split": "heldout", "question": "Where is f?", "expected": "In a.py.", "refs": [REF]},
                         {"id": "q2", "category": "u", "split": "dev", "question": "Where is billing?", "expected": "Nowhere.", "refs": [],
                          "unanswerable_because": "There is none."}]}


@pytest.fixture
def review(tmp_path):
    (tmp_path / "a.py").write_text(SOURCE, encoding="utf-8")
    return package(DATASET, tmp_path, {"q1": "check the grade"})


def fill(review, *verdicts):
    for verdict in verdicts:
        review = review.replace("Verdict: ____", f"Verdict: {verdict}", 1)
    return review


def test_package_shows_everything_a_reviewer_needs(review):
    for part in ("Where is f?", "In a.py.", "`a.py`", "`A.f`, lines 5–7", "line 6: `def f`", "Grade 2", "definition", "return os.sep",
                 "**Proposed as answerable:** yes", "**Proposed as answerable:** no", "There is none.", "check the grade", "pending human review"):
        assert part in review
    assert [v["verdict"] for v in read_verdicts(review).values()] == ["", ""] and "WARNING" not in review


def test_symbol_range(review):
    assert symbol_range(SOURCE, "A.f") == (5, 7) and symbol_range(SOURCE, "A") == (4, 7) and symbol_range(SOURCE, "g") is None


def test_symbol_ranges_for_decorators_nesting_one_liners_and_newer_syntax():
    source = """@a
@b(x=1)
async def f(
    one,
) -> None:
    try:
        pass
    except ValueError, TypeError:
        pass
# trailing comment


class C:
    def one(self): return 1

    def two(self):
        def inner():
            pass
        return inner
x = 1
"""
    assert symbol_range(source, "f") == (1, 9)
    assert symbol_range(source, "C") == (13, 19) and symbol_range(source, "C.one") == (14, 14)
    assert symbol_range(source, "C.two") == (16, 19) and symbol_range(source, "C.two.inner") == (17, 18)


def test_package_marks_unfindable_references_and_revisions(tmp_path):
    (tmp_path / "a.py").write_text(SOURCE, encoding="utf-8")
    data = copy.deepcopy(DATASET) | {"revisions": [{"version": "t-2", "changed": ["q1"], "basis": "Not a human review."}]}
    data["questions"][0]["refs"][0]["not_indexed"] = True
    text = package(data, tmp_path)
    assert "Not in any chunk" in text and "**Revised in `t-2`** (q1): Not a human review." in text


def test_with_chunks_coverage_comes_from_the_index_and_no_label_changes(tmp_path):
    (tmp_path / "a.py").write_text(SOURCE, encoding="utf-8")
    data = copy.deepcopy(DATASET)
    ref = data["questions"][0]["refs"][0]
    ref["not_indexed"] = True                                   # written against an older index
    before = copy.deepcopy(data)
    holding = {"chunk_id": "c", "file_path": ref["file"], "qualified_name": ref["symbol"], "chunk_type": "function",
               "start_line": 1, "end_line": 20, "content": SOURCE}
    assert "Not in any chunk" not in package(data, tmp_path, chunks=[holding])
    assert "Not in any chunk" in package(data, tmp_path, chunks=[])
    assert data == before


def test_a_blind_package_hides_everything_but_the_label_and_the_source(tmp_path):
    (tmp_path / "a.py").write_text(SOURCE, encoding="utf-8")
    data = copy.deepcopy(DATASET) | {"provenance": "Written before any retrieval run.",
                                     "revisions": [{"version": "t-2", "changed": ["q1"], "basis": "Advisory AI review."}]}
    data["questions"][0]["refs"][0]["not_indexed"] = True
    holding = {"chunk_id": "c", "file_path": "a.py", "qualified_name": "A.f", "chunk_type": "function",
               "start_line": 1, "end_line": 20, "content": SOURCE}
    text = package(data, tmp_path, chunks=[holding], blind=True)
    for hidden in ("retrieval", "Advisory", "Revised", "label author", "Not in any chunk", "(heldout)", "(dev)"):
        assert hidden not in text
    assert "Reference type: exact line" in text and "Reference check: ____" in text
    assert "Reference type: neither" in package(data, tmp_path, chunks=[], blind=True)
    plain = package(data, tmp_path)
    assert [v["label_hash"] for v in read_verdicts(text).values()] == [v["label_hash"] for v in read_verdicts(plain).values()]
    assert all(v["verdict"] == v["notes"] == "" for v in read_verdicts(text).values())
    for leak in ({"flags": {"q1": "x"}}, {"previous": plain}, {"chunks": None}):
        with pytest.raises(SystemExit):
            package(data, tmp_path, blind=True, **{"chunks": [holding]} | leak)


def test_a_withheld_question_shows_only_its_id_and_stays_locked(tmp_path):
    (tmp_path / "a.py").write_text(SOURCE, encoding="utf-8")
    text = package(DATASET, tmp_path, chunks=[], blind=True, withhold=("q1",))
    assert "Where is f?" not in text and "In a.py." not in text and "def f" not in text
    assert list(read_verdicts(text)) == ["q1", "q2"]
    done = record(copy.deepcopy(DATASET), text.rsplit("Verdict: ____", 1)[0] + "Verdict: Unanswerable\n", "R", True)
    assert done["review"]["status"] == "review_incomplete"


def test_the_command_line_builds_carries_over_and_records(tmp_path, monkeypatch):
    from eval.label_review import main
    (tmp_path / "a.py").write_text(SOURCE, encoding="utf-8")
    data = tmp_path / "d.json"
    data.write_text(json.dumps(DATASET), encoding="utf-8")

    def cli(*args):
        monkeypatch.setattr("sys.argv", ["label_review", args[0], "--dataset", str(data), *args[1:]])
        main()

    cli("package", "--checkout", str(tmp_path), "--out", str(tmp_path / "one.md"))
    (tmp_path / "one.md").write_text(fill((tmp_path / "one.md").read_text(encoding="utf-8"), "Approved"), encoding="utf-8")
    cli("package", "--checkout", str(tmp_path), "--previous", str(tmp_path / "one.md"), "--out", str(tmp_path / "two.md"))
    assert [v["verdict"] for v in read_verdicts((tmp_path / "two.md").read_text(encoding="utf-8")).values()] == ["approved", ""]
    with pytest.raises(SystemExit):                                   # an existing package is never overwritten
        cli("package", "--checkout", str(tmp_path), "--out", str(tmp_path / "two.md"))
    cli("record", "--review", str(tmp_path / "two.md"), "--reviewer", "Synthetic", "--independent")
    assert json.loads(data.read_text(encoding="utf-8"))["review"]["status"] == "review_incomplete"


def test_clearing_verdicts_unlock_and_record_who_and_when(review):
    assert not is_reviewed(DATASET)
    done = record(copy.deepcopy(DATASET), fill(review, "Approved", "Unanswerable"), "Reviewer", True)
    assert is_reviewed(done) and review_problems(done) == []
    assert done["review"]["reviewer"] == "Reviewer" and done["review"]["reviewed_at"]
    done["questions"][0]["refs"][0]["grade"] = 1
    assert not is_reviewed(done) and "changed after the review" in " ".join(review_problems(done))


@pytest.mark.parametrize("verdicts", [("Correct with edits", "Approved"), ("Incorrect", "Approved"), ("Ambiguous", "Approved"),
                                      ("Unanswerable", "Approved"), ("Approved",)])
def test_other_verdicts_are_recorded_but_stay_locked(review, verdicts):
    done = record(copy.deepcopy(DATASET), fill(review, *verdicts), "Reviewer", True)
    assert done["review"]["status"] == "review_incomplete" and not is_reviewed(done) and review_problems(done)


@pytest.mark.parametrize("verdict, reviewer, independent", [("Approved", " ", True), ("Approved", "R", False), ("fine", "R", True), ("____", "R", True)])
def test_refused_records(review, verdict, reviewer, independent):
    with pytest.raises(SystemExit):
        record(copy.deepcopy(DATASET), fill(review, verdict, verdict), reviewer, independent)


def test_a_verdict_does_not_survive_an_edited_question(review, tmp_path):
    changed = copy.deepcopy(DATASET)
    changed["questions"][0]["expected"] = "Edited."
    filled = fill(review, "Approved", "Unanswerable")
    with pytest.raises(SystemExit):
        record(copy.deepcopy(changed), filled, "R", True)
    again = read_verdicts(package(changed, tmp_path, previous=filled))
    assert again["q1"]["verdict"] == "" and again["q2"]["verdict"] == "unanswerable"


def test_split_overlap_is_refused_and_shared_evidence_is_listed():
    questions = copy.deepcopy(DATASET["questions"])
    assert overlap_problems(questions) == [] and shared_evidence(questions) == []
    questions[1] |= {"question": "where is F", "refs": [REF]}
    assert "question" in overlap_problems(questions)[0] and shared_evidence(questions) == ["q1"]


def test_the_mealie_labels_are_not_cleared_by_anyone_but_a_reviewer():
    data = json.loads((Path(__file__).parents[1] / "eval/datasets/mealie.json").read_text(encoding="utf-8"))
    assert is_reviewed(data) == (not review_problems(data))
