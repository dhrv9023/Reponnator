"""
api/routers/qa.py — Q&A endpoints (Phase 4)

Fix: RAGPipeline is now cached per repo_key (singleton pattern via functools.lru_cache).
     The pipeline.ask() call is offloaded to a thread-pool executor so the synchronous
     LLM HTTP calls never block the Uvicorn async event loop.
"""

import asyncio
import re
import logging
import functools
import uuid
from pathlib import Path
from types import SimpleNamespace
from fastapi import APIRouter, Request, Response

from api.models import QARequest, QAResponse
from api.citations import MAX_CITATIONS, build_citations
from api.middleware import CloudConsentRequired, PhaseNotCompleteError
from api.repo_paths import repo_folder
from api.self_description import describe, is_about_the_project

import sys
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from config import DATA_DIR
from chunking.embedder import Embedder
from chunking.vector_store import VectorStore
from rag import QueryType, RAGResponse, cancellation
from rag.conversation import SessionNotFoundError
from rag.hybrid_retriever import HybridRetriever
from rag.llm_client import LLMError
from rag.provider import consent_needed
from rag.query_processor import QueryProcessor
from rag.rag_pipeline import RAGPipeline, symbol_names
from rag.response_formatter import ResponseFormatter

logger = logging.getLogger(__name__)
router = APIRouter()


# ---------------------------------------------------------------------------
# Singleton cache — keyed by repo_key, built lazily on first request.
# Using functools.lru_cache keeps a single RAGPipeline (and therefore a single
# loaded Embedder + LLMClient) per repo rather than re-constructing on every call.
# ---------------------------------------------------------------------------

@functools.lru_cache(maxsize=8)
def _get_pipeline(repo_key: str, index_stamp: int = 0) -> RAGPipeline:
    """
    Return (or lazily create) a RAGPipeline for *repo_key*.

    Because lru_cache memoises the result, the Embedder model is loaded once per repo and index.
    ``index_stamp`` is the chunk manifest's modification time: a re-analysed repository gets a new
    pipeline instead of answering from the chunks it loaded before.
    """
    parts = repo_key.split("__", 1)          # an owner cannot contain "_", a repository name can contain "__"
    if len(parts) != 2:
        raise ValueError(f"Invalid repo_key format: {repo_key!r}. Expected: owner__repo")
    owner, repo_name = parts
    logger.info("Creating RAGPipeline singleton for %s", repo_key)
    return RAGPipeline(owner, repo_name)


class _NoModel:
    """Stands in for the language model where retrieval only asks it for optional query expansion."""

    def generate_short(self, *args, **kwargs):
        raise LLMError("no language model")


@functools.lru_cache(maxsize=4)
def _get_retriever(repo_key: str, index_stamp: int = 0) -> HybridRetriever:
    owner, repo_name = repo_key.split("__", 1)
    return HybridRetriever(VectorStore(), Embedder(), owner, repo_name, preload_cross_encoder=False)


def _evidence_only(repo_key: str, stamp: int, question: str, session=None):
    """What retrieval finds for a question, as citations. No text is generated."""
    retriever = _get_retriever(repo_key, stamp)
    processed = QueryProcessor(_NoModel(), symbol_names(retriever.chunks_data)).process(question, session)
    formatter = ResponseFormatter()
    chunks = retriever.retrieve(processed, n_results=MAX_CITATIONS)
    return [formatter._create_citation(chunk, "") for chunk in chunks], retriever.chunks_data


def _why(exc: LLMError) -> str:
    """Why no model answered, as a word the screen can explain."""
    if exc.reason != "model_unavailable":
        return exc.reason
    text = str(exc).lower()
    if "did not answer within" in text or "timed out" in text or "timeout" in text:
        return "timeout"
    if "not found" in text and "model" in text:
        return "model_missing"
    return "model_unavailable"


