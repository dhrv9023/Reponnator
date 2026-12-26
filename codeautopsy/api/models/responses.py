"""
api/models/responses.py — Pydantic response models

All API responses validated with Pydantic v2.
"""

from pydantic import BaseModel, Field
from typing import List, Dict, Any, Literal, Optional
from datetime import datetime


class JobResponse(BaseModel):
    """Response when a background job is created."""
    job_id: str = Field(..., description="Unique job identifier (UUID)")
    status: str = Field(..., description="Job status: queued, running, complete, failed")
    repo_key: str = Field(..., description="Repository key (owner__repo)")


class JobStatusResponse(BaseModel):
    """Detailed job status response."""
    job_id: str
    phase: str = Field(..., description="Phase name: ingest, parse, chunk, qa, diagram, story")
    repo_key: str
    status: str = Field(..., description="Job status: queued, running, complete, failed")
    progress_percent: int = Field(default=0, ge=0, le=100)
    current_step: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    error: str | None = None


class RepoSummary(BaseModel):
    """Summary of a repository."""
    repo_key: str
    owner: str
    name: str
    total_files: int
    primary_language: str
    ingested_at: datetime
    phases_complete: List[str] = Field(default_factory=list)


class RepoListResponse(BaseModel):
    """List of repositories."""
    repos: List[RepoSummary]


class RepoDetailResponse(BaseModel):
    """Detailed repository metadata."""
    repo_key: str
    owner: str
    name: str
    branch: str
    total_files: int
    total_bytes: int
    primary_language: str
    languages: Dict[str, Any]
    ingested_at: datetime
    phases_complete: List[str]


class ParseResponse(BaseModel):
    """Phase 2 parse output summary."""
    repo_key: str
    total_functions: int
    total_classes: int
    call_edges: int
    detected_patterns: List[str]
    entry_points: List[str]
    parse_duration_seconds: float
    files_parsed: int
    files_failed: int


class ChunkResponse(BaseModel):
    """Phase 3 chunk output summary."""
    repo_key: str
    total_chunks: int
    embedding_model: str
    embedding_dimensions: int
    total_tokens: int
    average_tokens_per_chunk: int
    chroma_collection_name: str
    embed_duration_seconds: float


class Citation(BaseModel):
    """Source code citation: a retrieved chunk.  A field is null when it is not known."""
    filename: str
    line_start: int | None = None
    line_end: int | None = None
    snippet: str | None = None
    symbol: str | None = None
    chunk_id: str | None = None          # the evidence reference: a chunk in chunks/chunks.jsonl
    commit_sha: str | None = None        # set only when the ingested files are pinned to a commit
    source_url: str | None = None
    named: bool = False                  # the answer names this file or symbol; otherwise it was only retrieved and shares words with the answer


class SourceWindow(BaseModel):
    """Lines of one ingested file, for the read-only source panel.  Secrets are masked."""
    path: str
    language: str
    commit_sha: str | None = None        # set only when the ingested files are pinned to a commit
    source_url: str | None = None
    first_line: int
    lines: List[str]
    total_lines: int


class QAResponse(BaseModel):
    """Phase 4 Q&A response."""
    answer: str
    citations: List[Citation] = Field(default_factory=list)
    session_id: str
    tokens_used: int
    confidence: str = Field(..., description="medium or low; retrieval is uncalibrated, so high is not currently produced")
    mode: str = Field(default="answer", description="answer; insufficient: the retrieved code does not answer the question, so there are no citations except code the text names; evidence_only: no model answered, so the places found are returned without one; or clarify: the answer asks what the question refers to, and nothing was searched")
    reason: str | None = Field(default=None, description="evidence_only: why no model answered: timeout, model_missing, model_unavailable, key_missing, key_refused, quota, busy or bad_answer")


class NodeMetadata(BaseModel):
    """Diagram node metadata."""
    id: str
    label: str
    type: str = Field(..., description="entry_point, core_utility, module")
    functions: List[str] = Field(default_factory=list)
    classes: List[str] = Field(default_factory=list)
    call_count: int


class DiagramResponse(BaseModel):
    """Phase 6 diagram output."""
    mermaid_syntax: str
    node_count: int
    edge_count: int
    metadata: List[NodeMetadata]


# The Phase 7 StoryResponse (origin story, founding metaphor, free narrative) was removed in Phase 5.
# GET /api/story/{repo_key} now returns story.schema.StoryEnvelope: claims, each tied to facts and evidence.


class HealthResponse(BaseModel):
    """Health check response."""
    status: str = Field(default="ok", description="The server answers. Whether questions can be answered is in `answers`.")
    version: str
    answers: Literal["ready", "missing", "unavailable", "no_key"] = Field(description="ready: questions get an answer. Otherwise they get the code that was found, without one")
    answer_model: str
    answer_help: Optional[str] = Field(default=None, description="What to do when the model is not ready")
    groq_configured: bool
    github_token_configured: bool
