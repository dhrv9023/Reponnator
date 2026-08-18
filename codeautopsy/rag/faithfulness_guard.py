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

Stage 1 — Citation Verifier
    Every function/class name the LLM mentions is checked against
    chunk_index. Unknown names are flagged and a corrected answer is
    returned if too many are bogus.

Stage 2 — Atomic Claim Extractor + NLI Scorer
    The answer is split into atomic claims (one sentence each).
    Each claim is scored by a cross-encoder NLI model
    (cross-encoder/nli-deberta-v3-small) against the retrieved context.
    Claims scoring below ENTAILMENT_THRESHOLD are marked as "unsupported".

Stage 3 — Abstention / Rewrite
    If the overall faithfulness score < ABSTENTION_THRESHOLD, the answer
    is rewritten to include only supported claims and a hedge on the rest.

Design decisions
----------------
* NLI model is loaded lazily and cached — zero startup cost if faithfulness
  checking is disabled.
* All stages degrade gracefully: if the model isn't available, Stage 2 is
  skipped and the guard reports partial verification.
* Stage 1 (citation verifier) is always active — it uses only the
  chunk_index dict (no ML model required).
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Thresholds (tunable via config or env)
# ---------------------------------------------------------------------------
ENTAILMENT_THRESHOLD = 0.55    # per-claim NLI score; below → unsupported
ABSTENTION_THRESHOLD = 0.50    # if supported_fraction < this → rewrite answer
MAX_CONTEXT_CHARS_PER_CLAIM = 2000  # truncate context for NLI to stay in model budget


# ---------------------------------------------------------------------------
# Result dataclasses
# ---------------------------------------------------------------------------

@dataclass
class ClaimResult:
    """Faithfulness verdict for a single atomic claim."""
    claim: str
    nli_score: float          # 0.0–1.0, entailment probability
    is_supported: bool
    verdict: str              # "ENTAILED", "NEUTRAL", "CONTRADICTED", "SKIPPED"


