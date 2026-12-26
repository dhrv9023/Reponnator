"""
api/main.py — FastAPI application entry point

Phase 8: Production-grade REST API for CodeAutopsy × Repponator
"""

import asyncio
import logging
import os
from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv

from utils.tls import use_system_trust_store

use_system_trust_store()

# Load environment variables
load_dotenv(Path(__file__).parent.parent / ".env")

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] [%(levelname)-8s] [%(name)s] — %(message)s'
)

logger = logging.getLogger(__name__)

# Import routers
from api.routers import repos, parse, chunk, qa, diagram, story, jobs, architecture, help
from api.middleware import setup_exception_handlers
from api.middleware.request_origin import RequestOriginMiddleware
from api.models import HealthResponse
from api.services import job_manager
from api.services.model_status import model_status

# Create FastAPI app
app = FastAPI(
    title="CodeAutopsy API",
    description="REST API for the CodeAutopsy × Repponator pipeline",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

# ---------------------------------------------------------------------------
# CORS — origins read from the CORS_ORIGINS environment variable.
#
# Local dev default (no .env change needed):
#   http://localhost:5173,http://localhost:5174,http://localhost:3000
#
# Staging / production — set in .env or deployment config:
#   CORS_ORIGINS=https://your-app.vercel.app,https://your-api.onrender.com
# ---------------------------------------------------------------------------
_raw_cors_origins = os.getenv(
    "CORS_ORIGINS",
    "http://localhost:5173,http://localhost:5174,http://localhost:3000,"
    "http://127.0.0.1:5173,http://127.0.0.1:5174,http://127.0.0.1:3000",
)
ALLOWED_ORIGINS: list[str] = [
    origin.strip() for origin in _raw_cors_origins.split(",") if origin.strip()
]

app.add_middleware(RequestOriginMiddleware, allowed_origins=ALLOWED_ORIGINS)      # inside CORS, so the app can read a refusal
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Setup exception handlers
setup_exception_handlers(app)

# Include routers
app.include_router(repos.router, prefix="/api/repos", tags=["Repositories"])
app.include_router(parse.router, prefix="/api/parse", tags=["Parsing"])
app.include_router(chunk.router, prefix="/api/chunk", tags=["Chunking"])
app.include_router(qa.router, prefix="/api/qa", tags=["Q&A"])
app.include_router(diagram.router, prefix="/api/diagram", tags=["Diagram"])
app.include_router(architecture.router, prefix="/api/architecture", tags=["Architecture"])
app.include_router(story.router, prefix="/api/story", tags=["Story"])
app.include_router(jobs.router, prefix="/api/jobs", tags=["Jobs"])
app.include_router(help.router, prefix="/api/help", tags=["Help"])

@app.on_event("startup")
async def recover_interrupted_jobs():
    count = await job_manager.fail_interrupted_jobs()
    if count:
        logger.warning("Marked %d job(s) left over from a previous run as failed", count)


# Health check endpoint
@app.get("/api/health", response_model=HealthResponse, tags=["Health"])
async def health_check():
    """Health check endpoint."""
    groq_key = os.getenv("GROQ_API_KEY")
    github_token = os.getenv("GITHUB_TOKEN")
    
    answers, name, hint = await asyncio.to_thread(model_status)
    return HealthResponse(
        status="ok",
        version="1.0.0",
        answers=answers,
        answer_model=name,
        answer_help=hint,
        groq_configured=bool(groq_key),
        github_token_configured=bool(github_token)
    )


@app.get("/", tags=["Root"])
async def root():
    """Root endpoint."""
    return {
        "message": "CodeAutopsy API",
        "version": "1.0.0",
        "docs": "/docs",
        "health": "/api/health"
    }


if __name__ == "__main__":
    import uvicorn
    # loopback only: most endpoints have no authentication (docs/SECURITY.md)
    uvicorn.run(app, host="127.0.0.1", port=8000, reload=True)
