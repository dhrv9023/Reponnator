"""
story/structured.py — Layer A2: claims checked against the *structured* values behind the facts (Evidence Integrity milestone).

Why this exists.  C6 (story/validate.py) only asks "does this number appear somewhere in a cited fact?".  A fact that says
"15 dependencies: 11 declared but never imported, 4 imported" contains 15, 11 and 4, so the claim "15 dependencies, only 11 are
imported" passed: every number was present, one was attached to the wrong category.  The model verifier read the same text and
made the same mistake.

What it does.  A few facts carry their values as data (``Fact.counts`` and ``Fact.names``, written by story/facts.py from the
blueprint, not parsed back from the sentence).  For a claim that cites such a fact:

  * a number written next to a recognised category word ("11 imported", "31 reach ... inferred", "512 unresolved") must equal a
    value that category allows; otherwise the claim is CONTRADICTED and rejected;
  * a dependency named as imported/used while the structured list says it is declared only is CONTRADICTED;
  * a technology said to be absent ("no X", "does not use X") while the sheet records it as used is CONTRADICTED.

What it does not do.  Anything it cannot map to a category with certainty is reported as "not checkable" and left to the existing
checks and to a human: a number with no category word, a category it has no value for, a fact without structured values.  It never
approves a claim; passing only means no contradiction was found in the values it knows.
"""

from __future__ import annotations

import re
from typing import Iterable

from story.schema import Fact

_NUM = re.compile(r"(?<![\w.])(\d[\d,]*)(?!\w)")
_SPLIT = re.compile(r"[;,]|\band\b|\bbut\b|\bwhile\b|\bwhereas\b|\(|\)", re.I)
_NEG = re.compile(r"\b(no|not|never|none|without|neither|nor|isn't|aren't|doesn't|don't|cannot|can't)\b", re.I)
_CLAUSE = re.compile(r"[.;]|\bbut\b|\bwhile\b|\bwhereas\b|\bhowever\b", re.I)
_USE = re.compile(r"\b(imports?|imported|uses?|used|using|initiali[sz]ed|calls?|called|operations?)\b", re.I)

# keyword in the segment -> count keys it may be.  Checked in this order; the first match decides the segment.
# A key is in the fact only when the builder wrote it, so a category with no value is "not checkable", never "wrong".
# Negative-form rules come first and are the only ones applied to a segment that contains a negation ("8 routes do not reach a
# system" is a 'none' count, not an 'established' one).  Bare nouns ("4373 calls", "8 routes") are often a sub-population the
# facts do not store, so they are judged against the total only with an explicit totality word ("in total", "overall", "all").
_NEGATIVE_RULES: list[tuple[re.Pattern, tuple[str, ...]]] = [
    (re.compile(r"\bnever imported\b|\bnot imported\b|\bunused\b|\bnot used\b", re.I), ("deps_declared_only",)),
    (re.compile(r"\b(?:do|does|did)(?: not|n't) reach\b|\breach(?:es|ing)? (?:none|no|nothing)\b", re.I), ("routes_none",)),
]
_TOTAL = re.compile(r"\b(?:in total|in all|altogether|overall|total(?: of)?|all)\b", re.I)
_RULES: list[tuple[re.Pattern, tuple[str, ...]]] = [
    (re.compile(r"\bnever imported\b|\bnot imported\b|\bunused\b|\bnot used\b", re.I), ("deps_declared_only",)),
    (re.compile(r"\binitiali[sz]ed\b", re.I), ("deps_initialized",)),
    (re.compile(r"\bimported\b|\bimports\b", re.I), ("deps_imported", "deps_imported_or_more")),
    (re.compile(r"\bdeclared\b|\bdeclares\b", re.I), ("deps_total", "deps_declared_only")),
    (re.compile(r"\bunresolved\b", re.I), ("calls_unresolved",)),
    (re.compile(r"\binferred\b|\bby inference\b|\binference\b", re.I), ("calls_inferred", "routes_inferred")),
    (re.compile(r"\breach(?:es|ing)? (?:none|no|nothing)\b", re.I), ("routes_none",)),
    (re.compile(r"\bestablished\b|\bresolved\b", re.I), ("calls_established", "routes_established")),
    (re.compile(r"\breach(?:es|ing)?\b", re.I), ("routes_established", "routes_established_or_inferred")),
    (re.compile(r"\bverified (?:http )?routes?\b", re.I), ("routes_total",)),
]
_BARE: list[tuple[re.Pattern, tuple[str, ...]]] = [          # judged only with a totality word in the segment
    (re.compile(r"\bdependenc(?:y|ies)\b", re.I), ("deps_total",)),
    (re.compile(r"\broutes?\b", re.I), ("routes_total",)),
    (re.compile(r"\bcalls?\b", re.I), ("calls_total",)),
    (re.compile(r"\bsource files?\b|\bfiles?\b", re.I), ("files_total",)),
]


