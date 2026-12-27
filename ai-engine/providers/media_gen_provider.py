"""Modular AI Media Generation Provider Adapters (Image, Video, Music, Voice).

Strictly never fabricates or simulates neural AI media when a model or GPU worker is absent.
"""

from __future__ import annotations

import base64
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from av_audio.music.procedural_bgm import synthesize_authorized_bgm_wav
from av_backend.config import get_settings


@dataclass
class GeneratedAssetResult:
    success: bool
    provider_name: str
    model_name: str
    file_path: Path | None
    mime_type: str | None
    duration_seconds: float | None
    width: int | None
    height: int | None
    license_tag: str
    error_message: str | None = None


async def generate_image_asset(
    prompt: str,
    out_path: Path,
    width: int = 1024,
    height: int = 1024,
    style: str | None = None,
) -> GeneratedAssetResult:
    settings = get_settings()
    provider = settings.av_image_gen_provider.lower()
    url = settings.av_image_gen_url.rstrip("/")
    if provider == "modal_cpu":
        return await _cpu_preview(prompt, out_path, width, height, False)

    if provider == "automatic1111" and url:
        try:
            async with httpx.AsyncClient(timeout=180.0) as client:
                resp = await client.post(
                    f"{url}/sdapi/v1/txt2img",
                    json={"prompt": prompt, "width": width, "height": height, "steps": 20},
                )
                resp.raise_for_status()
                images = resp.json().get("images", [])
                if not images:
                    raise RuntimeError("Empty image response from Automatic1111 worker.")
                raw = base64.b64decode(images[0])
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_bytes(raw)
                return GeneratedAssetResult(
                    success=True,
                    provider_name="automatic1111",
                    model_name="stable-diffusion",
                    file_path=out_path,
                    mime_type="image/png",
                    duration_seconds=None,
                    width=width,
                    height=height,
                    license_tag="openrail",
                )
        except Exception as exc:
            return GeneratedAssetResult(
                success=False,
                provider_name="automatic1111",
                model_name="stable-diffusion",
                file_path=None,
                mime_type=None,
                duration_seconds=None,
                width=None,
                height=None,
                license_tag="openrail",
                error_message=f"Image worker failed: {exc}",
            )

    if provider == "diffusers_worker" and url:
        try:
            async with httpx.AsyncClient(timeout=180.0) as client:
                resp = await client.post(
                    f"{url}/generate/image",
                    json={"prompt": prompt, "width": width, "height": height, "style": style},
                )
                resp.raise_for_status()
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_bytes(resp.content)
                return GeneratedAssetResult(
                    success=True,
                    provider_name="diffusers_worker",
                    model_name="sdxl-or-flux-open",
                    file_path=out_path,
                    mime_type="image/png",
                    duration_seconds=None,
                    width=width,
                    height=height,
                    license_tag="openrail",
                )
        except Exception as exc:
            return GeneratedAssetResult(
                success=False,
                provider_name="diffusers_worker",
                model_name="diffusers",
                file_path=None,
                mime_type=None,
                duration_seconds=None,
                width=None,
                height=None,
                license_tag="openrail",
                error_message=f"Diffusers image worker failed: {exc}",
            )

    return GeneratedAssetResult(
        success=False,
        provider_name=provider,
        model_name="none",
        file_path=None,
        mime_type=None,
        duration_seconds=None,
        width=None,
        height=None,
        license_tag="unconfigured",
        error_message=(
            "No AI image generation worker configured (AV_IMAGE_GEN_PROVIDER=none). "
            "Configure an Automatic1111, ComfyUI, or Diffusers GPU worker URL to generate neural images."
        ),
    )


