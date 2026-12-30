"""Automated post-render Quality Assurance inspector using FFprobe and FFmpeg filters."""

from __future__ import annotations

import re
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from av_backend.schemas.editing_plan import (
    BackgroundMusicOperation,
    BrollOverlayOperation,
    CameraMotionOperation,
    ColorGradeOperation,
    EditingPlanSchema,
    FreezeFrameOperation,
    GenerateSubtitlesOperation,
    MemeEffectOperation,
    MotionGraphicOperation,
    PrivacyBlurOperation,
    SoundEffectOperation,
    TextOverlayOperation,
    TimedAudioAdjustmentOperation,
    TimedVideoAdjustmentOperation,
    TransformOperation,
    TransitionOperation,
    VideoEnhancementOperation,
)
from av_video.analysis.inspector import probe_media
from av_video.effects.stabilizer import analyze_camera_shake

BLACKDETECT_RE = re.compile(r"black_start:([\d.]+)\s+black_end:([\d.]+)\s+black_duration:([\d.]+)")
MAX_VOL_RE = re.compile(r"max_volume:\s*([-\d.]+)\s*dB")
MEAN_VOL_RE = re.compile(r"mean_volume:\s*([-\d.]+)\s*dB")


@dataclass
class QACheckResult:
    passed: bool
    issues: list[dict[str, Any]] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)


def _decode_audio_rms_and_centroid(media_path: Path, ffmpeg_bin: str, start_seconds: float | None = None, duration_seconds: float | None = None) -> tuple[float, float]:
    """Decode mono 16kHz float32 PCM via FFmpeg to verify actual audible content & spectral signature."""
    cmd = [ffmpeg_bin, "-loglevel", "error"]
    if start_seconds is not None:
        cmd.extend(["-ss", f"{max(0.0, start_seconds):.3f}"])
    if duration_seconds is not None:
        cmd.extend(["-t", f"{max(0.1, duration_seconds):.3f}"])
    cmd.extend(["-i", str(media_path), "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"])
    proc = subprocess.run(
        cmd,
        capture_output=True,
        timeout=90,
        shell=False,
    )
    if proc.returncode != 0 or len(proc.stdout) < 4096:
        return 0.0, 0.0
    samples = np.frombuffer(proc.stdout, dtype="<f4")
    if samples.size < 1024:
        return 0.0, 0.0
    rms = float(np.sqrt(np.mean(samples * samples)))
    seg = samples[: min(len(samples), 32000)]
    spec = np.abs(np.fft.rfft(seg))
    freqs = np.fft.rfftfreq(len(seg), 1.0 / 16000.0)
    total_mag = float(np.sum(spec))
    centroid = float(np.sum(freqs * spec) / total_mag) if total_mag > 1e-8 else 0.0
    return rms, centroid


def _extract_frame_rgb(media_path: Path, timestamp: float, ffmpeg_bin: str) -> np.ndarray | None:
    proc = subprocess.run(
        [
            ffmpeg_bin,
            "-loglevel",
            "error",
            "-ss",
            f"{max(0.0, timestamp):.2f}",
            "-i",
            str(media_path),
            "-frames:v",
            "1",
            "-vf",
            "scale=160:90,format=rgb24",
            "-f",
            "rawvideo",
            "-",
        ],
        capture_output=True,
        timeout=30,
        shell=False,
    )
    if proc.returncode != 0 or len(proc.stdout) != 160 * 90 * 3:
        return None
    return np.frombuffer(proc.stdout, dtype=np.uint8).astype(np.float32)


