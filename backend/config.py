"""Centralized configuration for AV Studio backend, AI, video, and audio engines."""

from __future__ import annotations

import os
import shutil
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parent.parent


def normalize_database_url(url: str) -> str:
    """Ensure PostgreSQL URLs from cloud providers (Neon, Render, Supabase) use async psycopg driver."""
    clean = (url or "").strip()
    if clean.startswith("postgres://"):
        return "postgresql+psycopg://" + clean[len("postgres://") :]
    if clean.startswith("postgresql://"):
        return "postgresql+psycopg://" + clean[len("postgresql://") :]
    return clean


def _auto_detect_binary(configured: str, tool_name: str, extra_globs: list[str]) -> str:
    """Resolve binary from PATH or workspace .tools directory if present."""
    if configured and Path(configured).is_file():
        return str(Path(configured).resolve())
    found = shutil.which(configured or tool_name)
    if found:
        return found
    tools_root = REPO_ROOT / ".tools"
    if tools_root.exists():
        for pattern in extra_globs:
            matches = list(tools_root.glob(pattern))
            if matches:
                return str(matches[0].resolve())
    return configured or tool_name


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    av_env: str = Field(default="development")
    av_app_name: str = Field(default="AV Studio")
    av_api_host: str = Field(default="0.0.0.0")
    av_api_port: int = Field(default_factory=lambda: int(os.getenv("PORT", "8000")))
    av_public_base_url: str = Field(default="http://127.0.0.1:8000")
    av_cors_origins: str = Field(default="*")

    # Security & Authentication
    av_jwt_secret_key: str = Field(default="DEV_ONLY_UNSAFE_REPLACE_WITH_SECURE_SECRET_64_BYTES_MINIMUM")
    av_media_signing_secret: str = Field(default="DEV_ONLY_MEDIA_SECRET_REPLACE_IN_PRODUCTION_64_BYTES_MIN")
    av_access_token_expire_minutes: int = Field(default=30, ge=5, le=1440)
    av_refresh_token_expire_days: int = Field(default=14, ge=1, le=90)
    av_require_email_verification: bool = Field(default=False)
    av_dev_expose_verification_tokens: bool = Field(default=True)
    av_rate_limit_per_minute: int = Field(default=120)
    av_auth_rate_limit_per_minute: int = Field(default=20)

    # Database & Queue
    av_database_url: str = Field(
        default_factory=lambda: normalize_database_url(
            os.getenv("DATABASE_URL")
            or f"sqlite+aiosqlite:///{(REPO_ROOT / 'backend' / 'avstudio_dev.db').as_posix()}"
        )
    )

    @field_validator("av_database_url", mode="before")
    @classmethod
    def _normalize_db_url(cls, value: str) -> str:
        return normalize_database_url(value)
    av_queue_backend: str = Field(default="durable_local")  # durable_local | celery
    av_redis_url: str = Field(default="redis://localhost:6379/0")

    # Storage
    av_storage_backend: str = Field(default="local")  # local | s3
    av_storage_root: str = Field(default=str(REPO_ROOT / "backend" / "storage"))
    av_max_upload_mb: int = Field(default=2048)
    av_user_quota_mb: int = Field(default=10240)
    av_s3_endpoint_url: str = Field(default="")
    av_s3_access_key: str = Field(default="")
    av_s3_secret_key: str = Field(default="")
    av_s3_bucket: str = Field(default="av-studio-media")

    # Media Binaries & Hardware Limits (8GB RAM safe defaults)
    av_ffmpeg_bin: str = Field(default="ffmpeg")
    av_ffprobe_bin: str = Field(default="ffprobe")
    av_max_concurrent_renders: int = Field(default=1, ge=1, le=8)
    av_low_memory_mode: bool = Field(default=True)

    # AI Provider Adapters
    av_llm_provider: str = Field(default="ollama")  # ollama | openai_compatible | rule_assisted
    av_llm_base_url: str = Field(default="http://127.0.0.1:11434")
    av_llm_model: str = Field(default="qwen2.5:3b")
    av_llm_api_key: str = Field(default="")

    av_vlm_provider: str = Field(default="ollama")
    av_vlm_model: str = Field(default="qwen2.5vl:3b")

    av_asr_provider: str = Field(default="faster_whisper")  # faster_whisper | none
    av_asr_model: str = Field(default="base")
    av_asr_device: str = Field(default="cpu")
    av_asr_compute_type: str = Field(default="int8")

    # Generative AI Workers
    av_image_gen_provider: str = Field(default="none")  # none | comfyui | automatic1111 | diffusers_worker
    av_image_gen_url: str = Field(default="")
    av_video_gen_provider: str = Field(default="none")  # none | comfyui | wan_worker | cogvideo_worker
    av_video_gen_url: str = Field(default="")
    av_music_gen_provider: str = Field(default="none")  # none | musicgen_worker | authorized_library
    av_music_gen_url: str = Field(default="")
    av_tts_provider: str = Field(default="piper")  # piper | kokoro_worker | none
    av_piper_bin: str = Field(default="piper")
    av_piper_model_path: str = Field(default="")
    av_voice_clone_provider: str = Field(default="none")  # none | openvoice_worker
    av_voice_clone_url: str = Field(default="")

    # Autonomous Internet Media Discovery & Verification
    av_internet_search_enabled: bool = Field(default=True)
    av_strict_cc0_default: bool = Field(default=True)
    av_openverse_token: str = Field(default="")
    av_freesound_api_key: str = Field(default="")
    av_pexels_api_key: str = Field(default="")
    av_pixabay_api_key: str = Field(default="")
    av_max_external_download_mb: int = Field(default=35, ge=5, le=200)
    av_max_external_duration_seconds: float = Field(default=300.0, ge=10.0, le=900.0)
    av_search_rate_limit_per_minute: int = Field(default=30, ge=5, le=200)

    # SMTP
    av_smtp_host: str = Field(default="")
    av_smtp_port: int = Field(default=587)
    av_smtp_user: str = Field(default="")
    av_smtp_password: str = Field(default="")
    av_smtp_from: str = Field(default="noreply@avstudio.local")

    @property
    def storage_root_path(self) -> Path:
        path = Path(self.av_storage_root)
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def ffmpeg_path(self) -> str:
        return _auto_detect_binary(
            self.av_ffmpeg_bin,
            "ffmpeg",
            ["ffmpeg/**/ffmpeg.exe", "ffmpeg/**/ffmpeg"],
        )

    @property
    def ffprobe_path(self) -> str:
        return _auto_detect_binary(
            self.av_ffprobe_bin,
            "ffprobe",
            ["ffmpeg/**/ffprobe.exe", "ffmpeg/**/ffprobe"],
        )

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.av_cors_origins.split(",") if o.strip()]

    def validate_production_safety(self) -> None:
        """Fail closed if insecure development secrets are left active in production."""
        if self.av_env.lower() == "production":
            if "DEV_ONLY" in self.av_jwt_secret_key or len(self.av_jwt_secret_key) < 32:
                raise RuntimeError("Insecure AV_JWT_SECRET_KEY configured for production.")
            if "DEV_ONLY" in self.av_media_signing_secret or len(self.av_media_signing_secret) < 32:
                raise RuntimeError("Insecure AV_MEDIA_SIGNING_SECRET configured for production.")
            if self.av_dev_expose_verification_tokens:
                raise RuntimeError("AV_DEV_EXPOSE_VERIFICATION_TOKENS must be false in production.")


@lru_cache
def get_settings() -> Settings:
    """Return cached settings singleton."""
    settings = Settings()
    # Ensure PATH sees local .tools/ffmpeg if present
    ffmpeg_dir = str(Path(settings.ffmpeg_path).parent)
    if Path(ffmpeg_dir).is_dir() and ffmpeg_dir not in os.environ.get("PATH", ""):
        os.environ["PATH"] = ffmpeg_dir + os.pathsep + os.environ.get("PATH", "")
    return settings
