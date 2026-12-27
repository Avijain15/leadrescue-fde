"""Application entrypoint: wires config, API routes and the frontend.

Run locally:
    .venv/bin/uvicorn app.main:app --port 8766
Then open http://127.0.0.1:8766
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import create_router
from app.config import DEFAULT_DB_PATH, STATIC_DIR
from app.data.store import init_db


def create_app(db_path: str | Path = DEFAULT_DB_PATH) -> FastAPI:
    """Build the FastAPI app against a given database (tests pass a temp DB)."""
    init_db(db_path)
    app = FastAPI(
        title="LeadRescue FDE",
        description="From messy legacy CRM to a safe AI Relationship Manager.",
        version="1.0.0",
    )
    app.include_router(create_router(db_path))
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/health", tags=["ops"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
