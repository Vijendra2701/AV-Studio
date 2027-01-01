"""Authorized procedural DSP instrumental background music generator (CC0 internal, zero copyright risk)."""

from __future__ import annotations

import wave
from pathlib import Path
import numpy as np


MOOD_CONFIGS = {
    "cinematic": {"freqs": [130.81, 196.00, 261.63, 311.13], "bpm": 84, "pulse": 0.25},
    "corporate": {"freqs": [146.83, 220.00, 293.66, 369.99], "bpm": 112, "pulse": 0.35},
    "ambient": {"freqs": [110.00, 164.81, 220.00, 277.18], "bpm": 68, "pulse": 0.12},
    "emotional": {"freqs": [130.81, 155.56, 196.00, 233.08], "bpm": 74, "pulse": 0.18},
    "energetic": {"freqs": [164.81, 246.94, 329.63, 415.30], "bpm": 124, "pulse": 0.45},
    "relaxing": {"freqs": [123.47, 185.00, 246.94, 311.13], "bpm": 64, "pulse": 0.10},
    "gaming": {"freqs": [110.00, 164.81, 220.00, 261.63], "bpm": 132, "pulse": 0.52},
    "action": {"freqs": [98.00, 146.83, 196.00, 233.08], "bpm": 138, "pulse": 0.58},
    "suspense": {"freqs": [82.41, 123.47, 155.56, 174.61], "bpm": 76, "pulse": 0.30},
    "horror": {"freqs": [65.41, 92.50, 123.47, 130.81], "bpm": 58, "pulse": 0.22},
    "victory": {"freqs": [196.00, 246.94, 293.66, 392.00], "bpm": 120, "pulse": 0.42},
    "comedy": {"freqs": [196.00, 246.94, 293.66, 329.63], "bpm": 118, "pulse": 0.40},
}


def synthesize_authorized_bgm_wav(
    out_path: Path,
    mood: str = "cinematic",
    duration_seconds: float = 30.0,
    sample_rate: int = 44100,
) -> Path:
    """
    Generate a clean instrumental harmonic chord pad + rhythmic pulse WAV track
    using deterministic DSP synthesis (explicitly tagged as procedural instrumental audio).
    """
    cfg = MOOD_CONFIGS.get(mood, MOOD_CONFIGS["cinematic"])
    dur = max(2.0, min(300.0, duration_seconds))
    n_samples = int(round(dur * sample_rate))
    t = np.linspace(0.0, dur, n_samples, endpoint=False, dtype=np.float32)

    # Warm multi-harmonic pad with slow chord progression modulation
    pad = np.zeros(n_samples, dtype=np.float32)
    beat_hz = cfg["bpm"] / 60.0
    for idx, f in enumerate(cfg["freqs"]):
        detune = 1.0 + (idx - 1.5) * 0.0025
        pad += np.sin(2.0 * np.pi * f * detune * t) * (0.22 / (1.0 + 0.3 * idx))
        pad += np.sin(2.0 * np.pi * f * 2.0 * t) * 0.05

    # Gentle rhythmic envelope
    envelope = (1.0 - cfg["pulse"]) + cfg["pulse"] * 0.5 * (1.0 + np.sin(2.0 * np.pi * beat_hz * t))
    audio = pad * envelope * 0.32

    # Smooth fade-in and fade-out
    fade_n = min(n_samples // 4, int(1.2 * sample_rate))
    if fade_n > 0:
        audio[:fade_n] *= np.linspace(0.0, 1.0, fade_n, dtype=np.float32)
        audio[-fade_n:] *= np.linspace(1.0, 0.0, fade_n, dtype=np.float32)

    pcm = np.clip(audio * 32767.0, -32767, 32767).astype(np.int16)
    stereo = np.column_stack((pcm, pcm)).flatten()

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(stereo.tobytes())

    return out_path