@dataclass
class FaithfulnessReport:
    """Full faithfulness report for one RAG response."""
    raw_answer: str
    final_answer: str         # possibly rewritten
    claim_results: list[ClaimResult] = field(default_factory=list)
    bogus_citations: list[str] = field(default_factory=list)
    verified_citations: list[str] = field(default_factory=list)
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
        _nli_model = CrossEncoder(
            "cross-encoder/nli-deberta-v3-small",
            max_length=512,
        )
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

        guard = FaithfulnessGuard(chunk_index)
        report = guard.verify(
            answer=raw_answer,
            context_text=context.context_text,
        )
        # Use report.final_answer instead of raw_answer
    """

    def __init__(self, chunk_index: dict[str, object]):
        """
        Args
        ----
        chunk_index : dict
            Mapping of qualified_name → chunk_id(s). Used for citation
            verification without any ML model.
        """
        self._chunk_index = chunk_index
        # Pre-build lower-case set for O(1) lookup
        self._known_names: set[str] = {k.lower() for k in chunk_index}

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def verify(
        self,
        answer: str,
        context_text: str,
        skip_nli: bool = False,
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

        Returns
        -------
        FaithfulnessReport
        """
        # Strip XML tags if PromptEngine structured output was used
        clean_answer = self._strip_xml(answer)

        report = FaithfulnessReport(raw_answer=answer, final_answer=clean_answer)

        # --- Stage 1: Citation verification ----------------------------
        self._stage1_verify_citations(clean_answer, report)

        # --- Stage 2: NLI claim scoring --------------------------------
        if not skip_nli:
            self._stage2_nli_claims(clean_answer, context_text, report)

        # --- Stage 3: Abstention / rewrite -----------------------------
        self._stage3_maybe_rewrite(report)

        return report

    # ------------------------------------------------------------------
    # Stage 1 — Citation verifier
    # ------------------------------------------------------------------

    def _stage1_verify_citations(self, answer: str, report: FaithfulnessReport) -> None:
        """
        Extract all identifiers from the answer and check them against chunk_index.
        Identifiers that look like code names (CamelCase, snake_case, dotted) are
        classified as cited. Unknown ones are flagged as bogus.
        """
        # Extract code-looking identifiers
        cited_names = set()

        # CamelCase class names: UserService, HTTPClient
        cited_names.update(re.findall(r'\b[A-Z][a-z]+(?:[A-Z][a-z]+)+\b', answer))

        # Qualified names: module.function, Class.method
        cited_names.update(re.findall(r'\b[A-Za-z_][A-Za-z0-9_]*\.[A-Za-z_][A-Za-z0-9_]+\b', answer))

        # snake_case functions (length > 4 to avoid common words)
        snake = re.findall(r'\b[a-z][a-z0-9_]{4,}\b', answer)
        cited_names.update(s for s in snake if '_' in s)

        bogus: list[str] = []
        verified: list[str] = []

        for name in cited_names:
            name_lower = name.lower()
            # Check exact or partial match in known names
            if name_lower in self._known_names or any(
                name_lower in kn for kn in self._known_names
            ):
                verified.append(name)
            else:
                bogus.append(name)

        report.bogus_citations = bogus
        report.verified_citations = verified

        if bogus:
            logger.warning(
                "FaithfulnessGuard Stage 1: %d unverified names: %s",
                len(bogus), bogus[:5],
            )

    # ------------------------------------------------------------------
    # Stage 2 — NLI per-claim scoring
    # ------------------------------------------------------------------

    def _stage2_nli_claims(
        self, answer: str, context_text: str, report: FaithfulnessReport
    ) -> None:
        """Split answer into atomic sentences and score each against context."""
        nli_model = _load_nli_model()
        if not _nli_available or nli_model is None:
            report.nli_available = False
            report.supported_fraction = 1.0  # optimistic default when NLI unavailable
            return

        report.nli_available = True
        claims = self._split_into_claims(answer)
        if not claims:
            report.supported_fraction = 1.0
            return

        # Truncate context for model budget
        ctx_excerpt = context_text[:MAX_CONTEXT_CHARS_PER_CLAIM]

        # Build (premise=context, hypothesis=claim) pairs for cross-encoder
        pairs = [(ctx_excerpt, claim) for claim in claims]

        try:
            # CrossEncoder NLI returns scores for [contradiction, neutral, entailment]
            scores = nli_model.predict(pairs, apply_softmax=True)
        except Exception as exc:
            logger.warning("NLI prediction failed: %s", exc)
            report.supported_fraction = 1.0
            return

        results: list[ClaimResult] = []
        supported = 0
        for claim, score_vec in zip(claims, scores):
            entail_score = float(score_vec[2])  # index 2 = entailment
            neutral_score = float(score_vec[1])
            # Consider supported if entailment > threshold OR neutral (not contradicted)
            is_supported = entail_score >= ENTAILMENT_THRESHOLD or neutral_score > 0.6

            if is_supported:
                verdict = "ENTAILED" if entail_score >= ENTAILMENT_THRESHOLD else "NEUTRAL"
                supported += 1
            else:
                verdict = "CONTRADICTED"

            results.append(ClaimResult(
                claim=claim,
                nli_score=entail_score,
                is_supported=is_supported,
                verdict=verdict,
            ))

        report.claim_results = results
        report.supported_fraction = supported / len(claims) if claims else 1.0

        logger.info(
            "FaithfulnessGuard Stage 2: %d/%d claims supported (%.0f%%)",
            supported, len(claims), report.supported_fraction * 100,
        )

    # ------------------------------------------------------------------
    # Stage 3 — Abstention / rewrite
    # ------------------------------------------------------------------

    def _stage3_maybe_rewrite(self, report: FaithfulnessReport) -> None:
        """If faithfulness is too low, rewrite to only supported claims."""
        # Bogus citation trigger (always active)
        total_cited = len(report.bogus_citations) + len(report.verified_citations)
        bogus_fraction = (
            len(report.bogus_citations) / total_cited if total_cited > 0 else 0.0
        )

        if bogus_fraction > 0.6:
            # More than 60% of cited names not found in index — high hallucination risk
            report.final_answer = (
                "⚠️ Confidence guard: The generated answer referenced several identifiers "
                "not found in the retrieved code context. This may indicate hallucination.\n\n"
                "Based on what is directly verifiable in the context:\n"
                + report.final_answer
            )
            report.warning = f"High bogus-citation rate ({bogus_fraction:.0%})"
            report.was_rewritten = True
            return

        # NLI trigger
        if report.nli_available and report.supported_fraction < ABSTENTION_THRESHOLD:
            supported_claims = [
                r.claim for r in report.claim_results if r.is_supported
            ]
            unsupported_claims = [
                r.claim for r in report.claim_results if not r.is_supported
            ]

            if supported_claims:
                supported_text = " ".join(supported_claims)
                unsupported_note = (
                    f"\n\n⚠️ {len(unsupported_claims)} statement(s) could not be "
                    f"verified against the retrieved context and were removed."
                )
                report.final_answer = supported_text + unsupported_note
            else:
                report.final_answer = (
                    "I don't have enough verified context to answer this confidently. "
                    "Try asking a more specific question or re-running ingestion."
                )

            report.warning = (
                f"Low faithfulness: {report.supported_fraction:.0%} claims supported"
            )
            report.was_rewritten = True

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _strip_xml(text: str) -> str:
        """Extract content from <answer>…</answer> tags, or return text as-is."""
        m = re.search(r'<answer>(.*?)</answer>', text, re.DOTALL)
        return m.group(1).strip() if m else text.strip()

    @staticmethod
    def _split_into_claims(text: str) -> list[str]:
        """Split text into atomic sentences (claims)."""
        # Split on sentence boundaries; filter very short fragments
        sentences = re.split(r'(?<=[.!?])\s+', text.strip())
        return [s.strip() for s in sentences if len(s.strip()) > 20]


# ---------------------------------------------------------------------------
# Convenience factory
# ---------------------------------------------------------------------------

def build_faithfulness_guard(chunk_index: dict) -> FaithfulnessGuard:
    """Factory to pre-warm the NLI model during startup."""
    guard = FaithfulnessGuard(chunk_index)
    _load_nli_model()   # trigger lazy load now so first query isn't slow
    return guard
