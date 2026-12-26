"""
rag/llm_client.py — the one client for the configured language model: Ollama on this computer, or Gemini / Groq in the cloud.

The provider comes from rag/provider.py and is never exchanged for another one, whatever fails.  Every failure is an ``LLMError`` with a
``reason`` the interface can explain.  Keys are sent as a header only and never appear in a message or a log line.
"""

import logging
import os
import re
import sys
import time
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).parent.parent))
from config import (
    GEMINI_RPM_LIMIT,
    GEMINI_THINKING_HEADROOM_TOKENS,
    MAX_ANSWER_TOKENS,
    OLLAMA_BASE_URL,
    OLLAMA_NUM_CTX,
    OLLAMA_TIMEOUT_S,
)

from rag import cancellation
from rag.provider import configured

logger = logging.getLogger(__name__)

STOP = "</answer>"                       # only the text before it is used; a small model can go on listing sources up to the length limit
CUT_OFF = "\n\n[The answer was cut off at the length limit.]"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
CLOUD_TIMEOUT_S = 60.0
CLOUD_ATTEMPTS = 4                       # the first request and at most three more, for passing faults only
LONGEST_WAIT_S = 30.0


class LLMError(Exception):
    """A model call failed.  ``reason``: timeout, model_missing, model_unavailable, key_missing, key_refused, quota, busy, bad_answer."""

    def __init__(self, message: str, reason: str = "model_unavailable"):
        super().__init__(message)
        self.reason = reason


