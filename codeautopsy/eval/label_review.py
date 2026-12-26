"""
eval/label_review.py — hand a dataset's labels to a human, and record what the human decided.

    python -m eval.label_review package --dataset D.json --checkout DIR --out REVIEW.md [--flags F.json] [--previous OLD.md] [--chunks C.jsonl] [--blind [--withhold ID ...]]
    python -m eval.label_review record  --dataset D.json --review REVIEW.md --reviewer "Name" --independent

The package is built from the dataset and the source, and holds no retrieval output. With ``--chunks``, the note on
references that no chunk holds is computed from that index instead of the dataset's ``not_indexed`` flag, which
records the index the label was written against. ``--blind`` builds the copy for an independent reviewer: no label
author's flags, no earlier verdicts, no revision history and no split. ``record`` writes the
reviewer, the time and every verdict into the dataset. Held-out runs stay locked until every label is cleared,
and any later edit to a question or label removes the clearance. Verdicts are for a human reviewer, not for the
program or assistant that wrote the labels.
"""

import argparse
import hashlib
import io
import json
import re
import tokenize
from datetime import datetime, timezone
from pathlib import Path

VERDICTS = ("approved", "correct with edits", "incorrect", "ambiguous", "unanswerable")
MAX_EXCERPT = 60        # longer symbols are shown around the anchor


