"""
rag/model_router.py — sends a task to the configured model and keeps count of calls, tokens, time and estimated cost.

There is one model: the one rag/provider.py names.  An earlier version chose models per task and tried other providers after a failure, so
a question for Gemini could reach Groq, and the configured Gemini model was never asked.  Repository code must not go anywhere the user
did not choose, so a failure is reported instead (``LLMError``).
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass, field
from typing import Optional

from rag.llm_client import LLMError

logger = logging.getLogger(__name__)

MAX_OUTPUT_TOKENS = 2048
#: USD per million input and output tokens, as listed in December 2026.  Only an estimate; a model that is not listed counts as free.
PRICES = {"gemini-3.5-flash-lite": (0.30, 2.50)}
#: Cloud calls stop when their estimated cost since the server started reaches this; 0 switches the limit off.
BUDGET_USD = float(os.getenv("DAILY_LLM_BUDGET_USD", "5.0"))


@dataclass
class CostTracker:
    """In this process only; starts at zero with every restart."""
    total_cost_usd: float = 0.0
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    calls_by_task: dict[str, int] = field(default_factory=dict)
    seconds_by_task: dict[str, float] = field(default_factory=dict)

    def record(self, task: str, model: str, tokens_in: int, tokens_out: int, seconds: float) -> None:
        price_in, price_out = PRICES.get(model, (0.0, 0.0))
        self.total_cost_usd += (tokens_in * price_in + tokens_out * price_out) / 1e6
        self.total_input_tokens += tokens_in
        self.total_output_tokens += tokens_out
        self.calls_by_task[task] = self.calls_by_task.get(task, 0) + 1
        self.seconds_by_task[task] = self.seconds_by_task.get(task, 0.0) + seconds
        logger.info("Model call: task=%s model=%s in=%d out=%d seconds=%.1f", task, model, tokens_in, tokens_out, seconds)

    def summary(self) -> dict:
        return {
            "total_cost_usd": round(self.total_cost_usd, 6),
            "total_input_tokens": self.total_input_tokens,
            "total_output_tokens": self.total_output_tokens,
            "calls_by_task": dict(self.calls_by_task),
            "seconds_by_task": {k: round(v, 2) for k, v in self.seconds_by_task.items()},
        }


class ModelRouter:
    """
    Usage::

        router = ModelRouter(llm_client)
        answer = router.generate(task="final_answer", system_prompt=system, user_message=user)
    """

    def __init__(self, llm_client):
        self._client = llm_client
        self.tracker = CostTracker()

    def generate(self, task: str, system_prompt: str, user_message: str, max_tokens: Optional[int] = None, temperature: float = 0.1) -> str:
        """The configured model's text, or its LLMError.  No other model or provider is tried."""
        if getattr(self._client, "provider", "ollama") != "ollama" and 0 < BUDGET_USD <= self.tracker.total_cost_usd:
            raise LLMError(f"The cost limit of ${BUDGET_USD:.2f} for cloud models is reached (DAILY_LLM_BUDGET_USD)", "quota")
        started = time.monotonic()
        text = self._client.generate(system_prompt, user_message, max_tokens or MAX_OUTPUT_TOKENS, temperature)
        used = getattr(self._client, "last_usage", None) or {}
        self.tracker.record(task, str(getattr(self._client, "model", "")), used.get("prompt_tokens") or (len(system_prompt) + len(user_message)) // 4,
                            used.get("completion_tokens") or len(text) // 4, time.monotonic() - started)
        return text
