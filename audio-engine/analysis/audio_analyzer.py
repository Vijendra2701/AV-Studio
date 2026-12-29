"""Audio diagnostics (silence, loudness, clipping, noise floor, beat timestamps) and Faster-Whisper ASR adapter."""

from __future__ import annotations

import logging
import re
import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from av_video.analysis.inspector import probe_media

logger = logging.getLogger(__name__)

SILENCE_START_RE = re.compile(r"silence_start:\s*([-\d.]+)")
SILENCE_END_RE = re.compile(r"silence_end:\s*([-\d.]+)\s*\|\s*silence_duration:\s*([-\d.]+)")
MAX_VOL_RE = re.compile(r"max_volume:\s*([-\d.]+)\s*dB")
MEAN_VOL_RE = re.compile(r"mean_volume:\s*([-\d.]+)\s*dB")


@dataclass
class TranscriptSegment:
    start: float
    end: float
    text: str
    language: str
    words: list[dict[str, Any]]


def analyze_audio_stream(
    file_path: Path,
    work_dir: Path,
    ffmpeg_bin: str = "ffmpeg",
    ffprobe_bin: str = "ffprobe",
) -> dict[str, Any]:
    """Inspect speech activity, silence spans, loudness, clipping, noise floor, and beat peaks."""
    probe = probe_media(file_path, ffprobe_bin=ffprobe_bin)
    if not probe.has_audio:
        return {
            "has_audio": False,
            "silence_spans": [],
            "speech_detected": False,
            "max_volume_db": None,
            "mean_volume_db": None,
            "clipping_detected": False,
            "high_noise_floor": False,
            "beat_timestamps": [],
        }

    # 1. Silence detection & volume detection
    proc = subprocess.run(
        [
            ffmpeg_bin,
            "-i",
            str(file_path),
            "-vn",
            "-af",
            "silencedetect=noise=-35dB:d=0.6,volumedetect",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        timeout=120,
        shell=False,
    )
    stderr = proc.stderr or ""

    starts = [float(m.group(1)) for m in SILENCE_START_RE.finditer(stderr)]
    ends = [(float(m.group(1)), float(m.group(2))) for m in SILENCE_END_RE.finditer(stderr)]
    silence_spans: list[dict[str, float]] = []
    for idx, (end_t, dur_t) in enumerate(ends):
        st = starts[idx] if idx < len(starts) else max(0.0, end_t - dur_t)
        silence_spans.append({"start": round(st, 3), "end": round(end_t, 3), "duration": round(dur_t, 3)})

    max_m = MAX_VOL_RE.search(stderr)
    mean_m = MEAN_VOL_RE.search(stderr)
    max_db = float(max_m.group(1)) if max_m else -12.0
    mean_db = float(mean_m.group(1)) if mean_m else -24.0

    # 2. Extract lightweight mono 16kHz WAV for noise & beat envelope analysis
    wav_path = work_dir / f"{file_path.stem}_diag16k.wav"
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [ffmpeg_bin, "-y", "-i", str(file_path), "-vn", "-ac", "1", "-ar", "16000", "-sample_fmt", "s16", str(wav_path)],
        capture_output=True,
        text=True,
        timeout=120,
        shell=False,
    )

    beat_timestamps: list[float] = []
    noise_floor_db = -60.0
    speech_detected = mean_db > -50.0
    wind_detected = False
    hum_detected = False

    if wav_path.is_file() and wav_path.stat().st_size > 1024:
        try:
            with wave.open(str(wav_path), "rb") as wf:
                raw = wf.readframes(wf.getnframes())
            samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
            if len(samples) > 1600:
                hop = 800  # 50 ms windows at 16 kHz
                frames = samples[: (len(samples) // hop) * hop].reshape(-1, hop)
                rms = np.sqrt(np.mean(frames**2, axis=1) + 1e-10)
                rms_db = 20.0 * np.log10(rms + 1e-8)
                noise_floor_db = round(float(np.percentile(rms_db, 15)), 2)
                speech_detected = float(np.percentile(rms_db, 85)) > -38.0

                # Sub-120 Hz rumble & 50/60 Hz hum spectrum diagnostics
                spec = np.abs(np.fft.rfft(samples[: min(len(samples), 32000)]))
                freqs = np.fft.rfftfreq(min(len(samples), 32000), 1.0 / 16000.0)
                tot_e = float(np.sum(spec) + 1e-8)
                low_e = float(np.sum(spec[(freqs >= 15) & (freqs <= 110)])) / tot_e
                hum_e = float(np.sum(spec[((freqs >= 48) & (freqs <= 52)) | ((freqs >= 58) & (freqs <= 62))])) / tot_e
                wind_detected = low_e > 0.24
                hum_detected = hum_e > 0.08

                # Energy flux peak detection for beat-sync transitions
                flux = np.diff(rms, prepend=rms[0])
                thresh = float(np.mean(flux) + 1.8 * np.std(flux))
                last_beat = -1.0
                for idx_f, val in enumerate(flux):
                    t = round(idx_f * (hop / 16000.0), 2)
                    if val > thresh and t - last_beat >= 0.45:
                        beat_timestamps.append(t)
                        last_beat = t
        finally:
            wav_path.unlink(missing_ok=True)

    return {
        "has_audio": True,
        "duration_seconds": probe.duration_seconds,
        "sample_rate": probe.sample_rate,
        "channels": probe.channels,
        "speech_detected": speech_detected,
        "silence_spans": silence_spans,
        "max_volume_db": max_db,
        "mean_volume_db": mean_db,
        "noise_floor_db": noise_floor_db,
        "clipping_detected": max_db >= -0.2,
        "high_noise_floor": noise_floor_db > -36.0 and speech_detected,
        "wind_detected": wind_detected,
        "hum_detected": hum_detected,
        "low_volume": mean_db < -30.0 and speech_detected,
        "beat_timestamps": beat_timestamps[:120],
    }


FILLER_WORDS = frozenset({"um", "uh", "uhh", "umm", "ah", "ahh", "er", "erm", "hmm", "hmmm"})


def detect_filler_and_repeat_spans(transcript_dicts: list[dict[str, Any]]) -> dict[str, Any]:
    """
    Identify standalone hesitation fillers ('um', 'uh', 'ah') and consecutive repeated phrases
    using real word/segment timestamps so meaningful dialogue is never deleted.
    """
    filler_spans: list[dict[str, float | str]] = []
    repeat_spans: list[dict[str, float | str]] = []
    prev_clean_norm = ""

    for seg in transcript_dicts:
        words = seg.get("words") or []
        for w in words:
            tok = re.sub(r"[^a-zA-Z]", "", str(w.get("word") or "")).lower()
            if tok in FILLER_WORDS:
                st = float(w.get("start") or 0.0)
                en = float(w.get("end") or st)
                if 0.08 <= en - st <= 1.2:
                    filler_spans.append({"start": round(st, 3), "end": round(en, 3), "word": tok})

        norm = " ".join(re.findall(r"[a-z0-9]+", str(seg.get("text") or "").lower()))
        if norm and norm == prev_clean_norm and len(norm.split()) >= 2:
            st = float(seg.get("start") or 0.0)
            en = float(seg.get("end") or st)
            if en > st + 0.25:
                repeat_spans.append({"start": round(st, 3), "end": round(en, 3), "text": seg.get("text", "")})
        if norm:
            prev_clean_norm = norm

    return {"filler_spans": filler_spans, "repeat_spans": repeat_spans}


def compute_clean_speech_spans(
    total_duration: float,
    silence_spans: list[dict[str, float]],
    cut_spans: list[dict[str, Any]] | None = None,
    min_keep_dur: float = 0.65,
) -> list[tuple[float, float]]:
    """Subtract verified pauses/fillers/repeats from timeline cleanly without clipping speech edges."""
    if total_duration <= 0.4:
        return [(0.0, max(0.4, total_duration))]

    removals: list[tuple[float, float]] = []
    for sp in silence_spans:
        st = float(sp.get("start") or 0.0)
        en = float(sp.get("end") or st)
        if en - st >= 0.85:
            # Leave 0.12s breathing margin around real speech
            removals.append((round(st + 0.12, 3), round(en - 0.12, 3)))
    for sp in cut_spans or []:
        st = float(sp.get("start") or 0.0)
        en = float(sp.get("end") or st)
        if en - st >= 0.12:
            removals.append((round(st, 3), round(en, 3)))

    removals = sorted((a, b) for a, b in removals if b > a)
    if not removals:
        return [(0.0, round(total_duration, 3))]

    merged: list[list[float]] = []
    for a, b in removals:
        if not merged or a > merged[-1][1] + 0.05:
            merged.append([max(0.0, a), min(total_duration, b)])
        else:
            merged[-1][1] = max(merged[-1][1], min(total_duration, b))

    keeps: list[tuple[float, float]] = []
    cursor = 0.0
    for rs, re_t in merged:
        if rs - cursor >= min_keep_dur:
            keeps.append((round(cursor, 3), round(rs, 3)))
        cursor = max(cursor, re_t)
    if total_duration - cursor >= min_keep_dur:
        keeps.append((round(cursor, 3), round(total_duration, 3)))

    return keeps or [(0.0, round(total_duration, 3))]


def transcribe_audio_if_available(
    file_path: Path,
    work_dir: Path,
    model_size: str = "base",
    device: str = "cpu",
    compute_type: str = "int8",
    ffmpeg_bin: str = "ffmpeg",
) -> tuple[list[TranscriptSegment], str, str | None]:
    """
    Transcribe speech with Faster-Whisper if installed and model is available.
    Returns (segments, detected_language, status_note). Never fabricates fake dialogue.
    """
    try:
        from faster_whisper import WhisperModel  # type: ignore
    except ImportError:
        return [], "auto", "faster-whisper not installed; speech transcription skipped."

    wav_path = work_dir / f"{file_path.stem}_asr16k.wav"
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [ffmpeg_bin, "-y", "-i", str(file_path), "-vn", "-ac", "1", "-ar", "16000", "-sample_fmt", "s16", str(wav_path)],
        capture_output=True,
        text=True,
        timeout=120,
        shell=False,
    )
    if proc.returncode != 0 or not wav_path.is_file():
        return [], "auto", "No audio stream available for transcription."

    try:
        model = WhisperModel(model_size, device=device, compute_type=compute_type)
        seg_iter, info = model.transcribe(str(wav_path), word_timestamps=True, vad_filter=True)
        out: list[TranscriptSegment] = []
        detected_lang = getattr(info, "language", "en") or "en"
        for s in seg_iter:
            words = [
                {"word": w.word.strip(), "start": round(w.start, 3), "end": round(w.end, 3)}
                for w in (s.words or [])
                if w.word and w.word.strip()
            ]
            if s.text and s.text.strip():
                out.append(
                    TranscriptSegment(
                        start=round(s.start, 3),
                        end=round(s.end, 3),
                        text=s.text.strip(),
                        language=detected_lang,
                        words=words,
                    )
                )
        return out, detected_lang, None
    except Exception as exc:
        logger.warning("Faster-Whisper transcription unavailable: %s", exc)
        return [], "auto", f"Speech model unavailable ({exc})."
    finally:
        wav_path.unlink(missing_ok=True)
