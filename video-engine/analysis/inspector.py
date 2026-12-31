"""FFprobe media inspection, thumbnail extraction, and proxy video generation."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class MediaProbeResult:
    duration_seconds: float | None
    width: int | None
    height: int | None
    fps: float | None
    has_audio: bool
    has_video: bool
    sample_rate: int | None
    channels: int | None
    video_codec: str | None
    audio_codec: str | None
    bitrate_bps: int | None
    raw_format: dict[str, Any]


def _parse_fraction(val: str | None) -> float | None:
    if not val or val == "0/0":
        return None
    if "/" in val:
        num, den = val.split("/", 1)
        try:
            d = float(den)
            return round(float(num) / d, 3) if d > 0 else None
        except ValueError:
            return None
    try:
        return round(float(val), 3)
    except ValueError:
        return None


def probe_media(file_path: Path, ffprobe_bin: str = "ffprobe") -> MediaProbeResult:
    """Inspect audio/video/image properties via FFprobe (never shell=True)."""
    cmd = [
        ffprobe_bin,
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(file_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60, shell=False)
    if proc.returncode != 0:
        raise RuntimeError(f"FFprobe failed for {file_path.name}: {proc.stderr.strip()}")

    data = json.loads(proc.stdout or "{}")
    fmt = data.get("format", {})
    streams = data.get("streams", [])

    video_stream = next((s for s in streams if s.get("codec_type") == "video" and s.get("codec_name") != "mjpeg"), None)
    if video_stream is None:
        video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    duration = None
    for cand in (
        # A longer audio track or muxer padding must not set the picture length.
        video_stream.get("duration") if video_stream and not video_stream.get("disposition", {}).get("attached_pic") else None,
        fmt.get("duration"),
        audio_stream.get("duration") if audio_stream else None,
    ):
        if cand is not None:
            try:
                if not 0 < float(cand) < float("inf"):
                    continue
                duration = round(float(cand), 3)
                break
            except (TypeError, ValueError):
                pass

    width = int(video_stream["width"]) if video_stream and video_stream.get("width") else None
    height = int(video_stream["height"]) if video_stream and video_stream.get("height") else None
    fps = _parse_fraction(video_stream.get("avg_frame_rate") or video_stream.get("r_frame_rate")) if video_stream else None

    # Handle EXIF/stream rotation metadata (90/270 swaps displayed width & height)
    if video_stream and width and height:
        side_data = video_stream.get("side_data_list", [])
        tags = video_stream.get("tags", {})
        rotation = None
        if "rotate" in tags:
            try:
                rotation = abs(int(tags["rotate"]))
            except ValueError:
                pass
        for sd in side_data:
            if "rotation" in sd:
                try:
                    rotation = abs(int(sd["rotation"]))
                except (ValueError, TypeError):
                    pass
        if rotation in (90, 270):
            width, height = height, width

    sample_rate = int(audio_stream["sample_rate"]) if audio_stream and audio_stream.get("sample_rate") else None
    channels = int(audio_stream["channels"]) if audio_stream and audio_stream.get("channels") else None
    bitrate = int(fmt["bit_rate"]) if fmt.get("bit_rate") else None

    return MediaProbeResult(
        duration_seconds=duration,
        width=width,
        height=height,
        fps=fps,
        has_audio=audio_stream is not None,
        has_video=video_stream is not None,
        sample_rate=sample_rate,
        channels=channels,
        video_codec=video_stream.get("codec_name") if video_stream else None,
        audio_codec=audio_stream.get("codec_name") if audio_stream else None,
        bitrate_bps=bitrate,
        raw_format=fmt,
    )


def extract_thumbnail(
    file_path: Path,
    out_path: Path,
    at_seconds: float = 0.5,
    ffmpeg_bin: str = "ffmpeg",
) -> Path:
    """Extract single JPEG preview thumbnail without loading full video into memory."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    seek = max(0.0, at_seconds)
    cmd = [
        ffmpeg_bin,
        "-y",
        "-ss",
        f"{seek:.2f}",
        "-i",
        str(file_path),
        "-vframes",
        "1",
        "-vf",
        "scale=480:-2",
        "-q:v",
        "4",
        str(out_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=45, shell=False)
    if proc.returncode != 0 or not out_path.exists():
        # Retry at t=0 in case video is shorter than seek
        cmd[3] = "0.00"
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=45, shell=False)
        if proc.returncode != 0 or not out_path.exists():
            raise RuntimeError(f"Thumbnail extraction failed: {proc.stderr.strip()}")
    return out_path


def generate_proxy_video(
    file_path: Path,
    out_path: Path,
    ffmpeg_bin: str = "ffmpeg",
) -> Path:
    """Create lightweight 480p proxy copy for low-memory Android preview streaming."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        ffmpeg_bin,
        "-y",
        "-i",
        str(file_path),
        "-vf",
        "scale='min(854,iw)':-2",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-crf",
        "28",
        "-c:a",
        "aac",
        "-b:a",
        "96k",
        "-movflags",
        "+faststart",
        str(out_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300, shell=False)
    if proc.returncode != 0:
        raise RuntimeError(f"Proxy generation failed: {proc.stderr.strip()}")
    return out_path