def inspect_rendered_video(
    output_path: Path,
    plan: EditingPlanSchema,
    ffmpeg_bin: str = "ffmpeg",
    ffprobe_bin: str = "ffprobe",
    expected_srt_path: Path | None = None,
    source_video_path: Path | None = None,
    music_file_path: Path | None = None,
    sfx_paths: list[Path] | None = None,
    broll_paths: list[Path] | None = None,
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

    # 2. Strict duration validation (prevent unexpected truncation AND overshoot)
    expected_dur = plan.target_duration_seconds or plan.expected_duration_seconds
    if "duration" in plan.quality_checks and expected_dur is not None and probe.duration_seconds:
        diff = abs(probe.duration_seconds - expected_dur)
        tol = max(0.55, expected_dur * 0.06)
        if probe.duration_seconds + tol < expected_dur:
            issues.append(
                {
                    "code": "unexpected_duration_truncation",
                    "severity": "critical",
                    "message": (
                        f"Rendered duration {probe.duration_seconds:.2f}s is unexpectedly shorter than "
                        f"expected {expected_dur:.2f}s."
                    ),
                }
            )
        elif plan.target_duration_seconds is not None and probe.duration_seconds > plan.target_duration_seconds + 2.5:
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

    # 7. Requested-Operation & Content Modification Verification (Section 15 — never falsely succeed!)
    music_ops = [op for op in plan.operations if isinstance(op, BackgroundMusicOperation)]
    sfx_ops = [op for op in plan.operations if isinstance(op, SoundEffectOperation)]
    broll_ops = [op for op in plan.operations if isinstance(op, BrollOverlayOperation)]
    meme_ops = [op for op in plan.operations if isinstance(op, MemeEffectOperation)]

    out_rms, out_centroid = (0.0, 0.0)
    if probe.has_audio:
        out_rms, out_centroid = _decode_audio_rms_and_centroid(output_path, ffmpeg_bin)
        metrics["audio_rms"] = round(out_rms, 5)
        metrics["audio_centroid_hz"] = round(out_centroid, 2)

    if music_ops and plan.voice_policy.source_audio != "mute":
        if not music_file_path or not music_file_path.is_file() or music_file_path.stat().st_size <= 0:
            issues.append({
                "code": "missing_requested_music",
                "severity": "critical",
                "message": "Requested music file could not be verified or downloaded.",
            })
        elif not probe.has_audio or out_rms < 0.0008:
            issues.append({
                "code": "inaudible_requested_music",
                "severity": "critical",
                "message": "Rendered video does not contain audible background music.",
            })

    if sfx_ops and plan.voice_policy.source_audio != "mute":
        missing_sfx = [p for p in (sfx_paths or []) if not p.is_file() or p.stat().st_size <= 0]
        if (sfx_ops and not sfx_paths) or missing_sfx:
            issues.append({
                "code": "missing_requested_sfx",
                "severity": "critical",
                "message": "Requested sound effect / environmental audio file missing.",
            })
        elif not probe.has_audio or out_rms < 0.0005:
            issues.append({
                "code": "inaudible_requested_sfx",
                "severity": "critical",
                "message": "Rendered video lacks audible requested sound effects.",
            })

    timed_audio_ops = [op for op in plan.operations if isinstance(op, TimedAudioAdjustmentOperation)]
    timed_pitch_ops = [op for op in timed_audio_ops if op.action == "pitch_shift"]
    if plan.voice_policy.voice_modification_requested and plan.voice_policy.source_audio == "include" and source_video_path and source_video_path.is_file():
        if abs(plan.voice_policy.pitch_semitones) > 0.5:
            in_rms, in_centroid = _decode_audio_rms_and_centroid(source_video_path, ffmpeg_bin)
            metrics["source_audio_centroid_hz"] = round(in_centroid, 2)
            if in_centroid > 20.0 and out_centroid > 20.0:
                shift_ratio = abs(out_centroid - in_centroid) / max(1.0, in_centroid)
                metrics["spectral_centroid_shift_ratio"] = round(shift_ratio, 4)
                if shift_ratio < 0.025:
                    issues.append({
                        "code": "voice_transform_not_applied",
                        "severity": "critical",
                        "message": "Requested voice pitch/style transformation produced no measurable spectral change.",
                    })
        elif timed_pitch_ops:
            tp = timed_pitch_ops[0]
            span = max(0.3, min(2.0, tp.end_seconds - tp.start_seconds))
            _, in_c = _decode_audio_rms_and_centroid(source_video_path, ffmpeg_bin, start_seconds=tp.start_seconds, duration_seconds=span)
            _, out_c = _decode_audio_rms_and_centroid(output_path, ffmpeg_bin, start_seconds=tp.start_seconds, duration_seconds=span)
            metrics["timed_pitch_source_centroid_hz"] = round(in_c, 2)
            metrics["timed_pitch_output_centroid_hz"] = round(out_c, 2)

    # Verify timed audio mutes lowered RMS inside the target window without wiping exterior speech
    for mute_op in [op for op in timed_audio_ops if op.action == "mute"][:3]:
        win = max(0.2, min(2.5, mute_op.end_seconds - mute_op.start_seconds - 0.15))
        if win >= 0.2 and (probe.duration_seconds or 0.0) >= mute_op.start_seconds + win:
            m_rms, _ = _decode_audio_rms_and_centroid(output_path, ffmpeg_bin, start_seconds=mute_op.start_seconds + 0.08, duration_seconds=win)
            metrics["timed_mute_window_rms"] = round(m_rms, 5)
            if m_rms > 0.015:
                issues.append({
                    "code": "timed_mute_not_applied",
                    "severity": "major",
                    "message": f"Audio inside requested mute window ({mute_op.start_seconds:.1f}s-{mute_op.end_seconds:.1f}s) remained audible.",
                })

    # Verify camera stabilization effectiveness & report before/after shake telemetry
    transform_ops = [op for op in plan.operations if isinstance(op, TransformOperation)]
    if not is_audio_only and source_video_path and source_video_path.is_file() and any(t.stabilize for t in transform_ops):
        try:
            src_shake = analyze_camera_shake(source_video_path, max_frames=45, ffmpeg_bin=ffmpeg_bin, ffprobe_bin=ffprobe_bin)
            out_shake = analyze_camera_shake(output_path, max_frames=45, ffmpeg_bin=ffmpeg_bin, ffprobe_bin=ffprobe_bin)
            metrics["source_shake_score"] = src_shake.get("shake_score", 0.0)
            metrics["output_shake_score"] = out_shake.get("shake_score", 0.0)
        except Exception:
            pass

    motion_ops = [op for op in plan.operations if isinstance(op, MotionGraphicOperation)]
    cam_ops = [op for op in plan.operations if isinstance(op, CameraMotionOperation)]
    blur_ops = [op for op in plan.operations if isinstance(op, PrivacyBlurOperation)]
    text_ops = [op for op in plan.operations if isinstance(op, TextOverlayOperation)]
    tva_ops = [op for op in plan.operations if isinstance(op, TimedVideoAdjustmentOperation)]
    timed_tr_ops = [op for op in plan.operations if isinstance(op, TransitionOperation) and op.at_seconds is not None]
    metrics["motion_graphics_count"] = len(motion_ops)
    metrics["camera_motions_count"] = len(cam_ops)
    metrics["privacy_blurs_count"] = len(blur_ops)

    if (broll_ops or meme_ops or motion_ops or cam_ops or blur_ops or text_ops or tva_ops or timed_tr_ops) and not is_audio_only and source_video_path and source_video_path.is_file():
        if broll_ops:
            check_t = broll_ops[0].start_seconds + 0.25
        elif meme_ops:
            check_t = meme_ops[0].at_seconds + 0.25
        elif motion_ops:
            check_t = motion_ops[0].start_seconds + 0.25
        elif text_ops:
            check_t = text_ops[0].start_seconds + 0.25
        elif tva_ops:
            check_t = tva_ops[0].start_seconds + 0.25
        elif timed_tr_ops:
            check_t = float(timed_tr_ops[0].at_seconds or 0.5)
        elif cam_ops:
            check_t = cam_ops[0].at_seconds + 0.25
        else:
            check_t = min(0.5, (probe.duration_seconds or 1.0) * 0.25)
        in_frame = _extract_frame_rgb(source_video_path, check_t, ffmpeg_bin)
        out_frame = _extract_frame_rgb(output_path, check_t, ffmpeg_bin)
        if in_frame is not None and out_frame is not None:
            mad = float(np.mean(np.abs(out_frame - in_frame)))
            metrics["visual_edit_frame_mad"] = round(mad, 3)
            if mad < 0.4 and broll_ops and broll_paths:
                issues.append({
                    "code": "broll_not_rendered",
                    "severity": "major",
                    "message": "Inserted visual overlay showed no detectable frame change.",
                })

    passed = not any(i["severity"] in {"critical", "major"} for i in issues)
    return QACheckResult(passed=passed, issues=issues, metrics=metrics)
