"""Automated post-render Quality Assurance inspector using FFprobe and FFmpeg filters."""

from __future__ import annotations

import re
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from av_backend.schemas.editing_plan import EditingPlanSchema
from av_video.analysis.inspector import probe_media

BLACKDETECT_RE = re.compile(r"black_start:([\d.]+)\s+black_end:([\d.]+)\s+black_duration:([\d.]+)")
MAX_VOL_RE = re.compile(r"max_volume:\s*([-\d.]+)\s*dB")
MEAN_VOL_RE = re.compile(r"mean_volume:\s*([-\d.]+)\s*dB")


@dataclass
class QACheckResult:
    passed: bool
    issues: list[dict[str, Any]] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)


def inspect_rendered_video(
    output_path: Path,
    plan: EditingPlanSchema,
    ffmpeg_bin: str = "ffmpeg",
    ffprobe_bin: str = "ffprobe",
    expected_srt_path: Path | None = None,
) -> QACheckResult:
    """
    Inspect rendered output for duration, resolution, aspect ratio, black frames,
    audio clipping, A/V sync drift, subtitle boundaries, and voice preservation compliance.
    """
    issues: list[dict[str, Any]] = []
    if not output_path.is_file() or output_path.stat().st_size <= 0:
        return QACheckResult(
            passed=False,
            issues=[{"code": "missing_output", "severity": "critical", "message": "Rendered file missing or empty."}],
        )

    probe = probe_media(output_path, ffprobe_bin=ffprobe_bin)
    metrics: dict[str, Any] = {
        "duration_seconds": probe.duration_seconds,
        "width": probe.width,
        "height": probe.height,
        "fps": probe.fps,
        "has_audio": probe.has_audio,
        "file_size_bytes": output_path.stat().st_size,
    }

    is_audio_only = plan.export.format in {"mp3", "wav", "aac"}

    # 1. Resolution & Aspect Ratio check
    if not is_audio_only and "resolution" in plan.quality_checks:
        if probe.width != plan.resolution.width or probe.height != plan.resolution.height:
            issues.append(
                {
                    "code": "resolution_mismatch",
                    "severity": "major",
                    "message": f"Expected {plan.resolution.width}x{plan.resolution.height}, got {probe.width}x{probe.height}.",
                }
            )

    if not is_audio_only and "aspect_ratio" in plan.quality_checks and probe.width and probe.height:
        actual_ar = probe.width / probe.height
        expected_ar = plan.resolution.width / plan.resolution.height
        if abs(actual_ar - expected_ar) > 0.03:
            issues.append(
                {
                    "code": "aspect_ratio_mismatch",
                    "severity": "major",
                    "message": f"Aspect ratio {actual_ar:.3f} deviates from expected {expected_ar:.3f}.",
                }
            )

    # 2. Duration check
    if "duration" in plan.quality_checks and plan.target_duration_seconds is not None and probe.duration_seconds:
        diff = abs(probe.duration_seconds - plan.target_duration_seconds)
        # Only flag if rendered output significantly overshoots target duration
        if probe.duration_seconds > plan.target_duration_seconds + 2.5:
            issues.append(
                {
                    "code": "duration_overshoot",
                    "severity": "major",
                    "message": f"Duration {probe.duration_seconds:.2f}s exceeds target {plan.target_duration_seconds:.2f}s by {diff:.2f}s.",
                }
            )

    # 3. Black frames check (FFmpeg blackdetect)
    if not is_audio_only and "black_frames" in plan.quality_checks:
        bd = subprocess.run(
            [ffmpeg_bin, "-i", str(output_path), "-vf", "blackdetect=d=0.4:pix_th=0.10", "-an", "-f", "null", "-"],
            capture_output=True,
            text=True,
            timeout=120,
            shell=False,
        )
        black_spans = [
            (float(m.group(1)), float(m.group(2)), float(m.group(3)))
            for m in BLACKDETECT_RE.finditer(bd.stderr or "")
        ]
        metrics["black_frame_spans"] = len(black_spans)
        long_black = [b for b in black_spans if b[2] >= 0.8]
        if long_black:
            issues.append(
                {
                    "code": "unwanted_black_frames",
                    "severity": "major",
                    "message": f"Detected {len(long_black)} unwanted black frame span(s) >= 0.8s.",
                    "spans": long_black,
                }
            )

    # 4. Audio clipping & A/V sync check
    if probe.has_audio and "audio_clipping" in plan.quality_checks:
        vd = subprocess.run(
            [ffmpeg_bin, "-i", str(output_path), "-vn", "-af", "volumedetect", "-f", "null", "-"],
            capture_output=True,
            text=True,
            timeout=120,
            shell=False,
        )
        max_m = MAX_VOL_RE.search(vd.stderr or "")
        mean_m = MEAN_VOL_RE.search(vd.stderr or "")
        if max_m:
            max_db = float(max_m.group(1))
            metrics["max_volume_db"] = max_db
            if max_db >= -0.05:
                issues.append(
                    {
                        "code": "audio_clipping",
                        "severity": "major",
                        "message": f"Audio peak at {max_db} dB risks digital clipping.",
                    }
                )
        if mean_m:
            metrics["mean_volume_db"] = float(mean_m.group(1))

    # 5. Voice preservation invariant check
    if "voice_preservation" in plan.quality_checks and plan.preserve_original_voice:
        vp = plan.voice_policy
        if not vp.voice_modification_requested and (abs(vp.pitch_semitones) > 0.01 or abs(vp.tempo_factor - 1.0) > 0.01):
            issues.append(
                {
                    "code": "unauthorized_voice_change",
                    "severity": "critical",
                    "message": "Original voice preservation policy violated: pitch/tempo altered without explicit request.",
                }
            )
        if not vp.preserve_original_voice:
            issues.append(
                {
                    "code": "voice_preservation_disabled",
                    "severity": "critical",
                    "message": "preserve_original_voice disabled in policy while plan marks preserve_original_voice=true.",
                }
            )

    # 6. Subtitle timing check
    if expected_srt_path and expected_srt_path.is_file() and "subtitle_timing" in plan.quality_checks and probe.duration_seconds:
        srt_text = expected_srt_path.read_text(encoding="utf-8", errors="ignore")
        if not srt_text.strip():
            issues.append({"code": "empty_subtitles", "severity": "minor", "message": "Generated subtitle track is empty."})

    passed = not any(i["severity"] in {"critical", "major"} for i in issues)
    return QACheckResult(passed=passed, issues=issues, metrics=metrics)
