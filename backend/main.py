"""FastAPI application entry point."""

import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path

# Configure logging to stdout so Docker captures it
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    stream=sys.stdout,
)

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from config import settings
from db.migrations import run_migrations
from models.schemas import HealthResponse
from routers import pdf, chat, bookmark, cost, settings as settings_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup and shutdown events."""
    # Startup: ensure directories exist and run DB migrations
    Path(settings.pdf_storage_path).mkdir(parents=True, exist_ok=True)
    Path(settings.database_path).parent.mkdir(parents=True, exist_ok=True)
    run_migrations()
    yield
    # Shutdown: cleanup if needed


app = FastAPI(
    title="AI PDF Reader API",
    description="Backend API for AI-powered PDF reading with RAG-based Q&A",
    version="0.1.0",
    lifespan=lifespan,
)

# CORS middleware — allow frontend origin
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register routers
app.include_router(pdf.router)
app.include_router(chat.router)
app.include_router(bookmark.router)
app.include_router(cost.router)
app.include_router(settings_router.router)


@app.get("/api/health", response_model=HealthResponse, tags=["health"])
async def health_check():
    """Health check endpoint."""
    return HealthResponse(status="ok")
