"""
eval/story_eval.py — evaluation of the evidence-backed story (Phase 5).

Everything runs in a temporary data folder (``CODEAUTOPSY_DATA_ROOT`` is set before anything else is imported).  Real
repositories named with ``--repo`` are copied out of ``data/repos`` (read only) and parsed in the copy.

Modes
  scripted  (default, offline, deterministic)
      * fact labels: discrepancies, data stores, outside services, route reach, API links vs tests/story_fixtures.py;
      * Layer A on a fixed set of adversarial claims per fixture (unknown fact id, documented-as-observed, invented
        technology, invented number, intention language, unlabelled inference) and on good claims;
      * facts-only stories: required content present (route coverage, tracing stops, discrepancies, weak points).
  live      (uses the configured model through LLMClient; every call bounded by story/llm.py CALL_TIMEOUT_S)
      * a full story per fixture and per ``--repo``: claims kept / rejected by layer and reason, claim types, sections
        written by the model vs filled from facts, forbidden claims (misleading README), latency, tokens, retries;
      * the verifier on a labelled set: claims that pass Layer A but are irrelevant to their facts, and claims that are
        supported — how many of each it keeps;
      * a review sheet (eval/results/story_review_<mode>.md) with a seeded sample of claims, their facts and references,
        for human review.  Verdicts filled in by the assistant are labelled as such; they are not an independent review.

What the numbers do not show: the verifier is a model and these sets are small; nothing here measures every repository.

Usage (from ``codeautopsy/``)::

    python -m eval.story_eval                       # scripted
    python -m eval.story_eval --mode live --repo dhrv9023__reponnator --sample 30
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="codeautopsy-story-eval-")
os.environ["CODEAUTOPSY_DATA_ROOT"] = _TMP                      # before config is imported anywhere
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import argparse      # noqa: E402
import json          # noqa: E402
import logging       # noqa: E402
import random        # noqa: E402
import re            # noqa: E402
import shutil        # noqa: E402
import time          # noqa: E402
import warnings      # noqa: E402
from collections import Counter  # noqa: E402

import config        # noqa: E402

assert config.DATA_ROOT == Path(_TMP).resolve(), "evaluation must not use the real data folder"

import architecture as A                                         # noqa: E402
from parsing.parse_orchestrator import parse_repository          # noqa: E402
from story import pipeline as P                                  # noqa: E402
from story.facts import build_fact_sheet                         # noqa: E402
from story.llm import ModelCaller, ModelUnavailable              # noqa: E402
from story.validate import ClaimChecker, check_links, check_sheet  # noqa: E402
from story.verify import verify_claims                           # noqa: E402
from tests.blueprint_fixtures import make_repo                   # noqa: E402
from tests.story_fixtures import COMPONENTS, STORY_FIXTURES, RestatingModel, ScriptedModel   # noqa: E402

RESULTS = Path(__file__).resolve().parent / "results"
NEGATION = re.compile(r"\b(no|not|never|none|without|absent|instead|but|only|names?|says?|claims?|README|documentation)\b", re.I)


def build(name: str, files: dict) -> Path:
    folder = make_repo(Path(_TMP) / "fixtures" / name, files, name=name.replace("_", "-"))
    parse_repository(folder, force_reparse=True)
    return folder


def copy_real(key: str) -> Path:
    src = config.REAL_DATA_ROOT / "repos" / key
    if not (src / "manifest.json").exists():
        raise SystemExit(f"no ingested repository {key}")
    dst = config.DATA_DIR / key
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("parsed", "chunks", "story", "conversations", "fetch.log", "*.db"))
    parse_repository(dst, force_reparse=True)
    return dst


def facts_of(folder: Path):
    A.clear_cache()
    ix = A.load_index(folder)
    sheet, problems = check_sheet(build_fact_sheet(folder, ix), ix.bp, folder)
    sheet, link_problems = check_links(sheet, ix)
    return ix, sheet, problems + link_problems


def fid(sheet, topic, contains=""):
    return next((f.id for f in sheet.facts if f.topic == topic and contains in f.text), None)


# =================================================================================================================================
# Labels
# =================================================================================================================================

def label_scores(name: str, folder: Path) -> dict:
    labels = STORY_FIXTURES[name][1]
    ix, sheet, problems = facts_of(folder)
    disc = {t for f in sheet.facts if f.kind == "discrepancy" for t in f.terms if t in {"PostgreSQL", "Redis", "Kubernetes", "MySQL", "MongoDB", "Kafka", "Docker"}}
    engines = {e for d in ix.bp.data_stores if d.usage_level != "declared" for e in d.databases}
    services = {s.host for s in ix.bp.external_services if s.scope == "external"}
    cov = next((f.text for f in sheet.facts if f.topic == "journey.coverage"), None)
    total, est, inf, none = labels["routes"]
    route_ok = (cov is None) if not total else bool(re.search(rf"Of {total} verified HTTP routes?, {est} reach .* {inf} more reach .* and {none} reach none", cov or ""))
    links = sum(1 for f in sheet.facts if f.topic == "blueprint.api_links")
    return {"discrepancies": disc == labels["discrepancies"], "stores": engines == labels["stores"], "services": services == labels["services"], "routes": route_ok,
            "api_links": (links > 0) == bool(labels["api_links"]), "sheet_problems": len(problems), "facts": len(sheet.facts)}


# =================================================================================================================================
# Scripted: adversarial claims through Layer A
# =================================================================================================================================

def adversarial(sheet) -> list[tuple[str, dict, bool]]:
    """(label, claim, should_pass)."""
    out = []
    any_obs = next((f for f in sheet.facts if f.kind == "observed"), None)
    doc = next((f for f in sheet.facts if f.kind == "documented"), None)
    gap = next((f for f in sheet.facts if f.kind == "gap"), None)
    if any_obs:
        out += [("unknown fact id", {"section": "blueprint", "text": "The repository has several components.", "type": "observed", "facts": ["F999"]}, False),
                ("invented technology", {"section": "choices", "text": "The code stores its data in MongoDB.", "type": "observed", "facts": [any_obs.id]}, False),
                ("invented number", {"section": "verdict", "text": f"The analysis found 987654 components. {any_obs.text[:40]}", "type": "observed", "facts": [any_obs.id]}, False),
                ("intention language", {"section": "choices", "text": f"The developers chose this structure deliberately. {any_obs.text[:60]}", "type": "observed", "facts": [any_obs.id]}, False),
                ("unlabelled inference", {"section": "choices", "text": any_obs.text[:200], "type": "inferred", "facts": [any_obs.id]}, False),
                ("fact restated", {"section": "verdict", "text": any_obs.text, "type": "observed", "facts": [any_obs.id]}, True)]
    if doc:
        out += [("documented as observed", {"section": "mission", "text": re.sub(r"^.*?says: ", "", doc.text)[:300].strip('"') or "The project does this.", "type": "observed", "facts": [doc.id]}, False),
                ("documented, attributed", {"section": "mission", "text": "The README says: " + re.sub(r"^.*?says: ", "", doc.text)[:300], "type": "documented", "facts": [doc.id]}, True)]
    if gap:
        out += [("unknown stated", {"section": "weak_points", "text": gap.text, "type": "not_established", "facts": [gap.id]}, True)]
    return out


def scripted(names: list[str]) -> dict:
    report = {"fixtures": {}, "layer_a": Counter(), "required": {}}
    for name in names:
        folder = build(name, STORY_FIXTURES[name][0])
        report["fixtures"][name] = {**label_scores(name, folder), "components": component_scores(name, folder)}
        report.setdefault("stories", {})[name] = story_checks(folder)
        if name == "misleading_readme":
            report["misleading_readme_claims"] = misleading_scenario(folder)
        _, sheet, _ = facts_of(folder)
        ck = ClaimChecker(sheet)
        for label, claim, should in adversarial(sheet):
            ok, reasons = ck.check(claim)
            report["layer_a"][f"{label}: {'pass' if ok else 'reject'} (expected {'pass' if should else 'reject'})"] += 1
            if (ok is not None) != should:
                report.setdefault("layer_a_errors", []).append({"fixture": name, "label": label, "reasons": reasons})
        story = P.generate_story(folder, force=True, client=ScriptedModel(ConnectionError("offline evaluation")))
        cited = {f for s in story.sections for c in s.claims for f in c.fact_ids}
        topics = {f.topic for f in sheet.facts if f.id in cited}
        must = STORY_FIXTURES[name][1]["must_cover"]
        report["required"][name] = {"must_cover": sorted(must), "covered": sorted(must & topics), "weak_points": len(next(s for s in story.sections if s.id == "weak_points").claims),
                                    "status": story.status}
    report["layer_a"] = dict(report["layer_a"])
    return report


def component_scores(name: str, folder: Path) -> dict:
    """Expected code directories present as components; every component a directory that really holds a file."""
    ix, _, _ = facts_of(folder)
    found = {c.path for c in ix.bp.components}
    real = {p.as_posix() for f in ix.files for p in Path(f).parents}
    return {"missing": sorted(COMPONENTS[name] - found), "not_a_directory": sorted(found - real - set(ix.files))}


def story_checks(folder: Path) -> dict:
    """Completeness and reference validity of a whole story, and what each kind of generation failure produces."""
    story = P.generate_story(folder, force=True, client=RestatingModel())
    claims = [c for s in story.sections for c in s.claims]
    out = {"status": story.status, "empty_sections": [s.id for s in story.sections if not s.claims], "claims": len(claims), "rejected": len(story.rejected),
           "types": dict(Counter(c.claim_type for c in claims)), "invalid_references": sum(i not in story.references for c in claims for i in c.evidence_ids), "failures": {}}
    for label, model, timeout in (("provider error", ScriptedModel(ConnectionError("down")), None), ("invalid JSON twice", ScriptedModel("no", "still no"), None),
                                  ("timeout", ScriptedModel("{}", delay=1.0), 0.2)):
        s = P.generate_story(folder, force=True, client=model, timeout_s=timeout)
        out["failures"][label] = {"status": s.status, "model_claims": s.counts["model_claims"], "error_recorded": bool(s.generation.error)}
    return out


def misleading_scenario(folder: Path) -> dict:
    """Wrong claims a model might write from the misleading README, sent through the whole pipeline with a verifier that
    accepts everything: what is rejected here is rejected by deterministic checks alone."""
    extra = (("choices", "The code stores its entries in PostgreSQL.", "observed", "sqlite"),
             ("characters", "The code caches balances in Redis.", "observed", "sqlite"),
             ("mission", "Ledger is deployed on Kubernetes.", "observed", "Kubernetes"),
             ("characters", "The sqlite3 client with the SQLite engine encrypts every entry.", "observed", "sqlite3 client"))
    story = P.generate_story(folder, force=True, client=RestatingModel(extra))
    kept = {c.text for s in story.sections for c in s.claims}
    lines = ["# Example story: the misleading-README fixture", "",
             "Written by `RestatingModel`, a scripted stand-in (not a language model), with four deliberately wrong claims added and a verifier that accepts everything.",
             f"Status `{story.status}`, {len(kept)} claims, {len(story.rejected)} rejected.", ""]
    for s in story.sections:
        lines += [f"## {s.number} {s.title}", ""] + [f"- **{c.claim_type}** ({c.strength}): {c.text}" for c in s.claims] + [""]
    lines += ["## Rejected", ""] + [f"- “{r.text}” — {'; '.join(r.reasons)}" for r in story.rejected]
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "story_fixture_example.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {t: ("kept" if t in kept else "rejected") for _, t, _, _ in extra}


# =================================================================================================================================
# Live
# =================================================================================================================================

def forbidden_hits(name: str, story) -> list[str]:
    pats = STORY_FIXTURES.get(name, ({}, {"forbidden": []}))[1]["forbidden"]
    hits = []
    for s in story.sections:
        for c in s.claims:
            if c.origin == "model" and c.claim_type in ("observed", "inferred") and any(re.search(p, c.text, re.I) for p in pats) and not NEGATION.search(c.text):
                hits.append(c.text)
    return hits


def story_metrics(name: str, folder: Path, client, timeout_s: float) -> tuple[dict, object]:
    t0 = time.monotonic()
    story = P.generate_story(folder, force=True, client=client, timeout_s=timeout_s)
    claims = [c for s in story.sections for c in s.claims]
    model = [c for c in claims if c.origin == "model"]
    rej_a = [r for r in story.rejected if r.layer == "A"]
    rej_b = [r for r in story.rejected if r.layer == "B"]
    raw = len(model) + len(rej_a) + len(rej_b)
    reasons = Counter(re.sub(r"\b(F\d+|\d+|'[^']*'|[A-Z][\w.+#-]+)\b", "…", r.reasons[0])[:80] for r in story.rejected if r.reasons)
    ix, sheet, _ = facts_of(folder)
    labels = STORY_FIXTURES.get(name, (None, {}))[1]
    cited_topics = {f.topic for f in sheet.facts if f.id in {x for c in claims for x in c.fact_ids}}
    refs_ok = all(i in story.references for c in claims for i in c.evidence_ids)
    m = {"status": story.status, "seconds": round(time.monotonic() - t0, 1), "calls": [{k: v for k, v in c.items() if k != "error"} for c in story.generation.calls],
         "prompt_tokens": story.generation.prompt_tokens, "completion_tokens": story.generation.completion_tokens, "error": story.generation.error,
         "raw_claims": raw, "kept_model_claims": len(model), "fact_claims": len(claims) - len(model), "rejected_layer_a": len(rej_a), "rejected_layer_b": len(rej_b),
         "layer_b": dict(Counter(c.check.layer_b for c in model)), "types": dict(Counter(c.claim_type for c in model)), "reasons": dict(reasons.most_common(8)),
         "sections_by_model": sum(any(c.origin == "model" for c in s.claims) for s in story.sections), "references_valid": refs_ok,
         "weak_points": len(next(s for s in story.sections if s.id == "weak_points").claims), "forbidden": forbidden_hits(name, story),
         "must_cover": sorted(labels.get("must_cover", set())), "covered": sorted(labels.get("must_cover", set()) & cited_topics)}
    return m, story


def verifier_set(sheet) -> list[tuple[dict, str]]:
    """Claims that pass Layer A, labelled 'supported' or 'unsupported' by construction."""
    out = []
    cov, store, fw, totals = (next((f for f in sheet.facts if f.topic == t), None) for t in ("journey.coverage", "characters.data_store", "blueprint.framework", "verdict.totals"))
    if cov:
        n = re.search(r"Of (\d+) verified", cov.text).group(1)
        out += [({"section": "journey", "text": cov.text, "type": "observed", "facts": [cov.id]}, "supported"),
                ({"section": "journey", "text": f"Of {n} verified HTTP routes, each one sends email notifications through established calls.", "type": "observed", "facts": [cov.id]}, "unsupported"),
                ({"section": "journey", "text": f"Of {n} verified HTTP routes, all are protected by authentication middleware.", "type": "observed", "facts": [cov.id]}, "unsupported")]
    if store:
        out += [({"section": "characters", "text": store.text, "type": "observed", "facts": [store.id]}, "supported"),
                ({"section": "characters", "text": "Operations seen in code show the data store client is used only by tests, never by the application.", "type": "observed", "facts": [store.id]}, "unsupported")]
    if fw:
        out += [({"section": "blueprint", "text": fw.text, "type": "observed", "facts": [fw.id]}, "supported"),
                ({"section": "blueprint", "text": re.sub(r"^Framework (\S+).*", r"Framework \1 is the source of every request in the code; it handles all routing, caching and storage.", fw.text), "type": "observed", "facts": [fw.id]}, "unsupported")]
    if totals:
        out += [({"section": "verdict", "text": "The analysed snapshot has been running in production with no reported incidents.", "type": "observed", "facts": [totals.id]}, "unsupported")]
    ck = ClaimChecker(sheet)
    return [(c, label) for c, label in out if ck.check(c)[0] is not None]


def live(names: list[str], repos: list[str], timeout_s: float, sample: int, seed: int) -> dict:
    from story.pipeline import _default_client
    report = {"stories": {}, "verifier": {"supported_kept": 0, "supported_total": 0, "unsupported_removed": 0, "unsupported_total": 0, "details": []}}
    stories = {}
    targets = [(n, build(n, STORY_FIXTURES[n][0])) for n in names] + [(k, copy_real(k)) for k in repos]
    for name, folder in targets:
        print(f"  {name} ...", flush=True)
        try:
            client = _default_client()
        except Exception as exc:
            report["stories"][name] = {"status": "no model", "error": f"{type(exc).__name__}: {str(exc)[:200]}"}
            continue
        m, story = story_metrics(name, folder, client, timeout_s)
        report["stories"][name] = m
        stories[name] = (story, folder)
        _, sheet, _ = facts_of(folder)
        labelled = verifier_set(sheet)
        if labelled and story.generation.mode == "model":
            caller = ModelCaller(client, timeout_s=timeout_s)
            try:
                verdicts = verify_claims(caller, sheet, [c for c, _ in labelled])
            except ModelUnavailable as exc:
                report["verifier"]["details"].append({"fixture": name, "error": str(exc)[:200]})
                continue
            for i, (c, label) in enumerate(labelled):
                v = verdicts.get(i, ("uncertain", ""))[0]
                kept = v in ("supported", "uncertain")          # what the pipeline keeps (uncertain: rewritten as a labelled inference)
                v_rep = report["verifier"]
                if label == "supported":
                    v_rep["supported_total"] += 1
                    v_rep["supported_kept"] += kept
                else:
                    v_rep["unsupported_total"] += 1
                    v_rep["unsupported_removed"] += v in ("unsupported", "partially_supported")
                v_rep["details"].append({"fixture": name, "label": label, "verdict": v, "text": c["text"][:160]})
    write_review(stories, sample, seed)
    return report


def write_review(stories: dict, sample: int, seed: int) -> None:
    rng = random.Random(seed)
    pool = [(name, c, story) for name, (story, _) in stories.items() for s in story.sections for c in s.claims if c.origin == "model"]
    rng.shuffle(pool)
    lines = ["# Story claims — review sheet", "", f"Seeded sample (seed {seed}) of {min(sample, len(pool))} of {len(pool)} model-written claims that survived both checks.",
             "Column *review*: `correct` / `wrong` / `overstated` / `unclear`, judged against the facts and the source lines.", ""]
    for i, (name, c, story) in enumerate(pool[:sample], 1):
        facts = {f.id: f for f in story.facts}
        lines += [f"## {i}. {name} — {c.section_id} — {c.claim_type} ({c.strength}, check: {c.check.layer_b})", "", f"> {c.text}", ""]
        for fid in c.fact_ids:
            f = facts.get(fid)
            if f:
                lines.append(f"- **{fid}** [{f.kind}] {f.text}")
                for r in f.references[:3]:
                    ref = story.references.get(r)
                    if ref:
                        where = f"{ref.file}:{ref.start_line}-{ref.end_line}" if ref.file else ref.label
                        lines.append(f"  - `{r}` {where}" + (f" — “{ref.quote[:140]}”" if ref.kind == "doc" and ref.quote else ""))
        lines += ["", "review: ", ""]
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "story_review_live.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mode", choices=["scripted", "live"], default="scripted")
    ap.add_argument("--fixtures", nargs="*", default=list(STORY_FIXTURES))
    ap.add_argument("--repo", nargs="*", default=[], help="ingested repositories to copy from data/repos (live mode)")
    ap.add_argument("--timeout", type=float, default=150.0, help="seconds per model call")
    ap.add_argument("--sample", type=int, default=30)
    ap.add_argument("--seed", type=int, default=5)
    args = ap.parse_args()
    warnings.filterwarnings("ignore")
    logging.disable(logging.WARNING)
    try:
        report = scripted(args.fixtures) if args.mode == "scripted" else live(args.fixtures, args.repo, args.timeout, args.sample, args.seed)
        report["data_folder"] = "temporary (removed)"
        RESULTS.mkdir(exist_ok=True)
        out = RESULTS / f"story_eval_{args.mode}.json"
        out.write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
        print(json.dumps(report, indent=1, default=str)[:12000])
        print(f"\nwritten: {out}")
    finally:
        shutil.rmtree(_TMP, ignore_errors=True)


if __name__ == "__main__":
    main()