class LLMClient:
    """
    Usage:
        client = LLMClient()
        answer = client.generate(system_prompt, user_message)
    """

    def __init__(self):
        chosen = configured()
        self.provider, self.model = chosen.name, chosen.model
        self.last_request_time = 0.0
        self.last_usage: Optional[dict] = None   # token counts of the last answer, when the provider reports them
        self.last_call: Optional[dict] = None    # cloud only: attempts, seconds of the request that worked, seconds in all, statuses that failed

        if self.provider == "ollama":
            self._init_ollama()
        elif chosen.is_cloud:
            if not chosen.has_key:
                raise LLMError(f"{chosen.key_name} is not set. Add it to codeautopsy/.env, or set LLM_PROVIDER=ollama to use a local model.", "key_missing")
            self._key = os.environ[chosen.key_name].strip()
        else:
            raise LLMError(f"Unknown LLM_PROVIDER: {self.provider}. Must be 'ollama', 'gemini' or 'groq'.")

        logger.info("LLM client initialized: provider=%s, model=%s", self.provider, self.model)

    def _init_ollama(self):
        try:
            import ollama
        except ImportError:
            raise LLMError("Ollama package not installed. Install with: pip install ollama")

        self.client = ollama.Client(host=OLLAMA_BASE_URL, timeout=float(os.getenv("OLLAMA_TIMEOUT_S", OLLAMA_TIMEOUT_S)))
        self.num_ctx = int(os.getenv("OLLAMA_NUM_CTX", OLLAMA_NUM_CTX))
        self._verify_ollama()

    def _verify_ollama(self):
        """Is the server there, and is the model installed?"""
        try:
            models = self.client.list()
        except Exception as e:
            raise LLMError(f"Ollama is not running or not accessible at {OLLAMA_BASE_URL} ({type(e).__name__}). Start it with: ollama serve. "
                           "The question was not sent anywhere else.")
        names = [m['name'] for m in models.get('models', [])]
        if not any(self.model in name for name in names):
            logger.warning("Model '%s' is not installed. Pull it with: ollama pull %s", self.model, self.model)

    def generate(
        self,
        system_prompt: str,
        user_message: str,
        max_tokens: int = MAX_ANSWER_TOKENS,
        temperature: float = 0.1
    ) -> str:
        """The model's text.  Raises LLMError; no other provider is asked instead."""
        call = {"ollama": self._generate_ollama, "gemini": self._generate_gemini, "groq": self._generate_groq}[self.provider]
        return call(system_prompt, user_message, max_tokens, temperature)

    def _ollama_chat(self, **request):
        """One chat request.  When somebody can stop the question, it is sent so that stopping closes the connection."""
        token = cancellation.current.get()
        if token is None:
            return self.client.chat(**request)

        async def call():
            import ollama
            client = ollama.AsyncClient(host=OLLAMA_BASE_URL, timeout=self.client._client.timeout)
            try:
                return await client.chat(**request)
            finally:
                await client._client.aclose()

        return cancellation.run(token, call)

    def _generate_ollama(
        self,
        system_prompt: str,
        user_message: str,
        max_tokens: int,
        temperature: float
    ) -> str:
        """Generate response using Ollama."""
        import httpx
        import ollama

        max_retries = 3
        retry_delay = 2.0
        self.last_usage = None

        for attempt in range(max_retries):
            cancellation.check()
            try:
                response = self._ollama_chat(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_message}
                    ],
                    options={
                        "temperature": temperature,
                        "num_predict": max_tokens,
                        "num_ctx": self.num_ctx,
                        "stop": [STOP],
                    }
                )

                content = response['message']['content']
                if not content or not content.strip():
                    raise LLMError("Ollama returned empty response")

                prompt_tokens = int(response.get('prompt_eval_count') or 0)
                completion_tokens = int(response.get('eval_count') or 0)
                self.last_usage = {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens,
                                   "total_tokens": prompt_tokens + completion_tokens}
                if response.get('done_reason') == 'length':
                    logger.warning("Ollama answer stopped at the length limit")
                    return content.strip() + CUT_OFF

                return content.strip()

            except httpx.TimeoutException:
                # trying again would only queue the same slow work a second time
                raise LLMError(f"Ollama did not answer within {self.client._client.timeout.read:.0f} s", "timeout")
            except Exception as e:
                missing = isinstance(e, ollama.ResponseError) and e.status_code == 404
                if attempt < max_retries - 1 and not missing:
                    logger.warning(
                        f"Ollama request failed (attempt {attempt + 1}/{max_retries}): {e}. "
                        f"Retrying in {retry_delay}s..."
                    )
                    time.sleep(retry_delay)
                else:
                    raise LLMError(f"Ollama generation failed: {e}", "model_missing" if missing else "model_unavailable")

        raise LLMError("Ollama generation failed")

    # ------------------------------------------------------------------
    # Cloud providers
    # ------------------------------------------------------------------

    def _generate_gemini(self, system_prompt: str, user_message: str, max_tokens: int, temperature: float) -> str:
        """REST, because the SDK joined both prompts into one, repeated requests without saying so and needed gRPC."""
        wait = 60.0 / GEMINI_RPM_LIMIT - (time.monotonic() - self.last_request_time)
        if self.last_request_time and wait > 0:
            time.sleep(wait)
        body = {
            "contents": [{"role": "user", "parts": [{"text": user_message}]}],
            "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens + GEMINI_THINKING_HEADROOM_TOKENS, "stopSequences": [STOP]},
        }
        if system_prompt:
            body["systemInstruction"] = {"parts": [{"text": system_prompt}]}
        data = self._post(GEMINI_URL.format(model=self.model), {"x-goog-api-key": self._key}, body)
        self.last_request_time = time.monotonic()

        used = data.get("usageMetadata") or {}
        self.last_usage = {"prompt_tokens": int(used.get("promptTokenCount") or 0),
                           "completion_tokens": int(used.get("candidatesTokenCount") or 0) + int(used.get("thoughtsTokenCount") or 0),
                           "total_tokens": int(used.get("totalTokenCount") or 0)}
        candidate = (data.get("candidates") or [{}])[0]
        parts = (candidate.get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
        finish = candidate.get("finishReason") or (data.get("promptFeedback") or {}).get("blockReason") or "no reason given"
        if not text:
            raise LLMError(f"Gemini returned no text ({finish})", "bad_answer")
        return text + CUT_OFF if finish == "MAX_TOKENS" else text

    def _generate_groq(self, system_prompt: str, user_message: str, max_tokens: int, temperature: float) -> str:
        messages = [{"role": "system", "content": system_prompt}] if system_prompt else []
        data = self._post("https://api.groq.com/openai/v1/chat/completions", {"Authorization": f"Bearer {self._key}"},
                          {"messages": [*messages, {"role": "user", "content": user_message}], "model": self.model, "temperature": temperature,
                           "max_tokens": max_tokens, "stop": [STOP]})
        used = data.get("usage") or {}
        self.last_usage = {k: int(used.get(k) or 0) for k in ("prompt_tokens", "completion_tokens", "total_tokens")}
        choice = (data.get("choices") or [{}])[0]
        text = ((choice.get("message") or {}).get("content") or "").strip()
        if not text:
            raise LLMError("Groq returned no text", "bad_answer")
        return text + CUT_OFF if choice.get("finish_reason") == "length" else text

    def _post(self, url: str, headers: dict, body: dict) -> dict:
        """One JSON request, repeated only after faults that pass.  Messages carry the status and never the provider's text, the prompt or the key."""
        import httpx

        name, started, failed = self.provider.capitalize(), time.monotonic(), []
        self.last_usage = self.last_call = None
        for attempt in range(1, CLOUD_ATTEMPTS + 1):
            cancellation.check()
            t0, wait = time.monotonic(), 2.0 ** attempt
            try:
                response = self._send(url, headers, body)
            except httpx.TimeoutException:
                error = LLMError(f"{name} did not answer within {CLOUD_TIMEOUT_S:.0f} s", "timeout")
                failed.append("timeout")
            except httpx.HTTPError as e:
                error = LLMError(f"{name} could not be reached ({type(e).__name__})")
                failed.append(type(e).__name__)
            else:
                if response.status_code == 200:
                    try:
                        data = response.json()
                    except ValueError:
                        data = None
                    self.last_call = {"attempts": attempt, "seconds": round(time.monotonic() - t0, 2), "total_seconds": round(time.monotonic() - started, 2), "failed": failed}
                    if not isinstance(data, dict):
                        raise LLMError(f"{name} sent an answer that cannot be read", "bad_answer")
                    return data
                error, again, asked = self._refusal(name, response)
                failed.append(response.status_code)
                if not again:
                    self.last_call = {"attempts": attempt, "seconds": None, "total_seconds": round(time.monotonic() - started, 2), "failed": failed}
                    raise error
                wait = max(wait, asked)
            if attempt < CLOUD_ATTEMPTS:
                logger.warning("%s (attempt %d of %d); trying again in %.0f s", error, attempt, CLOUD_ATTEMPTS, min(wait, LONGEST_WAIT_S))
                self._pause(min(wait, LONGEST_WAIT_S))
        self.last_call = {"attempts": CLOUD_ATTEMPTS, "seconds": None, "total_seconds": round(time.monotonic() - started, 2), "failed": failed}
        raise error

    def _refusal(self, name: str, response) -> tuple[LLMError, bool, float]:
        """(the error, whether asking again can help, the seconds the provider asks to wait)"""
        status, text = response.status_code, response.text
        if status in (401, 403) or status == 400 and "API_KEY" in text.upper().replace(" ", "_"):
            return LLMError(f"{name} refused the key (status {status}). Check the key in codeautopsy/.env.", "key_refused"), False, 0.0
        if status == 404:
            return LLMError(f"{name} does not know the model '{self.model}' (status 404)", "model_missing"), False, 0.0
        if status == 429:
            if "PerDay" in text:
                return LLMError(f"{name}: the daily limit of this key is used up (status 429)", "quota"), False, 0.0
            m = re.search(r'"retryDelay":\s*"(\d+(?:\.\d+)?)s"', text)
            return LLMError(f"{name}: too many requests (status 429)", "quota"), True, float(m.group(1)) if m else float(response.headers.get("retry-after") or 0)
        if status >= 500:
            return LLMError(f"{name} is overloaded or down (status {status})", "busy"), True, 0.0
        return LLMError(f"{name} refused the request (status {status})"), False, 0.0

    def _send(self, url: str, headers: dict, body: dict):
        """Sent so that stopping the question closes the connection."""
        import httpx

        token = cancellation.current.get()
        if token is None:
            return httpx.post(url, headers=headers, json=body, timeout=CLOUD_TIMEOUT_S)

        async def call():
            async with httpx.AsyncClient(timeout=CLOUD_TIMEOUT_S) as client:
                return await client.post(url, headers=headers, json=body)

        return cancellation.run(token, call)

    @staticmethod
    def _pause(seconds: float) -> None:
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0:
            cancellation.check()
            time.sleep(min(left, 0.5))

    def generate_short(self, prompt: str, max_tokens: int = 100, temperature: float = 0.1) -> str:
        """A short text from one prompt (query expansion)."""
        return self.generate("", prompt, max_tokens, temperature)

    def get_model_info(self) -> dict:
        return {"provider": self.provider, "model_name": self.model, "is_local": self.provider == "ollama"}
