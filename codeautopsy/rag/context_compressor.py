"""
rag/context_compressor.py — Context Compression Pipeline

Problem
-------
The existing ContextBuilder fills the token window greedily by chunk
but never prunes within chunks. A 200-line function chunk injected
wholesale wastes most of the context window on irrelevant lines.
Conversation history is truncated to 300 chars — losing entity context.
Semantic duplicates (same logic, different wording) consume double space.

Solution
--------
Four compression passes applied after chunk selection, before injection:

Pass 1 — Semantic deduplication
    Cosine similarity between chunk pairs; if > 0.92, drop the lower-ranked one.

Pass 2 — Line-level relevance filtering (within-chunk compression)
    Score each line of a function chunk against the query using TF-IDF overlap.
    Keep top-60% most relevant lines. Preserve leading signature + docstring.

Pass 3 — Hierarchical conversation history
    Compress turns older than 2 into a one-line entity summary.
    Last 2 turns kept verbatim.

Pass 4 — Smart truncation
    If a chunk still exceeds its per-chunk token budget, truncate at a
    logical boundary (function definition end, class boundary) rather
    than mid-token.
"""

from __future__ import annotations

import logging
import math
import re
from typing import Optional

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
DEDUP_THRESHOLD = 0.92          # cosine similarity → drop duplicate
LINE_KEEP_FRACTION = 0.60       # keep 60% of most-relevant lines per chunk
MAX_CHUNK_TOKENS = 800          # hard cap per chunk before injection
HISTORY_VERBATIM_TURNS = 2      # keep last N turns in full


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _bag_of_words(text: str) -> dict[str, float]:
    """Simple TF bag-of-words (normalised)."""
    counts: dict[str, float] = {}
    words = re.findall(r'[a-zA-Z_][a-zA-Z0-9_]{2,}', text.lower())
    for w in words:
        counts[w] = counts.get(w, 0.0) + 1.0
    total = sum(counts.values()) or 1.0
    return {w: c / total for w, c in counts.items()}


def _cosine_sim(a: dict[str, float], b: dict[str, float]) -> float:
    shared = sum(a.get(w, 0.0) * b.get(w, 0.0) for w in a)
    mag_a = math.sqrt(sum(v * v for v in a.values())) or 1e-9
    mag_b = math.sqrt(sum(v * v for v in b.values())) or 1e-9
    return shared / (mag_a * mag_b)


