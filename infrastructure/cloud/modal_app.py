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

# Install OS libs + Python dependencies BEFORE copying source directories so Modal caches the heavy layer
image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("ffmpeg", "libgl1", "libglib2.0-0", "fonts-noto-core")
    .add_local_file(ROOT / "pyproject.toml", "/opt/avstudio/pyproject.toml", copy=True)
    .add_local_file(ROOT / "README.md", "/opt/avstudio/README.md", copy=True)
    .run_commands(
        "python -c \"import tomllib; d=tomllib.load(open('/opt/avstudio/pyproject.toml','rb')); "
        "deps=d['project']['dependencies']+d['project']['optional-dependencies']['asr']; "
        "open('/tmp/reqs.txt','w').write('\\n'.join(deps))\"",
        "python -m pip install --no-cache-dir 'setuptools>=69.0' wheel modal==1.7.1 -r /tmp/reqs.txt",
    )
)
for name in ("backend", "ai-engine", "audio-engine", "video-engine"):
    image = image.add_local_dir(
        ROOT / name, f"/opt/avstudio/{name}", copy=True,
        ignore=["**/__pycache__/**", "**/*.pyc", "**/*.db*", "**/storage/**", "**/tests/**"],
    )
image = image.run_commands("python -m pip install --no-cache-dir --no-deps --no-build-isolation -e /opt/avstudio")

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
    "AV_RATE_LIMIT_PER_MINUTE": "120",
    "AV_AUTH_RATE_LIMIT_PER_MINUTE": "30",
    "AV_LLM_PROVIDER": "rule_assisted",
    "AV_VLM_PROVIDER": "none",
    "AV_ASR_PROVIDER": "faster_whisper",
    "AV_ASR_MODEL": "tiny",
    "AV_ASR_DEVICE": "cpu",
    "AV_ASR_COMPUTE_TYPE": "int8",
    "AV_IMAGE_GEN_PROVIDER": "modal_cpu",
    "AV_VIDEO_GEN_PROVIDER": "modal_cpu",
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
    scaledown_window=180, timeout=600, startup_timeout=180,
)
@modal.concurrent(max_inputs=16, target_inputs=8)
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
        media = Path(DATA) / "media"
        media.mkdir(exist_ok=True)
        probe = os.urandom(24)
        (media / ".volume-check").write_bytes(probe)
        self.verified_volume = False
        await self.persist()
        # Read the committed version through the volume service, independently
        # of the running container's local view. Do not reload an open SQLite DB.
        try:
            remote = b"".join([chunk async for chunk in volume.read_file.aio("media/.volume-check")])
            db_file = Path(DATA) / "avstudio.sqlite3"
            entries = await volume.listdir.aio("/")
            if remote == probe and any(Path(e.path).name == db_file.name and e.size > 0 for e in entries):
                self.verified_volume = (db_file, media, probe)
        except Exception:
            import logging
            logging.exception("Could not verify committed Modal storage")

    async def persist(self):
        # One writer per deployment; serialize commits of the durable volume.
        async with self.commit_lock:
            # Flush committed SQLite WAL pages before publishing a volume version.
            from av_backend.database.session import get_engine
            from sqlalchemy import text
            async with get_engine().connect() as conn:
                await conn.execute(text("PRAGMA wal_checkpoint(PASSIVE)"))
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
        api.state.verified_volume = self.verified_volume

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


CACHE_WEIGHTS = """
from huggingface_hub import snapshot_download, hf_hub_download
snapshot_download("stable-diffusion-v1-5/stable-diffusion-v1-5", allow_patterns=[
        "model_index.json", "scheduler/*.json", "tokenizer/*", "*/config.json",
        "unet/diffusion_pytorch_model.safetensors", "vae/diffusion_pytorch_model.safetensors",
        "text_encoder/model.safetensors", "feature_extractor/*.json",
        "safety_checker/model.safetensors",
    ])
hf_hub_download("ByteDance/AnimateDiff-Lightning", "animatediff_lightning_2step_diffusers.safetensors")
"""

