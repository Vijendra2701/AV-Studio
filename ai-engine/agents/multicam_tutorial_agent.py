"""Multi-Camera Podcast Synchronization & Screen-Recording Tutorial Agent (Sections 18 & 19)."""

from __future__ import annotations

import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from av_backend.schemas.editing_plan import (
    CameraMotionOperation,
    MotionGraphicOperation,
    PrivacyBlurOperation,
    SplitScreenOperation,
)


def compute_audio_sync_offset_seconds(
    ref_media: Path,
    other_media: Path,
    work_dir: Path,
    ffmpeg_bin: str = "ffmpeg",
) -> float:
    """Estimate sub-second synchronization offset between two cameras via waveform envelope cross-correlation."""
    work_dir.mkdir(parents=True, exist_ok=True)
    envs = []
    for tag, src in (("a", ref_media), ("b", other_media)):
        wav = work_dir / f"sync_{tag}.wav"
        proc = subprocess.run(
            [ffmpeg_bin, "-y", "-i", str(src), "-vn", "-ac", "1", "-ar", "4000", "-t", "20", "-sample_fmt", "s16", str(wav)],
            capture_output=True,
            timeout=60,
            shell=False,
        )
        if proc.returncode != 0 or not wav.is_file():
            return 0.0
        with wave.open(str(wav), "rb") as wf:
            raw = wf.readframes(wf.getnframes())
        wav.unlink(missing_ok=True)
        arr = np.abs(np.frombuffer(raw, dtype=np.int16).astype(np.float32))
        if len(arr) < 400:
            return 0.0
        # Downsample into 25ms RMS bins (40 Hz)
        step = 100
        bins = arr[: (len(arr) // step) * step].reshape(-1, step).mean(axis=1)
        bins = (bins - bins.mean()) / (bins.std() + 1e-6)
        envs.append(bins)

    if len(envs) != 2 or len(envs[0]) < 10 or len(envs[1]) < 10:
        return 0.0
    corr = np.correlate(envs[0], envs[1], mode="full")
    lag_bins = int(np.argmax(corr)) - (len(envs[1]) - 1)
    return round(float(lag_bins * 0.025), 3)


@dataclass
class MultiCamAndTutorialResult:
    split_screen: SplitScreenOperation | None
    camera_ops: list[CameraMotionOperation]
    graphics: list[MotionGraphicOperation]
    privacy_blurs: list[PrivacyBlurOperation]
    sync_offset_seconds: float | None = None


def build_multicam_and_tutorial_plan(
    *,
    video_items: list[dict[str, Any]],
    source_paths: dict[str, tuple[Path, str, dict[str, Any]]],
    work_dir: Path,
    instruction: str,
    total_duration: float,
    ffmpeg_bin: str = "ffmpeg",
) -> MultiCamAndTutorialResult:
    low = instruction.lower()
    split_op: SplitScreenOperation | None = None
    cams: list[CameraMotionOperation] = []
    graphics: list[MotionGraphicOperation] = []
    blurs: list[PrivacyBlurOperation] = []
    sync_offset: float | None = None

    # Multi-camera / Podcast split-screen & sync
    if len(video_items) >= 2 and any(k in low for k in ("podcast", "interview", "split", "multi-cam", "multicam", "sync")):
        v0 = video_items[0]["id"]
        v1 = video_items[1]["id"]
        if v0 in source_paths and v1 in source_paths:
            try:
                sync_offset = compute_audio_sync_offset_seconds(source_paths[v0][0], source_paths[v1][0], work_dir, ffmpeg_bin)
            except Exception:
                sync_offset = 0.0
            split_op = SplitScreenOperation(
                secondary_source_id=v1,
                layout="horizontal" if "side by side" in low or "horizontal" in low else "vertical",
            )
            graphics.append(
                MotionGraphicOperation(
                    graphic_kind="lower_third",
                    title="Host & Guest",
                    subtitle=f"Synced Conversation ({sync_offset:+.2f}s align)" if sync_offset else "Synced Conversation",
                    start_seconds=0.5,
                    end_seconds=min(3.8, total_duration - 0.2),
                    position="bottom_left",
                )
            )

    # Tutorial / Screen Recording annotations & cursor zoom
    if any(k in low for k in ("tutorial", "screen recording", "clicked", "shortcut", "password", "step by step", "steps")):
        if total_duration >= 2.0:
            cams.append(
                CameraMotionOperation(
                    effect="cursor_zoom",
                    at_seconds=round(min(1.0, total_duration * 0.25), 2),
                    duration_seconds=min(2.2, max(0.8, total_duration * 0.4)),
                    intensity=1.35,
                    focus_x=0.45,
                    focus_y=0.40,
                )
            )
            graphics.append(
                MotionGraphicOperation(
                    graphic_kind="shortcut_badge",
                    title="Step 1",
                    subtitle="Follow Action",
                    start_seconds=0.4,
                    end_seconds=round(min(total_duration - 0.2, 3.0), 2),
                    position="top_right",
                )
            )

    # Privacy Blurs (face blur / password blur / number plate blur)
    if any(k in low for k in ("blur face", "face blur", "hide face", "privacy blur")):
        blurs.append(PrivacyBlurOperation(mode="auto_faces", box_x=0.35, box_y=0.18, box_w=0.30, box_h=0.32))
    elif any(k in low for k in ("blur password", "blur sensitive", "number plate", "hide password", "blur info")):
        blurs.append(PrivacyBlurOperation(mode="sensitive_region", box_x=0.25, box_y=0.42, box_w=0.50, box_h=0.16))

    return MultiCamAndTutorialResult(
        split_screen=split_op,
        camera_ops=cams,
        graphics=graphics,
        privacy_blurs=blurs,
        sync_offset_seconds=sync_offset,
    )
