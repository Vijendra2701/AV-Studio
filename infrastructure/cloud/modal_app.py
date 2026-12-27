"""AV Studio CPU-only, on-demand personal beta for Modal's Starter allowance.

Deploy from the repository root: modal deploy infrastructure/cloud/modal_app.py.
The single container owns the SQLite database and media volume. No GPU, paid
model API, third-party database, or continuously warm instance is requested.
"""
from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path

import modal

# Modal imports the deployed entrypoint from a shallow runtime mount. The
# image already contains the source tree at /opt/avstudio; only the deploy
# client needs to resolve the GitHub checkout relative to this script.
IMAGE_ROOT = Path("/opt/avstudio")
ROOT = IMAGE_ROOT if (IMAGE_ROOT / "pyproject.toml").is_file() else Path(__file__).resolve().parents[2]
DATA = "/av-data"
app = modal.App("av-studio")
volume = modal.Volume.from_name("av-studio-data", create_if_missing=True)
runtime_secret = modal.Secret.from_name(
    "av-studio-runtime",
    required_keys=[
        "AV_JWT_SECRET_KEY", "AV_MEDIA_SIGNING_SECRET",
        "AV_OWNER_EMAIL", "AV_OWNER_PASSWORD",
    ],
)

image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("ffmpeg", "libgl1", "libglib2.0-0", "fonts-noto-core")
)
for name in ("pyproject.toml", "README.md"):
    image = image.add_local_file(ROOT / name, f"/opt/avstudio/{name}", copy=True)
for name in ("backend", "ai-engine", "audio-engine", "video-engine"):
    image = image.add_local_dir(
        ROOT / name, f"/opt/avstudio/{name}", copy=True,
        ignore=["**/__pycache__/**", "**/*.pyc", "**/*.db*", "**/storage/**", "**/tests/**"],
    )
image = image.run_commands("python -m pip install --no-cache-dir '/opt/avstudio[asr]'")

ENV = {
    "AV_ENV": "production",
    "AV_DATABASE_URL": f"sqlite+aiosqlite:///{DATA}/avstudio.sqlite3",
    "AV_STORAGE_ROOT": f"{DATA}/media",
    "AV_STORAGE_BACKEND": "local",
    "AV_QUEUE_BACKEND": "durable_local",
    "AV_DEV_EXPOSE_VERIFICATION_TOKENS": "false",
    "AV_REQUIRE_EMAIL_VERIFICATION": "false",
    "AV_CORS_ORIGINS": "",
    "AV_LOW_MEMORY_MODE": "true",
    "AV_MAX_CONCURRENT_RENDERS": "1",
    "AV_MAX_UPLOAD_MB": "50",
    "AV_USER_QUOTA_MB": "300",
    "AV_RATE_LIMIT_PER_MINUTE": "60",
    "AV_AUTH_RATE_LIMIT_PER_MINUTE": "10",
    "AV_LLM_PROVIDER": "rule_assisted",
    "AV_VLM_PROVIDER": "none",
    "AV_ASR_PROVIDER": "faster_whisper",
    "AV_ASR_MODEL": "tiny",
    "AV_ASR_DEVICE": "cpu",
    "AV_ASR_COMPUTE_TYPE": "int8",
    "AV_IMAGE_GEN_PROVIDER": "none",
    "AV_VIDEO_GEN_PROVIDER": "none",
    "AV_MUSIC_GEN_PROVIDER": "none",
    "AV_TTS_PROVIDER": "none",
    "AV_VOICE_CLONE_PROVIDER": "none",
    "HF_HOME": f"{DATA}/model-cache",
    "OMP_NUM_THREADS": "1",
    "OPENBLAS_NUM_THREADS": "1",
    "PYTHONDONTWRITEBYTECODE": "1",
}

