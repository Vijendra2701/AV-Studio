"""Camera shake analysis (optical flow + trajectory jitter decomposition) & Vid.stab / OpenCV stabilisation."""

from __future__ import annotations

import logging
import subprocess
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np

from av_video.analysis.inspector import probe_media

logger = logging.getLogger(__name__)

try:
    import cv2  # type: ignore

    _CV2_AVAILABLE = True
except Exception:
    cv2 = None  # type: ignore
    _CV2_AVAILABLE = False

STABILIZATION_PRESETS: dict[str, dict[str, Any]] = {
    "low": {
        "shakiness": 4,
        "accuracy": 12,
        "stepsize": 6,
        "mincontrast": 0.25,
        "smoothing": 10,
        "optzoom": 1,
        "zoom": 0.0,
        "maxshift": 18,
        "maxangle": 0.045,
        "deshake_rx": 16,
        "deshake_ry": 16,
    },
    "medium": {
        "shakiness": 6,
        "accuracy": 15,
        "stepsize": 6,
        "mincontrast": 0.22,
        "smoothing": 16,
        "optzoom": 1,
        "zoom": 0.0,
        "maxshift": 28,
        "maxangle": 0.08,
        "deshake_rx": 32,
        "deshake_ry": 32,
    },
    "high": {
        "shakiness": 8,
        "accuracy": 15,
        "stepsize": 5,
        "mincontrast": 0.18,
        "smoothing": 24,
        "optzoom": 1,
        "zoom": 0.5,
        "maxshift": 40,
        "maxangle": 0.12,
        "deshake_rx": 48,
        "deshake_ry": 48,
    },
    "maximum": {
        "shakiness": 10,
        "accuracy": 15,
        "stepsize": 4,
        "mincontrast": 0.15,
        "smoothing": 34,
        "optzoom": 1,
        "zoom": 2.0,
        "maxshift": 56,
        "maxangle": 0.16,
        "deshake_rx": 64,
        "deshake_ry": 64,
    },
}


@lru_cache(maxsize=8)
def has_vidstab(ffmpeg_bin: str = "ffmpeg") -> bool:
    """Return True only if both vidstabdetect and vidstabtransform are compiled in FFmpeg."""
    try:
        proc = subprocess.run(
            [ffmpeg_bin, "-hide_banner", "-filters"],
            capture_output=True,
            text=True,
            timeout=10,
            shell=False,
        )
        out = proc.stdout or ""
        return "vidstabdetect" in out and "vidstabtransform" in out
    except Exception:
        return False


@lru_cache(maxsize=8)
def has_cas_filter(ffmpeg_bin: str = "ffmpeg") -> bool:
    try:
        proc = subprocess.run(
            [ffmpeg_bin, "-hide_banner", "-filters"],
            capture_output=True,
            text=True,
            timeout=10,
            shell=False,
        )
        return " cas " in (proc.stdout or "")
    except Exception:
        return False


def _smooth_1d(arr: np.ndarray, radius: int = 4) -> np.ndarray:
    if len(arr) < 3:
        return arr.copy()
    win = max(3, radius * 2 + 1)
    padded = np.pad(arr, radius, mode="edge")
    kernel = np.ones(win, dtype=np.float64) / win
    return np.convolve(padded, kernel, mode="valid")[: len(arr)]


def _score_trajectory_jitter(dx: list[float], dy: list[float], da: list[float], frame_w: int) -> dict[str, Any]:
    if len(dx) < 3:
        return {
            "shake_score": 0.0,
            "is_shaky": False,
            "is_intentional_pan": False,
            "recommended_level": "none",
            "trans_jitter_px": 0.0,
            "rot_jitter_deg": 0.0,
        }

    dx_a = np.asarray(dx, dtype=np.float64)
    dy_a = np.asarray(dy, dtype=np.float64)
    da_a = np.asarray(da, dtype=np.float64)

    cx = np.cumsum(dx_a)
    cy = np.cumsum(dy_a)
    ca = np.cumsum(da_a)

    # Subtract low-frequency smooth camera trajectory to keep intentional panning/tracking untouched
    trend_x = _smooth_1d(cx, radius=4)
    trend_y = _smooth_1d(cy, radius=4)
    trend_a = _smooth_1d(ca, radius=4)

    hp_x = cx - trend_x
    hp_y = cy - trend_y
    hp_a = ca - trend_a

    trans_rms = float(np.sqrt(np.mean(hp_x**2 + hp_y**2)))
    rot_rms_deg = float(np.degrees(np.sqrt(np.mean(hp_a**2))))
    trend_vel = float(np.mean(np.sqrt(np.diff(trend_x, prepend=trend_x[0])**2 + np.diff(trend_y, prepend=trend_y[0])**2)))

    norm_trans = trans_rms / max(120.0, float(frame_w))
    effective_trans = max(0.0, norm_trans - 0.0045)
    effective_rot = max(0.0, rot_rms_deg - 0.18)
    raw_score = min(1.0, effective_trans * 48.0 + effective_rot * 0.25)

    # Suppress false positives during smooth intentional camera pans
    intentional_pan = trend_vel > 3.5 and norm_trans < 0.007 and rot_rms_deg < 0.45
    if intentional_pan:
        raw_score *= 0.45

    shake_score = round(float(max(0.0, min(1.0, raw_score))), 3)
    if shake_score < 0.14:
        rec = "none"
    elif shake_score < 0.30:
        rec = "low"
    elif shake_score < 0.52:
        rec = "medium"
    elif shake_score < 0.74:
        rec = "high"
    else:
        rec = "maximum"

    return {
        "shake_score": shake_score,
        "is_shaky": shake_score >= 0.14,
        "is_intentional_pan": intentional_pan,
        "recommended_level": rec,
        "trans_jitter_px": round(trans_rms, 2),
        "rot_jitter_deg": round(rot_rms_deg, 3),
    }


