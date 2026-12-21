"""ToneAnvil FastAPI application entrypoint."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlmodel import Session

from app.config import APP_VERSION, FRONTEND_DIST_DIR, ensure_directories
from app.db import get_or_create_settings, get_session, init_db
from app.routes import assets as assets_routes
from app.routes import jobs as jobs_routes
from app.routes import projects as projects_routes
from app.routes import settings as settings_routes
from app.services.job_queue import job_queue


@asynccontextmanager
async def lifespan(_app: FastAPI):
    ensure_directories()
    init_db()
    job_queue.start()
    try:
        yield
    finally:
        await job_queue.stop()


app = FastAPI(
    title="ToneAnvil",
    version=APP_VERSION,
    description="Indie Game Audio Studio - ACE Music V1 Flash + TangoFlux + FFmpeg DSP",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:4210",
        "http://localhost:4210",
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(projects_routes.router)
app.include_router(assets_routes.router)
app.include_router(jobs_routes.router)
app.include_router(settings_routes.router)


@app.get("/api/ping")
def ping_check() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/health")
async def health_check(session: Session = Depends(get_session)) -> dict[str, Any]:
    s = get_or_create_settings(session)
    engines = await settings_routes.collect_engine_health(s)
    return {
        "status": "ok",
        "version": APP_VERSION,
        "engines": engines,
    }


def _mount_frontend(application: FastAPI, dist_dir: Path) -> None:
    assets_dir = dist_dir / "assets"
    if assets_dir.exists():
        application.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

    @application.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API endpoint not found.")
        if dist_dir.exists():
            candidate = (dist_dir / full_path).resolve()
            if (
                full_path
                and candidate.is_file()
                and str(candidate).startswith(str(dist_dir.resolve()))
            ):
                return FileResponse(str(candidate))
            index_file = dist_dir / "index.html"
            if index_file.exists():
                return FileResponse(
                    str(index_file),
                    headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
                )
        raise HTTPException(
            status_code=404,
            detail="Frontend build (frontend/dist/index.html) not found. Run npm run build in frontend/.",
        )


_mount_frontend(app, FRONTEND_DIST_DIR)
