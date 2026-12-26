"""
story/llm.py — calling the configured model for the story, with hard limits (Phase 5).

Uses rag.llm_client.LLMClient, the provider the rest of the application uses (``LLM_PROVIDER`` in .env).  No new
provider, no new dependency.

* Every call runs in a worker thread with a wall-clock limit (``CALL_TIMEOUT_S``).  LLMClient has its own retries and a
  180 s request timeout; this limit is the one the story pipeline relies on.  A call that runs past it is abandoned: its
  answer is ignored even if it arrives later.
* The answer must be one JSON object.  An answer that does not parse, or does not have the expected shape, is retried with
  the error appended to the prompt, at most ``MAX_ATTEMPTS`` times in total.
* Each attempt is recorded (purpose, attempt, seconds, outcome, token counts when the provider reports them).
* Nothing here logs prompts, answers or keys.
"""

from __future__ import annotations

import concurrent.futures
import json
import logging
import re
import time
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)

CALL_TIMEOUT_S = 150.0
# A local model on a small GPU writes a few tokens a second, so a whole story draft takes minutes.
LOCAL_CALL_TIMEOUT_S = 600.0
MAX_ATTEMPTS = 2


class ModelUnavailable(Exception):
    """The model could not produce a usable answer: provider error, timeout, or no valid JSON after the retries."""


class _WallClockTimeout(Exception):
    """Our own limit ran out (distinct from a TimeoutError raised by the provider, which is the same class in Python 3.11+)."""


def parse_json_object(text: str) -> dict:
    """The JSON object in a model answer (tolerates a ``json`` code fence and text around the object)."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("empty answer")
    t = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", t, re.S)
    if fence:
        t = fence.group(1).strip()
    start, end = t.find("{"), t.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("no JSON object in the answer")
    obj = json.loads(t[start:end + 1])
    if not isinstance(obj, dict):
        raise ValueError("the answer is not a JSON object")
    return obj


class ModelCaller:
    """One model for one story run.  ``client`` is an LLMClient or anything with ``generate(system, user, max_tokens, temperature)``."""

    def __init__(self, client: Any, timeout_s: Optional[float] = None, max_attempts: int = MAX_ATTEMPTS):
        self.client = client
        self.max_attempts = max_attempts
        self.calls: list[dict] = []
        info = getattr(client, "get_model_info", lambda: {})() or {}
        self.provider: Optional[str] = info.get("provider")
        self.timeout_s = timeout_s or (LOCAL_CALL_TIMEOUT_S if self.provider == "ollama" else CALL_TIMEOUT_S)
        self.model: Optional[str] = info.get("model_name")
        self.fixture: bool = bool(info.get("is_fixture"))

    def _once(self, system: str, user: str, max_tokens: int, temperature: float) -> tuple[str, dict]:
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix="story-llm")
        try:
            fut = pool.submit(self.client.generate, system, user, max_tokens, temperature)
            done, _ = concurrent.futures.wait([fut], timeout=self.timeout_s)
            if not done:
                raise _WallClockTimeout()
            text = fut.result()
            usage = dict(getattr(self.client, "last_usage", None) or {})
            return text, usage
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    def json_call(self, purpose: str, system: str, user: str, check: Callable[[dict], None], max_tokens: int = 4096, temperature: float = 0.2) -> dict:
        """A JSON object that passes ``check`` (which raises ValueError to reject it).

        Raises:
            ModelUnavailable: provider error, timeout, or no acceptable answer within ``max_attempts``.
        """
        prompt, last_error = user, "no attempt"
        for attempt in range(1, self.max_attempts + 1):
            t0 = time.monotonic()
            record = {"purpose": purpose, "attempt": attempt}
            try:
                text, usage = self._once(system, prompt, max_tokens, temperature)
            except _WallClockTimeout:
                record.update(seconds=round(time.monotonic() - t0, 2), outcome="timeout")
                self.calls.append(record)
                raise ModelUnavailable(f"{purpose}: the model did not answer within {self.timeout_s:.0f} s")
            except Exception as exc:                                   # provider error: no retry here, LLMClient already retried
                record.update(seconds=round(time.monotonic() - t0, 2), outcome="provider_error", error=type(exc).__name__)
                self.calls.append(record)
                raise ModelUnavailable(f"{purpose}: provider error ({type(exc).__name__}: {str(exc)[:200]})")
            record.update(seconds=round(time.monotonic() - t0, 2), prompt_tokens=usage.get("prompt_tokens"), completion_tokens=usage.get("completion_tokens"))
            try:
                obj = parse_json_object(text)
                check(obj)
            except (ValueError, json.JSONDecodeError) as exc:
                last_error = str(exc)[:300]
                record.update(outcome="invalid_json")
                self.calls.append(record)
                prompt = f"{user}\n\nYour previous answer could not be used ({last_error}). Return only the JSON object described above."
                continue
            record.update(outcome="ok")
            self.calls.append(record)
            return obj
        raise ModelUnavailable(f"{purpose}: no valid JSON answer after {self.max_attempts} attempts ({last_error})")

    def tokens(self) -> tuple[Optional[int], Optional[int]]:
        p = [c.get("prompt_tokens") for c in self.calls if c.get("prompt_tokens") is not None]
        c = [c.get("completion_tokens") for c in self.calls if c.get("completion_tokens") is not None]
        return (sum(p) if p else None, sum(c) if c else None)
