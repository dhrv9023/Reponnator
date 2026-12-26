"""Label checks: schema, stale or misplaced anchors, chunk-level distortions and evidence shared across splits."""

import copy
import json
from pathlib import Path

from eval.dataset_audit import chunk_report, overlap, schema_problems, source_problems
from eval.retrieval_benchmark import source_location

SOURCE = 'x = "needle"\n\n\ndef f():\n    return 1\n\n\ndef g():\n    return "needle"\n'


def ref(anchor, symbol, grade=2, **extra):
    line, digest = source_location(SOURCE, anchor)
    return {"file": "a.py", "symbol": symbol, "anchor": anchor, "grade": grade, "reason": "r", "line": line, "line_sha": digest, **extra}


def question(qid, split, refs, category="c"):
    return {"id": qid, "category": category, "split": split, "question": qid, "expected": "e", "refs": refs}


CHUNKS = [{"chunk_id": name, "file_path": "a.py", "qualified_name": name, "chunk_type": "function", "content": f"def {name}():\n    return {value}"}
          for name, value in (("f", "1"), ("g", '"needle"'))]
DATASET = {"version": "v", "repository": {"commit": "c"},
           "questions": [question("q1", "dev", [ref("def f", "f")]), question("q2", "heldout", [ref("def f", "f"), ref("def g", "g", 1)]),
                         question("q3", "heldout", [], "unanswerable") | {"unanswerable_because": "none"}]}


def test_a_sound_dataset_has_no_problems(tmp_path):
    (tmp_path / "a.py").write_text(SOURCE, encoding="utf-8")
    assert schema_problems(DATASET) == [] and source_problems(DATASET, tmp_path) == []
    assert chunk_report(DATASET, CHUNKS) == ([], [])


def test_schema_rules():
    bad = copy.deepcopy(DATASET)
    bad["questions"][0]["refs"][0]["grade"] = 1                       # answerable without a grade 2
    bad["questions"][2]["refs"] = [ref("def f", "f")]                 # unanswerable with a reference
    bad["questions"].append(question("q1", "test", [ref("def f", "f")]))
    text = " | ".join(schema_problems(bad))
    for part in ("needs a grade 2", "no references", "duplicate id q1", "unknown split"):
        assert part in text


def test_stale_and_misplaced_anchors_are_found(tmp_path):
    (tmp_path / "a.py").write_text(SOURCE, encoding="utf-8")
    bad = copy.deepcopy(DATASET)
    bad["questions"][0]["refs"] = [ref('"needle"', "g")]              # first occurrence is above g
    assert "outside g" in source_problems(bad, tmp_path)[0]
    bad["questions"][0]["refs"] = [ref("def f", "f") | {"line_sha": "0" * 16}]
    assert "stale" in source_problems(bad, tmp_path)[0]


def test_duplicate_evidence_and_unfindable_references():
    bad = copy.deepcopy(DATASET)
    bad["questions"][0]["refs"] = [ref("def f", "f"), ref("return 1", "f", 1)]
    assert "same chunks" in chunk_report(bad, CHUNKS)[0][0]
    bad["questions"][0]["refs"] = [ref("def f", "f"), ref("x =", "x", 1, not_indexed=True)]
    problems, notes = chunk_report(bad, CHUNKS)
    assert problems == [] and "no exact credit" in notes[0]


def test_overlap_reports_symbol_file_and_chunk_levels():
    report = overlap(DATASET, CHUNKS)
    assert report["symbols"] == {"a.py :: f": {"dev": ["q1"], "heldout": ["q2"]}}
    assert list(report["files"]) == ["a.py"] and report["chunks"] == {"f": {"dev": ["q1"], "heldout": ["q2"]}}
    assert report["heldout_sharing_chunks"] == ["q2"] and report["heldout_answerable"] == 1
    assert overlap(DATASET)["chunks"] == {}                           # nothing is claimed without chunks


def test_the_mealie_dataset_passes_its_schema_and_is_still_pending():
    data = json.loads((Path(__file__).parents[1] / "eval/datasets/mealie.json").read_text(encoding="utf-8"))
    assert schema_problems(data) == []
    assert all(not q["refs"] for q in data["questions"] if q["category"] == "unanswerable")
    assert data["review"]["status"] == "pending_human_review" or data["review"].get("independent")