async def generate_video_asset(
    prompt: str,
    out_path: Path,
    duration_seconds: float = 5.0,
    width: int = 720,
    height: int = 1280,
) -> GeneratedAssetResult:
    settings = get_settings()
    provider = settings.av_video_gen_provider.lower()
    url = settings.av_video_gen_url.rstrip("/")
    if provider == "modal_cpu":
        return await _cpu_preview(prompt, out_path, width, height, True)

    if provider in {"wan_worker", "cogvideo_worker", "comfyui"} and url:
        try:
            async with httpx.AsyncClient(timeout=300.0) as client:
                resp = await client.post(
                    f"{url}/generate/video",
                    json={"prompt": prompt, "duration_seconds": duration_seconds, "width": width, "height": height},
                )
                resp.raise_for_status()
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_bytes(resp.content)
                return GeneratedAssetResult(
                    success=True,
                    provider_name=provider,
                    model_name=provider,
                    file_path=out_path,
                    mime_type="video/mp4",
                    duration_seconds=duration_seconds,
                    width=width,
                    height=height,
                    license_tag="apache-2.0",
                )
        except Exception as exc:
            return GeneratedAssetResult(
                success=False,
                provider_name=provider,
                model_name=provider,
                file_path=None,
                mime_type=None,
                duration_seconds=None,
                width=None,
                height=None,
                license_tag="apache-2.0",
                error_message=f"Video generation worker error: {exc}",
            )

    return GeneratedAssetResult(
        success=False,
        provider_name=provider,
        model_name="none",
        file_path=None,
        mime_type=None,
        duration_seconds=None,
        width=None,
        height=None,
        license_tag="unconfigured",
        error_message=(
            "AI video generation requires a compatible GPU worker (Wan 2.1 or CogVideoX). "
            "Set AV_VIDEO_GEN_PROVIDER and AV_VIDEO_GEN_URL; local 8 GB CPU inference is unsupported."
        ),
    )


async def generate_music_asset(
    prompt: str,
    out_path: Path,
    mood: str = "cinematic",
    duration_seconds: float = 30.0,
) -> GeneratedAssetResult:
    settings = get_settings()
    provider = settings.av_music_gen_provider.lower()
    url = settings.av_music_gen_url.rstrip("/")

    if provider == "musicgen_worker" and url:
        try:
            async with httpx.AsyncClient(timeout=180.0) as client:
                resp = await client.post(
                    f"{url}/generate/music",
                    json={"prompt": prompt, "mood": mood, "duration_seconds": duration_seconds},
                )
                resp.raise_for_status()
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_bytes(resp.content)
                return GeneratedAssetResult(
                    success=True,
                    provider_name="musicgen_worker",
                    model_name="musicgen-remote",
                    file_path=out_path,
                    mime_type="audio/wav",
                    duration_seconds=duration_seconds,
                    width=None,
                    height=None,
                    license_tag="verify-model-card-cc-by-nc",
                )
        except Exception as exc:
            return GeneratedAssetResult(
                success=False,
                provider_name="musicgen_worker",
                model_name="musicgen-remote",
                file_path=None,
                mime_type=None,
                duration_seconds=None,
                width=None,
                height=None,
                license_tag="unknown",
                error_message=f"Music worker error: {exc}",
            )

    # Authorized deterministic DSP procedural instrumental synth (explicitly labeled)
    wav_path = out_path.with_suffix(".wav")
    synthesize_authorized_bgm_wav(wav_path, mood=mood, duration_seconds=duration_seconds)
    return GeneratedAssetResult(
        success=True,
        provider_name="av_procedural_synth",
        model_name="harmonic_dsp_v1",
        file_path=wav_path,
        mime_type="audio/wav",
        duration_seconds=duration_seconds,
        width=None,
        height=None,
        license_tag="cc0_procedural_internal",
    )


