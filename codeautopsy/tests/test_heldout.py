"""The held-out command end to end, on a tiny synthetic repository with a synthetic review. Uses cached models."""

import copy
import json
import os
import subprocess
import sys
from pathlib import Path

from eval.label_review import package, record
from eval.retrieval_benchmark import source_location

ROOT = Path(__file__).resolve().parents[1]
SOURCES = {
    "pay.py": 'def process_payment(order):\n    """Charge the card for an order."""\n    return order.total\n',
    "mail.py": 'def send_reminder(user):\n    """Email a reminder to a user."""\n    return user.email\n',
}


def git(folder, *args):
    return subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "core.autocrlf=false", *args],
                          check=True, capture_output=True, text=True).stdout.strip()


def cli(module, command, data, checkout, work, *extra):
    env = {k: v for k, v in os.environ.items() if k != "CODEAUTOPSY_DATA_ROOT"}
    return subprocess.run([sys.executable, "-W", "ignore", "-m", module, command, "--dataset", str(data), "--checkout", str(checkout),
                           "--workdir", str(work), *extra], cwd=ROOT, env=env, capture_output=True, text=True, timeout=600)


def test_heldout_runs_once_and_only_after_review_and_freeze(tmp_path):
    checkout, work, data = tmp_path / "repo", tmp_path / "work", tmp_path / "datasets" / "t.json"
    checkout.mkdir()
    data.parent.mkdir()
    for name, text in SOURCES.items():
        (checkout / name).write_text(text, encoding="utf-8", newline="\n")
    git(checkout, "init", "-q")
    git(checkout, "add", ".")
    git(checkout, "commit", "-qm", "x")

    def question(qid, split, text, file, anchor):
        line, digest = source_location(SOURCES[file], anchor)
        return {"id": qid, "category": "c", "split": split, "question": text, "expected": anchor,
                "refs": [{"file": file, "symbol": anchor.split()[1].split("(")[0], "anchor": anchor, "grade": 2, "reason": "r",
                          "line": line, "line_sha": digest}]}

    dataset = {"version": "synthetic-1", "review": {"status": "pending_human_review"},
               "repository": {"owner": "o", "name": "n", "url": "local", "tag": "v1", "commit": git(checkout, "rev-parse", "HEAD"), "root": "."},
               "questions": [question("q1", "dev", "How is a payment processed?", "pay.py", "def process_payment(order)"),
                             question("q2", "heldout", "How is a reminder sent?", "mail.py", "def send_reminder(user)")]}
    data.write_text(json.dumps(dataset), encoding="utf-8")

    def expect(module, command, ok, text, *extra):
        done = cli(module, command, data, checkout, work, *extra)
        output = done.stdout + done.stderr
        assert (done.returncode == 0) is ok and text in output, output[-3000:]

    expect("eval.retrieval_benchmark", "build", True, '"chunks"')
    expect("eval.heldout", "run", False, "labels are not cleared")
    expect("eval.heldout", "freeze", False, "cannot freeze")

    expect("eval.retrieval_benchmark", "run", False, "only through", "--split", "heldout")

    review = package(dataset, checkout).replace("Verdict: ____", "Verdict: Approved")
    signed = record(copy.deepcopy(dataset), review, "Synthetic Reviewer", True)
    data.write_text(json.dumps(signed), encoding="utf-8")
    expect("eval.heldout", "run", False, "not frozen")
    expect("eval.heldout", "freeze", True, "frozen")

    tampered = copy.deepcopy(signed)
    tampered["questions"][1]["expected"] = "something else"
    data.write_text(json.dumps(tampered), encoding="utf-8")
    expect("eval.heldout", "run", False, "changed after the review")
    data.write_text(json.dumps(signed), encoding="utf-8")

    expect("eval.heldout", "check", True, "ready to run")
    expect("eval.heldout", "run", True, "saved")
    report = json.loads((tmp_path / "results" / "heldout_synthetic-1.json").read_text(encoding="utf-8"))
    assert [q["id"] for q in report["questions"]] == ["q2"]
    assert report["configs"]["default"]["per_question"]["q2"]["top"]
    assert {"recall@5", "recall@10", "precision@5", "mrr@10", "ndcg@5"} <= set(report["configs"]["A_semantic"]["aggregate"])
    assert report["frozen"]["identity"]["tokenizer_version"] and report["configs"]["B_bm25"]["latency_ms"]["median"] >= 0
    expect("eval.heldout", "run", False, "already run")