def sha(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def labels_sha(questions: list) -> str:
    return sha(questions)


def clears(question: dict, verdict: str) -> bool:
    """"unanswerable" confirms a label with no references; on an answerable one it means the label is wrong."""
    return verdict == "approved" or (verdict == "unanswerable" and not question["refs"])


def is_reviewed(dataset: dict) -> bool:
    """True for a dataset with no review record (older sets) or one a human cleared, unchanged since."""
    review = dataset.get("review")
    if review is None:
        return True
    return review.get("status") == "human_reviewed" and review.get("labels_sha256") == labels_sha(dataset["questions"])


def review_problems(dataset: dict) -> list[str]:
    """Why the review record does not allow a held-out run. Empty means it does."""
    review = dataset.get("review")
    if not review:
        return ["no human review metadata"]
    problems = [f"review metadata is missing: {k}" for k in ("reviewer", "reviewed_at", "independent", "verdicts", "labels_sha256") if not review.get(k)]
    if review.get("status") != "human_reviewed":
        problems.append(f"labels are not cleared (status: {review.get('status')})")
    if review.get("labels_sha256") and review["labels_sha256"] != labels_sha(dataset["questions"]):
        problems.append("questions or labels changed after the review")
    given = review.get("verdicts") or {}
    pending = [q["id"] for q in dataset["questions"] if not clears(q, given.get(q["id"], {}).get("verdict", ""))]
    if given and pending:
        problems.append(f"{len(pending)} question(s) without a clearing verdict: {', '.join(pending[:8])}")
    return problems


def definitions(source: str) -> dict:
    """{"name" or "Class.method": (first line, last line)}, decorators included.

    Works on tokens rather than ``ast``, so it can read syntax newer than the Python running it.
    """
    found, stack, depth, decorated, pending, last, start_of_line = {}, [], 0, None, None, 1, True
    tokens = tokenize.generate_tokens(io.StringIO(source).readline)
    for token in tokens:
        if token.type in (tokenize.NL, tokenize.COMMENT):
            continue
        if pending and token.type != tokenize.INDENT:          # a one-line body: it ended at its NEWLINE
            found.setdefault(pending[0], (pending[1], last))
            pending = None
        if token.type == tokenize.INDENT:
            depth += 1
            if pending:
                stack.append((*pending, depth))
                pending = None
        elif token.type == tokenize.DEDENT:
            depth -= 1
            while stack and stack[-1][2] > depth:
                name, first, _ = stack.pop()
                found.setdefault(name, (first, last))
        elif token.type == tokenize.NEWLINE:
            last, start_of_line = token.start[0], True
            continue
        elif start_of_line:
            start_of_line = False
            if token.string == "@":
                decorated = decorated or token.start[0]
            else:
                word = next(tokens) if token.string == "async" else token
                if word.string in ("def", "class"):
                    name = ".".join([*(n.split(".")[-1] for n, _, _ in stack), next(tokens).string])
                    rest = next(tokens)
                    while rest.type != tokenize.NEWLINE:
                        rest = next(tokens)
                    pending, last, start_of_line = (name, decorated or token.start[0]), rest.start[0], True
                decorated = None
    return found


def symbol_range(source: str, symbol: str) -> tuple[int, int] | None:
    return definitions(source).get(symbol)


def read_verdicts(review: str) -> dict:
    """{question id: {"verdict", "notes", "label_hash"}} from a review file."""
    found, current = {}, None
    for line in review.splitlines():
        heading = re.match(r"## (\S+) — ", line)
        if heading:
            current = found.setdefault(heading.group(1), {"verdict": "", "notes": "", "label_hash": ""})
        elif current is None:
            continue
        elif line.startswith("Label hash:"):
            current["label_hash"] = line.split(":", 1)[1].strip()
        elif line.startswith("Verdict:"):
            current["verdict"] = " ".join(line.split(":", 1)[1].strip().strip("_ .").lower().split())
        elif line.startswith("Notes:"):
            current["notes"] = line.split(":", 1)[1].strip()
    return found


def package(dataset: dict, checkout: Path, flags: dict | None = None, previous: str = "", chunks: list | None = None,
            blind: bool = False, withhold: tuple = ()) -> str:
    repo, flags, earlier = dataset["repository"], flags or {}, read_verdicts(previous)
    held = None
    if blind and (flags or previous or chunks is None):
        raise SystemExit("a blind package takes --chunks, and neither --flags nor --previous")
    if chunks is not None:
        from eval.retrieval_benchmark import EXACT, SUMMARY, evidence
        found = evidence(dataset["questions"], chunks)
        held = {qid: [bool(f[EXACT]) for f in refs] for qid, refs in found.items()}
        kinds = {qid: ["exact line: an indexed piece of code holds it" if f[EXACT]
                       else "summary only: no indexed piece holds this exact line, a class or file summary stands for it" if f[SUMMARY]
                       else "neither: no indexed piece or summary supports it" for f in refs] for qid, refs in found.items()}
    out = [f"# Label review: {repo['owner']}/{repo['name']} {repo['tag']}", "",
           f"Dataset `{dataset['version']}`, commit `{repo['commit']}`. Status: **pending human review**.", "",
           dataset.get("provenance", ""), "",
           *[line for r in dataset.get("revisions", []) for line in
             (f"**Revised in `{r['version']}`** ({', '.join(r['changed'])}): {r['basis']}", "")],
           "## How to review", "",
           "Judge each label against the source, not against search results: do not open `eval/results` first. Excerpts are below; "
           "open the files at the pinned commit for anything more, including to look for references that are missing.", "",
           "Write one of these after `Verdict:`, and anything to change after `Notes:`.", "",
           "| Verdict | Meaning |", "|---|---|",
           "| Approved | Question, answer, references and grades are right and complete enough. |",
           "| Correct with edits | The question is usable once the answer, references or grades are changed as noted. |",
           "| Incorrect | The label is wrong. |",
           "| Ambiguous | The question has no single fair answer. |",
           "| Unanswerable | The repository cannot answer it. |", "",
           "Only `Approved`, or `Unanswerable` on a question that has no references, clears a label. After other verdicts, edit the "
           "dataset JSON (or remove the question) and build a new package with `--previous this_file`: verdicts on unchanged "
           "questions carry over.", "",
           "Grades: 2 answers the question, 1 supports it. Flags marked *label author* come from the assistant that wrote the labels; "
           "they are leads to check, not findings of a reviewer.", "",
           "```", 'python -m eval.label_review record --dataset <dataset.json> --review <this file> --reviewer "Your name" --independent', "```", "",
           "`--independent` states that you did not write these labels.", ""]
    if blind:
        out = blind_header(repo, dataset["version"])
    for q in dataset["questions"]:
        digest = sha(q)[:16]
        kept = earlier.get(q["id"], {})
        kept = kept if kept.get("label_hash") == digest else {}
        if q["id"] in withhold:
            out += [f"## {q['id']} — {q['category']}", "", f"Label hash: {digest}", "",
                    "Not included in this file. The project owner arranges its review separately.", "",
                    "Verdict: ____", "", "Notes: ", ""]
            continue
        heading = f"## {q['id']} — {q['category']}" + ("" if blind else f" ({q['split']})")
        out += [heading, "", f"Label hash: {digest}", "", f"**Question:** {q['question']}", "",
                f"**Proposed as answerable:** {'yes' if q['refs'] else 'no'}", "", f"**Proposed answer:** {q['expected']}", ""]
        if not q["refs"]:
            out += [f"**Proposed reason it is unanswerable:** {q.get('unanswerable_because', '')}", ""]
        if not blind:
            out += [f"**Possible ambiguity (label author):** {flags.get(q['id'], 'none noticed')}", ""]
        for number, ref in enumerate(q["refs"]):
            missing = not blind and (ref.get("not_indexed") if held is None else not held[q["id"]][number])
            source = (checkout / ref["file"]).read_text(encoding="utf-8")
            lines = source.splitlines()
            span = symbol_range(source, ref["symbol"]) if ref["symbol"] else None
            first, last = span or (ref["line"], ref["line"])
            if not span:
                first, last = max(1, ref["line"] - 5), min(len(lines), ref["line"] + 15)
            elif last - first >= MAX_EXCERPT:
                first, last = max(first, ref["line"] - 10), min(last, ref["line"] + MAX_EXCERPT - 10)
            out += [f"**Grade {ref['grade']}** — `{ref['file']}`", "",
                    f"- Symbol: `{ref['symbol'] or '(module level)'}`" + (f", lines {span[0]}–{span[1]}" if span else ""),
                    f"- Anchor, line {ref['line']}: `{ref['anchor']}`",
                    f"- Reason: {ref['reason']}",
                    *(["- **Not in any chunk:** retrieval cannot find this evidence, so it lowers the best possible recall."] if missing else []),
                    *([f"- **WARNING: the anchor line is outside this symbol, so the recorded line is wrong.**"]
                      if span and not span[0] <= ref["line"] <= span[1] else []), "",
                    "```python", *[f"{n:5d}{'>' if n == ref['line'] else ' '} {lines[n - 1]}" for n in range(first, last + 1)], "```", ""]
            if blind:
                out += [f"Reference type: {kinds[q['id']][number]}", "", "Reference check: ____", "", "Reference reasoning: ", ""]
        out += [f"Verdict: {kept.get('verdict') or '____'}", "", f"Notes: {kept.get('notes', '')}", ""]
    return "\n".join(out)


def blind_header(repo: dict, version: str) -> list[str]:
    return [f"# Independent label review: {repo['owner']}/{repo['name']} {repo.get('tag', '')}", "",
            f"Dataset `{version}`, commit `{repo['commit']}`. Status: **pending human review**.", "",
            "Each question below has a proposed answer and the source lines said to support it. Decide from the source "
            "whether that is true. Nothing here has been approved.", "",
            "## How to review", "",
            "1. Read the question and decide what a correct answer must show.",
            "2. Check every claim in the proposed answer against the source at the commit above.",
            "3. For each reference, open the file. The `>` line must be in the named function or class and must itself "
            "show what the reason says. Then fill `Reference check:` with one of:", "",
            "| Reference check | Meaning |", "|---|---|",
            "| exact | The marked line supports the claim, and the reference type is `exact line` |",
            "| summary | A class or file summary supports the claim but does not contain the line (type `summary only`) |",
            "| unsupported | The cited source does not support the answer |",
            "| wrong anchor | The location is wrong, or more evidence is needed (say what) |",
            "| ambiguous | You cannot tell with confidence |", "",
            "Never write `exact` for a reference whose type is `summary only`. Look also for evidence that is missing.", "",
            "4. Then write the question's `Verdict:` (one of the five below) and your reasons after `Notes:`, on one line.", "",
            "| Verdict | Meaning |", "|---|---|",
            "| Approved | Question, answer, references and grades are right and complete enough |",
            "| Correct with edits | Usable once the answer, references or grades are changed as you note |",
            "| Incorrect | The label is wrong |",
            "| Ambiguous | The question has no single fair answer |",
            "| Unanswerable | The repository cannot answer it |", "",
            "Do not approve a question with a reference you marked unsupported, wrong anchor or ambiguous. Grades: 2 "
            "answers the question, 1 supports it. Leave `Label hash:` lines and headings as they are.", ""]


def record(dataset: dict, review: str, reviewer: str, independent: bool) -> dict:
    """Write the reviewer's decisions into the dataset. Raises SystemExit if they cannot be accepted."""
    if not reviewer.strip():
        raise SystemExit("not recorded: the reviewer must be named")
    if not independent:
        raise SystemExit("not recorded: pass --independent to state that you did not write these labels")
    given = read_verdicts(review)
    verdicts = {}
    for q in dataset["questions"]:
        item = given.get(q["id"], {})
        verdict = item.get("verdict", "")
        if not verdict:
            continue
        if verdict not in VERDICTS:
            raise SystemExit(f"not recorded: {q['id']}: unknown verdict {verdict!r}; use one of {', '.join(VERDICTS)}")
        if item["label_hash"] != sha(q)[:16]:
            raise SystemExit(f"not recorded: {q['id']} changed since this package was built; build it again")
        verdicts[q["id"]] = {"verdict": verdict, "notes": item["notes"]}
    if not verdicts:
        raise SystemExit("not recorded: the file holds no verdicts")
    cleared = all(clears(q, verdicts.get(q["id"], {}).get("verdict", "")) for q in dataset["questions"])
    dataset["review"] = {"status": "human_reviewed" if cleared else "review_incomplete", "reviewer": reviewer.strip(),
                         "reviewed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "independent": True,
                         "verdicts": verdicts, "labels_sha256": labels_sha(dataset["questions"])}
    return dataset


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    parser.add_argument("command", choices=["package", "record"])
    parser.add_argument("--dataset", required=True, type=Path)
    parser.add_argument("--checkout", type=Path)
    parser.add_argument("--review", type=Path)
    parser.add_argument("--reviewer", default="")
    parser.add_argument("--independent", action="store_true")
    parser.add_argument("--flags", type=Path)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--chunks", type=Path)
    parser.add_argument("--blind", action="store_true")
    parser.add_argument("--withhold", nargs="*", default=[])
    args = parser.parse_args()
    dataset = json.loads(args.dataset.read_text(encoding="utf-8"))
    if args.command == "package":
        if args.out.exists():
            raise SystemExit(f"{args.out} exists; choose a new name")
        flags = json.loads(args.flags.read_text(encoding="utf-8")) if args.flags else None
        previous = args.previous.read_text(encoding="utf-8") if args.previous else ""
        args.out.parent.mkdir(parents=True, exist_ok=True)
        chunks = [json.loads(line) for line in args.chunks.read_text(encoding="utf-8").splitlines()] if args.chunks else None
        args.out.write_text(package(dataset, args.checkout, flags, previous, chunks, args.blind, tuple(args.withhold)), encoding="utf-8")
        return
    reviewed = record(dataset, args.review.read_text(encoding="utf-8"), args.reviewer, args.independent)
    args.dataset.write_text(json.dumps(reviewed, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"recorded {len(reviewed['review']['verdicts'])} verdicts; status: {reviewed['review']['status']}")
    for problem in review_problems(reviewed):
        print("  still blocked:", problem)


if __name__ == "__main__":
    main()
