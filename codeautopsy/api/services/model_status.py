"""
api/services/model_status.py — can the configured language model answer right now?

Asked by the health check.  Only a local Ollama is contacted.  For a cloud provider this says whether a key is set: a request would
cost money, and would send the user's address to it each time somebody looks at the health page.
"""

from __future__ import annotations

import json
import urllib.request

import config
from rag.provider import configured

TIMEOUT_S = 2.0


def model_status() -> tuple[str, str, str | None]:
    """(``ready`` | ``missing`` | ``unavailable`` | ``no_key``, the model's name, what to do about it)"""
    chosen = configured()
    name = chosen.model
    if chosen.is_cloud:
        return ("ready", name, None) if chosen.has_key else ("no_key", name, f"Set {chosen.key_name} in codeautopsy/.env, or set LLM_PROVIDER=ollama to use a local model.")
    try:
        with urllib.request.urlopen(f"{config.OLLAMA_BASE_URL.rstrip('/')}/api/tags", timeout=TIMEOUT_S) as r:
            installed = {m.get("name", "") for m in json.loads(r.read()).get("models", [])}
    except (OSError, ValueError):
        return "unavailable", name, "Start Ollama. The server cannot reach it."
    if name in installed or f"{name}:latest" in installed:
        return "ready", name, None
    return "missing", name, f"Run: ollama pull {name}"