@app.cls(
    image=image, env=ENV, secrets=[runtime_secret], volumes={DATA: volume},
    cpu=1.0, memory=2048, min_containers=0, max_containers=1,
    scaledown_window=10, timeout=600, startup_timeout=180,
)
@modal.concurrent(max_inputs=8, target_inputs=4)
class AVStudio:
    @modal.enter()
    async def startup(self):
        from sqlalchemy import select, update
        from av_backend.authentication.service import register_user
        from av_backend.config import get_settings
        from av_backend.database.models import ProcessingJob, User
        from av_backend.database.session import init_db, session_scope
        from av_backend.security.logging_filter import configure_logging

        get_settings().validate_production_safety()
        configure_logging()
        self.worker_lock = asyncio.Lock()
        self.commit_lock = asyncio.Lock()
        await init_db()
        # Bootstrap the owner before the endpoint can accept public requests.
        # The password lives only in the Modal secret, never in the repo.
        email = os.environ["AV_OWNER_EMAIL"].strip().lower()
        async with session_scope() as db:
            owner = await db.scalar(select(User).where(User.email == email))
            if owner is None:
                await register_user(db, email, os.environ["AV_OWNER_PASSWORD"], "Vijendra")
            await db.execute(
                update(ProcessingJob).where(ProcessingJob.status == "running").values(
                    status="queued", current_stage="recovering",
                    stage_message="Recovering interrupted cloud job",
                )
            )
        await self.persist()

    async def persist(self):
        # One writer per deployment; serialize commits of the durable volume.
        async with self.commit_lock:
            await volume.commit.aio()

    @modal.method()
    async def process_job(self, job_id: str):
        from sqlalchemy import select
        from av_backend.database.models import ProcessingJob
        from av_backend.database.session import session_scope
        from av_backend.workers.job_runner import execute_job_by_id

        # Each spawned Modal call is a live input, so processing survives
        # the mobile client disconnecting, within the workspace's limits.
        async with self.worker_lock:
            while True:
                async with session_scope() as db:
                    job = await db.scalar(select(ProcessingJob).where(ProcessingJob.id == job_id))
                    if not job or job.status != "queued":
                        return
                await execute_job_by_id(job_id)
                await self.persist()
                # The real worker sets a retryable failure back to queued.
                # A completed, cancelled or terminally failed job exits.

    @modal.asgi_app(label="av-studio-api")
    def web(self):
        from fastapi import Request
        from fastapi.responses import JSONResponse
        from sqlalchemy import select
        from av_backend.database.models import ProcessingJob
        from av_backend.database.session import session_scope
        from av_backend.main import create_app
        from av_backend.workers.job_runner import job_coordinator

        api = create_app()

        async def enqueue(job_id: str):
            await self.persist()
            await AVStudio().process_job.spawn.aio(job_id)

        # Retain the existing routers, schemas, render pipeline and job records,
        # but dispatch jobs as Modal inputs instead of idle-container tasks.
        job_coordinator.enqueue = enqueue

        @asynccontextmanager
        async def lifespan(_api):
            async with session_scope() as db:
                queued = (await db.scalars(
                    select(ProcessingJob.id).where(ProcessingJob.status == "queued")
                )).all()
            for job_id in queued:
                await enqueue(job_id)
            yield
            await self.persist()

        api.router.lifespan_context = lifespan

        @api.middleware("http")
        async def protect_personal_beta(request: Request, call_next):
            # This free workspace is for the owner. Public registration would
            # let strangers consume all compute or claim the owner's email.
            if request.method == "POST" and request.url.path.rstrip("/") in {
                "/api/v1/auth/register", "/api/v1/auth/password-reset/request",
                "/api/v1/auth/password-reset/confirm",
            }:
                return JSONResponse(
                    status_code=403,
                    content={"detail": "Registration and email reset are disabled for this personal cloud beta."},
                )
            # Modal terminates TLS. Keep generated media URLs HTTPS.
            request.scope["scheme"] = "https"
            response = await call_next(request)
            if request.method not in {"GET", "HEAD", "OPTIONS"} and response.status_code < 500:
                await self.persist()
            return response

        return api
