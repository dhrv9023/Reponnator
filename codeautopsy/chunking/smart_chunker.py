"""
chunking/smart_chunker.py — Production-Grade Smart Chunker

Improvements over chunker.py:

1. **Dual-surface chunks**
   Each chunk stores two text fields:
   - `content`       : raw source code (used for display and code-level analysis)
   - `search_surface`: docstring + signature + keywords (what gets embedded)
   This separates "what to show" from "what to search" — the single biggest
   embedding quality improvement possible without changing the model.

2. **Sliding-window overlap**
   Long functions (> MAX_FUNCTION_LINES) are split into overlapping windows
   of WINDOW_LINES lines with OVERLAP_LINES overlap. This prevents
   context loss at chunk boundaries.

3. **Hierarchical parent-child relationships**
   CLASS_SUMMARY chunks carry `child_chunk_ids` so the retriever can
   fetch the full class context from a single parent fetch.
   FUNCTION chunks carry `parent_class_chunk_id`.

4. **Relaxed minimum token filter**
   Constructors and __init__ methods bypass MIN_CHUNK_TOKENS since
   they are structurally critical even when trivially short.

5. **Configurable thresholds via env vars**
   CHUNK_WINDOW_LINES, CHUNK_OVERLAP_LINES — tunable without code change.
"""

from __future__ import annotations

import os
import re
import uuid
from pathlib import Path
from typing import Optional

from utils.logger import get_logger
import config
from chunking import ChunkType, CodeChunk
from chunking.chunker import Chunker, _build_signature, _fill_template, _count_tokens, _extract_keywords, _words_from_text, _STOP_WORDS
from parsing import ParsedFile, ParsedFunction, ParsedClass

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
MAX_FUNCTION_LINES  = int(os.getenv("CHUNK_MAX_FUNCTION_LINES", "100"))
WINDOW_LINES        = int(os.getenv("CHUNK_WINDOW_LINES", "80"))
OVERLAP_LINES       = int(os.getenv("CHUNK_OVERLAP_LINES", "15"))


# ---------------------------------------------------------------------------
# SmartChunker
# ---------------------------------------------------------------------------

