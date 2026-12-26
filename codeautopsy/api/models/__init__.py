"""
api/models/__init__.py — Pydantic models for request/response validation
"""

from .requests import (
    IngestRequest,
    ParseRequest,
    ChunkRequest,
    QARequest,
    DiagramRequest,
    StoryRequest,
)

from .responses import (
    JobResponse,
    JobStatusResponse,
    RepoSummary,
    RepoListResponse,
    RepoDetailResponse,
    ParseResponse,
    ChunkResponse,
    QAResponse,
    DiagramResponse,
    HealthResponse,
    Citation,
    SourceWindow,
    NodeMetadata,
)

__all__ = [
    # Requests
    "IngestRequest",
    "ParseRequest",
    "ChunkRequest",
    "QARequest",
    "DiagramRequest",
    "StoryRequest",
    # Responses
    "JobResponse",
    "JobStatusResponse",
    "RepoSummary",
    "RepoListResponse",
    "RepoDetailResponse",
    "ParseResponse",
    "ChunkResponse",
    "QAResponse",
    "DiagramResponse",
    "HealthResponse",
    "Citation",
    "SourceWindow",
    "NodeMetadata",
]