# Weights live in the image, outside the owner's media volume. No public inference endpoint.
cpu_image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("ffmpeg")
    .pip_install("torch==2.6.0+cpu", "torchvision==0.21.0+cpu",
                 extra_index_url="https://download.pytorch.org/whl/cpu")
    .pip_install("diffusers==0.33.1", "transformers==4.49.0", "accelerate==1.5.2",
                 "huggingface_hub==0.30.2", "numpy<2", "safetensors", "pillow")
    .env({"HF_HOME": "/models", "HF_HUB_DISABLE_TELEMETRY": "1"})
    .run_commands("python - <<'PY'\n" + CACHE_WEIGHTS + "\nPY")
    .env({"HF_HUB_OFFLINE": "1"})
)


@app.function(image=cpu_image, serialized=True, cpu=4, memory=14336, max_containers=1,
              min_containers=0, scaledown_window=5, timeout=140, retries=0)
def generate_preview(prompt: str, video: bool, width: int, height: int):
    import io
    import subprocess
    import torch
    from diffusers import (AnimateDiffPipeline, MotionAdapter, EulerDiscreteScheduler,
                           StableDiffusionPipeline, DPMSolverMultistepScheduler)
    from huggingface_hub import hf_hub_download
    from safetensors.torch import load_file

    torch.set_num_threads(4)
    base = "stable-diffusion-v1-5/stable-diffusion-v1-5"
    with torch.inference_mode():
        if not video:
            pipe = StableDiffusionPipeline.from_pretrained(base, use_safetensors=True)
            pipe.scheduler = DPMSolverMultistepScheduler.from_config(pipe.scheduler.config)
            result = pipe(prompt, width=width, height=height, num_inference_steps=12)
            if any(result.nsfw_content_detected or []):
                raise ValueError("Image filtered")
            buf = io.BytesIO()
            result.images[0].save(buf, format="PNG")
            return buf.getvalue()

        adapter = MotionAdapter()
        adapter.load_state_dict(load_file(hf_hub_download(
            "ByteDance/AnimateDiff-Lightning", "animatediff_lightning_2step_diffusers.safetensors")))
        pipe = AnimateDiffPipeline.from_pretrained(base, motion_adapter=adapter, use_safetensors=True)
        pipe.scheduler = EulerDiscreteScheduler.from_config(
            pipe.scheduler.config, timestep_spacing="trailing", beta_schedule="linear")
        pipe.enable_vae_slicing()
        # Eight diffusion frames at preview resolution fit the free CPU deadline.
        # Preserve the requested output aspect and duration during H.264 encoding.
        w, h = {(448, 256): (256, 144), (256, 448): (144, 256),
                (320, 320): (192, 192), (256, 320): (160, 200)}[(width, height)]
        frames = pipe(prompt, width=w, height=h, num_frames=8,
                      guidance_scale=1.0, num_inference_steps=2).frames[0]
        import tempfile
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "clip.mp4"
            subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                            "-s", f"{w}x{h}", "-framerate", "8/5", "-i", "-",
                            "-vf", f"scale={width}:{height}:flags=lanczos,fps=24", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                            "-movflags", "+faststart", str(path)],
                           input=b"".join(frame.convert("RGB").tobytes() for frame in frames),
                           check=True, timeout=20)
            # Reject truncated, static or undecodable clips before reporting success.
            raw = subprocess.check_output(["ffmpeg", "-v", "error", "-xerror", "-i", str(path),
                                           "-vf", "scale=32:32", "-pix_fmt", "gray",
                                           "-f", "rawvideo", "-"], timeout=10)
            if len(raw) != 120 * 1024 or len(set(raw[i:i+1024] for i in range(0, len(raw), 1024))) < 2:
                raise RuntimeError("Expected five seconds of changing video frames")
            return path.read_bytes()
