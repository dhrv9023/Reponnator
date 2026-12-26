"""
api/routers/help.py — the in-app help chat (POST /api/help/ask).

The browser sends only the question.  The Groq key and the system prompt (``api/help_knowledge.md``) stay here: a key
shipped to the frontend is public, and a caller-chosen prompt would turn this into an open proxy on that key.
The endpoint is unauthenticated, so the question length and the request rate are capped.
"""

import logging
import os
import threading
import time
from collections import deque
from pathlib import Path

import requests
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from config import GROQ_MODEL

logger = logging.getLogger(__name__)
router = APIRouter()

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
TIMEOUT_SECONDS = 30
MAX_REQUESTS_PER_MINUTE = 10          # for the whole server process: a spending cap, not per-user fairness
_KNOWLEDGE = Path(__file__).parent.parent / "help_knowledge.md"
_recent: deque = deque()
_lock = threading.Lock()


class HelpRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)


class HelpResponse(BaseModel):
    answer: str


def _take_slot() -> None:
    now = time.monotonic()
    with _lock:
        while _recent and now - _recent[0] > 60:
            _recent.popleft()
        if len(_recent) >= MAX_REQUESTS_PER_MINUTE:
            raise HTTPException(429, "Too many help questions. Try again in a minute.")
        _recent.append(now)


@router.post("/ask", response_model=HelpResponse)
def ask(request: HelpRequest) -> HelpResponse:
    api_key = os.getenv("GROQ_API_KEY", "")
    if not api_key:
        raise HTTPException(503, "The help chat is not configured. Set GROQ_API_KEY in codeautopsy/.env and restart the backend.")
    _take_slot()
    try:
        response = requests.post(
            GROQ_URL,
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": os.getenv("GROQ_MODEL") or GROQ_MODEL,
                "temperature": 0.5,
                "max_tokens": 800,
                "messages": [{"role": "system", "content": _KNOWLEDGE.read_text(encoding="utf-8")}, {"role": "user", "content": request.question}],
            },
            timeout=TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        answer = response.json()["choices"][0]["message"]["content"]
    except (requests.RequestException, KeyError, IndexError, TypeError, ValueError) as exc:
        # Only the error type: provider messages can echo request details.
        logger.warning("Help chat provider call failed: %s", type(exc).__name__)
        raise HTTPException(502, "The language model provider did not answer. Try again later.")
    return HelpResponse(answer=(answer or "").strip() or "No response received.")
