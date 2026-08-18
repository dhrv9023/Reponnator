"""
chunking/tokens.py — Module-level tiktoken singleton and shared token utilities

Problem solved
--------------
Previously both chunker.py and splitter.py each contained their own copy of
``_count_tokens()`` / ``_count_tokens_fast()``.  Both called
``tiktoken.get_encoding("cl100k_base")`` on every invocation, re-initialising
the BPE tables inside a cache-lookup hot-path.  On a 50,000-file monorepo
producing ~200,000 chunks this adds measurable latency and doubles memory
pressure from two independent encoder objects.

Design
------
* A single module-level ``_ENC`` encoder is created once at import time.
* ``count_tokens(text)`` is the single canonical function imported by every
  Phase 3 module that needs token counting.
* ``encode(text)`` exposes the raw token ids list for callers that need it.
* Falls back gracefully (char // 4) if tiktoken is not installed or raises.

Big-O impact
------------
Before: O(init) per call × N chunks  (init ≈ 0.5–2ms on first BPE lookup)
After:  O(1) singleton init + O(text_length) BPE encode per call
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Singleton encoder — initialised once at module import.
# cl100k_base is the GPT-4 / text-embedding-ada-002 encoding, compatible with
# all modern sentence-transformers models for token budget estimation.
# ---------------------------------------------------------------------------
_ENC = None
_FALLBACK_WARNED = False


def _get_encoder():
    """Lazily initialise and cache the tiktoken encoder."""
    global _ENC, _FALLBACK_WARNED
    if _ENC is not None:
        return _ENC
    try:
        import tiktoken
        _ENC = tiktoken.get_encoding("cl100k_base")
        logger.debug("tiktoken encoder initialised (cl100k_base)")
        return _ENC
    except Exception as exc:  # noqa: BLE001
        if not _FALLBACK_WARNED:
            logger.warning(
                "tiktoken unavailable (%s) — using char//4 token estimate. "
                "Install with: pip install tiktoken",
                exc,
            )
            _FALLBACK_WARNED = True
        return None


def count_tokens(text: str) -> int:
    """
    Return the number of tokens in *text* using the cl100k_base BPE encoding.

    Falls back to ``len(text) // 4`` if tiktoken is unavailable.  The fallback
    is consistent (same formula everywhere) so split decisions stay predictable.

    Args:
        text: Any string to count tokens for.

    Returns:
        Non-negative integer token count.
    """
    enc = _get_encoder()
    if enc is None:
        return max(0, len(text) // 4)
    try:
        return len(enc.encode(text))
    except Exception as exc:  # noqa: BLE001
        logger.debug("tiktoken encode failed (%s) — using char estimate", exc)
        return max(0, len(text) // 4)


def encode(text: str) -> list[int]:
    """
    Return the raw BPE token id list for *text*.

    Useful for callers that need to truncate at an exact token boundary.
    Returns an empty list if tiktoken is unavailable.
    """
    enc = _get_encoder()
    if enc is None:
        return []
    try:
        return list(enc.encode(text))
    except Exception as exc:  # noqa: BLE001
        logger.debug("tiktoken encode failed (%s)", exc)
        return []
