"""
rag/faithfulness_guard.py — Production Hallucination Reduction Layer

Problem
-------
The existing system instructs the LLM to "answer only from context" but
*never verifies* that it did. A model can confidently cite functions that
don't exist, describe behaviours not present in the retrieved code, or
subtly contradict the actual source.

Solution
--------
A three-stage faithfulness pipeline run AFTER LLM generation, BEFORE the
response is emitted to the caller:

Stage 1 — Exact facts (rag/exact_facts.py)
    Route paths, code names, numbers and quoted code are looked up literally in the
    code the model was given. What is not written there is named in a note.

Stage 2 — Atomic Claim Extractor + NLI Scorer
    The answer is split into atomic claims (one sentence each).
    Each claim is scored by a cross-encoder NLI model
    (cross-encoder/nli-deberta-v3-small) against the retrieved context.
    A claim below ENTAILMENT_THRESHOLD is "unconfirmed", which is not "false":
    the model scores many true statements about code low.

Stage 3 — Abstention / Notes
    The answer is replaced by a refusal only when none of its claims is supported and
    nothing exact in it is found in the code. Otherwise the text stays as the model
    wrote it, with notes on what could not be confirmed. Sentences are never cut out:
    that removed true statements and changed what the remaining ones referred to.

Design decisions
----------------
* NLI model is loaded lazily and cached — zero startup cost if faithfulness
  checking is disabled.
* All stages degrade gracefully: if the model isn't available, Stage 2 is
  skipped and the guard reports partial verification.
* Stage 1 is always active — it needs no ML model.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Optional, Sequence

from rag import cancellation
from rag.exact_facts import FENCE, Code, check, misquoted
from utils.local_models import load_model

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Thresholds (tunable via config or env)
# ---------------------------------------------------------------------------
ENTAILMENT_THRESHOLD = 0.55    # per-claim NLI score; below → unsupported
ABSTENTION_THRESHOLD = 0.50    # if supported_fraction < this → rewrite answer
MAX_CONTEXT_CHARS_PER_CLAIM = 2000  # of one retrieved chunk; the model reads 512 tokens
ENTAILMENT_INDEX = 1           # cross-encoder/nli-deberta-v3-small: contradiction, entailment, neutral
MAX_NAMES_SHOWN = 5
_COMMON = {"what", "which", "where", "when", "does", "with", "from", "this", "that", "have", "used", "uses", "work", "called", "default", "value", "many", "much", "code", "file", "function", "method", "class"}
_DECLINED = re.compile(r"\b(?:code|context|files?)\b[^.]{0,60}\b(?:does|do|did) not (?:show|contain|define|mention|include)\b|\bnot shown\b", re.I)
#: "This is not in the code", "there is no such route": the model saw a few excerpts, so it cannot know this about the repository.
_ABSENT = re.compile(r"\b(?:is|are|was|were)(?: not|n't) (?:in|part of|present in|found in|defined|registered|implemented)\b[^.]{0,40}\b(?:code|codebase|repository|project|anywhere)\b"
                     r"|\bdo(?:es)?(?: not|n't) exist\b|\bthere (?:is|are) no such\b|\bcode(?: does not| doesn't) (?:show|contain|include|mention) any\b", re.I)
ABSENCE_NOTE = "⚠️ This rests only on the code that was found for the question, not on the whole repository. It can still be elsewhere."
CHUNKS_PER_CLAIM = 6           # a claim is compared with the chunks that share most of its words, not with all of them
#: What replaces an answer none of whose claims is supported.  Such an answer has no sources.
ABSTENTION_ANSWER = (
    "I don't have enough verified context to answer this confidently. "
    "Try asking a more specific question or re-running ingestion."
)


# ---------------------------------------------------------------------------
# Result dataclasses
# ---------------------------------------------------------------------------

@dataclass
class ClaimResult:
    """Faithfulness verdict for a single atomic claim."""
    claim: str
    nli_score: float          # 0.0–1.0, entailment probability
    is_supported: bool
    verdict: str              # "SUPPORTED"; "UNCONFIRMED": nothing speaks against it; "NOT_FOUND": it names something the code found does not contain
    missing: list[str] = field(default_factory=list)


@dataclass
class FaithfulnessReport:
    """Full faithfulness report for one RAG response."""
    raw_answer: str
    final_answer: str         # possibly rewritten
    claim_results: list[ClaimResult] = field(default_factory=list)
    missing_names: list[str] = field(default_factory=list)      # names, routes and numbers that are not written in the code found
    found_names: list[str] = field(default_factory=list)
    misquoted_lines: list[str] = field(default_factory=list)    # lines shown as code that are not in it
    nearby_routes: dict[str, str] = field(default_factory=dict)
    supported_fraction: float = 1.0
    was_rewritten: bool = False
    nli_available: bool = False
    warning: str = ""


# ---------------------------------------------------------------------------
# NLI model loader (lazy singleton)
# ---------------------------------------------------------------------------

_nli_model = None
_nli_available = False


def _load_nli_model():
    global _nli_model, _nli_available
    if _nli_model is not None:
        return _nli_model
    try:
        from sentence_transformers import CrossEncoder  # type: ignore
        _nli_model = load_model("cross-encoder/nli-deberta-v3-small", lambda source: CrossEncoder(source, max_length=512))
        _nli_available = True
        logger.info("NLI faithfulness model loaded: cross-encoder/nli-deberta-v3-small")
    except Exception as exc:
        logger.warning(
            "NLI model unavailable (%s). Stage 2 faithfulness check disabled.", exc
        )
        _nli_available = False
    return _nli_model


# ---------------------------------------------------------------------------
# FaithfulnessGuard
# ---------------------------------------------------------------------------

class FaithfulnessGuard:
    """
    Post-generation faithfulness verification and hallucination reduction.

    Usage::

        guard = FaithfulnessGuard()
        report = guard.verify(
            answer=raw_answer,
            context_text=context.context_text,
        )
        # Use report.final_answer instead of raw_answer
    """

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def verify(
        self,
        answer: str,
        context_text: str,
        skip_nli: bool = False,
        question: str = "",
        known: Sequence[str] = (),
    ) -> FaithfulnessReport:
        """
        Run all three faithfulness stages.

        Parameters
        ----------
        answer : str
            Raw LLM answer (may contain <answer>…</answer> tags).
        context_text : str
            Full retrieved context string.
        skip_nli : bool
            If True, skip Stage 2 (useful in low-latency paths).
        question : str
            What was asked; names taken from it are not claims of the answer.
        known : Sequence[str]
            The names in the question that the repository defines.

        Returns
        -------
        FaithfulnessReport
        """
        # Strip XML tags if PromptEngine structured output was used
        clean_answer = self._strip_xml(answer)

        report = FaithfulnessReport(raw_answer=answer, final_answer=clean_answer)

        # --- Stage 1: Exact facts ---------------------------------------
        code = Code(context_text)
        claims = self._split_into_claims(clean_answer)
        report.claim_results = [self._exact(claim, code, question, report) for claim in claims]
        for line in FENCE.sub("\n", clean_answer).splitlines():
            if line.rstrip().endswith(":"):                            # "It is set in the `default_separator` field:" is no claim, but its names count
                self._exact(line, code, question, report)
        report.misquoted_lines = misquoted(clean_answer, code)

        # --- Stage 2: NLI claim scoring --------------------------------
        if not skip_nli:
            self._stage2_nli_claims(claims, context_text, report)

        # --- Stage 3: Abstention / rewrite -----------------------------
        self._stage3_notes(report, code, question, known)
        for r in report.claim_results:
            if r.verdict != "SUPPORTED":
                logger.info("Claim %s (entailment %.2f%s): %.160s", r.verdict, r.nli_score, f", not in the code found: {', '.join(r.missing)}" if r.missing else "", r.claim)

        return report

    # ------------------------------------------------------------------
    # Stage 1 — Exact facts
    # ------------------------------------------------------------------

    @staticmethod
    def _exact(claim: str, code: Code, question: str, report: FaithfulnessReport) -> ClaimResult:
        facts = check(claim, code, question)
        report.found_names += [n for n in facts.found if n not in report.found_names]
        report.missing_names += [n for n in facts.missing + facts.numbers if n not in report.missing_names]
        report.nearby_routes.update(facts.nearby)
        # a number can be worked out from the code (1 hour = 3600 seconds), so on its own it does not mark the claim
        return ClaimResult(claim=claim, nli_score=0.0, is_supported=False, verdict="NOT_FOUND" if facts.missing else "UNCONFIRMED", missing=facts.missing)

    # ------------------------------------------------------------------
    # Stage 2 — NLI per-claim scoring
    # ------------------------------------------------------------------

    def _stage2_nli_claims(
        self, claims: list[str], context_text: str, report: FaithfulnessReport
    ) -> None:
        """Score each claim against the chunks closest to it."""
        nli_model = _load_nli_model()
        if not _nli_available or nli_model is None:
            report.nli_available = False
            report.supported_fraction = 1.0  # optimistic default when NLI unavailable
            return

        report.nli_available = True
        if not claims:
            report.supported_fraction = 1.0
            return

        # A claim needs one chunk that supports it.  Comparing it with the start of the whole context only ever saw the first
        # chunk or two, so true statements about the others were removed.
        chunks = [c[:MAX_CONTEXT_CHARS_PER_CLAIM] for c in context_text.split("\n---\n") if c.strip()]
        if not chunks:
            report.supported_fraction = 1.0
            return
        closest = [self._closest_chunks(claim, chunks) for claim in claims]
        best = [0.0] * len(claims)

        # Two chunks at a time: most supported claims are settled by the first two, and need no further scoring.
        # Only entailment counts, because unrelated code scores "neutral" as often as related code does.
        try:
            for start in range(0, CHUNKS_PER_CLAIM, 2):
                cancellation.check()
                pending = [(i, chunk) for i in range(len(claims)) if best[i] < ENTAILMENT_THRESHOLD
                           for chunk in closest[i][start:start + 2]]
                if not pending:
                    break
                scores = nli_model.predict([(chunk, claims[i]) for i, chunk in pending], apply_softmax=True)
                for (i, _), score_vec in zip(pending, scores):
                    best[i] = max(best[i], float(score_vec[ENTAILMENT_INDEX]))
        except Exception as exc:
            logger.warning("NLI prediction failed: %s", exc)
            report.supported_fraction = 1.0
            return

        for result, entail_score in zip(report.claim_results, best):
            result.nli_score = entail_score
            result.is_supported = entail_score >= ENTAILMENT_THRESHOLD and result.verdict != "NOT_FOUND"
            if result.is_supported:
                result.verdict = "SUPPORTED"
        supported = sum(r.is_supported for r in report.claim_results)
        report.supported_fraction = supported / len(claims) if claims else 1.0

        logger.info(
            "FaithfulnessGuard Stage 2: %d/%d claims supported (%.0f%%)",
            supported, len(claims), report.supported_fraction * 100,
        )

    # ------------------------------------------------------------------
    # Stage 3 — Abstention / notes
    # ------------------------------------------------------------------

    def _stage3_notes(self, report: FaithfulnessReport, code: Code, question: str, known: Sequence[str] = ()) -> None:
        """Refuse when nothing holds; otherwise keep the text and say what could not be confirmed."""
        results = report.claim_results
        if report.final_answer.lower().startswith("insufficient context"):
            return                                                    # the model declined by itself
        if report.nli_available and results and all(r.nli_score < ENTAILMENT_THRESHOLD for r in results) and not self._anchored(report, code, question, known):
            report.final_answer, report.was_rewritten = ABSTENTION_ANSWER, True
            report.warning = "No claim is supported, and nothing exact in the answer is in the retrieved code"
            return

        notes = []
        for path, written in report.nearby_routes.items():
            notes.append(f"⚠️ `{path}` is not written in the code that was found. The closest route there is `{written}`.")
        rest = [n for n in report.missing_names if n not in report.nearby_routes]
        if rest:
            names = ", ".join(f"`{n}`" for n in rest[:MAX_NAMES_SHOWN]) + (f" and {len(rest) - MAX_NAMES_SHOWN} more" if len(rest) > MAX_NAMES_SHOWN else "")
            notes.append(f"⚠️ Not written in the code that was found, so check before relying on it: {names}.")
        if report.misquoted_lines:
            n = len(report.misquoted_lines)
            notes.append(f"⚠️ {n} {'line' if n == 1 else 'lines'} of the code shown in this answer {'is' if n == 1 else 'are'} not an exact quote. Open the source for the real lines.")
        if self._claims_absence(report.final_answer):
            notes.append(ABSENCE_NOTE)
        elif report.nli_available and results and report.supported_fraction < ABSTENTION_THRESHOLD:
            n = len(results) - sum(r.is_supported for r in results)
            notes.append(f"⚠️ {n} of {len(results)} statements could not be confirmed automatically. They can still be right." if len(results) > 1
                         else "⚠️ This could not be confirmed automatically. It can still be right.")
        if notes:
            report.final_answer = report.final_answer + "\n\n" + "\n".join(notes)
            report.warning = " ".join(notes)
            report.was_rewritten = True

    @staticmethod
    def _claims_absence(answer: str) -> bool:
        """"The route does not exist." says it; "raises KeyError if the parcel does not exist" describes what the code does."""
        for sentence in re.split(r"(?<=[.!?])\s+|\n", FENCE.sub("\n", answer)):
            found = _ABSENT.search(sentence)
            if found and not re.search(r"\b(?:if|when|unless|whether|that|which|because|for)\b", sentence[:found.start()], re.I):
                return True
        return False

    @staticmethod
    def _anchored(report: FaithfulnessReport, code: Code, question: str, known: Sequence[str] = ()) -> bool:
        """An unconfirmed answer is still shown when it states something exact that the code contains, about a subject the code mentions."""
        if not report.missing_names and not report.misquoted_lines:
            answer = report.final_answer
            if _DECLINED.search(answer):
                return True                                           # "the code does not show …" says so better than the refusal does
            # "No, `load_dotenv` does not override …" repeats only names from the question.  They are in the code, so it is about the code.
            typed = [n for n in re.findall(r"[A-Za-z_][\w.]*\w", question) if re.search(r"[a-z0-9][A-Z]|_|\w\.\w", n)]
            if any(re.search(rf"\b{re.escape(n)}\b", answer) and code.has(n) for n in [*typed, *known]):
                return True
        subject = [w for w in re.findall(r"[a-z][a-z0-9_]{3,}", question.lower()) if w not in _COMMON]
        if subject and not any(c.startswith(w[:6]) or len(w) >= 6 and w[:6] in c for w in {w.rstrip("s") for w in subject} for c in code.words):        # "decoded" is about `decode`
            return False
        if subject and not report.missing_names and not report.misquoted_lines:
            # Nothing in it is invented and the code is about the subject.  "The exception propagates up." was right and was replaced:
            # the entailment model rarely confirms short sentences about code, so its silence is a reason for a note, not for a refusal.
            return True
        exact = [n for n in report.found_names if "/" not in n and not re.search(r"\.[a-z]{1,5}$", n)]
        return bool(report.nearby_routes) or len(exact) > len(report.missing_names)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _closest_chunks(claim: str, chunks: list[str]) -> list[str]:
        """The chunks sharing the most distinct words with the claim; ties keep the retrieval order."""
        words = {w for w in re.findall(r"[a-z0-9_]{3,}", claim.lower())}
        return sorted(chunks, key=lambda c: -len(words & set(re.findall(r"[a-z0-9_]{3,}", c.lower()))))[:CHUNKS_PER_CLAIM]

    @staticmethod
    def _strip_xml(text: str) -> str:
        """Extract content from <answer>…</answer> tags, or return text as-is."""
        m = re.search(r'<answer>(.*?)(?:</answer>|\Z)', text, re.DOTALL)      # an answer cut off at the length limit has no closing tag
        return m.group(1).strip() if m else text.strip()

    @staticmethod
    def _split_into_claims(text: str) -> list[str]:
        """The statements of an answer: its sentences and list items, without quoted code, headings and lines that only announce code."""
        prose = FENCE.sub("\n", text)
        parts = [s for line in prose.splitlines() for s in re.split(r'(?<=[.!?])\s+', re.sub(r"^\s*(?:[-*•]|\d+[.)]|#+)\s+", "", line).strip())]
        return [s.strip() for s in parts if len(s.strip()) > 20 and not s.strip().endswith(":")]


# ---------------------------------------------------------------------------
# Convenience factory
# ---------------------------------------------------------------------------

def build_faithfulness_guard() -> FaithfulnessGuard:
    """Factory to pre-warm the NLI model during startup."""
    guard = FaithfulnessGuard()
    _load_nli_model()   # trigger lazy load now so first query isn't slow
    return guard
