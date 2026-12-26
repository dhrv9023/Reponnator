"""
api/middleware/__init__.py — FastAPI middleware
"""

from .error_handler import (
    CloudConsentRequired,
    RepoNotFoundError,
    PhaseNotCompleteError,
    JobAlreadyRunningError,
    ExternalAPIError,
    setup_exception_handlers,
)

__all__ = [
    "CloudConsentRequired",
    "RepoNotFoundError",
    "PhaseNotCompleteError",
    "JobAlreadyRunningError",
    "ExternalAPIError",
    "setup_exception_handlers",
]
