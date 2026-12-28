"""Environmental audio and comedy/transition sound-effect search & CC0 procedural synthesis."""

from __future__ import annotations

import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import numpy as np
from sqlalchemy.ext.asyncio import AsyncSession

from av_backend.providers.base_provider import BaseMediaProvider
from av_backend.services.asset_manager import lock_project_asset, register_internal_substitution_asset
from av_backend.services.media_discovery import discover_and_acquire_media
from av_backend.services.storage_service import StorageService


def synthesize_sfx_or_ambience_wav(
    out_path: Path,
    effect_kind: str = "rain",
    duration_seconds: float = 8.0,
    sample_rate: int = 44100,
) -> Path:
    """Synthesize verified original CC0 acoustic ambience or SFX WAV via NumPy DSP."""
    dur = max(0.5, min(60.0, duration_seconds))
    n = int(round(dur * sample_rate))
    t = np.linspace(0.0, dur, n, endpoint=False, dtype=np.float32)
    rng = np.random.default_rng(42)

    low = effect_kind.lower()
    if "rain" in low or "thunder" in low or "wind" in low:
        white = rng.normal(0.0, 0.35, size=n).astype(np.float32)
        # Running-mean lowpass shaping creates realistic warm rainfall hiss without harsh white hiss
        kernel = np.ones(14, dtype=np.float32) / 14.0
        rain_base = np.convolve(white, kernel, mode="same")
        droplets = (rng.random(n) < 0.0025).astype(np.float32) * rng.normal(0.4, 0.15, size=n).astype(np.float32)
        sig = (rain_base * 0.55 + droplets * 0.35) * (0.85 + 0.15 * np.sin(2.0 * np.pi * 0.25 * t))
    elif "whoosh" in low or "swoosh" in low:
        env = np.sin(np.pi * (t / dur)) ** 2
        noise = rng.normal(0.0, 0.5, size=n).astype(np.float32)
        kernel = np.ones(8, dtype=np.float32) / 8.0
        sig = np.convolve(noise, kernel, mode="same") * env
    elif "boing" in low or "spring" in low or "cartoon" in low:
        freq = 280.0 + 180.0 * np.sin(2.0 * np.pi * 9.0 * t) * np.exp(-2.5 * t)
        phase = 2.0 * np.pi * np.cumsum(freq) / sample_rate
        sig = np.sin(phase) * np.exp(-2.2 * t) * 0.65
    else:
        # Pop / comedic ding chime
        sig = (np.sin(2.0 * np.pi * 660.0 * t) + 0.5 * np.sin(2.0 * np.pi * 1320.0 * t)) * np.exp(-5.0 * t) * 0.6

    fade_n = min(n // 8, int(0.15 * sample_rate))
    if fade_n > 2:
        sig[:fade_n] *= np.linspace(0.0, 1.0, fade_n, dtype=np.float32)
        sig[-fade_n:] *= np.linspace(1.0, 0.0, fade_n, dtype=np.float32)

    pcm = np.clip(sig * 32767.0, -32767, 32767).astype(np.int16)
    stereo = np.column_stack((pcm, pcm)).flatten()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(stereo.tobytes())
    return out_path


@dataclass
class SelectedSoundEffect:
    file_path: Path
    source_kind: str
    external_asset_id: str | None
    licence_record_id: str | None
    title: str
    licence_type: str
    substituted: bool
    note: str


async def find_or_acquire_sound_effect(
    db: AsyncSession,
    storage: StorageService,
    *,
    user_id: str,
    project_id: str,
    work_dir: Path,
    query: str,
    duration_seconds: float = 8.0,
    strict_cc0_only: bool = True,
    allow_internet: bool = True,
    providers: Sequence[BaseMediaProvider] | None = None,
    resolve_dns: bool = True,
) -> SelectedSoundEffect:
    if allow_internet:
        discovered, _ = await discover_and_acquire_media(
            db,
            storage,
            user_id=user_id,
            project_id=project_id,
            query=query,
            category="sfx",
            strict_cc0_only=strict_cc0_only,
            providers=providers,
            resolve_dns=resolve_dns,
        )
        if discovered:
            await lock_project_asset(
                db,
                user_id=user_id,
                project_id=project_id,
                external_asset_id=discovered.asset.id,
                licence_record_id=discovered.licence_record.id,
                role="sfx",
            )
            return SelectedSoundEffect(
                file_path=discovered.file_path,
                source_kind="internet_verified",
                external_asset_id=discovered.asset.id,
                licence_record_id=discovered.licence_record.id,
                title=discovered.asset.title,
                licence_type=discovered.licence_record.licence_type,
                substituted=False,
                note=f"Downloaded verified {discovered.licence_record.licence_type.upper()} audio from {discovered.asset.provider_name}.",
            )

    safe_tag = "".join(c if c.isalnum() else "_" for c in query.lower())[:24] or "sfx"
    wav_path = synthesize_sfx_or_ambience_wav(work_dir / f"proc_{safe_tag}.wav", effect_kind=query, duration_seconds=duration_seconds)
    note = f"No verified external SFX found for '{query}'; substituted procedural CC0 audio."
    asset, stored_path, lic = await register_internal_substitution_asset(
        db,
        storage,
        user_id=user_id,
        project_id=project_id,
        role="sfx",
        title=f"AV Studio {query.title()} Effect (CC0 Procedural)",
        media_type="sfx",
        file_path=wav_path,
        mime_type="audio/wav",
        note=note,
    )
    return SelectedSoundEffect(
        file_path=stored_path,
        source_kind="internal_procedural_cc0",
        external_asset_id=asset.id,
        licence_record_id=lic.id,
        title=asset.title,
        licence_type="internal_procedural_cc0",
        substituted=True,
        note=note,
    )