def _values(facts: Iterable[Fact]) -> dict[str, set[int]]:
    out: dict[str, set[int]] = {}
    for f in facts:
        for k, v in f.counts.items():
            out.setdefault(k, set()).add(v)
    return out


def _segments(text: str) -> list[str]:
    return [s.strip() for s in _SPLIT.split(text) if s and s.strip()]


def check_numbers(text: str, cited: list[Fact]) -> tuple[list[str], list[str]]:
    """``(contradictions, notes)``.  Only segments whose number sits next to a category word the cited facts have a value for are judged."""
    vals = _values(cited)
    if not vals:
        return [], []
    langs = {k[5:].lower(): v for k, vs in vals.items() if k.startswith("lang:") for v in vs}
    bad: list[str] = []
    checked = unchecked = 0
    for seg in _segments(text):
        nums = [int(n.replace(",", "")) for n in _NUM.findall(seg)]
        if not nums:
            continue
        n = nums[0]
        keys: tuple[str, ...] = ()
        lang = next((w for w in re.findall(r"[A-Za-z+#]+", seg) if w.lower() in langs), None)
        if lang and not _NEG.search(seg) and not any(p.search(seg) for p, _ in _RULES[:4]):
            keys, allowed = ("lang",), {langs[lang.lower()]}
            label = lang
        else:
            negated = bool(_NEG.search(seg))
            rules = _NEGATIVE_RULES if negated else _RULES + (_BARE if _TOTAL.search(seg) else [])
            for pat, ks in rules:
                if pat.search(seg):
                    keys = ks
                    break
            allowed = {v for k in keys for v in vals.get(k, ())}
            label = keys[0] if keys else ""
        if not keys or not allowed:
            unchecked += 1
            continue
        checked += 1
        if n not in allowed:
            other = sorted(k for k, vs in vals.items() if n in vs and k not in keys)
            bad.append(f"contradicts the structured facts: {n} is not a value for '{label.replace('_', ' ')}' "
                       f"(the facts give {sorted(allowed)})" + (f"; {n} is the value for '{other[0].replace('_', ' ')}'" if other else ""))
    notes = []
    if checked or unchecked:
        notes.append(f"Numbers checked against structured values: {checked} matched, {unchecked} not checkable (no category with a stored value)." if not bad
                     else f"Numbers checked against structured values: {len(bad)} contradicted.")
    return bad, notes


def check_names(text: str, cited: list[Fact], sheet_facts: list[Fact]) -> list[str]:
    """Dependency/technology names against the structured lists.  Cited facts decide 'declared only'; the whole sheet decides 'used'."""
    bad: list[str] = []
    declared_only = {n.lower(): n for f in cited for n in f.names.get("declared_only", [])}
    used = {n.lower(): n for f in sheet_facts for n in f.names.get("used", [])}
    for clause in (c.strip() for c in _CLAUSE.split(text) if c and c.strip()):   # "uses A, B and psycopg" is one clause
        if _NEG.search(clause) or not _USE.search(clause):
            continue
        for key, name in declared_only.items():
            if re.search(r"(?<![\w-])" + re.escape(key) + r"(?![\w-])", clause.lower()) and not re.search(r"\b(declared|declares|declare)\b", clause, re.I):
                bad.append(f"contradicts the structured facts: {name} is declared but never imported, yet the claim says it is imported or used")
    for seg in _segments(text):
        low = seg.lower()
        for key, name in used.items():
            if len(key) < 4 or not re.search(r"(?<![\w-])" + re.escape(key) + r"(?![\w-])", low) or re.search(r"\b(declared|declares)\b", low):
                continue
            k = re.escape(key)
            if (re.search(r"\b(does not|doesn't|do not|don't|did not|never|no longer)\s+(use|uses|import|imports|call|calls|include|includes|contain|contains|rely on|employ|employs)\b[^.]{0,40}" + k, low)
                    or re.search(r"\b(no|without)\s+(use of\s+|usage of\s+)?" + k, low)
                    or re.search(k + r"[^.]{0,30}\b(is|are|was|were)\s+(not|never)\s+(used|imported|present|found|in use|called)\b", low)
                    or re.search(k + r"[^.]{0,30}\b(is|are)\s+(absent|missing)\b", low)):
                bad.append(f"contradicts the structured facts: {name} is recorded as used by the analysis, yet the claim says it is absent or unused")
    return list(dict.fromkeys(bad))
