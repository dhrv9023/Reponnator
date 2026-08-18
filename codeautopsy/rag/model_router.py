"""
rag/model_router.py — Task-Based Model Router with Cost Tracking

Problem
-------
The existing system uses a single LLM_PROVIDER env var for every task.
This means:
- Expensive Gemini-Pro is used for trivial 2-line query expansions
- No latency SLO: slow model makes the whole pipeline slow
- No cost visibility: no tracking of tokens spent per task
- No fallback: if primary model fails, the whole request fails

Solution
--------
A ModelRouter that selects the optimal model per task using:
1. Task routing table (task_name → model profile)
2. Cost estimation (input+output tokens × price/1K)
3. Latency SLO fallback (downgrade if p95 > threshold)
4. Daily budget cap via in-process counter (no Redis dependency)
5. Transparent fallback chain: primary → fallback → local

Task categories:
- 'query_expansion'  → fastest/cheapest model (groq llama-3.1-8b)
- 'hyde_generation'  → fast model (groq llama-3.1-70b or gemini-flash)
- 'final_answer'     → best model (gemini-1.5-pro or ollama)
- 'confidence_check' → tiny model or skip
- 'faithfulness_nli' → cross-encoder (no LLM cost)
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Model profiles
# ---------------------------------------------------------------------------

@dataclass
class ModelProfile:
    """Cost and capability profile for one model."""
    provider: str                  # "gemini" | "groq" | "ollama"
    model_name: str
    input_cost_per_1k: float       # USD per 1K input tokens
    output_cost_per_1k: float      # USD per 1K output tokens
    p95_latency_ms: float          # observed p95 latency in milliseconds
    max_output_tokens: int = 2048
    fallback: Optional[str] = None # next profile name if this one fails


_PROFILES: dict[str, ModelProfile] = {
    # Fastest + cheapest — for expansions / classifications
    "groq-fast": ModelProfile(
        provider="groq",
        model_name="llama-3.1-8b-instant",
        input_cost_per_1k=0.00005,
        output_cost_per_1k=0.00008,
        p95_latency_ms=300,
        max_output_tokens=256,
        fallback="gemini-flash",
    ),
    # Mid-tier — for HyDE, summaries
    "gemini-flash": ModelProfile(
        provider="gemini",
        model_name="gemini-1.5-flash",
        input_cost_per_1k=0.000075,
        output_cost_per_1k=0.00030,
        p95_latency_ms=800,
        max_output_tokens=512,
        fallback="groq-mid",
    ),
    # Mid-tier alternative
    "groq-mid": ModelProfile(
        provider="groq",
        model_name="llama-3.3-70b-versatile",
        input_cost_per_1k=0.00059,
        output_cost_per_1k=0.00079,
        p95_latency_ms=700,
        max_output_tokens=1024,
        fallback="ollama-local",
    ),
    # Best quality — for final answers
    "gemini-pro": ModelProfile(
        provider="gemini",
        model_name="gemini-1.5-pro",
        input_cost_per_1k=0.00125,
        output_cost_per_1k=0.00500,
        p95_latency_ms=3000,
        max_output_tokens=4096,
        fallback="groq-mid",
    ),
    # Local fallback — zero cost, higher latency
    "ollama-local": ModelProfile(
        provider="ollama",
        model_name=os.getenv("OLLAMA_MODEL", "mistral"),
        input_cost_per_1k=0.0,
        output_cost_per_1k=0.0,
        p95_latency_ms=5000,
        max_output_tokens=2048,
        fallback=None,
    ),
}


# ---------------------------------------------------------------------------
# Task routing table
# ---------------------------------------------------------------------------

_TASK_ROUTING: dict[str, str] = {
    "query_expansion":   "groq-fast",
    "hyde_generation":   "gemini-flash",
    "confidence_check":  "groq-fast",
    "final_answer":      "gemini-pro",
    "summarization":     "gemini-flash",
    "default":           "gemini-pro",
}

# Latency SLO (ms) per task — exceed this → downgrade one tier
_LATENCY_SLO: dict[str, float] = {
    "query_expansion":   500,
    "hyde_generation":  1200,
    "final_answer":     5000,
    "default":          4000,
}

# Daily USD budget cap (set to 0 to disable)
DAILY_BUDGET_USD = float(os.getenv("DAILY_LLM_BUDGET_USD", "5.0"))


# ---------------------------------------------------------------------------
# CostTracker (in-process; resets on restart)
# ---------------------------------------------------------------------------

@dataclass
class CostTracker:
    total_cost_usd: float = 0.0
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    calls_by_task: dict[str, int] = field(default_factory=dict)
    cost_by_task: dict[str, float] = field(default_factory=dict)
    latency_samples: dict[str, list[float]] = field(default_factory=dict)

    def record(
        self,
        task: str,
        profile: ModelProfile,
        input_tokens: int,
        output_tokens: int,
        latency_ms: float,
    ) -> float:
        cost = (
            input_tokens / 1000 * profile.input_cost_per_1k +
            output_tokens / 1000 * profile.output_cost_per_1k
        )
        self.total_cost_usd += cost
        self.total_input_tokens += input_tokens
        self.total_output_tokens += output_tokens
        self.calls_by_task[task] = self.calls_by_task.get(task, 0) + 1
        self.cost_by_task[task] = self.cost_by_task.get(task, 0.0) + cost
        self.latency_samples.setdefault(task, []).append(latency_ms)

        logger.info(
            "Cost: task=%s model=%s in=%d out=%d cost=$%.5f total=$%.4f",
            task, profile.model_name, input_tokens, output_tokens,
            cost, self.total_cost_usd,
        )
        return cost

    def p95_latency(self, task: str) -> float:
        samples = self.latency_samples.get(task, [])
        if not samples:
            return 0.0
        s = sorted(samples)
        idx = int(len(s) * 0.95)
        return s[min(idx, len(s) - 1)]

    def budget_remaining(self) -> float:
        if DAILY_BUDGET_USD <= 0:
            return float('inf')
        return max(0.0, DAILY_BUDGET_USD - self.total_cost_usd)

    def summary(self) -> dict:
        return {
            "total_cost_usd": round(self.total_cost_usd, 6),
            "total_input_tokens": self.total_input_tokens,
            "total_output_tokens": self.total_output_tokens,
            "calls_by_task": dict(self.calls_by_task),
            "cost_by_task": {k: round(v, 6) for k, v in self.cost_by_task.items()},
            "budget_remaining_usd": round(self.budget_remaining(), 4),
        }


# ---------------------------------------------------------------------------
# ModelRouter
# ---------------------------------------------------------------------------

class ModelRouter:
    """
    Routes LLM calls to the optimal model based on task, latency SLO,
    and cost budget.

    Usage::

        router = ModelRouter(llm_client)
        answer = router.generate(
            task="final_answer",
            system_prompt=system,
            user_message=user,
            input_tokens_hint=len(system)//4 + len(user)//4,
        )
        print(router.tracker.summary())
    """

    def __init__(self, llm_client):
        from rag.llm_client import LLMClient
        self._base_client: LLMClient = llm_client
        self.tracker = CostTracker()

    def generate(
        self,
        task: str,
        system_prompt: str,
        user_message: str,
        input_tokens_hint: Optional[int] = None,
        max_tokens: Optional[int] = None,
        temperature: float = 0.1,
    ) -> str:
        """
        Generate a response using the task-optimal model.

        Falls back through the profile's fallback chain on errors.
        """
        # Budget check
        if self.tracker.budget_remaining() <= 0:
            logger.warning("Daily LLM budget exhausted — using local fallback")
            profile_name = "ollama-local"
        else:
            profile_name = self._select_profile(task)

        profile = _PROFILES[profile_name]
        max_out = max_tokens or profile.max_output_tokens

        # Try with fallback chain
        for attempt_profile in self._profile_chain(profile_name):
            try:
                t0 = time.monotonic()
                result = self._call_profile(
                    attempt_profile, system_prompt, user_message,
                    max_out, temperature,
                )
                latency_ms = (time.monotonic() - t0) * 1000

                # Estimate tokens (rough: 4 chars = 1 token)
                inp = input_tokens_hint or (len(system_prompt) + len(user_message)) // 4
                out = len(result) // 4

                self.tracker.record(task, attempt_profile, inp, out, latency_ms)
                return result

            except Exception as exc:
                logger.warning(
                    "ModelRouter: %s failed for task=%s: %s — trying fallback",
                    attempt_profile.model_name, task, exc,
                )

        raise RuntimeError(f"All model profiles exhausted for task={task}")

    def generate_short(
        self,
        task: str,
        prompt: str,
        max_tokens: int = 150,
    ) -> str:
        """Convenience wrapper for short single-prompt generation."""
        return self.generate(
            task=task,
            system_prompt="",
            user_message=prompt,
            max_tokens=max_tokens,
            temperature=0.2,
        )

    # ------------------------------------------------------------------
    # Private
    # ------------------------------------------------------------------

    def _select_profile(self, task: str) -> str:
        """Choose profile for task, downgrading if p95 > SLO."""
        base_name = _TASK_ROUTING.get(task, _TASK_ROUTING["default"])
        slo = _LATENCY_SLO.get(task, _LATENCY_SLO["default"])

        p95 = self.tracker.p95_latency(task)
        if p95 > 0 and p95 > slo:
            # Downgrade to the fallback profile
            base_profile = _PROFILES.get(base_name)
            if base_profile and base_profile.fallback:
                logger.info(
                    "Latency SLO exceeded (p95=%.0fms > %.0fms) — "
                    "downgrading %s → %s for task=%s",
                    p95, slo, base_name, base_profile.fallback, task,
                )
                return base_profile.fallback

        return base_name

    def _profile_chain(self, start: str) -> list[ModelProfile]:
        """Return ordered list of profiles to try (primary then fallbacks)."""
        chain: list[ModelProfile] = []
        seen: set[str] = set()
        current = start
        while current and current not in seen:
            seen.add(current)
            profile = _PROFILES.get(current)
            if profile:
                chain.append(profile)
                current = profile.fallback or ""
            else:
                break
        return chain

    def _call_profile(
        self,
        profile: ModelProfile,
        system_prompt: str,
        user_message: str,
        max_tokens: int,
        temperature: float,
    ) -> str:
        """Route a call to the correct provider backend."""
        # Temporarily override provider on the base client
        original_provider = self._base_client.provider
        try:
            # Dynamically patch the client for this call
            if profile.provider == "groq":
                return self._call_groq(
                    profile.model_name, system_prompt, user_message,
                    max_tokens, temperature,
                )
            elif profile.provider == "gemini":
                return self._call_gemini(
                    profile.model_name, system_prompt, user_message,
                    max_tokens, temperature,
                )
            else:
                # Fallback to base client (ollama or whatever is configured)
                return self._base_client.generate(
                    system_prompt, user_message, max_tokens, temperature
                )
        finally:
            self._base_client.provider = original_provider

    def _call_groq(
        self, model: str, system: str, user: str, max_tokens: int, temperature: float
    ) -> str:
        api_key = os.getenv("GROQ_API_KEY", "")
        if not api_key:
            raise ValueError("GROQ_API_KEY not set")
        import urllib.request, json as _json
        payload = _json.dumps({
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }).encode()
        req = urllib.request.Request(
            "https://api.groq.com/openai/v1/chat/completions",
            data=payload,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = _json.loads(resp.read())
        return data["choices"][0]["message"]["content"].strip()

    def _call_gemini(
        self, model: str, system: str, user: str, max_tokens: int, temperature: float
    ) -> str:
        import google.generativeai as genai  # type: ignore
        api_key = os.getenv("GEMINI_API_KEY", "")
        if not api_key:
            raise ValueError("GEMINI_API_KEY not set")
        genai.configure(api_key=api_key)
        m = genai.GenerativeModel(model)
        full_prompt = f"{system}\n\nUser: {user}" if system else user
        resp = m.generate_content(
            full_prompt,
            generation_config=genai.types.GenerationConfig(
                max_output_tokens=max_tokens,
                temperature=temperature,
            ),
        )
        return resp.text.strip()
