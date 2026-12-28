"""Downloaded media integrity, stream probe, and duration limit validator (Section 16)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from av_backend.config import get_settings
from av_video.analysis.inspector import probe_media


@dataclass
class VerifiedMediaInfo:
    mime_type: str
    size_bytes: int
    duration_seconds: float | None = None
    width: int | None = None
    height: int | None = None


def verify_downloaded_media_integrity(
    file_path: Path,
    expected_kind: str,  # audio | video | image
    detected_mime: str,
    max_duration_seconds: float | None = None,
    ffprobe_bin: str | None = None,
) -> VerifiedMediaInfo:
    """
    Validate actual decoded media stream / image structure using FFprobe or Pillow.
    Enforces duration ceilings and stream presence.
    """
    settings = get_settings()
    ffprobe = ffprobe_bin or settings.ffprobe_path
    max_dur = max_duration_seconds or settings.av_max_external_duration_seconds
    size_bytes = file_path.stat().st_size

    if expected_kind == "image":
        try:
            with Image.open(file_path) as img:
                img.verify()
            with Image.open(file_path) as img2:
                w, h = img2.size
        except Exception as exc:
            raise ValueError(f"Downloaded image failed integrity check: {exc}") from exc
        if w < 16 or h < 16:
            raise ValueError(f"Downloaded image dimensions {w}x{h} too small.")
        return VerifiedMediaInfo(mime_type=detected_mime, size_bytes=size_bytes, width=w, height=h)

    probe = probe_media(file_path, ffprobe_bin=ffprobe)
    dur = probe.duration_seconds or 0.0
    if dur <= 0.05:
        raise ValueError("Downloaded media contains no playable duration.")
    if dur > max_dur:
        raise ValueError(f"Downloaded media duration ({dur:.1f}s) exceeds max allowed ({max_dur:.1f}s).")

    if expected_kind == "audio" and not probe.has_audio:
        raise ValueError("Downloaded audio asset contains no valid audio stream.")
    if expected_kind == "video" and (not probe.width or not probe.height):
        raise ValueError("Downloaded video asset contains no valid video stream.")

    return VerifiedMediaInfo(
        mime_type=detected_mime,
        size_bytes=size_bytes,
        duration_seconds=round(dur, 3),
        width=probe.width,
        height=probe.height,
    )