def _known_session(pipeline: RAGPipeline, session_id: str | None) -> str:
    """The given conversation if this repository has it, else a new one (it was started without a model, or its file is gone)."""
    if session_id:
        try:
            pipeline.conversation_manager.get_session(session_id)
            return session_id
        except SessionNotFoundError:
            logger.info("Conversation is not known; starting a new one")
    return pipeline.new_session()


def _describe(repo_key: str, stamp: int, folder: Path, question: str, session_id: str | None) -> QAResponse | None:
    """The repository's own description, when that is what was asked.  It becomes a turn, so a follow-up can refer to it."""
    if not is_about_the_project(question, repo_key.split("__", 1)[-1]):
        return None
    found = describe(folder)
    if found is None:
        return None
    text, citations = found
    try:
        pipeline = _get_pipeline(repo_key, stamp)
        session_id = _known_session(pipeline, session_id)
        turn = len(pipeline.conversation_manager.get_session(session_id).turns) + 1
        pipeline.conversation_manager.add_turn(session_id, RAGResponse(
            question=question, answer=text, citations=[], confidence="medium", confidence_reason="quoted from the repository", query_type=QueryType.GENERAL,
            chunks_retrieved=0, chunks_used_in_context=0, model_used="none", response_time_seconds=0.0, session_id=session_id, turn_number=turn), [])
    except (LLMError, RuntimeError, ValueError) as exc:         # no provider is set up: quoting needs none
        logger.info("Description answered without a conversation: %s", type(exc).__name__)
        session_id = session_id or str(uuid.uuid4())
    return QAResponse(answer=text, citations=citations, session_id=session_id, tokens_used=len(text.split()), confidence="medium")


def _ask(repo_key: str, stamp: int, question: str, session_id: str | None):
    """(rag response or the reason there is none, session id, citations, chunk rows)."""
    session = None
    try:
        pipeline = _get_pipeline(repo_key, stamp)
        session_id = _known_session(pipeline, session_id)
        session = pipeline.conversation_manager.get_session(session_id)
        response = pipeline.ask(question, session_id)
        return response, session_id, response.citations, pipeline.retriever.chunks_data
    except LLMError as exc:
        reason = _why(exc)
        logger.warning("No model answer for %s (%s: %s); returning evidence only", repo_key, reason, exc)
    cancellation.check()
    citations, rows = _evidence_only(repo_key, stamp, question, session)
    return reason, session_id or str(uuid.uuid4()), citations, rows


_DECLINES = ("insufficient context", "i don't have enough verified context", "i do not have enough verified context")
_ABSENCE_FROM_CONTEXT = re.compile(r"\b(?:no|not|none|neither|nor|n't|cannot|unable)\b[^.]{0,80}\b(?:provided|retrieved|given|available|shown|visible)\b[^.]{0,20}\b(?:context|code|snippets?|excerpts?)\b"
                                   r"|\b(?:provided|retrieved|given)\s+(?:code\s+)?(?:context|snippets?|excerpts?)\b[^.]{0,60}\b(?:does not|doesn't|do not|no)\b"
                                   r"|\b(?:provided|retrieved|given)\s+code\s+(?:does not|doesn't)\s+(?:contain|show|include|mention|define|provide|specify)\b", re.I)


#: An answer that is nothing but "This is not in the code."
_ONLY_ABSENT = re.compile(r"^\W*(?:this|that|it|the \w+)(?: is|'s)? not (?:shown |found |present )?in the (?:\w+ )?code(?:base)?\W*$", re.I)


def _own_words(answer: str) -> str:
    """The model's text: without the list of sources and without the faithfulness guard's notes
    ("⚠️ `/main/follow` is not written in the code that was found ...")."""
    body = answer.split("\n---\n")[0]
    return "\n".join(l for l in body.splitlines() if not l.lstrip().startswith("⚠️")).strip()


def _declined(answer: str) -> bool:
    text = _own_words(answer).lower()
    return text.startswith(_DECLINES) or text.strip(" .") == "not shown"


