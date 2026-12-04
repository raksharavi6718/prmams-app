"""
app/main.py
-----------
FastAPI application entrypoint for PRMAMS.

Startup:  creates all tables and seeds the database (force=False).
Routing:  /api/health, /api/metadata, and all CRUD routers.
Static:   serves files from the top-level static/ directory.
"""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.auth import get_current_user, require_admin
from app.db.database import get_connection
from app.db.schema import create_all_tables
from app.db.seed_data import seed_database
from app.routes.ai_analyzer import router as ai_analyzer_router
from app.routes.analytics import router as analytics_router
from app.routes.auth import router as auth_router
from app.routes.data_io import router as data_io_router
from app.routes.mitigations import router as mitigations_router
from app.routes.projects import router as projects_router
from app.routes.risks import router as risks_router


# ---------------------------------------------------------------------------
# Lifespan (startup / shutdown)
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialise the database on startup; nothing needed on shutdown."""
    create_all_tables()
    seed_database(force=False)
    yield


# ---------------------------------------------------------------------------
# Application
# ---------------------------------------------------------------------------

app = FastAPI(
    title="PRMAMS API",
    description="Project Risk Management and Monitoring System REST API",
    version="2.0.0",
    lifespan=lifespan,
)


# ---------------------------------------------------------------------------
# Static files (graceful — only mount if the directory exists)
# ---------------------------------------------------------------------------

_STATIC_DIR = Path(__file__).resolve().parents[1] / "static"
if _STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(_STATIC_DIR)), name="static")


# ---------------------------------------------------------------------------
# Include routers
# ---------------------------------------------------------------------------

app.include_router(auth_router)
app.include_router(projects_router,    dependencies=[Depends(get_current_user)])
app.include_router(risks_router,       dependencies=[Depends(get_current_user)])
app.include_router(mitigations_router, dependencies=[Depends(get_current_user)])
app.include_router(analytics_router,   dependencies=[Depends(get_current_user)])
app.include_router(data_io_router,     dependencies=[Depends(get_current_user)])
app.include_router(ai_analyzer_router)


# ---------------------------------------------------------------------------
# Health and metadata endpoints
# ---------------------------------------------------------------------------

@app.get("/", tags=["frontend"], summary="Serve frontend SPA", include_in_schema=False)
def serve_frontend():
    """Serve the static/index.html SPA entry point."""
    index = _STATIC_DIR / "index.html"
    return FileResponse(str(index), media_type="text/html")


@app.get("/api/health", tags=["system"], summary="Health check")
def health_check():
    """Return service status and confirm the database is reachable."""
    with get_connection() as conn:
        db_ok = conn.execute("SELECT 1").fetchone() is not None
    return {"status": "ok", "database": "connected" if db_ok else "error"}


@app.get("/api/metadata", tags=["system"], summary="Active dataset metadata and live counts",
         dependencies=[Depends(get_current_user)])
def get_metadata():
    """Return the most recent dataset_metadata row plus live row counts."""
    with get_connection() as conn:
        meta_row = conn.execute(
            "SELECT * FROM dataset_metadata ORDER BY created_at DESC LIMIT 1"
        ).fetchone()

        counts = {
            "projects":     conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0],
            "risks":        conn.execute("SELECT COUNT(*) FROM risks").fetchone()[0],
            "mitigations":  conn.execute("SELECT COUNT(*) FROM mitigations").fetchone()[0],
            "risk_history": conn.execute("SELECT COUNT(*) FROM risk_history").fetchone()[0],
        }

    result = {"live_counts": counts}
    if meta_row is not None:
        m = dict(meta_row)
        # Parse stored JSON counts if present
        if m.get("record_counts_json"):
            try:
                m["record_counts_json"] = json.loads(m["record_counts_json"])
            except (json.JSONDecodeError, TypeError):
                pass
        result["dataset_metadata"] = m

    return result