class SmartChunker(Chunker):
    """
    Production chunker with dual-surface, overlap splitting, and hierarchy.

    Inherits Chunker and overrides the function/class/file chunk creators.
    """

    def create_chunks_from_file(
        self,
        parsed_file: ParsedFile,
        repo_owner: str,
        repo_name: str,
    ) -> list[CodeChunk]:
        """Override: adds dual-surface, overlap, and hierarchy."""
        chunks: list[CodeChunk] = []

        # STEP 1 — Function / Method chunks (with overlap splitting)
        for func in parsed_file.functions:
            try:
                new_chunks = self._create_function_chunks_smart(
                    func, parsed_file, repo_owner, repo_name
                )
                chunks.extend(new_chunks)
            except Exception as exc:
                logger.error(
                    "SmartChunker: function chunk failed for %s in %s: %s",
                    func.qualified_name, parsed_file.file_path, exc,
                )

        # STEP 2 — Class summary chunks (with child IDs)
        for cls in parsed_file.classes:
            try:
                chunk = self._create_class_chunk_smart(
                    cls, parsed_file, repo_owner, repo_name, chunks
                )
                if chunk is not None:
                    chunks.append(chunk)
            except Exception as exc:
                logger.error("SmartChunker: class chunk failed for %s: %s", cls.qualified_name, exc)

        # STEP 3 — File summary (always)
        try:
            chunks.append(
                self._create_file_summary_chunk(parsed_file, repo_owner, repo_name)
            )
        except Exception as exc:
            logger.error("SmartChunker: file summary failed for %s: %s", parsed_file.file_path, exc)

        # STEP 4 — Import context chunk
        if len(parsed_file.imports) > 3:
            try:
                ic = self._create_import_context_chunk(parsed_file, repo_owner, repo_name)
                if ic:
                    chunks.append(ic)
            except Exception as exc:
                logger.error("SmartChunker: import context failed for %s: %s", parsed_file.file_path, exc)

        return chunks

    # ------------------------------------------------------------------
    # STEP 1 — Smart function chunks
    # ------------------------------------------------------------------

    def _create_function_chunks_smart(
        self,
        func: ParsedFunction,
        parsed_file: ParsedFile,
        repo_owner: str,
        repo_name: str,
    ) -> list[CodeChunk]:
        """
        Create one or more chunks per function.

        Short functions (≤ MAX_FUNCTION_LINES): one chunk, same as before.
        Long functions (> MAX_FUNCTION_LINES): sliding-window split.
        """
        body = (func.full_body or "").replace("\x00", "")
        body_lines = body.split('\n')
        is_long = len(body_lines) > MAX_FUNCTION_LINES

        if not is_long:
            chunk = self._build_function_chunk(func, parsed_file, repo_owner, repo_name, body)
            return [chunk] if chunk else []

        # Sliding-window split for long functions
        chunks: list[CodeChunk] = []
        window_start = 0
        window_index = 0
        total_lines = len(body_lines)

        while window_start < total_lines:
            window_end = min(window_start + WINDOW_LINES, total_lines)
            window_body = '\n'.join(body_lines[window_start:window_end])

            # Add "continued" annotation for non-first windows
            if window_index > 0:
                window_body = (
                    f"# ... (continuation of {func.name}, "
                    f"lines {window_start}–{window_end}) ...\n" + window_body
                )

            qualified_name = (
                f"{func.qualified_name}__part{window_index}"
                if window_index > 0 else func.qualified_name
            )

            chunk = self._build_function_chunk(
                func, parsed_file, repo_owner, repo_name, window_body,
                qualified_name_override=qualified_name,
                start_line_offset=window_start,
            )
            if chunk:
                chunks.append(chunk)

            window_start += WINDOW_LINES - OVERLAP_LINES
            window_index += 1

        logger.debug(
            "SmartChunker: split %s into %d windows", func.qualified_name, len(chunks)
        )
        return chunks

    def _build_function_chunk(
        self,
        func: ParsedFunction,
        parsed_file: ParsedFile,
        repo_owner: str,
        repo_name: str,
        body: str,
        qualified_name_override: Optional[str] = None,
        start_line_offset: int = 0,
    ) -> Optional[CodeChunk]:
        """Build a single function chunk with dual-surface."""
        decorators_line = "\n".join(f"@{d}" for d in func.decorators) if func.decorators else ""
        signature_line  = _build_signature(func)
        docstring_block = f'"""{func.docstring}"""' if func.docstring else ""
        qualified_name  = qualified_name_override or func.qualified_name

        # Full content (code for display)
        content = _fill_template(
            config.FUNCTION_CONTENT_TEMPLATE,
            file_path       = parsed_file.file_path,
            language        = parsed_file.language,
            qualified_name  = qualified_name,
            decorators_line = decorators_line,
            signature_line  = signature_line,
            docstring_block = docstring_block,
            body            = body,
        )
        if not content.strip():
            return None

        token_count = _count_tokens(content, chunk_id=qualified_name)

        # Bypass MIN_CHUNK_TOKENS for constructors (they matter even when tiny)
        is_constructor = func.is_constructor or func.name in ('__init__', '__new__')
        if token_count < config.MIN_CHUNK_TOKENS and not is_constructor:
            return None

        # Dual-surface: build search_surface from docstring + signature + keywords
        search_surface = self._build_search_surface(func, signature_line)

        keywords = _extract_keywords(func, docstring=func.docstring)
        chunk_type = ChunkType.METHOD if func.is_method else ChunkType.FUNCTION

        chunk = CodeChunk(
            chunk_id        = str(uuid.uuid4()),
            repo_owner      = repo_owner,
            repo_name       = repo_name,
            chunk_type      = chunk_type,
            file_path       = parsed_file.file_path,
            language        = parsed_file.language,
            start_line      = func.start_line + start_line_offset,
            end_line        = func.end_line,
            sha             = parsed_file.sha,
            content         = content,
            content_preview = content[:config.MAX_CONTENT_PREVIEW_CHARS],
            token_count     = token_count,
            name            = func.name,
            qualified_name  = qualified_name,
            parent_class    = func.parent_class if func.is_method else None,
            parent_function = None,
            calls           = list(func.calls),
            called_by       = [],
            imports_used    = [],
            file_imports    = [imp.module for imp in parsed_file.imports],
            files_this_depends_on   = [],
            files_depending_on_this = [],
            complexity_score       = func.complexity_score,
            is_entry_point         = parsed_file.is_entry_point,
            is_constructor         = func.is_constructor,
            is_private             = func.is_private,
            is_async               = func.is_async,
            decorators             = list(func.decorators),
            architectural_patterns = [],
            search_keywords        = keywords,
            docstring              = func.docstring,
        )

        # Attach search_surface as dynamic attribute (EmbeddingEngine reads it)
        chunk.search_surface = search_surface  # type: ignore[attr-defined]
        return chunk

    # ------------------------------------------------------------------
    # STEP 2 — Smart class chunk with child IDs
    # ------------------------------------------------------------------

    def _create_class_chunk_smart(
        self,
        cls: ParsedClass,
        parsed_file: ParsedFile,
        repo_owner: str,
        repo_name: str,
        existing_chunks: list[CodeChunk],
    ) -> Optional[CodeChunk]:
        """Class chunk with child_chunk_ids populated."""
        chunk = self._create_class_chunk(cls, parsed_file, repo_owner, repo_name)
        if chunk is None:
            return None

        # Find child function chunks belonging to this class
        child_ids = [
            c.chunk_id for c in existing_chunks
            if c.metadata.get('parent_class') == cls.qualified_name
            or (hasattr(c, 'parent_class') and c.parent_class == cls.qualified_name)
        ]
        chunk.child_chunk_ids = child_ids  # type: ignore[attr-defined]

        # Build search surface for class
        methods_str = ' '.join(m.split('.')[-1] for m in cls.methods[:10])
        search_surface = (
            f"Class {cls.name} "
            + (f"extends {', '.join(cls.base_classes)}. " if cls.base_classes else "")
            + (f"{cls.docstring}. " if cls.docstring else "")
            + f"Methods: {methods_str}"
        )
        chunk.search_surface = search_surface  # type: ignore[attr-defined]

        # Back-link: set parent_class_chunk_id on child chunks
        for child in existing_chunks:
            if child.chunk_id in child_ids:
                child.parent_class_chunk_id = chunk.chunk_id  # type: ignore[attr-defined]

        return chunk

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _build_search_surface(func: ParsedFunction, signature: str) -> str:
        """
        Build the search surface for a function chunk.

        This is what the embedding model encodes — focused on semantic
        meaning, not syntactic noise.
        """
        parts: list[str] = []

        # 1. Docstring (highest information density)
        if func.docstring:
            parts.append(func.docstring.strip())

        # 2. Signature (type hints, parameter names)
        parts.append(signature)

        # 3. Decorator names (signals intent: @property, @cached, @api_route)
        for d in func.decorators:
            clean = d.lstrip('@').split('(')[0]
            if clean:
                parts.append(f"decorator: {clean}")

        # 4. Called functions (reveals purpose via call targets)
        if func.calls:
            parts.append("calls: " + ", ".join(list(func.calls)[:8]))

        return " | ".join(parts) if parts else signature