def answer_mode(answer: str) -> str:
    """``insufficient`` when the model declined, or when it only says the retrieved code does not show something.

    Such an answer is a statement about what retrieval found, not about the repository: "no endpoint is mentioned in the provided
    context" does not mean there is no endpoint.  The caller then drops the citations the text does not name."""
    if _declined(answer) or _ONLY_ABSENT.search(_own_words(answer)) or _ABSENCE_FROM_CONTEXT.search(_own_words(answer)):
        return "insufficient"
    return "answer"


def _mark_named(citations: list, answer: str, chunks_by_id: dict) -> None:
    """Set ``named`` on the citations whose file or symbol the answer mentions.  That is a link between text and code, not proof."""
    formatter, body = ResponseFormatter(), answer.split("\n---\n")[0]
    for c in citations:
        c.named = formatter._is_named(body, SimpleNamespace(metadata=chunks_by_id[c.chunk_id]))


@router.post("", response_model=QAResponse)
async def ask_question(request: QARequest, http: Request):
    """Ask a natural language question about a repository (Phase 4 RAG).

    When the client closes the connection, the work stops too: see rag/cancellation.py.  A search or scoring step that has begun runs to its end."""
    token = cancellation.CancelToken()

    async def watch():
        while (await http.receive())["type"] != "http.disconnect":
            pass
        token.cancel()

    watcher, before = asyncio.create_task(watch()), cancellation.current.set(token)
    try:
        return await _answer(request)
    except cancellation.Cancelled:
        logger.info("Question stopped by the client for %s", request.repo_key)
        return Response(status_code=499)                        # nobody reads it; the access log shows it
    finally:
        cancellation.current.reset(before)
        watcher.cancel()


async def _answer(request: QARequest) -> QAResponse:
    folder = repo_folder(request.repo_key, DATA_DIR)

    # Check Phase 3 complete
    if not (folder / "chunks" / "chunk_manifest.json").exists():
        raise PhaseNotCompleteError("qa", "chunk")

    stamp = (folder / "chunks" / "chunk_manifest.json").stat().st_mtime_ns

    described = await asyncio.to_thread(_describe, request.repo_key, stamp, folder, request.question, request.session_id)
    if described is not None:
        return described

    cloud = consent_needed(request.cloud_consent)
    if cloud:
        raise CloudConsentRequired(cloud)

    # Model loading, retrieval and the provider's HTTP calls all block, so they run off the event loop.
    response, session_id, found, rows = await asyncio.to_thread(
        _ask, request.repo_key, stamp, request.question, request.session_id)

    chunks_by_id = {chunk["chunk_id"]: chunk for chunk in rows}
    citations = await asyncio.to_thread(build_citations, found, chunks_by_id, folder)

    if isinstance(response, str):
        answer = ("No language model answered, so no explanation was written. These are the places in the code that "
                  "search ranked highest for your question; read them to judge whether they answer it."
                  if citations else "No language model answered, and search found no source for this question.")
        return QAResponse(answer=answer, citations=citations, session_id=session_id, tokens_used=0,
                          confidence="low", mode="evidence_only", reason=response)

    if response.clarifies:
        return QAResponse(answer=response.answer, citations=[], session_id=session_id, tokens_used=0, confidence="low", mode="clarify")

    citations = list({(c.filename, c.line_start, c.line_end): c for c in reversed(citations)}.values())[::-1]      # two chunks can cover the same lines
    await asyncio.to_thread(_mark_named, citations, response.answer, chunks_by_id)
    mode = "insufficient" if response.chunks_retrieved == 0 else answer_mode(response.answer)
    if mode == "insufficient":
        # a refusal gets no sources: what search happened to find does not support it.  A partial answer keeps the code it names.
        citations = [] if _declined(response.answer) else [c for c in citations if c.named]

    # Rough token estimate
    tokens_used = len(request.question.split()) + len(response.answer.split())

    return QAResponse(
        answer=response.answer,
        citations=citations,
        session_id=session_id,
        tokens_used=tokens_used,
        confidence=response.confidence,
        mode=mode,
    )
