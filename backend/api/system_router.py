"""System health and real hardware/AI capability discovery routes."""

from __future__ import annotations

import os
from pathlib import Path
import platform
import shutil
import subprocess
import time

import httpx
from fastapi import APIRouter, Request

from av_ai.providers.llm_provider import LLMProviderAdapter
from av_backend.config import get_settings
from av_backend.schemas.api_models import AppUpdateInfoResponse

EXPECTED_RELEASE_CERT_SHA256 = "58c450aa26e3991f094423188cd2c501cad085fd2d3ef4a00c7b3a93f0c3899d"
_UPDATE_CACHE: dict[str, object] = {"ts": 0.0, "data": None}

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


def _parse_version_code(tag: str) -> int:
    clean = tag.strip().lstrip("vV")
    parts = [int(p) for p in clean.split(".") if p.isdigit()]
    if len(parts) >= 3 and parts[0] == 1 and parts[1] == 0:
        return parts[2] + 1  # 1.0.5 -> 6, 1.0.6 -> 7
    return max(1, sum(parts))


@router.get("/app-update", response_model=AppUpdateInfoResponse)
async def check_app_update() -> AppUpdateInfoResponse:
    now = time.monotonic()
    cached = _UPDATE_CACHE.get("data")
    if isinstance(cached, AppUpdateInfoResponse) and (now - float(_UPDATE_CACHE.get("ts") or 0.0)) < 300.0:
        return cached

    fallback = AppUpdateInfoResponse(
        latest_version_name="1.0.10",
        latest_version_code=11,
        release_notes="Release v1.0.10: Full AI YouTube Gaming Video Editor upgrade — game classification (BGMI, Free Fire, GTA, Minecraft, Valorant, Horror, Racing), 10 Gaming Director modes, grounded gameplay event detection, impact FX, gaming neon subtitles, Indian/Hinglish meme reactions, gaming audio moods & SFX, animated Like/Subscribe/Bell buttons, end-screen-safe outro, 5 titles SEO package, 3 gaming thumbnails, 60 FPS preservation, and strict footage/duration preservation (including c2d9c2e reel-timeline checks).",
        apk_download_url="https://github.com/Vijendra2701/AV-Studio/releases/download/v1.0.10/AV-Studio.apk",
        lite_apk_download_url="https://github.com/Vijendra2701/AV-Studio/releases/download/v1.0.10/AV-Studio-Lite.apk",
        expected_signing_sha256=EXPECTED_RELEASE_CERT_SHA256,
        release_page_url="https://github.com/Vijendra2701/AV-Studio/releases/latest",
    )
    try:
        async with httpx.AsyncClient(timeout=12.0, follow_redirects=True) as client:
            resp = await client.get(
                "https://api.github.com/repos/Vijendra2701/AV-Studio/releases/latest",
                headers={"Accept": "application/vnd.github+json", "User-Agent": "AV-Studio-Backend/1.0"},
            )
            if resp.status_code == 200:
                rel = resp.json()
                tag = str(rel.get("tag_name") or "v1.0.6")
                assets = rel.get("assets") or []
                std_url = next((a["browser_download_url"] for a in assets if a.get("name") == "AV-Studio.apk"), fallback.apk_download_url)
                lite_url = next((a["browser_download_url"] for a in assets if a.get("name") == "AV-Studio-Lite.apk"), fallback.lite_apk_download_url)
                info = AppUpdateInfoResponse(
                    latest_version_name=tag.lstrip("vV"),
                    latest_version_code=_parse_version_code(tag),
                    release_notes=str(rel.get("body") or fallback.release_notes)[:3000],
                    apk_download_url=std_url,
                    lite_apk_download_url=lite_url,
                    expected_signing_sha256=EXPECTED_RELEASE_CERT_SHA256,
                    release_page_url=str(rel.get("html_url") or fallback.release_page_url),
                )
                _UPDATE_CACHE["ts"] = now
                _UPDATE_CACHE["data"] = info
                return info
    except Exception:
        pass
    return fallback