async def generate_voice_asset(
    text: str,
    out_path: Path,
    language: str = "en",
    voice_profile_embedding_path: Path | None = None,
    speed: float = 1.0,
) -> GeneratedAssetResult:
    settings = get_settings()

    if voice_profile_embedding_path is not None:
        provider = settings.av_voice_clone_provider.lower()
        url = settings.av_voice_clone_url.rstrip("/")
        if provider == "openvoice_worker" and url:
            try:
                async with httpx.AsyncClient(timeout=120.0) as client:
                    resp = await client.post(
                        f"{url}/synthesize",
                        json={"text": text, "language": language, "speed": speed, "profile_path": str(voice_profile_embedding_path)},
                    )
                    resp.raise_for_status()
                    wav_path = out_path.with_suffix(".wav")
                    wav_path.parent.mkdir(parents=True, exist_ok=True)
                    wav_path.write_bytes(resp.content)
                    return GeneratedAssetResult(
                        success=True,
                        provider_name="openvoice_worker",
                        model_name="openvoice-v2",
                        file_path=wav_path,
                        mime_type="audio/wav",
                        duration_seconds=None,
                        width=None,
                        height=None,
                        license_tag="mit",
                    )
            except Exception as exc:
                return GeneratedAssetResult(
                    success=False,
                    provider_name="openvoice_worker",
                    model_name="openvoice-v2",
                    file_path=None,
                    mime_type=None,
                    duration_seconds=None,
                    width=None,
                    height=None,
                    license_tag="mit",
                    error_message=f"Authorized voice cloning worker failed: {exc}",
                )
        return GeneratedAssetResult(
            success=False,
            provider_name=provider,
            model_name="none",
            file_path=None,
            mime_type=None,
            duration_seconds=None,
            width=None,
            height=None,
            license_tag="unconfigured",
            error_message="Authorized voice cloning requires AV_VOICE_CLONE_PROVIDER=openvoice_worker and worker URL.",
        )

    # Standard local Piper TTS if configured
    piper_bin = shutil.which(settings.av_piper_bin)
    model_path = Path(settings.av_piper_model_path) if settings.av_piper_model_path else None
    if piper_bin and model_path and model_path.is_file():
        wav_path = out_path.with_suffix(".wav")
        wav_path.parent.mkdir(parents=True, exist_ok=True)
        proc = subprocess.run(
            [piper_bin, "--model", str(model_path), "--output_file", str(wav_path), "--length_scale", f"{1.0 / max(0.5, speed):.2f}"],
            input=text,
            text=True,
            capture_output=True,
            timeout=60,
            shell=False,
        )
        if proc.returncode == 0 and wav_path.is_file():
            return GeneratedAssetResult(
                success=True,
                provider_name="piper",
                model_name=model_path.stem,
                file_path=wav_path,
                mime_type="audio/wav",
                duration_seconds=None,
                width=None,
                height=None,
                license_tag="mit",
            )

    return GeneratedAssetResult(
        success=False,
        provider_name=settings.av_tts_provider,
        model_name="none",
        file_path=None,
        mime_type=None,
        duration_seconds=None,
        width=None,
        height=None,
        license_tag="unconfigured",
        error_message="TTS model not configured. Install Piper binary and set AV_PIPER_MODEL_PATH (or configure Kokoro worker).",
    )


async def _cpu_preview(prompt, path, width, height, video):
    import asyncio
    import logging
    model = "AnimateDiff-Lightning" if video else "SD 1.5"
    if width == height:
        w = h = 320 if video else 448
    else:
        w, h = (448, 256) if video else (512, 288)
        if width < height:
            w, h = h, w
        if width * 5 == height * 4:
            w, h = (256, 320) if video else (384, 480)
    try:
        import modal
        worker = modal.Function.from_name("av-studio", "generate_preview")
        data = await asyncio.wait_for(worker.remote.aio(prompt, video, w, h), timeout=145)
        if not (data[4:8] == b"ftyp" if video else data.startswith(b"\x89PNG\r\n\x1a\n")):
            raise ValueError("Invalid preview format")
        path.write_bytes(data)
        return GeneratedAssetResult(True, "modal_cpu", model, path,
                                    "video/mp4" if video else "image/png",
                                    5.0 if video else None, w, h, "CreativeML Open RAIL-M")
    except Exception:
        logging.getLogger(__name__).exception("CPU preview failed for %s", model)
        return GeneratedAssetResult(False, "modal_cpu", model, None, None, None, None, None,
                                    "CreativeML Open RAIL-M",
                                    "CPU generation failed. Check the Modal allowance and worker logs before retrying.")