def _count_tokens_approx(text: str) -> int:
    """Rough token estimate: 1 token ≈ 4 chars."""
    return max(1, len(text) // 4)


# ---------------------------------------------------------------------------
# ContextCompressor
# ---------------------------------------------------------------------------

class ContextCompressor:
    """
    Compresses the list of selected chunks before LLM injection.

    Usage::

        compressor = ContextCompressor()
        compressed_chunks, history_text = compressor.compress(
            chunks=selected_chunks,
            query_text=query.cleaned,
            conversation=session,
        )
    """

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def compress(
        self,
        chunks: list,               # list[RetrievedChunk]
        query_text: str,
        conversation=None,          # Optional[ConversationSession]
        token_budget: int = 6000,
    ) -> tuple[list, str]:
        """
        Run all compression passes.

        Returns
        -------
        (compressed_chunks, history_text)
        """
        # Pass 1 — semantic deduplication
        chunks = self._pass1_dedup(chunks)

        # Pass 2 — line-level relevance filtering
        chunks = self._pass2_line_filter(chunks, query_text)

        # Pass 3 — smart truncation to per-chunk cap
        chunks = self._pass3_truncate(chunks)

        # Pass 4 — total budget enforcement (drop lowest-ranked if over)
        chunks = self._pass4_budget(chunks, token_budget)

        # Conversation history (Pass 3 for history)
        history = self._compress_history(conversation)

        removed_count = 0  # tracked inside passes
        logger.info(
            "ContextCompressor: %d chunks after compression", len(chunks)
        )
        return chunks, history

    # ------------------------------------------------------------------
    # Pass 1 — Semantic deduplication
    # ------------------------------------------------------------------

    def _pass1_dedup(self, chunks: list) -> list:
        """Remove chunks with cosine similarity > DEDUP_THRESHOLD to a higher-ranked one."""
        if len(chunks) <= 1:
            return chunks

        bags = [_bag_of_words(c.content) for c in chunks]
        keep = [True] * len(chunks)

        for i in range(len(chunks)):
            if not keep[i]:
                continue
            for j in range(i + 1, len(chunks)):
                if not keep[j]:
                    continue
                sim = _cosine_sim(bags[i], bags[j])
                if sim >= DEDUP_THRESHOLD:
                    # Drop the lower-ranked one (j has lower rank since list is sorted)
                    keep[j] = False
                    logger.debug(
                        "Dedup: dropped chunk %s (sim=%.3f to %s)",
                        chunks[j].chunk_id, sim, chunks[i].chunk_id,
                    )

        result = [c for c, k in zip(chunks, keep) if k]
        if len(result) < len(chunks):
            logger.info("Pass1-dedup: removed %d duplicate chunks", len(chunks) - len(result))
        return result

    # ------------------------------------------------------------------
    # Pass 2 — Line-level relevance filtering
    # ------------------------------------------------------------------

    def _pass2_line_filter(self, chunks: list, query_text: str) -> list:
        """
        For FUNCTION/METHOD chunks, keep only the most query-relevant lines.
        FILE_SUMMARY and CLASS_SUMMARY chunks are kept as-is (they're already summaries).
        """
        query_bag = _bag_of_words(query_text)
        result = []

        for chunk in chunks:
            chunk_type = chunk.metadata.get('chunk_type', '')
            if chunk_type not in ('FUNCTION', 'METHOD'):
                result.append(chunk)
                continue

            lines = chunk.content.split('\n')
            if len(lines) <= 10:
                # Short chunks: keep in full
                result.append(chunk)
                continue

            # Always keep: signature line (def/async def), decorator lines, docstring
            protected_indices = set()
            in_docstring = False
            for i, line in enumerate(lines):
                stripped = line.strip()
                if stripped.startswith(('@', 'def ', 'async def ', 'class ')):
                    protected_indices.add(i)
                if stripped.startswith('"""') or stripped.startswith("'''"):
                    protected_indices.add(i)
                    in_docstring = not in_docstring
                if in_docstring:
                    protected_indices.add(i)

            # Score remaining lines
            n_keep = max(
                len(protected_indices),
                int(len(lines) * LINE_KEEP_FRACTION)
            )
            non_protected = [(i, lines[i]) for i in range(len(lines)) if i not in protected_indices]

            line_scores = []
            for i, line in non_protected:
                line_bag = _bag_of_words(line)
                score = _cosine_sim(query_bag, line_bag) if line_bag else 0.0
                line_scores.append((i, score))

            line_scores.sort(key=lambda x: x[1], reverse=True)
            keep_non_protected = {i for i, _ in line_scores[: n_keep - len(protected_indices)]}

            keep_indices = protected_indices | keep_non_protected
            filtered_lines = [lines[i] for i in sorted(keep_indices)]

            # Replace content with compressed version
            compressed_content = '\n'.join(filtered_lines)
            if len(filtered_lines) < len(lines):
                compressed_content += f'\n# ... [{len(lines) - len(filtered_lines)} lines filtered] ...'

            # Mutate a copy to avoid modifying original chunk
            from dataclasses import replace as dc_replace
            try:
                compressed_chunk = dc_replace(chunk, content=compressed_content)
            except TypeError:
                # chunk may not be a dataclass — fallback: mutate directly
                chunk.content = compressed_content
                compressed_chunk = chunk

            result.append(compressed_chunk)

        return result

    # ------------------------------------------------------------------
    # Pass 3 — Smart truncation
    # ------------------------------------------------------------------

    def _pass3_truncate(self, chunks: list) -> list:
        """Truncate chunks exceeding MAX_CHUNK_TOKENS at a logical boundary."""
        result = []
        for chunk in chunks:
            tokens = _count_tokens_approx(chunk.content)
            if tokens <= MAX_CHUNK_TOKENS:
                result.append(chunk)
                continue

            # Find a logical truncation point
            max_chars = MAX_CHUNK_TOKENS * 4
            truncated = chunk.content[:max_chars]

            # Try to cut at a newline rather than mid-identifier
            last_newline = truncated.rfind('\n')
            if last_newline > max_chars * 0.8:
                truncated = truncated[:last_newline]

            truncated += '\n# ... [truncated for context window] ...'

            try:
                from dataclasses import replace as dc_replace
                result.append(dc_replace(chunk, content=truncated))
            except TypeError:
                chunk.content = truncated
                result.append(chunk)

        return result

    # ------------------------------------------------------------------
    # Pass 4 — Total budget enforcement
    # ------------------------------------------------------------------

    def _pass4_budget(self, chunks: list, budget: int) -> list:
        """Drop lowest-ranked chunks (from the end) if total exceeds budget."""
        selected = []
        used = 0
        for chunk in chunks:
            tokens = _count_tokens_approx(chunk.content)
            if used + tokens > budget:
                logger.debug(
                    "Budget exceeded at chunk %s (%d tokens); stopping",
                    chunk.chunk_id, tokens,
                )
                break
            selected.append(chunk)
            used += tokens
        return selected

    # ------------------------------------------------------------------
    # Conversation history compression
    # ------------------------------------------------------------------

    def _compress_history(self, conversation) -> str:
        """
        Build compressed conversation history.

        - Turns older than HISTORY_VERBATIM_TURNS → entity summary
        - Last HISTORY_VERBATIM_TURNS turns → verbatim (truncated at 500 chars)
        """
        if not conversation or not getattr(conversation, 'turns', None):
            return ""

        turns = conversation.turns
        old_turns = turns[:-HISTORY_VERBATIM_TURNS] if len(turns) > HISTORY_VERBATIM_TURNS else []
        recent_turns = turns[-HISTORY_VERBATIM_TURNS:]

        parts: list[str] = []

        # Old turns → entity summary
        if old_turns:
            all_entities: list[str] = []
            topics: list[str] = []
            for t in old_turns:
                # Extract CamelCase from questions
                entities = re.findall(r'\b[A-Z][a-zA-Z0-9]+\b', t.question)
                all_entities.extend(entities[:3])
                topics.append(t.question[:60])
            entity_str = ', '.join(list(dict.fromkeys(all_entities))[:8])
            parts.append(
                f"[Earlier conversation covered: {entity_str or 'general questions'}]"
            )

        # Recent turns → verbatim
        for turn in recent_turns:
            answer = turn.answer.split('\n---\n')[0].strip()        # without the generated list of sources
            ans = answer[:500] + ('...' if len(answer) > 500 else '')
            parts.append(f"Q: {turn.question}\nA: {ans}")

        return '\n\n'.join(parts)
