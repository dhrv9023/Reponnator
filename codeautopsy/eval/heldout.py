"""
eval/heldout.py — the held-out evaluation: freeze everything, then run it once.

    python -m eval.heldout check  --dataset D.json --checkout DIR --workdir DIR    what still blocks a run
    python -m eval.heldout freeze --dataset D.json --checkout DIR --workdir DIR    after the human review
    python -m eval.heldout run    --dataset D.json --checkout DIR --workdir DIR    once

``--workdir`` holds the index built by ``python -m eval.retrieval_benchmark build``. No step but ``run`` sends a
held-out question to retrieval. ``freeze`` writes D.freeze.json; ``run`` refuses if anything in it has changed,
if it already ran, or if its result file exists.
"""

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path

from eval import retrieval_benchmark as bench
from eval.fixtures import fixtures, independent_heldout, replacement_problems
from eval.label_review import labels_sha, review_problems

CONFIGS = ["A_semantic", "B_bm25_old", "B_bm25", "C_rrf_old", "C_rrf", "default_old", "default", "P_rrf_rerank"]
REPEATS = 2


def freeze_path(dataset_path: Path) -> Path:
    return dataset_path.with_suffix(".freeze.json")


def result_path(dataset: dict, dataset_path: Path) -> Path:
    """eval/results for a dataset in eval/datasets."""
    return dataset_path.resolve().parent.parent / "results" / f"heldout_{dataset['version']}.json"


def sides(questions: list, used=()) -> tuple[list, list]:
    """(development, held-out). A fixture was used in development, whatever its ``split`` says."""
    dev = [q for q in questions if q["split"] == "dev" or q["id"] in used]
    return dev, [q for q in questions if q["split"] == "heldout" and q["id"] not in used]


def overlap_problems(questions: list, used=()) -> list[str]:
    problems, (developed, held) = [], sides(questions, used)
    for field, clean in (("id", str), ("question", lambda s: " ".join(s.lower().split()).rstrip("?. "))):
        dev = {clean(q[field]) for q in developed}
        both = [q["id"] for q in held if clean(q[field]) in dev]
        if both:
            problems.append(f"development and held-out share a question {field}: {', '.join(both)}")
    if not held:
        problems.append("there are no held-out questions")
    return problems


def shared_evidence(questions: list, used=()) -> list[str]:
    """Held-out questions citing a symbol a development question also cites. Allowed, but reported."""
    developed, held = sides(questions, used)
    dev = {(r["file"], r["symbol"]) for q in developed for r in q["refs"]}
    return [q["id"] for q in held if any((r["file"], r["symbol"]) in dev for r in q["refs"])]


def identity(dataset: dict, checkout: Path) -> tuple[dict, list[str]]:
    """What a result depends on, as it is now, and why it cannot be established. Retrieves nothing."""
    import config
    from rag.tokenization import TOKENIZER_VERSION

    problems = []
    repo_meta = dataset.get("repository") or {}
    if not all(repo_meta.get(k) for k in ("url", "commit", "tag")):
        return {}, ["the dataset has no snapshot identity (url, tag, commit)"]
    bench.verify_checkout(dataset, checkout)
    repo = bench.repo_folder(dataset)
    if not (repo / "snapshot.json").exists() or not (repo / "chunks" / "chunks.jsonl").exists():
        return {}, [f"no built index in {repo}: run eval.retrieval_benchmark build"]
    snapshot = json.loads((repo / "snapshot.json").read_text(encoding="utf-8"))
    tree = bench.git(checkout, "rev-parse", "HEAD^{tree}")
    if snapshot.get("commit") != repo_meta["commit"] or snapshot.get("tree") != tree:
        problems.append("the index was not built from the pinned snapshot")
    chunks = [json.loads(line) for line in (repo / "chunks" / "chunks.jsonl").read_text(encoding="utf-8").splitlines()]
    _, unresolved = bench.resolve(dataset["questions"], chunks)
    problems += [f"reference does not resolve: {p}" for p in unresolved]
    for q in dataset["questions"]:
        for ref in q["refs"]:
            try:
                found = bench.source_location((repo / "files" / ref["file"]).read_text(encoding="utf-8"), ref["anchor"])
            except (ValueError, FileNotFoundError):
                found = None
            if found != (ref["line"], ref["line_sha"]):
                problems.append(f"{q['id']}: the source no longer matches {ref['file']}:{ref['line']}")
    # Chunk ids are random per build, so the corpus is identified by what the chunks say.
    corpus = sorted(f"{c['file_path']}\x00{c.get('qualified_name')}\x00{c['content']}".replace("\\", "/") for c in chunks)
    return {
        "dataset_version": dataset["version"],
        "questions_sha256": labels_sha(dataset["questions"]),
        "snapshot": {"url": repo_meta["url"], "commit": repo_meta["commit"], "tree": tree},
        "index": {"chunks": len(chunks), "corpus_sha256": hashlib.sha256("\x01".join(corpus).encode()).hexdigest(),
                  "parser_version": snapshot.get("parser_version"), "chunker_version": snapshot.get("chunker_version"),
                  "embedding_model": config.EMBEDDING_MODEL_NAME,
                  "embedding_revision": bench.model_revision(f"sentence-transformers/{config.EMBEDDING_MODEL_NAME}")},
        "tokenizer_version": TOKENIZER_VERSION,
        "fixtures": sorted(fixtures(dataset)),
        "retrieval": {"configs": {n: list(bench.CONFIGS[n]) for n in CONFIGS}, "repeats": REPEATS, "top_n": bench.TOP_N,
                      **{k: getattr(config, k) for k in ("TOP_K_SEMANTIC", "TOP_K_KEYWORD", "BM25_NAME_WEIGHT", "BM25_REJOIN_DOUBLED_STEMS", "RERANK_ENABLED",
                                                        "MMR_LAMBDA", "RERANK_MAX_CHARS")}},
        "code": {"rag": bench.source_hash("rag"), "eval": hashlib.sha256(b"".join(
            (bench.ROOT / "eval" / f).read_bytes().replace(b"\r\n", b"\n") for f in ("retrieval_benchmark.py", "heldout.py"))).hexdigest()[:12]},
        "libraries": {name: version(name) for name in ("rank-bm25", "nltk", "chromadb", "sentence-transformers", "torch")},
    }, problems


