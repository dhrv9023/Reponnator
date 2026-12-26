"""
eval/fixtures.py — held-out questions that were used while building the system, and so no longer test it.

The dataset keeps them as written (same ids, labels and ``split``); this registry is what takes them out of the
held-out set. It is keyed by repository, so a new dataset version cannot quietly put one back. A freeze is refused
until each has ``replaced_by`` naming a new held-out question written without sight of any retrieval result.
"""

FIXTURES = {
    ("mealie-recipes", "mealie"): {
        "m36": {"reason": "used as a structural-indexing fixture", "replaced_by": None},
        "m38": {"reason": "used as a structural-indexing fixture", "replaced_by": None},
    },
}


def fixtures(dataset: dict) -> dict:
    repo = dataset.get("repository") or {}
    return FIXTURES.get((repo.get("owner"), repo.get("name")), {})


def independent_heldout(dataset: dict) -> list[dict]:
    used = fixtures(dataset)
    return [q for q in dataset["questions"] if q["split"] == "heldout" and q["id"] not in used]


def replacement_problems(dataset: dict) -> list[str]:
    used, problems, taken = fixtures(dataset), [], set()
    independent = {q["id"]: q for q in independent_heldout(dataset)}
    questions = {q["id"]: q for q in dataset["questions"]}
    for qid, entry in used.items():
        if qid not in questions:
            continue
        new = entry["replaced_by"]
        if new not in independent or new in taken or bool(independent[new]["refs"]) != bool(questions[qid]["refs"]):
            problems.append(f"{qid} is a development fixture and has no independent held-out replacement")
        taken.add(new)
    return problems
