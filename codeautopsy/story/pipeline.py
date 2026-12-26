"""
story/pipeline.py — the evidence-backed story, end to end (Phase 5).

    RepoBlueprint ─► fact sheet (story/facts.py) ─► Layer A sheet check ─► claim generation (model, story/generate.py)
                  ─► Layer A per claim (story/validate.py) ─► Layer B support check (model, story/verify.py)
                  ─► assembly: sections, required content, evidence strength ─► story/evidence_story.json (+ history)

Failure handling
* No blueprint, or a blueprint this version cannot read: raises; nothing is written.
* The model cannot be created or does not answer (timeout, provider error, invalid JSON after the bounded retries):
  a **facts-only** story is written — the facts stated directly, status ``facts_only``, the error recorded.  It is never
  labelled as a generated narrative, and the API job is marked failed.
* The verifier fails: claims that passed Layer A are kept with ``layer_b = not_run`` and the story is ``unverified``.
* A section the model left empty, or a required fact it did not cover (route coverage, where tracing stops, every
  discrepancy, the weak points), is filled with the fact itself (``origin = fact``) and the story is ``partial``.

Caching and versions
* cache key = sha256(fact sheet digest, which includes the blueprint hash | prompt version | facts version | story schema |
  provider:model).  A story with the same key is reused unless ``force``.
* Every story records the commit, blueprint hash, schema, prompt and facts versions and the model.  GET compares them with
  the current blueprint and code: a story from another blueprint or another generator version is returned with
  ``is_current = false`` and the reasons, and the UI says so.  Earlier stories are kept in ``story/history/``.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from story.facts import build_fact_sheet
from story.generate import generate_claims
from story.llm import ModelCaller, ModelUnavailable
from story.schema import (FACTS_VERSION, PROMPT_VERSION, SECTION_IDS, SECTIONS, STORY_SCHEMA_VERSION, Check, Claim, Fact, FactSheet, Generation, RejectedClaim,
                          Section, Story, StoryEnvelope, ViewRef)
from story.validate import HEDGE, ClaimChecker, check_links, check_sheet
from story.verify import verify_claims

logger = logging.getLogger(__name__)

STORY_DIR = "story"
STORY_FILE = "evidence_story.json"
LEGACY_FILE = "story_output.json"          # Phase 7 narrative; never shown again
HISTORY_DIR = "history"
HISTORY_KEEP = 10

SECTION_LINKS = {
    "blueprint": [ViewRef(view="components", label="Components view"), ViewRef(view="context", label="Context view")],
    "journey": [ViewRef(view="flow", label="Request flow")],
    "characters": [ViewRef(view="context", label="Context view")],
    "choices": [ViewRef(view="deployment", label="Deployment view")],
}
#: fact topics that a section must cover; a missing one is added as a fact claim
REQUIRED = {"journey": ("journey.coverage", "journey.stops", "journey.no_routes"), "weak_points": ("choices.discrepancy",)}

ProgressFn = Callable[[int, str], None]


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def cache_key(sheet: FactSheet, provider: Optional[str], model: Optional[str]) -> str:
    return hashlib.sha256(f"{sheet.digest}|{PROMPT_VERSION}|{FACTS_VERSION}|{STORY_SCHEMA_VERSION}|{provider}:{model}".encode()).hexdigest()


# =================================================================================================================================
# Evidence strength
# =================================================================================================================================

_ORDER = ["none", "limited", "moderate", "strong"]


def _level(conf: float) -> str:
    return "strong" if conf >= 0.85 else "moderate" if conf >= 0.6 else "limited"


def fact_strength(sheet: FactSheet, f: Fact) -> str:
    if f.kind == "gap":
        return "none"
    confs = [1.0 if (r := sheet.references[i]).kind in ("doc", "analysis") else (r.confidence or 0.0) for i in f.references if i in sheet.references]
    best = _level(max(confs)) if confs else "limited"
    return min(best, "moderate", key=_ORDER.index) if f.basis == "inferred" else best


def claim_strength(sheet: FactSheet, facts: list[Fact], ctype: str, support: str) -> str:
    if ctype == "not_established":
        return "none"
    levels = [fact_strength(sheet, f) for f in facts if f.kind != "gap"] or ["limited"]
    s = min(levels, key=_ORDER.index)
    if ctype == "inferred" or support in ("partially_supported", "uncertain"):
        s = min(s, "limited", key=_ORDER.index)
    return s if s != "none" else "limited"


# =================================================================================================================================
# Assembly
# =================================================================================================================================

def _type_of_fact(f: Fact) -> str:
    return {"documented": "documented", "observed": "observed", "discrepancy": "observed", "gap": "not_established"}[f.kind]


def _limitations(sheet: FactSheet, facts: list[Fact], ctype: str) -> list[str]:
    out = []
    if ctype == "documented":
        out.append("States what the documentation says, not what the code does.")
    if ctype == "inferred":
        out.append("An inference from the cited facts; no single fact states it.")
    if any(f.basis == "inferred" for f in facts):
        out.append("Rests on at least one inferred link (a matched route or a module-level instance), not a proven call.")
    if any(f.kind == "discrepancy" for f in facts):
        out.append("“Not found” covers the ingested files only; skipped files were not searched.")
    if not sheet.pinned:
        out.append("The analysis is not pinned to a commit.")
    return out


class _Assembler:
    def __init__(self, sheet: FactSheet):
        self.sheet = sheet
        self.facts = {f.id: f for f in sheet.facts}
        self.claims: dict[str, list[Claim]] = {s: [] for s in SECTION_IDS}
        self.filled: set[str] = set()                   # sections that received fact claims to cover a gap

    def add(self, section: str, text: str, ctype: str, fids: list[str], origin: str, support: str = "not_run", reason: Optional[str] = None, notes: Optional[list[str]] = None) -> Claim:
        facts = [self.facts[i] for i in fids]
        refs = list(dict.fromkeys(r for f in facts for r in f.references))
        num = next(n for sid, n, _, _ in SECTIONS if sid == section)
        cid = f"c{num}_" + hashlib.sha1(f"{section}|{text}".encode()).hexdigest()[:8]
        notes = list(notes or [])
        if support == "not_run" and origin == "model":
            notes.append("The claim-support check did not run for this claim.")
        if support == "partially_supported":
            notes.append(f"Only partly supported by the cited facts: {reason}" if reason else "Only partly supported by the cited facts.")
        c = Claim(claim_id=cid, section_id=section, text=text, claim_type=ctype, origin=origin, fact_ids=fids, evidence_ids=refs,
                  blueprint_refs=list(dict.fromkeys(e for f in facts for e in f.entities)), views=list({(v.view, v.node, v.edge, v.entry): v for f in facts for v in f.views}.values())[:6],
                  strength=claim_strength(self.sheet, facts, ctype, support), check=Check(layer_b=support, layer_b_reason=reason, notes=notes), limitations=_limitations(self.sheet, facts, ctype))
        self.claims[section].append(c)
        return c

    def add_fact(self, section: str, f: Fact, checker: ClaimChecker) -> None:
        ok, _ = checker.check({"section": section, "text": f.text, "type": _type_of_fact(f), "facts": [f.id]})
        if ok is not None:                                        # a fact sentence fails Layer A only if it repeats an earlier claim
            self.add(section, f.text, _type_of_fact(f), [f.id], "fact")
            self.filled.add(section)

    def cited(self, section: Optional[str] = None) -> set[str]:
        secs = [section] if section else SECTION_IDS
        return {fid for s in secs for c in self.claims[s] for fid in c.fact_ids}

    def complete(self, checker: ClaimChecker) -> None:
        """Required content: every section non-empty; journey coverage and tracing stops; every discrepancy; weak points ≥ 2."""
        for section, topics in REQUIRED.items():
            for f in self.sheet.facts:
                if f.topic in topics and f.id not in (self.cited(section) if section != "weak_points" else self.cited("weak_points") | self.cited("choices")):
                    self.add_fact(section, f, checker)
        gaps = [f for f in self.sheet.facts if f.kind in ("gap", "discrepancy") and "weak_points" in f.sections]
        for f in gaps:
            if len(self.claims["weak_points"]) >= 2:
                break
            if f.id not in self.cited("weak_points"):
                self.add_fact("weak_points", f, checker)
        for section in SECTION_IDS:
            if not self.claims[section]:
                for f in [f for f in self.sheet.facts if f.sections and f.sections[0] == section][:4] or [f for f in self.sheet.facts if section in f.sections][:3]:
                    self.add_fact(section, f, checker)

    def sections(self, notes: dict[str, str]) -> list[Section]:
        return [Section(id=sid, number=n, title=t, purpose=p, claims=self.claims[sid], links=SECTION_LINKS.get(sid, []), note=notes.get(sid)) for sid, n, t, p in SECTIONS]


def facts_only_sections(sheet: FactSheet) -> tuple[list[Section], _Assembler]:
    a = _Assembler(sheet)
    checker = ClaimChecker(sheet)
    for f in sheet.facts:
        a.add_fact(f.sections[0] if f.sections and f.sections[0] in SECTION_IDS else "verdict", f, checker)
    a.complete(checker)
    return a.sections({s: "Facts stated directly from the analysis; no model-written text." for s in SECTION_IDS}), a


# =================================================================================================================================
# Run
# =================================================================================================================================

def _default_client() -> Any:
    from dotenv import load_dotenv
    from utils.tls import use_system_trust_store
    use_system_trust_store()                     # as api/main.py and main.py do; HTTPS through re-signing proxies/antivirus
    load_dotenv(Path(__file__).parent.parent / ".env")
    from rag.llm_client import LLMClient
    return LLMClient()


def generate_story(folder: Path, force: bool = False, client: Any = None, client_factory: Optional[Callable[[], Any]] = None, progress: Optional[ProgressFn] = None,
                   timeout_s: Optional[float] = None) -> Story:
    """Build, check, store and return the story of one analysed repository.

    Args:
        client:          a model client (tests pass a fake); default: the configured LLMClient.
        client_factory:  how to make the client when ``client`` is None.
        timeout_s:       wall-clock limit per model call (story/llm.py default otherwise).

    Raises:
        FileNotFoundError / blueprint.errors.BlueprintError: no usable blueprint.  Nothing is written.
    """
    from architecture import registry

    say = progress or (lambda p, m: None)
    t0, started = time.monotonic(), _now()
    say(10, "Reading the blueprint")
    ix = registry.load_index(folder)
    bp = ix.bp
    sheet = build_fact_sheet(folder, ix)
    sheet, problems = check_sheet(sheet, bp, folder)
    sheet, link_problems = check_links(sheet, ix)
    problems += link_problems
    for p in problems[:20]:
        logger.warning("fact sheet: %s", p)
    say(25, f"{len(sheet.facts)} facts from the blueprint")

    error: Optional[str] = None
    caller: Optional[ModelCaller] = None
    try:
        made = client if client is not None else (client_factory or _default_client)()
        caller = ModelCaller(made, **({"timeout_s": timeout_s} if timeout_s else {}))
    except Exception as exc:                                       # provider not configured, package missing, key missing
        error = f"model unavailable ({type(exc).__name__}: {(str(exc).splitlines() or [''])[0][:200]})"
    key = cache_key(sheet, caller.provider if caller else None, caller.model if caller else None)

    if not force and caller is not None:
        old = _read_current(folder)
        if old is not None and old.generation.cache_key == key and old.status in ("complete", "partial"):
            say(100, "Story unchanged since the last generation (same blueprint, prompt and model)")
            return old

    rejected: list[RejectedClaim] = []
    raw: Optional[list[dict]] = None
    if caller is not None:
        say(35, "Writing claims from the facts")
        try:
            raw = generate_claims(caller, sheet)
        except ModelUnavailable as exc:
            error = str(exc)

    if raw is None:                                                # ---------------- facts only
        sections, a = facts_only_sections(sheet)
        p_tok, c_tok = caller.tokens() if caller else (None, None)
        gen = Generation(mode="facts_only", provider=caller.provider if caller else None, model=caller.model if caller else None, fixture=bool(caller and caller.fixture), started_at=started, duration_s=round(time.monotonic() - t0, 2),
                         calls=caller.calls if caller else [], prompt_tokens=p_tok, completion_tokens=c_tok, verification="not_run", error=error, cache_key=key)
        story = _story(sheet, gen, sections, rejected, "facts_only", f"The language model did not produce claims ({error}). This page states the analysis facts directly; nothing on it was written by a model.")
        _save(folder, story)
        say(100, "Facts-only story saved (the model did not answer)")
        return story

    say(60, f"Checking {len(raw)} claims (Layer A)")
    checker = ClaimChecker(sheet)
    passed: list[dict] = []
    for r in raw:
        ok, reasons = checker.check(r)
        if ok is None:
            rejected.append(RejectedClaim(section_id=str(r.get("section"))[:40], text=str(r.get("text"))[:600], claim_type=str(r.get("type"))[:30],
                                          fact_ids=[str(x)[:12] for x in (r.get("facts") or [])][:12] if isinstance(r.get("facts"), list) else [], layer="A", reasons=reasons))
        else:
            passed.append(ok)

    say(75, f"Checking whether the facts support {len(passed)} claims (Layer B)")
    verification, verdicts = "ran", {}
    try:
        verdicts = verify_claims(caller, sheet, passed) if passed else {}
    except ModelUnavailable as exc:
        verification, error = "failed", str(exc)

    a = _Assembler(sheet)
    recheck = ClaimChecker(sheet)
    for i, c in enumerate(passed):
        if verification != "ran":
            recheck.check(c)
            a.add(c["section"], c["text"], c["type"], c["facts"], "model", notes=c.get("det"))
            continue
        verdict, reason = verdicts.get(i, ("uncertain", "the verifier gave no verdict"))
        if verdict in ("unsupported", "partially_supported"):     # a claim that says more than its facts is removed, not softened
            rejected.append(RejectedClaim(section_id=c["section"], text=c["text"], claim_type=c["type"], fact_ids=c["facts"], layer="B", reasons=[f"{verdict.replace('_', ' ')}: {reason}"]))
            continue
        if verdict == "uncertain" and c["type"] != "inferred":
            text = c["text"] if HEDGE.search(c["text"]) else "Possibly: " + c["text"][0].lower() + c["text"][1:]
            ok, reasons = recheck.check({**c, "text": text, "type": "inferred"})
            if ok is None:
                rejected.append(RejectedClaim(section_id=c["section"], text=c["text"], claim_type=c["type"], fact_ids=c["facts"], layer="B", reasons=[f"uncertain: {reason}", *reasons]))
                continue
            a.add(c["section"], text, "inferred", c["facts"], "model", "uncertain", reason, notes=[f"Rewritten as an inference: the support check was uncertain ({reason})." if reason else "Rewritten as an inference: the support check was uncertain.", *(c.get("det") or [])])
            continue
        recheck.check(c)
        a.add(c["section"], c["text"], c["type"], c["facts"], "model", verdict, reason, notes=c.get("det"))
    a.complete(recheck)

    notes = {s: "Holds facts stated directly: the model's claims for this section did not pass the checks." for s in a.filled if not any(c.origin == "model" for c in a.claims[s])}
    sections = a.sections(notes)
    p_tok, c_tok = caller.tokens()
    gen = Generation(mode="model", provider=caller.provider, model=caller.model, fixture=caller.fixture, started_at=started, duration_s=round(time.monotonic() - t0, 2), calls=caller.calls,
                     prompt_tokens=p_tok, completion_tokens=c_tok, verification=verification, error=error, cache_key=key)
    if verification != "ran":
        status, detail = "unverified", f"Claims passed the deterministic checks, but the claim-support check did not run ({error})."
    elif a.filled:
        status, detail = "partial", f"Some required content was missing or rejected; {sum(c.origin == 'fact' for s in sections for c in s.claims)} claims are facts stated directly."
    else:
        status, detail = "complete", "Every claim passed the deterministic checks and the claim-support check. The support check is a model and can be wrong."
    story = _story(sheet, gen, sections, rejected, status, detail)
    _save(folder, story)
    say(100, f"Story saved ({status})")
    return story


def _story(sheet: FactSheet, gen: Generation, sections: list[Section], rejected: list[RejectedClaim], status: str, detail: str) -> Story:
    cited = {r for s in sections for c in s.claims for r in c.evidence_ids}
    used_facts = {f for s in sections for c in s.claims for f in c.fact_ids}
    claims = [c for s in sections for c in s.claims]
    counts = {"claims": len(claims), "model_claims": sum(c.origin == "model" for c in claims), "fact_claims": sum(c.origin == "fact" for c in claims),
              "rejected_layer_a": sum(r.layer == "A" for r in rejected), "rejected_layer_b": sum(r.layer == "B" for r in rejected), "facts": len(sheet.facts), "facts_cited": len(used_facts),
              "references": len(cited)}
    for t in ("documented", "observed", "inferred", "not_established"):
        counts[t] = sum(c.claim_type == t for c in claims)
    return Story(status=status, status_detail=detail, repo=sheet.repo, commit_sha=sheet.commit_sha, pinned=sheet.pinned, blueprint_hash=sheet.blueprint_hash, fact_sheet_digest=sheet.digest,
                 generation=gen, sections=sections, facts=[f for f in sheet.facts if f.id in used_facts], references={k: v for k, v in sheet.references.items() if k in cited}, rejected=rejected, counts=counts)


# =================================================================================================================================
# Store
# =================================================================================================================================

def _write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _save(folder: Path, story: Story) -> None:
    text = story.model_dump_json(indent=1)
    out = folder / STORY_DIR
    _write_atomic(out / STORY_FILE, text)
    stamp = re.sub(r"\D", "", story.generation.started_at)
    _write_atomic(out / HISTORY_DIR / f"{stamp}_{story.generation.cache_key[:10]}.json", text)
    old = sorted((out / HISTORY_DIR).glob("*.json"))
    for p in old[:-HISTORY_KEEP]:
        p.unlink(missing_ok=True)


def _read_current(folder: Path) -> Optional[Story]:
    p = folder / STORY_DIR / STORY_FILE
    try:
        return Story.model_validate_json(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _stored_schema(folder: Path) -> Any:
    try:
        return json.loads((folder / STORY_DIR / STORY_FILE).read_text(encoding="utf-8")).get("schema_version")
    except (OSError, ValueError, AttributeError):
        return None


def load_envelope(folder: Path) -> StoryEnvelope:
    """The stored story and whether it still describes the current analysis (never raises for a missing story)."""
    from architecture import registry

    story = _read_current(folder)
    history = []
    for p in sorted((folder / STORY_DIR / HISTORY_DIR).glob("*.json"), reverse=True)[:HISTORY_KEEP]:
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            history.append({"generated_at": d["generation"]["started_at"], "status": d["status"], "model": d["generation"].get("model"), "blueprint_hash": d["blueprint_hash"][:12],
                            "commit_sha": d.get("commit_sha"), "prompt_version": d["generation"].get("prompt_version")})
        except (OSError, ValueError, KeyError, TypeError):
            continue
    try:
        bp = registry.load_index(folder).bp
        cur_hash, cur_commit, bp_error = bp.content_hash, bp.snapshot.commit_sha, None
    except Exception as exc:                                      # missing or outdated blueprint
        cur_hash = cur_commit = None
        bp_error = f"the current analysis cannot be read ({type(exc).__name__})"
    legacy = story is None and (folder / STORY_DIR / LEGACY_FILE).exists()
    if story is None:
        outdated = _stored_schema(folder)
        if outdated is not None and outdated != STORY_SCHEMA_VERSION:
            return StoryEnvelope(available=False, is_current=False, current_blueprint_hash=cur_hash, current_commit_sha=cur_commit, history=history,
                                 stale_reasons=[f"The stored story uses story schema {outdated}; the current schema is {STORY_SCHEMA_VERSION}. Generate it again."])
        return StoryEnvelope(available=False, is_current=False, legacy=legacy, current_blueprint_hash=cur_hash, current_commit_sha=cur_commit, history=history,
                             stale_reasons=["Only an old narrative (Phase 7 format) exists; it is not evidence-backed and is not shown."] if legacy else [])
    reasons = []
    if bp_error:
        reasons.append(bp_error)
    elif story.blueprint_hash != cur_hash:
        reasons.append("The repository was analysed again since this story was made (the blueprint changed)." + (f" Story commit {story.commit_sha[:12]}, current {cur_commit[:12]}." if story.commit_sha and cur_commit and story.commit_sha != cur_commit else ""))
    if story.generation.prompt_version != PROMPT_VERSION:
        reasons.append(f"Made with prompt version {story.generation.prompt_version}; the current version is {PROMPT_VERSION}.")
    if story.generation.facts_version != FACTS_VERSION:
        reasons.append(f"Made with fact rules version {story.generation.facts_version}; the current version is {FACTS_VERSION}.")
    return StoryEnvelope(available=True, is_current=not reasons, stale_reasons=reasons, story=story, current_blueprint_hash=cur_hash, current_commit_sha=cur_commit, history=history)
