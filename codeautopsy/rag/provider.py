"""
rag/provider.py — which language model is configured, and what the user must know before anything is sent to a cloud service.

One rule, used by every part that asks a model: the provider is the one named in LLM_PROVIDER, and nothing else is ever tried in its
place.  The default is Ollama on this computer.  A cloud provider needs three things: LLM_PROVIDER naming it, its key, and the user's
consent to the notice below, which the API asks for before the first request (``require_consent``).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Optional

import config

CLOUD = {"gemini": ("Google", "GEMINI_API_KEY"), "groq": ("Groq", "GROQ_API_KEY")}


@dataclass(frozen=True)
class Provider:
    name: str                    # "ollama", "gemini" or "groq"
    model: str

    @property
    def is_cloud(self) -> bool:
        return self.name in CLOUD

    @property
    def key_name(self) -> str:
        return CLOUD[self.name][1] if self.is_cloud else ""

    @property
    def has_key(self) -> bool:
        return not self.is_cloud or bool(os.getenv(self.key_name, "").strip())

    @property
    def id(self) -> str:
        """What the user agrees to: consent for one model is no consent for another."""
        return f"{self.name}/{self.model}"

    @property
    def notice(self) -> str:
        company = CLOUD[self.name][0]
        training = " On Gemini's free tier, Google can use this content to improve its products; the paid tier has different terms." if self.name == "gemini" else ""
        return (f"Answers are set to come from {self.model}, a cloud model run by {company}. Your question and the parts of the repository's source code "
                f"found for it will be sent to {company}, which processes them under its API terms.{training} Do not continue with confidential code "
                "unless you have checked those terms. The cloud model is optional: with LLM_PROVIDER=ollama everything stays on this computer.")


def configured() -> Provider:
    """The provider in use now.  An unset or empty setting means the local default."""
    name = (os.getenv("LLM_PROVIDER") or config.LLM_PROVIDER).strip().lower()
    setting, default = {"gemini": ("GEMINI_MODEL", config.GEMINI_MODEL), "groq": ("GROQ_MODEL", config.GROQ_MODEL)}.get(name, ("OLLAMA_MODEL", config.OLLAMA_MODEL))
    return Provider(name, (os.getenv(setting) or default).strip())


def consent_needed(given: Optional[str]) -> Optional[Provider]:
    """The cloud provider the user has not agreed to yet, or None.  Without a key nothing can be sent, so nothing is asked."""
    provider = configured()
    return provider if provider.is_cloud and provider.has_key and given != provider.id else None
