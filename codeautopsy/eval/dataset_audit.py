"""
eval/dataset_audit.py — check a dataset's labels against its source and index, and report evidence shared by
the development and held-out splits. It reads labels, source files and chunks; it never retrieves anything.

    python -m eval.dataset_audit --dataset D.json --checkout DIR --chunks chunks.jsonl
"""

import argparse
import itertools
import json
import sys
from pathlib import Path

from eval.fixtures import fixtures, independent_heldout
from eval.label_review import definitions
from eval.retrieval_benchmark import EXACT, METADATA, SUMMARY, evidence, resolve, source_location

QUESTION_KEYS = {"id", "category", "split", "question", "expected", "refs"}
REF_KEYS = {"file", "symbol", "anchor", "grade", "reason", "line", "line_sha"}


def schema_problems(dataset: dict) -> list[str]:
    problems = [f"dataset: missing {k}" for k in ("version", "repository", "questions") if not dataset.get(k)]
    ids = [q.get("id") for q in dataset.get("questions", [])]
    problems += [f"duplicate id {i}" for i in sorted({i for i in ids if ids.count(i) > 1})]
    for q in dataset.get("questions", []):
        name = q.get("id", "?")
        if missing := QUESTION_KEYS - set(q):
            problems.append(f"{name}: missing {', '.join(sorted(missing))}")
            continue
        if q["split"] not in ("dev", "heldout"):
            problems.append(f"{name}: unknown split {q['split']!r}")
        unanswerable = q["category"] == "unanswerable"
        if unanswerable and (q["refs"] or not q.get("unanswerable_because")):
            problems.append(f"{name}: an unanswerable question needs a reason and no references")
        if not unanswerable and not any(r.get("grade") == 2 for r in q["refs"]):
            problems.append(f"{name}: an answerable question needs a grade 2 reference")
        for ref in q["refs"]:
            if missing := REF_KEYS - set(ref):
                problems.append(f"{name}: a reference is missing {', '.join(sorted(missing))}")
            elif ref["grade"] not in (1, 2):
                problems.append(f"{name}: grade {ref['grade']!r}")
    return problems


def source_problems(dataset: dict, checkout: Path) -> list[str]:
    """Stale lines or hashes, and anchors outside the function or class they are said to be in."""
    problems, cache = [], {}
    for q in dataset["questions"]:
        for ref in q["refs"]:
            where = f"{q['id']}: {ref['file']}:{ref['line']}"
            if ref["file"] not in cache:
                text = (checkout / ref["file"]).read_text(encoding="utf-8")
                cache[ref["file"]] = text, definitions(text)
            text, spans = cache[ref["file"]]
            try:
                if source_location(text, ref["anchor"]) != (ref["line"], ref["line_sha"]):
                    problems.append(f"{where}: stale line or hash")
            except ValueError as error:
                problems.append(f"{where}: {error}")
            span = spans.get(ref["symbol"])
            if span and not span[0] <= ref["line"] <= span[1]:
                problems.append(f"{where}: anchor is outside {ref['symbol']} (lines {span[0]}-{span[1]})")
    return problems


def chunk_report(dataset: dict, chunks: list) -> tuple[list[str], list[str]]:
    """Problems and notes that depend on how the repository was chunked."""
    truth, problems = resolve(dataset["questions"], chunks)
    found = evidence(dataset["questions"], chunks)
    notes = []
    for q in dataset["questions"]:
        refs = q["refs"]
        for (i, (_, a)), (j, (_, b)) in itertools.combinations(enumerate(truth[q["id"]]), 2):
            if a and a == b:
                problems.append(f"{q['id']}: references {i + 1} and {j + 1} are the same chunks, which distorts recall and nDCG")
        for ref, match in zip(refs, found[q["id"]]):
            where = f"{q['id']}: {ref['file']}:{ref['line']}"
            if match[EXACT]:
                if ref.get("not_indexed"):
                    notes.append(f"{where}: marked not_indexed, but this index holds the line")
                continue
            kind = SUMMARY if match[SUMMARY] else METADATA if match[METADATA] else "no chunk"
            notes.append(f"{where}: no chunk holds the line ({kind}), so it gets no exact credit")
    return problems, notes


def overlap(dataset: dict, chunks: list | None = None) -> dict:
    """Evidence cited by both splits: the same symbol, the same file, and (with chunks) the same chunk."""
    truth = resolve(dataset["questions"], chunks)[0] if chunks else {}
    cited: dict = {"symbols": {}, "files": {}, "chunks": {}}
    used = fixtures(dataset)
    for q in dataset["questions"]:
        for number, ref in enumerate(q["refs"]):
            symbol = f"{ref['file']} :: {ref['symbol'] or '(module level)'}"
            keys = [("symbols", symbol), ("files", ref["file"])]
            keys += [("chunks", chunk) for chunk in (truth[q["id"]][number][1] if chunks else ())]
            side = "dev" if q["id"] in used else q["split"]          # a fixture was used in development
            for kind, key in keys:
                cited[kind].setdefault(key, {"dev": set(), "heldout": set()})[side].add(q["id"])
    shared = {kind: {key: {s: sorted(ids) for s, ids in splits.items()} for key, splits in sorted(items.items())
                     if splits["dev"] and splits["heldout"]} for kind, items in cited.items()}
    shared["heldout_answerable"] = sum(bool(q["refs"]) for q in independent_heldout(dataset))
    shared["fixtures"] = sorted(used)
    for kind in ("symbols", "files", "chunks"):
        shared[f"heldout_sharing_{kind}"] = sorted({i for v in shared[kind].values() for i in v["heldout"]})
    return shared


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    parser.add_argument("--dataset", required=True, type=Path)
    parser.add_argument("--checkout", required=True, type=Path)
    parser.add_argument("--chunks", type=Path)
    args = parser.parse_args()
    dataset = json.loads(args.dataset.read_text(encoding="utf-8"))
    chunks = [json.loads(line) for line in args.chunks.read_text(encoding="utf-8").splitlines()] if args.chunks else None
    problems = schema_problems(dataset) or source_problems(dataset, args.checkout)
    notes = []
    if chunks and not problems:
        found, notes = chunk_report(dataset, chunks)
        problems += found
    print(json.dumps({"dataset": dataset["version"], "problems": problems, "notes": notes, "overlap": overlap(dataset, chunks)}, indent=1))
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
