"""System health and real hardware/AI capability discovery routes."""

from __future__ import annotations

import os
from pathlib import Path
import platform
import shutil
import subprocess

from fastapi import APIRouter, Request

from av_ai.providers.llm_provider import LLMProviderAdapter
from av_backend.config import get_settings

router = APIRouter(prefix="/api/v1/system", tags=["System"])


@router.api_route("/health", methods=["GET", "HEAD"])
async def health(request: Request) -> dict:
    settings = get_settings()
    # Only the Modal bootstrap can attest a committed volume. A local
    # SQLite file or a directory inside an ephemeral container is insufficient.
    volume = getattr(request.app.state, "verified_volume", None)
    database = not settings.av_database_url.startswith("sqlite")
    storage = settings.av_storage_backend == "s3"
    if volume:
        db_path, media_root, probe = volume
        database = (settings.av_database_url == f"sqlite+aiosqlite:///{db_path}"
                    and db_path.is_file() and db_path.stat().st_size > 0)
        storage = (settings.av_storage_backend == "local"
                   and Path(settings.av_storage_root).resolve() == media_root.resolve()
                   and (media_root / ".volume-check").is_file()
                   and (media_root / ".volume-check").read_bytes() == probe)
    return {
        "status": "ok" if volume is None or (database and storage) else "degraded",
        "service": "av-studio-backend",
        "environment": settings.av_env,
        "persistent_database": database,
        "persistent_storage": storage,
    }


@router.get("/capabilities")
async def capabilities() -> dict:
    settings = get_settings()
    ffmpeg_ok = bool(shutil.which(settings.ffmpeg_path) or os.path.isfile(settings.ffmpeg_path))
    ffprobe_ok = bool(shutil.which(settings.ffprobe_path) or os.path.isfile(settings.ffprobe_path))
    h265_ok = False
    if ffmpeg_ok:
        try:
            enc_proc = subprocess.run([settings.ffmpeg_path, "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=5, shell=False)
            h265_ok = "libx265" in (enc_proc.stdout or "")
        except Exception:
            h265_ok = False
    llm_status = await LLMProviderAdapter().check_availability()

    faster_whisper_installed = False
    try:
        import faster_whisper  # noqa: F401

        faster_whisper_installed = True
    except ImportError:
        pass

    nvidia_gpu = False
    if shutil.which("nvidia-smi"):
        proc = subprocess.run(["nvidia-smi", "-L"], capture_output=True, text=True, timeout=5, shell=False)
        nvidia_gpu = proc.returncode == 0 and bool(proc.stdout.strip())

    return {
        "os": platform.system(),
        "cpu_cores": os.cpu_count() or 1,
        "nvidia_gpu_available": nvidia_gpu,
        "low_memory_mode": settings.av_low_memory_mode,
        "max_concurrent_renders": settings.av_max_concurrent_renders,
        "max_export_resolution": "4k",
        "ffmpeg_available": ffmpeg_ok,
        "ffprobe_available": ffprobe_ok,
        "h265_supported": h265_ok,
        "editing_styles_count": 30,
        "youtube_assistant_enabled": True,
        "llm": llm_status,
        "asr": {
            "provider": settings.av_asr_provider,
            "installed": faster_whisper_installed,
            "model": settings.av_asr_model,
            "device": settings.av_asr_device,
        },
        "generative_workers": {
            "image": {"provider": settings.av_image_gen_provider, "configured": settings.av_image_gen_provider == "modal_cpu" or bool(settings.av_image_gen_url)},
            "video": {"provider": settings.av_video_gen_provider, "configured": settings.av_video_gen_provider == "modal_cpu" or bool(settings.av_video_gen_url)},
            "music": {"provider": settings.av_music_gen_provider, "procedural_synth_available": True},
            "tts": {"provider": settings.av_tts_provider, "configured": bool(settings.av_piper_model_path)},
            "voice_clone": {"provider": settings.av_voice_clone_provider, "configured": bool(settings.av_voice_clone_url)},
        },
        "internet_search": {
            "enabled": settings.av_internet_search_enabled,
            "strict_cc0_default": settings.av_strict_cc0_default,
            "providers": ["openverse", "wikimedia_commons", "internet_archive", "public_domain"]
            + (["freesound_cc0"] if settings.av_freesound_api_key else [])
            + (["pexels"] if settings.av_pexels_api_key else [])
            + (["pixabay"] if settings.av_pixabay_api_key else []),
        },
    }
