"""
story/validate.py — Layer A: deterministic checks on the fact sheet and on every claim (Phase 5).

These checks decide structure, not truth.  A claim that passes them cites facts that exist, uses the claim type its facts
allow, and names nothing (technology, identifier, number) that its facts do not contain.  It can still be a wrong reading
of those facts; that is what Layer B (story/verify.py) and the human-reviewed evaluation are for.

Sheet checks (``check_sheet``):
  S1  the sheet was built from the blueprint that is current now (content hash);
  S2  every ``ev_``/``be_`` reference exists in that blueprint and names the same file and lines;
  S3  every file reference is an ingested file and its lines exist in it;
  S4  every ``doc_`` reference still matches the file: same lines, same sha256;
  S5  every fact cites at least one valid reference.  A fact whose references all fail is dropped.
  S6  (``check_links``) component/symbol ids exist in the blueprint; view links name a node or edge the view draws.

Claim checks (``check_claim``), each failure is a rejection reason:
  C1  section and claim type are known; text is one paragraph of 12–600 characters;
  C2  1–8 cited facts, every one of them in the sheet and valid ("unknown fact id" otherwise);
  C3  claim type fits the facts:
        documented      -> cites a documented fact and attributes it ("README says", "the docstring describes" ...);
        observed        -> cites no documented fact (documentation never becomes an observation);
        inferred        -> says it is an inference ("likely", "suggests", "may" ...);
        not_established -> cites a gap or discrepancy fact;
      a claim resting only on inferred links must be inferred or say "inferred";
  C4  no intention or design-rationale language ("designed to", "chose", "the developers wanted" ...) unless a cited
      documented fact says it;
  C5  every technology name in the claim is in a cited fact; so is every distinctive identifier from the sheet
      (``codeautopsy-web``, ``api.groq.com``, ``sqlite3``);
  C6  every number in the claim appears in a cited fact;
  C6b numbers and names next to a recognised category word agree with the structured values of the cited facts (story/structured.py);
  C7  no story-telling or marketing language (origin story, founding, metaphor, seamless, cutting-edge ...);
  C8  the claim shares at least one content word or number with its facts;
  C9  not a duplicate of an earlier claim.

Before the checks, fact ids written into the sentence ("... [F11]") are removed: they belong in the cited facts, and a fact
kind given as claim type is mapped (gap -> not_established, discrepancy -> observed); the C3 rules then apply as usual.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any, Optional

from story import structured, tech
from story.schema import SECTION_IDS, Fact, FactSheet

HEDGE = re.compile(r"\b(likely|probably|suggests?|appears?|seems?|may|might|could|possibly|presumably|indicates?|perhaps|inferred|inference|presumably)\b", re.I)
ATTRIBUTION = re.compile(r"\b(README|documentation|documented|docstrings?|describes?|described|says|states?|stated|according|claims?|manifest|package\.json|pyproject|titled|calls itself|presents itself)\b", re.I)
INTENTION = re.compile(r"\b(designed (?:to|for|so|with|around)|chose|chosen|choice was|decided|decision to|intend(?:ed|s)?|intention|deliberate(?:ly)?|purposely|on purpose|wanted to|"
                       r"in order to|(?:was|were) built to|so that (?:they|developers|the team)|the (?:authors?|developers?|maintainers?|creators?|engineers?)\b|philosophy|vision|motivat\w*)", re.I)
NARRATIVE = re.compile(r"\b(origin story|founding|once upon|metaphor|visionary|revolutionary|game[- ]chang\w*|cutting[- ]edge|state[- ]of[- ]the[- ]art|seamless(?:ly)?|leverag\w*|"
                       r"powerful|elegant(?:ly)?|robust|world[- ]class|best[- ]in[- ]class|journey began|born from|at its heart|beating heart|backbone of)\b", re.I)
NUMBER = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)?%?(?![\w])")
_WORD = re.compile(r"[a-z][a-z0-9_-]{3,}")
_STOP = set("""this that with from have been were will what when which they them their there these those than then into onto over
under about after before also only just more most some such very each other same both either neither does done uses used using
code codebase repository project analysis analysed analyzed shows show found finds file files says stated claim claims through""".split())
MAX_FACTS_PER_CLAIM = 8
#: fact kinds a model sometimes uses as claim types, mapped to the claim type they correspond to (C3 checks the result)
FACT_KIND_AS_TYPE = {"gap": "not_established", "unknown": "not_established", "discrepancy": "observed"}


def _norm(s: str) -> str:
    return re.sub(r"\W+", " ", s.lower()).strip()


def _distinctive(term: str) -> bool:
    """Identifiers that cannot be ordinary words: they contain a separator, a digit or an inner capital."""
    return len(term) >= 4 and (bool(re.search(r"[./\-_]|\d", term)) or bool(re.search(r"[a-z][A-Z]", term)))


# =================================================================================================================================
# Sheet
# =================================================================================================================================

def check_sheet(sheet: FactSheet, bp, folder: Path) -> tuple[FactSheet, list[str]]:
    """The sheet with invalid references and unsupported facts removed, and what was removed (S1–S5).

    Raises:
        ValueError: S1 — the sheet was built from another blueprint.  Nothing built on it may be shown as current.
    """
    if sheet.blueprint_hash != bp.content_hash:
        raise ValueError(f"fact sheet was built from blueprint {sheet.blueprint_hash[:12]}, current is {bp.content_hash[:12]}")
    problems: list[str] = []
    files = {f.path for f in bp.inventory.files}
    cache: dict[str, Optional[list[str]]] = {}

    def lines(path: str) -> Optional[list[str]]:
        if path not in cache:
            p = folder / "files" / path
            try:
                cache[path] = p.read_text(encoding="utf-8", errors="replace").splitlines() if path in files and p.resolve().is_relative_to((folder / "files").resolve()) else None
            except OSError:
                cache[path] = None
        return cache[path]

    bad: set[str] = set()
    for rid, ref in sheet.references.items():
        if ref.id != rid:
            bad.add(rid); problems.append(f"{rid}: id mismatch"); continue
        if ref.kind == "evidence":
            ev = bp.evidence.get(rid)
            if ev is None or not re.fullmatch(r"(ev|be)_[0-9a-f]{16}", rid):
                bad.add(rid); problems.append(f"{rid}: not in the blueprint"); continue
            if (ev.file, ev.start_line, ev.end_line) != (ref.file, ref.start_line, ref.end_line):
                bad.add(rid); problems.append(f"{rid}: location differs from the blueprint"); continue
        if ref.file is not None:
            if ref.file not in files:
                bad.add(rid); problems.append(f"{rid}: {ref.file} is not an ingested file"); continue
            ls = lines(ref.file)
            if ref.start_line and ls is not None and (ref.end_line or ref.start_line) > max(len(ls), 1):
                bad.add(rid); problems.append(f"{rid}: line {ref.end_line or ref.start_line} is past the end of {ref.file}"); continue
        if ref.kind == "doc":
            ls = lines(ref.file or "")
            if ls is None or not ref.start_line or not ref.end_line:
                bad.add(rid); problems.append(f"{rid}: documentation file not readable"); continue
            raw = "\n".join(ls[ref.start_line - 1:ref.end_line])
            if hashlib.sha256(raw.encode("utf-8")).hexdigest() != ref.quote_sha:
                bad.add(rid); problems.append(f"{rid}: {ref.file} lines {ref.start_line}-{ref.end_line} changed"); continue
        if ref.kind == "analysis" and not rid.startswith("an_"):
            bad.add(rid); problems.append(f"{rid}: analysis reference without an_ prefix")
    facts = []
    for f in sheet.facts:
        refs = [r for r in f.references if r in sheet.references and r not in bad]
        if not refs:
            problems.append(f"{f.id}: no valid reference left; fact dropped")
            continue
        facts.append(f.model_copy(update={"references": refs}))
    return sheet.model_copy(update={"facts": facts, "references": {k: v for k, v in sheet.references.items() if k not in bad}}), problems


def check_links(sheet: FactSheet, ix) -> tuple[FactSheet, list[str]]:
    """Facts with only component/symbol ids the blueprint has, and only view links whose node or edge the view draws (S6)."""
    from architecture import build_view

    known = set().union(ix.components, ix.symbols, ix.files, ix.entries, ix.stores, ix.services, ix.brokers, ix.channels, ix.infra)
    problems: list[str] = []

    def drawn(v) -> bool:
        try:
            view = build_view(ix, v.view, v.expanded or None, v.entry)
        except Exception:                                        # unknown view or entry point, or a view that fails its own check
            return False
        return (v.node is None or any(n.id == v.node for n in view.nodes)) and (v.edge is None or any(e.id == v.edge for e in view.edges))

    facts = []
    for f in sheet.facts:
        entities = [e for e in f.entities if e in known]
        views = [v for v in f.views if drawn(v)]
        if len(entities) != len(f.entities):
            problems.append(f"{f.id}: unknown blueprint id(s) {sorted(set(f.entities) - known)[:3]}")
        if len(views) != len(f.views):
            problems.append(f"{f.id}: {len(f.views) - len(views)} architecture link(s) point at nothing the view draws")
        facts.append(f.model_copy(update={"entities": entities, "views": views}))
    return sheet.model_copy(update={"facts": facts}), problems


# =================================================================================================================================
# Claims
# =================================================================================================================================

class ClaimChecker:
    def __init__(self, sheet: FactSheet):
        self.sheet = sheet
        self.facts: dict[str, Fact] = {f.id: f for f in sheet.facts}
        self.identifiers = {t for f in sheet.facts for t in f.terms if _distinctive(t)}
        self.seen: set[str] = set()

    def check(self, raw: Any) -> tuple[Optional[dict], list[str]]:
        """``(claim, [])`` when it passes, ``(None, reasons)`` when it is rejected."""
        reasons: list[str] = []
        if not isinstance(raw, dict):
            return None, ["not an object"]
        section, text, ctype, fids = raw.get("section"), raw.get("text"), raw.get("type"), raw.get("facts")
        ctype = FACT_KIND_AS_TYPE.get(ctype, ctype)          # the model sometimes answers with the fact kind; C3 still applies
        # C1
        if section not in SECTION_IDS:
            reasons.append(f"unknown section {section!r}")
        if ctype not in ("documented", "observed", "inferred", "not_established"):
            reasons.append(f"unknown claim type {ctype!r}")
        if not isinstance(text, str) or not (12 <= len(text.strip()) <= 600) or "\n\n" in text.strip():
            return None, reasons + ["text must be one paragraph of 12-600 characters"]
        text = re.sub(r"\s+", " ", re.sub(r"\s*[\[(]F\d{2,3}(?:\s*,\s*F\d{2,3})*[\])]", "", text)).strip()   # fact ids belong in "facts", not in the sentence
        # C2
        if not isinstance(fids, list) or not fids or not all(isinstance(x, str) for x in fids):
            return None, reasons + ["cites no fact"]
        fids = list(dict.fromkeys(x.strip() for x in fids))
        unknown = [x for x in fids if x not in self.facts]
        if unknown:
            reasons.append(f"unknown fact id {', '.join(unknown[:5])}")
        if len(fids) > MAX_FACTS_PER_CLAIM:
            reasons.append(f"cites {len(fids)} facts (at most {MAX_FACTS_PER_CLAIM})")
        cited = [self.facts[x] for x in fids if x in self.facts]
        if not cited or reasons:
            return None, reasons
        kinds = {f.kind for f in cited}
        fact_text = " ".join(f.text for f in cited)
        documented_text = " ".join(f.text for f in cited if f.kind == "documented")
        # C3
        if ctype == "documented":
            if "documented" not in kinds:
                reasons.append("documented claim cites no documented fact")
            elif not ATTRIBUTION.search(text):
                reasons.append("documented claim does not say that the documentation states it")
        elif ctype == "observed":
            if "documented" in kinds:
                reasons.append("observed claim cites documentation; documentation is not an observation of the code")
            observed = [f for f in cited if f.kind == "observed"]
            if observed and all(f.basis == "inferred" for f in observed) and kinds <= {"observed"} and not re.search(r"\binferr", text, re.I):
                reasons.append("rests only on inferred links but does not say it is inferred")
        elif ctype == "inferred":
            if not HEDGE.search(text):
                reasons.append("inferred claim is not worded as an inference")
        elif ctype == "not_established" and not kinds & {"gap", "discrepancy"}:
            reasons.append("not_established claim cites no gap or discrepancy fact")
        # C4
        for m in INTENTION.finditer(text):
            if m.group(0).lower() not in documented_text.lower():
                reasons.append(f"states intention or design rationale ({m.group(0)!r}) that no cited documentation states")
                break
        # C5
        allowed = {t.lower() for f in cited for t in f.terms} | {t.lower() for t in tech.mentions(fact_text)}
        for name in sorted(tech.vocabulary_hits(text)):
            if name.lower() not in allowed:
                reasons.append(f"names {name}, which no cited fact contains")
        for ident in sorted(tech.names_in(text, self.identifiers)):
            if ident.lower() not in allowed and ident.lower() not in fact_text.lower():
                reasons.append(f"names {ident}, which no cited fact contains")
        # C6
        fact_numbers = {n.replace(",", "") for n in NUMBER.findall(fact_text)}
        for n in NUMBER.findall(text):
            if n.replace(",", "") not in fact_numbers:
                reasons.append(f"number {n} is not in a cited fact")
                break
        # C6b: numbers and names against the structured values behind the facts (story/structured.py); it can only contradict, never approve
        contradictions, det_notes = structured.check_numbers(text, cited)
        reasons += contradictions + structured.check_names(text, cited, self.sheet.facts)
        # C7
        m = NARRATIVE.search(text)
        if m and m.group(0).lower() not in documented_text.lower():
            reasons.append(f"story-telling or marketing language ({m.group(0)!r})")
        # C8
        words = {w for w in _WORD.findall(text.lower()) if w not in _STOP}
        fwords = {w for w in _WORD.findall(fact_text.lower()) if w not in _STOP}
        if not (words & fwords or (set(NUMBER.findall(text)) & fact_numbers)):
            reasons.append("shares no subject word or number with the cited facts")
        # C9
        key = _norm(text)
        if key in self.seen:
            reasons.append("duplicate of an earlier claim")
        if reasons:
            return None, reasons
        self.seen.add(key)
        return {"section": section, "text": text, "type": ctype, "facts": fids, "det": det_notes}, []
