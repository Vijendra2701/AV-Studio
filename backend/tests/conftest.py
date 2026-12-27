"""Shared pytest fixtures generating real MP4/WAV/PNG media assets via FFmpeg (zero fake mocks)."""

from __future__ import annotations

import os
import subprocess
import wave
from pathlib import Path

import numpy as np
import pytest
from httpx import ASGITransport, AsyncClient

from av_backend.config import get_settings
from av_backend.database.session import init_db, reset_engine_cache


def _generate_synthetic_speech_like_wav(path: Path, duration: float = 5.0, freq_hz: float = 165.0) -> None:
    sr = 16000
    n = int(sr * duration)
    t = np.linspace(0.0, duration, n, endpoint=False)
    # Multi-harmonic voiced signal (~165 Hz fundamental + formants) with syllabic modulation
    syllable_env = 0.5 + 0.5 * np.sin(2 * np.pi * 2.4 * t)
    sig = (
        0.50 * np.sin(2 * np.pi * freq_hz * t)
        + 0.25 * np.sin(2 * np.pi * freq_hz * 2.0 * t)
        + 0.12 * np.sin(2 * np.pi * freq_hz * 3.0 * t)
    ) * syllable_env * 0.45
    pcm = np.clip(sig * 32767.0, -32767, 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def generate_test_mp4(out_path: Path, duration: float = 6.0, width: int = 720, height: int = 1280) -> Path:
    """Create a genuine multi-scene MP4 video with audio using FFmpeg."""
    settings = get_settings()
    wav_tmp = out_path.with_suffix(".wav")
    _generate_synthetic_speech_like_wav(wav_tmp, duration=duration, freq_hz=165.0)

    # Create two visually distinct scenes (bright blue-violet then warm amber) so PySceneDetect & OpenCV analyze real cuts
    half = duration / 2.0
    cmd = [
        settings.ffmpeg_path,
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"color=c=#3B28CC:s={width}x{height}:d={half:.2f}:r=30",
        "-f",
        "lavfi",
        "-i",
        f"color=c=#D97706:s={width}x{height}:d={half:.2f}:r=30",
        "-i",
        str(wav_tmp),
        "-filter_complex",
        "[0:v][1:v]concat=n=2:v=1:a=0,format=yuv420p[v]",
        "-map",
        "[v]",
        "-map",
        "2:a",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-c:a",
        "aac",
        "-ar",
        "48000",
        "-shortest",
        str(out_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60, shell=False)
    wav_tmp.unlink(missing_ok=True)
    if proc.returncode != 0 or not out_path.is_file():
        raise RuntimeError(f"Failed to generate test MP4: {proc.stderr}")
    return out_path


@pytest.fixture()
async def test_app(tmp_path: Path, monkeypatch):
    """Isolated FastAPI app + SQLite DB + temp object storage per test module/case."""
    db_file = tmp_path / "test_avstudio.db"
    storage_dir = tmp_path / "storage"
    storage_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("AV_ENV", "test")
    monkeypatch.setenv("AV_DATABASE_URL", f"sqlite+aiosqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("AV_STORAGE_ROOT", str(storage_dir))
    monkeypatch.setenv("AV_LLM_PROVIDER", "rule_assisted")
    monkeypatch.setenv("AV_REQUIRE_EMAIL_VERIFICATION", "false")
    monkeypatch.setenv("AV_RATE_LIMIT_PER_MINUTE", "1000")
    monkeypatch.setenv("AV_AUTH_RATE_LIMIT_PER_MINUTE", "200")

    get_settings.cache_clear()
    reset_engine_cache()

    from av_backend.main import create_app

    app = create_app()
    await init_db()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        yield app, client, tmp_path

    reset_engine_cache()
    get_settings.cache_clear()