def blockers(dataset: dict, checkout: Path, dataset_path: Path, frozen_required: bool) -> list[str]:
    problems = review_problems(dataset) + replacement_problems(dataset) + overlap_problems(dataset["questions"], fixtures(dataset))
    current, found = identity(dataset, checkout)
    problems += found
    if not frozen_required:
        return problems
    path = freeze_path(dataset_path)
    if not path.exists():
        return problems + ["not frozen: run 'freeze' after the review"]
    frozen = json.loads(path.read_text(encoding="utf-8"))
    if frozen.get("ran_at"):
        problems.append(f"the held-out set was already run at {frozen['ran_at']}")
    if result_path(dataset, dataset_path).exists():
        problems.append(f"{result_path(dataset, dataset_path).name} exists; results are never overwritten")
    was = frozen.get("identity", {})
    problems += [f"changed since the freeze: {key}" for key in sorted(set(was) | set(current)) if current and was.get(key) != current.get(key)]
    return problems


def freeze(dataset: dict, checkout: Path, dataset_path: Path) -> None:
    if freeze_path(dataset_path).exists():
        raise SystemExit(f"{freeze_path(dataset_path).name} exists; a freeze is never overwritten")
    problems = blockers(dataset, checkout, dataset_path, frozen_required=False)
    if problems:
        raise SystemExit("cannot freeze:\n" + "\n".join(f"  - {p}" for p in problems))
    current, _ = identity(dataset, checkout)
    freeze_path(dataset_path).write_text(json.dumps({
        "frozen_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "reviewer": dataset["review"]["reviewer"],
        "command": "python -m eval.heldout run", "identity": current,
        "shared_evidence_with_dev": shared_evidence(dataset["questions"], fixtures(dataset)), "ran_at": None,
    }, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"frozen: {freeze_path(dataset_path).name}")


def run(dataset: dict, checkout: Path, dataset_path: Path) -> None:
    problems = blockers(dataset, checkout, dataset_path, frozen_required=True)
    if problems:
        raise SystemExit("held-out run refused:\n" + "\n".join(f"  - {p}" for p in problems))
    frozen = json.loads(freeze_path(dataset_path).read_text(encoding="utf-8"))
    report = bench.run(dataset, "heldout", CONFIGS, REPEATS)
    shared = set(frozen["shared_evidence_with_dev"])
    answerable = [q["id"] for q in independent_heldout(dataset) if q["refs"]]
    report["frozen"] = frozen
    report["review"] = {k: dataset["review"][k] for k in ("reviewer", "reviewed_at", "independent", "labels_sha256")}
    report["without_shared_evidence"] = {
        name: bench.aggregate([c["per_question"][i] for i in answerable if i not in shared])
        for name, c in report["configs"].items() if set(answerable) - shared}
    out = result_path(dataset, dataset_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf-8") as handle:                      # never overwrites
        json.dump(report, handle, indent=1, default=lambda o: o.item())
    out.with_suffix(".md").write_text(bench.summary(report), encoding="utf-8")
    frozen["ran_at"] = report["evaluated_at"]
    freeze_path(dataset_path).write_text(json.dumps(frozen, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(bench.summary(report))
    print(f"saved {out}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    parser.add_argument("command", choices=["check", "freeze", "run"])
    parser.add_argument("--dataset", required=True, type=Path)
    parser.add_argument("--checkout", required=True, type=Path)
    parser.add_argument("--workdir", required=True, type=Path)
    args = parser.parse_args()
    bench.isolate(args.workdir)
    dataset = bench.load_dataset(args.dataset)
    if args.command == "check":
        problems = blockers(dataset, args.checkout, args.dataset, frozen_required=True)
        print("ready to run" if not problems else "not ready:\n" + "\n".join(f"  - {p}" for p in problems))
        sys.exit(1 if problems else 0)
    (freeze if args.command == "freeze" else run)(dataset, args.checkout, args.dataset)


if __name__ == "__main__":
    main()