def _phase_shift_fft(g0: np.ndarray, g1: np.ndarray) -> tuple[float, float]:
    f0 = np.fft.rfft2(g0.astype(np.float32) - float(np.mean(g0)))
    f1 = np.fft.rfft2(g1.astype(np.float32) - float(np.mean(g1)))
    cross = f0 * np.conj(f1)
    mag = np.abs(cross) + 1e-8
    corr = np.fft.irfft2(cross / mag, s=g0.shape)
    iy, ix = np.unravel_index(int(np.argmax(corr)), corr.shape)
    h, w = g0.shape
    dy = float(iy - h if iy > h // 2 else iy)
    dx = float(ix - w if ix > w // 2 else ix)
    return dx, dy


def analyze_camera_shake(
    file_path: Path,
    max_frames: int = 90,
    ffmpeg_bin: str = "ffmpeg",
    ffprobe_bin: str = "ffprobe",
) -> dict[str, Any]:
    """
    Estimate camera translational + rotational shake separately from smooth panning
    using OpenCV sparse optical flow (with FFmpeg+FFT phase-correlation fallback).
    """
    probe = probe_media(file_path, ffprobe_bin=ffprobe_bin)
    dur = float(probe.duration_seconds or 0.0)
    if dur <= 0.15 or not probe.width:
        return _score_trajectory_jitter([], [], [], 320)

    sample_fps = min(12.0, max(4.0, max_frames / max(1.0, dur)))
    dx_list: list[float] = []
    dy_list: list[float] = []
    da_list: list[float] = []
    times_list: list[float] = []
    used_w = 320

    if _CV2_AVAILABLE:
        cap = cv2.VideoCapture(str(file_path))
        try:
            src_fps = float(cap.get(cv2.CAP_PROP_FPS) or probe.fps or 30.0)
            step = max(1, int(round(src_fps / sample_fps)))
            prev_gray = None
            frame_idx = 0
            sampled = 0
            while sampled < max_frames:
                ok, frame = cap.read()
                if not ok or frame is None:
                    break
                if frame_idx % step == 0:
                    h, w = frame.shape[:2]
                    scale = min(1.0, 320.0 / max(1, w))
                    small = cv2.resize(frame, (max(64, int(w * scale)), max(48, int(h * scale)))) if scale < 1.0 else frame
                    used_w = small.shape[1]
                    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
                    if prev_gray is not None:
                        pts = cv2.goodFeaturesToTrack(prev_gray, maxCorners=120, qualityLevel=0.01, minDistance=16, blockSize=3)
                        if pts is not None and len(pts) >= 6:
                            curr_pts, status, _ = cv2.calcOpticalFlowPyrLK(prev_gray, gray, pts, None)
                            valid = status.reshape(-1) == 1
                            p0 = pts[valid]
                            p1 = curr_pts[valid]
                            if len(p0) >= 6:
                                flow_vecs = (p1 - p0).reshape(-1, 2)
                                flow_mags = np.linalg.norm(flow_vecs, axis=1)
                                stationary_ratio = float(np.mean(flow_mags < 1.0))
                                if stationary_ratio >= 0.38:
                                    # Background consensus is static -> camera is steady (any motion is foreground subject)
                                    dx_list.append(0.0)
                                    dy_list.append(0.0)
                                    da_list.append(0.0)
                                    times_list.append(round(frame_idx / max(1.0, src_fps), 3))
                                else:
                                    mat, _ = cv2.estimateAffinePartial2D(
                                        p0, p1, method=cv2.RANSAC, ransacReprojThreshold=2.5, maxIters=500
                                    )
                                    if mat is not None:
                                        dx_list.append(float(mat[0, 2]))
                                        dy_list.append(float(mat[1, 2]))
                                        da_list.append(float(np.arctan2(mat[1, 0], mat[0, 0])))
                                        times_list.append(round(frame_idx / max(1.0, src_fps), 3))
                    prev_gray = gray
                    sampled += 1
                frame_idx += 1
        finally:
            cap.release()
    else:
        sw = 240
        sh = max(64, int(round(240 * (probe.height or 16) / max(1, probe.width or 9) / 2) * 2))
        used_w = sw
        proc = subprocess.run(
            [
                ffmpeg_bin, "-v", "error", "-i", str(file_path),
                "-vf", f"fps={sample_fps:.2f},scale={sw}:{sh},format=gray",
                "-frames:v", str(max_frames), "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1",
            ],
            capture_output=True,
            timeout=60,
            shell=False,
        )
        fb = sw * sh
        if proc.returncode == 0 and len(proc.stdout) >= fb * 2:
            n = len(proc.stdout) // fb
            frames = np.frombuffer(proc.stdout[: n * fb], dtype=np.uint8).reshape((n, sh, sw))
            for i in range(1, n):
                dx, dy = _phase_shift_fft(frames[i - 1], frames[i])
                dx_list.append(dx)
                dy_list.append(dy)
                da_list.append(0.0)
                times_list.append(round(i / sample_fps, 3))

    result = _score_trajectory_jitter(dx_list, dy_list, da_list, used_w)
    # Identify localized high-shake timestamps for diagnostics
    unstable_times: list[float] = []
    if len(dx_list) >= 3 and result["is_shaky"]:
        mags = np.sqrt(np.asarray(dx_list)**2 + np.asarray(dy_list)**2)
        hi = np.percentile(mags, 70)
        for t, m in zip(times_list, mags):
            if m >= max(2.0, hi):
                unstable_times.append(t)
    result["unstable_timestamps"] = unstable_times[:20]
    return result


def resolve_effective_stabilization_level(
    mode: str,
    shake_info: dict[str, Any] | None = None,
    explicit_requested: bool = False,
) -> str:
    """Resolve UI/command stabilization mode ('off'|'auto'|'low'|'medium'|'high'|'maximum') to effective level."""
    norm = (mode or "auto").strip().lower()
    if norm == "off":
        return "none"
    if norm in STABILIZATION_PRESETS:
        return norm
    # Auto mode: adapt intelligently to measured camera shake while skipping already-stable footage
    rec = (shake_info or {}).get("recommended_level", "none")
    if rec in STABILIZATION_PRESETS:
        return rec
    if explicit_requested:
        return "medium"
    return "none"


def render_stabilized_source_clip(
    src_path: Path,
    dst_path: Path,
    start_seconds: float,
    raw_duration: float,
    level: str,
    work_dir: Path,
    ffmpeg_bin: str = "ffmpeg",
) -> Path | None:
    """
    Perform genuine two-pass Vid.stab camera stabilization on a source clip BEFORE scaling/color effects.
    Preserves original audio and frame duration cleanly. Returns dst_path on success, None on fallback.
    """
    preset = STABILIZATION_PRESETS.get(level)
    if not preset:
        return None
    if not has_vidstab(ffmpeg_bin):
        return None

    trf_file = work_dir / f"{dst_path.stem}.trf"
    pass1_filter = (
        f"vidstabdetect=shakiness={preset['shakiness']}:accuracy={preset['accuracy']}:"
        f"stepsize={preset['stepsize']}:mincontrast={preset['mincontrast']}:result={trf_file.name}"
    )
    cmd1 = [
        ffmpeg_bin,
        "-y",
        "-ss", f"{start_seconds:.3f}",
        "-t", f"{raw_duration:.3f}",
        "-i", str(src_path),
        "-vf", pass1_filter,
        "-an",
        "-f", "null",
        "-",
    ]
    p1 = subprocess.run(cmd1, cwd=str(work_dir), capture_output=True, text=True, timeout=180, shell=False)
    if p1.returncode != 0 or not trf_file.is_file() or trf_file.stat().st_size == 0:
        logger.warning("vidstabdetect pass1 skipped/failed (%s); falling back to single-pass deshake.", p1.returncode)
        return None

    pass2_filter = (
        f"vidstabtransform=input={trf_file.name}:smoothing={preset['smoothing']}:"
        f"optzoom={preset['optzoom']}:zoom={preset['zoom']:.1f}:"
        f"maxshift={preset['maxshift']}:maxangle={preset['maxangle']:.3f}:"
        f"crop=black:interpol=bicubic:unsharp=0"
    )
    cmd2 = [
        ffmpeg_bin,
        "-y",
        "-ss", f"{start_seconds:.3f}",
        "-t", f"{raw_duration:.3f}",
        "-i", str(src_path),
        "-vf", pass2_filter,
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-crf", "16",
        "-c:a", "copy",
        str(dst_path),
    ]
    p2 = subprocess.run(cmd2, cwd=str(work_dir), capture_output=True, text=True, timeout=240, shell=False)
    if p2.returncode != 0 or not dst_path.is_file() or dst_path.stat().st_size == 0:
        # Retry without -c:a copy in case source has unusual audio layout
        cmd2_re = [c if c != "copy" else "aac" for c in cmd2]
        p2 = subprocess.run(cmd2_re, cwd=str(work_dir), capture_output=True, text=True, timeout=240, shell=False)
    trf_file.unlink(missing_ok=True)
    if p2.returncode == 0 and dst_path.is_file() and dst_path.stat().st_size > 0:
        return dst_path
    return None
