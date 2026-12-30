"""FastAPI application entrypoint for AV Studio backend."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from av_backend.api import (
    auth_router,
    creative_router,
    exports_router,
    jobs_router,
    media_router,
    projects_router,
    storage_router,
    system_router,
)
from av_backend.config import get_settings
from av_backend.database.session import init_db
from av_backend.security.logging_filter import configure_logging
from av_backend.workers.job_runner import job_coordinator


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    settings.validate_production_safety()
    configure_logging()
    await init_db()
    await job_coordinator.start()
    try:
        yield
    finally:
        await job_coordinator.stop()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="AV Studio API",
        version="1.0.0",
        description="Autonomous AI Video Editing Backend & Orchestration API",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(system_router.router)
    app.include_router(auth_router.router)
    app.include_router(media_router.router)
    app.include_router(projects_router.router)
    app.include_router(jobs_router.router)
    app.include_router(creative_router.router)
    app.include_router(exports_router.router)
    app.include_router(storage_router.router)

    @app.api_route("/", methods=["GET", "HEAD"], tags=["System"])
    async def root(request: Request) -> dict:
        volume = getattr(request.app.state, "verified_volume", None)
        ok = True
        if volume:
            db_path, media_root, probe = volume
            ok = (
                db_path.is_file()
                and db_path.stat().st_size > 0
                and (media_root / ".volume-check").is_file()
                and (media_root / ".volume-check").read_bytes() == probe
            )
        return {
            "status": "ok" if ok else "degraded",
            "service": "av-studio-backend",
            "environment": settings.av_env,
            "health_url": "/api/v1/system/health",
        }

    return app


app = create_app()
