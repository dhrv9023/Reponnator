"""
rag/reranking.py — the reranker score contract.

The rule everything here follows: a reranker score only compares the candidates of one call. It is never
read as a probability, never divided by a maximum, never clipped, and never feeds answer confidence.

* Direction   - each reranker declares ``score_direction``. A model that declares none is not used.
* Ranking     - ``order_by_score`` returns candidate positions, best first. The sign of the scores is irrelevant.
* Ties        - equal scores keep their original (fusion) order.
* Invalid     - a wrong score count, a missing, non-numeric, NaN or infinite value, an exception or a timeout
                rejects the whole batch (``RerankError``). No score is attached to any candidate and the
                caller keeps the fusion order.
* Ordering key - ``position_score`` turns a final POSITION into a key in (0, 1] so that downstream code,
                which sorts "higher first" and applies multiplicative penalties, is safe for any score range.
* Normalising - one place only: diversity selection (MMR) trades relevance against similarity and so needs
                the gaps between scores, not just their order. ``pool_relevance`` min-max scales one pool,
                best = 1 and worst = 0, in the declared direction. It preserves order, and adding a constant
                to every score or flipping their sign convention does not change it.
"""

import math
import threading
from enum import Enum


class ScoreDirection(str, Enum):
    HIGHER_IS_BETTER = "higher_is_better"   # logits, similarities
    LOWER_IS_BETTER = "lower_is_better"     # distances


class RerankError(Exception):
    """The reranker did not produce one usable score per candidate."""


# Predictions that outlived their timeout. Python cannot kill a thread, so no new one is started while any runs.
_abandoned: list[threading.Thread] = []


def validate_scores(raw, expected: int) -> list[float]:
    """One finite float per candidate, in candidate order, or RerankError."""
    try:
        values = list(raw)
    except TypeError:
        raise RerankError(f"scores are not a sequence: {type(raw).__name__}") from None
    if len(values) != expected:
        raise RerankError(f"{len(values)} scores for {expected} candidates")
    scores = []
    for index, value in enumerate(values):
        if value is None or isinstance(value, (str, bytes, bool)):
            raise RerankError(f"score {index} is missing or not a number")
        try:
            score = float(value)
        except (TypeError, ValueError):
            raise RerankError(f"score {index} is not a single number") from None
        if not math.isfinite(score):
            raise RerankError(f"score {index} is {score}")
        scores.append(score)
    return scores


def predict_scores(model, pairs: list[tuple[str, str]], timeout_s: float) -> list[float]:
    """``model.predict(pairs)`` with a time limit, validated. Raises RerankError."""
    _abandoned[:] = [t for t in _abandoned if t.is_alive()]
    if _abandoned:
        raise RerankError("an earlier prediction is still running")

    outcome: dict = {}

    def run() -> None:
        try:
            outcome["scores"] = model.predict(pairs, show_progress_bar=False)
        except Exception as exc:
            outcome["error"] = exc

    worker = threading.Thread(target=run, daemon=True, name="rerank")
    worker.start()
    worker.join(timeout_s)
    if worker.is_alive():
        _abandoned.append(worker)
        raise RerankError(f"prediction exceeded {timeout_s}s")
    if "scores" not in outcome:
        raise RerankError(f"prediction failed: {outcome.get('error')!r}")
    return validate_scores(outcome["scores"], len(pairs))


def order_by_score(scores: list[float], direction: ScoreDirection) -> list[int]:
    """Candidate positions, best first. ``sorted`` is stable, so ties keep the incoming order."""
    sign = -1.0 if direction is ScoreDirection.HIGHER_IS_BETTER else 1.0
    return sorted(range(len(scores)), key=lambda i: sign * scores[i])


def pool_relevance(scores: list[float], direction: ScoreDirection) -> list[float]:
    """Scores scaled to [0, 1] within one pool, 1 = best. All equal: all 1 (nothing distinguishes them)."""
    if not scores:
        return []
    oriented = scores if direction is ScoreDirection.HIGHER_IS_BETTER else [-s for s in scores]
    low, span = min(oriented), max(oriented) - min(oriented)
    if not (span > 0 and math.isfinite(span)):
        return [1.0] * len(scores)
    return [(s - low) / span for s in oriented]


def position_score(index: int, total: int) -> float:
    """Ordering key for the candidate at 0-based ``index``: 1.0 for the first, 1/total for the last."""
    return (total - index) / total
