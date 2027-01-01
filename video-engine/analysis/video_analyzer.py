"""Scene-based video understanding using PySceneDetect/OpenCV with pure FFmpeg+NumPy fallback."""

from __future__ import annotations

import logging
import re
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np

from av_video.analysis.inspector import probe_media
from av_video.effects.stabilizer import analyze_camera_shake

logger = logging.getLogger(__name__)

try:
    import cv2  # type: ignore

    _CV2_AVAILABLE = True
except Exception as exc:  # ImportError / DLL load failed on headless Windows N
    cv2 = None  # type: ignore
    _CV2_AVAILABLE = False
    logger.warning("OpenCV cv2 unavailable (%s); using FFmpeg+NumPy pixel analyzer.", exc)


@dataclass
class SceneInsight:
    scene_index: int
    start_seconds: float
    end_seconds: float
    duration_seconds: float
    avg_brightness: float
    avg_sharpness: float
    motion_score: float
    face_detected: bool
    subject_center_x: float
    subject_center_y: float
    dominant_colors_hex: list[str]
    is_dark: bool
    is_blurry: bool
    is_shaky: bool
    is_black_frame: bool
    is_duplicate: bool
    highlight_score: float


def _dhash(gray_img: np.ndarray, hash_size: int = 8) -> int:
    # Subsample cleanly using numpy slicing / PIL if cv2 absent
    h, w = gray_img.shape[:2]
    ys = np.linspace(0, h - 1, hash_size).astype(int)
    xs = np.linspace(0, w - 1, hash_size + 1).astype(int)
    small = gray_img[np.ix_(ys, xs)]
    diff = small[:, 1:] > small[:, :-1]
    value = 0
    for idx, bit in enumerate(diff.flatten()):
        if bit:
            value |= 1 << idx
    return value


def _hamming_distance(h1: int, h2: int) -> int:
    return (h1 ^ h2).bit_count()


def _is_duplicate_scene(
    rep_hash: int | None,
    avg_bright: float,
    scene_colors: list[str],
    seen_sigs: list[tuple[int, float, str]],
) -> bool:
    """Detect repeated scenes while guarding against flat uniform-color frames hashing identically to 0."""
    if rep_hash is None:
        return False
    primary_color = scene_colors[0] if scene_colors else ""
    matched = any(
        _hamming_distance(rep_hash, ph) <= 5
        and abs(avg_bright - pb) < 15.0
        and (rep_hash != 0 or primary_color == pcol)
        for ph, pb, pcol in seen_sigs
    )
    seen_sigs.append((rep_hash, avg_bright, primary_color))
    return matched


def _estimate_noise_mad(gray: np.ndarray) -> float:
    """Estimate spatial noise sigma using fast 3x3 smoothing residual median absolute deviation."""
    g = gray.astype(np.float32)
    if g.shape[0] < 5 or g.shape[1] < 5:
        return 0.0
    smooth = (
        g[:-2, :-2] + g[:-2, 1:-1] + g[:-2, 2:]
        + g[1:-1, :-2] + g[1:-1, 1:-1] + g[1:-1, 2:]
        + g[2:, :-2] + g[2:, 1:-1] + g[2:, 2:]
    ) / 9.0
    residual = g[1:-1, 1:-1] - smooth
    mad = float(np.median(np.abs(residual - np.median(residual))))
    return round(mad / 0.6745, 2)


def _compute_quality_profile(
    *,
    width: int,
    height: int,
    brightness_samples: list[float],
    sharpness_samples: list[float],
    texture_stds: list[float],
    noise_sigmas: list[float],
    overexposed_ratios: list[float],
    underexposed_ratios: list[float],
    rgb_means: list[tuple[float, float, float]],
    shake_info: dict[str, Any],
    has_faces: bool,
) -> dict[str, Any]:
    avg_bright = float(np.mean(brightness_samples)) if brightness_samples else 110.0
    avg_sharp = float(np.mean(sharpness_samples)) if sharpness_samples else 120.0
    avg_std = float(np.mean(texture_stds)) if texture_stds else 20.0
    avg_noise = float(np.mean(noise_sigmas)) if noise_sigmas else 0.0
    avg_over = float(np.mean(overexposed_ratios)) if overexposed_ratios else 0.0
    avg_under = float(np.mean(underexposed_ratios)) if underexposed_ratios else 0.0

    # Flicker: alternating frame brightness oscillations
    flicker_score = 0.0
    if len(brightness_samples) >= 4:
        b = np.asarray(brightness_samples, dtype=np.float32)
        d2 = np.abs(np.diff(b, n=2))
        flicker_score = round(float(min(1.0, np.mean(d2) / 14.0)), 3)

    needs_low_light = avg_bright < 58.0 or avg_under > 0.35
    needs_highlight_recovery = avg_over > 0.14 or avg_bright > 215.0
    # Flat uniform cards (avg_std < 4) are not flagged as blurred camera video
    needs_deblur = avg_std >= 4.0 and avg_sharp < 52.0
    needs_denoise = avg_noise >= 6.5 and avg_sharp < 350.0
    needs_flicker = flicker_score >= 0.45
    needs_upscale = 0 < max(width, height) < 960

    wb_rs, wb_gs, wb_bs = 0.0, 0.0, 0.0
    needs_wb = False
    if rgb_means:
        rm = float(np.mean([c[0] for c in rgb_means]))
        gm = float(np.mean([c[1] for c in rgb_means]))
        bm = float(np.mean([c[2] for c in rgb_means]))
        avg_rgb = (rm + gm + bm) / 3.0
        max_cast = max(abs(rm - gm), abs(bm - gm))
        # Avoid fighting intentional solid-color backgrounds or warm golden-hour scenes
        if 14.0 <= max_cast <= 42.0 and avg_std >= 10.0 and 45.0 <= avg_rgb <= 210.0:
            needs_wb = True
            wb_rs = round(max(-0.08, min(0.08, (avg_rgb - rm) / 600.0)), 3)
            wb_gs = round(max(-0.06, min(0.06, (avg_rgb - gm) / 700.0)), 3)
            wb_bs = round(max(-0.08, min(0.08, (avg_rgb - bm) / 600.0)), 3)

    defect_count = sum([
        bool(needs_low_light),
        bool(needs_highlight_recovery),
        bool(needs_deblur),
        bool(needs_denoise),
        bool(needs_flicker),
        bool(shake_info.get("is_shaky")),
    ])
    overall = "poor" if defect_count >= 2 else ("moderate" if defect_count == 1 or needs_wb else "high")

    return {
        "overall_quality": overall,
        "avg_brightness": round(avg_bright, 2),
        "avg_sharpness": round(avg_sharp, 2),
        "noise_sigma": round(avg_noise, 2),
        "flicker_score": flicker_score,
        "overexposed_ratio": round(avg_over, 3),
        "underexposed_ratio": round(avg_under, 3),
        "needs_denoise": needs_denoise,
        "needs_deblur": needs_deblur,
        "needs_low_light": needs_low_light,
        "needs_highlight_recovery": needs_highlight_recovery,
        "needs_flicker_reduction": needs_flicker,
        "needs_white_balance": needs_wb,
        "needs_upscale": needs_upscale,
        "wb_rs": wb_rs,
        "wb_gs": wb_gs,
        "wb_bs": wb_bs,
        "has_faces": has_faces,
    }


def _laplacian_variance(gray: np.ndarray) -> float:
    g = gray.astype(np.float32)
    if g.shape[0] < 3 or g.shape[1] < 3:
        return 0.0
    lap = (
        g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:] - 4.0 * g[1:-1, 1:-1]
    )
    return float(np.var(lap))


def _extract_dominant_colors_rgb(rgb_img: np.ndarray, k: int = 3) -> list[str]:
    h, w = rgb_img.shape[:2]
    ys = np.linspace(0, max(0, h - 1), 24).astype(int)
    xs = np.linspace(0, max(0, w - 1), 24).astype(int)
    small = rgb_img[np.ix_(ys, xs)].reshape(-1, 3)
    # Quantize to 4-bit per channel for fast deterministic palette clustering
    quant = (small // 32) * 32 + 16
    colors, counts = np.unique(quant, axis=0, return_counts=True)
    order = np.argsort(-counts)
    out = []
    for idx in order[:k]:
        r, g, b = [int(max(0, min(255, c))) for c in colors[idx]]
        out.append(f"#{r:02X}{g:02X}{b:02X}")
    return out or ["#18181B"]


def _detect_scene_cuts_ffmpeg(file_path: Path, total_duration: float, ffmpeg_bin: str = "ffmpeg") -> list[tuple[float, float]]:
    """Detect real scene cuts using FFmpeg scene-score filter (works on any OS without cv2)."""
    cmd = [
        ffmpeg_bin,
        "-i",
        str(file_path),
        "-vf",
        "fps=4,scale=160:-2,select='gt(scene,0.25)',showinfo",
        "-an",
        "-f",
        "null",
        "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=90, shell=False)
    pts_times = [float(m.group(1)) for m in re.finditer(r"pts_time:([\d.]+)", proc.stderr or "")]
    cuts = sorted(set([0.0] + [t for t in pts_times if 0.2 < t < max(0.3, total_duration - 0.2)] + [total_duration]))
    spans: list[tuple[float, float]] = []
    for i in range(len(cuts) - 1):
        if cuts[i + 1] - cuts[i] >= 0.15:
            spans.append((round(cuts[i], 3), round(cuts[i + 1], 3)))
    return spans or ([(0.0, total_duration)] if total_duration > 0 else [])


def _sample_rgb_frames_ffmpeg(
    file_path: Path,
    sample_fps: float = 1.5,
    max_frames: int = 120,
    ffmpeg_bin: str = "ffmpeg",
    ffprobe_bin: str = "ffprobe",
) -> list[tuple[float, np.ndarray]]:
    """Decode scaled RGB24 frames via FFmpeg stdout pipe (bounded low memory)."""
    sw, sh = 240, 240
    probe = probe_media(file_path, ffprobe_bin=ffprobe_bin)
    if probe.width and probe.height and probe.height > 0:
        if probe.width >= probe.height:
            sw = 240
            sh = max(32, int(round(240 * probe.height / probe.width / 2) * 2))
        else:
            sh = 240
            sw = max(32, int(round(240 * probe.width / probe.height / 2) * 2))

    cmd = [
        ffmpeg_bin,
        "-v",
        "error",
        "-i",
        str(file_path),
        "-vf",
        f"fps={sample_fps:.2f},scale={sw}:{sh}",
        "-frames:v",
        str(max_frames),
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "pipe:1",
    ]
    proc = subprocess.run(cmd, capture_output=True, timeout=90, shell=False)
    frame_bytes = sw * sh * 3
    if proc.returncode != 0 or len(proc.stdout) < frame_bytes:
        return []
    n_frames = len(proc.stdout) // frame_bytes
    arr = np.frombuffer(proc.stdout[: n_frames * frame_bytes], dtype=np.uint8).reshape((n_frames, sh, sw, 3))
    return [(round(i / sample_fps, 3), arr[i]) for i in range(n_frames)]


def analyze_video_content(
    file_path: Path,
    sample_fps: float = 1.5,
    max_sampled_frames: int = 180,
    ffmpeg_bin: str = "ffmpeg",
    ffprobe_bin: str = "ffprobe",
) -> dict[str, Any]:
    """
    Analyze scenes, shot boundaries, lighting, blur, camera shake, faces,
    duplicate scenes, and safe areas using sampled frames (8GB RAM safe).
    Uses OpenCV+PySceneDetect when available, with FFmpeg+NumPy pixel fallback.
    """
    probe = probe_media(file_path, ffprobe_bin=ffprobe_bin)
    total_duration = round(float(probe.duration_seconds or 0.0), 3)
    width = int(probe.width or 0)
    height = int(probe.height or 0)
    fps = float(probe.fps or 30.0)

    if _CV2_AVAILABLE:
        base = _analyze_with_cv2(file_path, total_duration, width, height, fps, sample_fps, max_sampled_frames)
    else:
        base = _analyze_with_ffmpeg_numpy(
            file_path, total_duration, width, height, fps, sample_fps, max_sampled_frames, ffmpeg_bin, ffprobe_bin
        )

    shake_info = analyze_camera_shake(file_path, ffmpeg_bin=ffmpeg_bin, ffprobe_bin=ffprobe_bin)
    base["stabilization_profile"] = shake_info
    if shake_info.get("is_shaky"):
        base["quality_flags"]["has_shaky_scenes"] = True
    return base


def _analyze_with_ffmpeg_numpy(
    file_path: Path,
    total_duration: float,
    width: int,
    height: int,
    fps: float,
    sample_fps: float,
    max_sampled_frames: int,
    ffmpeg_bin: str,
    ffprobe_bin: str = "ffprobe",
) -> dict[str, Any]:
    scene_ranges = _detect_scene_cuts_ffmpeg(file_path, total_duration, ffmpeg_bin=ffmpeg_bin)
    sampled = _sample_rgb_frames_ffmpeg(
        file_path,
        sample_fps=sample_fps,
        max_frames=min(120, max_sampled_frames),
        ffmpeg_bin=ffmpeg_bin,
        ffprobe_bin=ffprobe_bin,
    )

    scenes_out: list[SceneInsight] = []
    seen_sigs: list[tuple[int, float, str]] = []
    all_colors: list[str] = []
    g_bright, g_sharp, g_std, g_noise, g_over, g_under, g_rgb = [], [], [], [], [], [], []
    motion_spikes: list[float] = []
    flash_timestamps: list[float] = []
    red_alert_timestamps: list[float] = []
    prev_global_bright: float | None = None
    hud_bottom_busy: list[float] = []
    hud_top_busy: list[float] = []

    for idx, (start_s, end_s) in enumerate(scene_ranges):
        dur = max(0.1, round(end_s - start_s, 3))
        timed_frames = [(t, rgb) for t, rgb in sampled if start_s <= t <= end_s]
        if not timed_frames and sampled:
            timed_frames = [sampled[min(len(sampled) - 1, idx)]]

        bright_vals, sharp_vals, motion_vals, std_vals = [], [], [], []
        prev_gray = None
        rep_hash = None
        scene_colors: list[str] = []

        for ft, rgb in timed_frames:
            gray = (0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]).astype(np.uint8)
            bm = float(np.mean(gray))
            shv = _laplacian_variance(gray)
            sdv = float(np.std(gray))
            bright_vals.append(bm)
            sharp_vals.append(shv)
            std_vals.append(sdv)
            g_bright.append(bm)
            g_sharp.append(shv)
            g_std.append(sdv)
            g_noise.append(_estimate_noise_mad(gray))
            g_over.append(float(np.mean(gray > 242)))
            g_under.append(float(np.mean(gray < 28)))
            rm, gm, bmc = float(np.mean(rgb[:, :, 0])), float(np.mean(rgb[:, :, 1])), float(np.mean(rgb[:, :, 2]))
            g_rgb.append((rm, gm, bmc))
            if prev_global_bright is not None and (bm - prev_global_bright) > 42.0 and bm > 135.0:
                flash_timestamps.append(round(float(ft), 2))
            prev_global_bright = bm
            if rm > max(120.0, gm * 1.45) and rm > bmc * 1.45:
                red_alert_timestamps.append(round(float(ft), 2))
            gh = gray.shape[0]
            if gh >= 20:
                hud_top_busy.append(float(np.std(gray[: max(4, gh // 6), :])))
                hud_bottom_busy.append(float(np.std(gray[gh - max(4, gh // 6) :, :])))
            if prev_gray is not None:
                mdiff = float(np.mean(np.abs(gray.astype(np.float32) - prev_gray.astype(np.float32))))
                motion_vals.append(mdiff)
                if mdiff > 32.0:
                    motion_spikes.append(round(float(ft), 2))
            prev_gray = gray
            if rep_hash is None:
                rep_hash = _dhash(gray)
                scene_colors = _extract_dominant_colors_rgb(rgb, k=3)

        avg_bright = round(float(np.mean(bright_vals)) if bright_vals else 100.0, 2)
        avg_sharp = round(float(np.mean(sharp_vals)) if sharp_vals else 100.0, 2)
        avg_std = float(np.mean(std_vals)) if std_vals else 20.0
        avg_motion = round(float(np.mean(motion_vals)) if motion_vals else 0.0, 2)
        is_black = avg_bright < 12.0
        is_dark = avg_bright < 52.0
        is_blurry = avg_std >= 4.0 and avg_sharp < 42.0
        is_shaky = avg_motion > 28.0
        is_dup = _is_duplicate_scene(rep_hash, avg_bright, scene_colors, seen_sigs)

        score = 0.55
        if not is_blurry:
            score += min(0.2, avg_sharp / 1500.0)
        if 55.0 <= avg_bright <= 205.0:
            score += 0.1
        if is_black or is_dup:
            score -= 0.4
        if is_blurry:
            score -= 0.15
        highlight = round(max(0.0, min(1.0, score)), 3)

        all_colors.extend(scene_colors)
        scenes_out.append(
            SceneInsight(
                scene_index=idx,
                start_seconds=start_s,
                end_seconds=end_s,
                duration_seconds=dur,
                avg_brightness=avg_bright,
                avg_sharpness=avg_sharp,
                motion_score=avg_motion,
                face_detected=False,
                subject_center_x=0.5,
                subject_center_y=0.5,
                dominant_colors_hex=scene_colors or ["#18181B"],
                is_dark=is_dark,
                is_blurry=is_blurry,
                is_shaky=is_shaky,
                is_black_frame=is_black,
                is_duplicate=is_dup,
                highlight_score=highlight,
            )
        )

    avg_shot_dur = round(sum(s.duration_seconds for s in scenes_out) / max(1, len(scenes_out)), 2)
    q_prof = _compute_quality_profile(
        width=width,
        height=height,
        brightness_samples=g_bright,
        sharpness_samples=g_sharp,
        texture_stds=g_std,
        noise_sigmas=g_noise,
        overexposed_ratios=g_over,
        underexposed_ratios=g_under,
        rgb_means=g_rgb,
        shake_info={},
        has_faces=False,
    )
    return {
        "duration_seconds": total_duration,
        "width": width,
        "height": height,
        "fps": round(fps, 3),
        "scene_count": len(scenes_out),
        "avg_shot_duration_seconds": avg_shot_dur,
        "safe_subtitle_zone": "bottom",
        "has_faces": False,
        "smile_timestamps": [],
        "color_palette": list(dict.fromkeys(all_colors))[:6],
        "quality_profile": q_prof,
        "gaming_telemetry": {
            "motion_spikes": sorted(set(motion_spikes))[:12],
            "flash_timestamps": sorted(set(flash_timestamps))[:10],
            "red_alert_timestamps": sorted(set(red_alert_timestamps))[:10],
            "dark_ratio": round(sum(1 for b in g_bright if b < 55.0) / max(1, len(g_bright)), 2),
            "hud_safe_zone": "top" if (hud_bottom_busy and hud_top_busy and float(np.mean(hud_bottom_busy)) > float(np.mean(hud_top_busy)) * 1.35) else "bottom",
        },
        "quality_flags": {
            "has_dark_scenes": any(s.is_dark for s in scenes_out),
            "has_blurry_scenes": any(s.is_blurry for s in scenes_out),
            "has_shaky_scenes": any(s.is_shaky for s in scenes_out),
            "has_black_frames": any(s.is_black_frame for s in scenes_out),
            "has_duplicate_scenes": any(s.is_duplicate for s in scenes_out),
            "has_overexposed_scenes": q_prof["needs_highlight_recovery"],
            "has_noisy_scenes": q_prof["needs_denoise"],
            "has_flicker": q_prof["needs_flicker_reduction"],
        },
        "scenes": [asdict(s) for s in scenes_out],
    }


def _analyze_with_cv2(
    file_path: Path,
    total_duration: float,
    width: int,
    height: int,
    fps: float,
    sample_fps: float,
    max_sampled_frames: int,
) -> dict[str, Any]:
    from scenedetect import ContentDetector, detect

    scene_ranges: list[tuple[float, float]] = []
    try:
        detected = detect(str(file_path), ContentDetector(threshold=27.0))
        for start_tc, end_tc in detected:
            s = round(start_tc.get_seconds(), 3)
            e = round(end_tc.get_seconds(), 3)
            if e > s + 0.1:
                scene_ranges.append((s, e))
    except Exception:
        scene_ranges = []

    if not scene_ranges and total_duration > 0:
        scene_ranges = [(0.0, total_duration)]

    face_cascade_path = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
    face_cascade = cv2.CascadeClassifier(str(face_cascade_path)) if face_cascade_path.exists() else None
    smile_cascade_path = Path(cv2.data.haarcascades) / "haarcascade_smile.xml"
    smile_cascade = cv2.CascadeClassifier(str(smile_cascade_path)) if smile_cascade_path.exists() else None

    cap = cv2.VideoCapture(str(file_path))
    scenes_out: list[SceneInsight] = []
    seen_sigs: list[tuple[int, float, str]] = []
    all_colors: list[str] = []
    face_y_positions: list[float] = []
    smile_timestamps: list[float] = []
    g_bright, g_sharp, g_std, g_noise, g_over, g_under, g_rgb = [], [], [], [], [], [], []
    motion_spikes: list[float] = []
    flash_timestamps: list[float] = []
    red_alert_timestamps: list[float] = []
    prev_global_bright: float | None = None
    hud_bottom_busy: list[float] = []
    hud_top_busy: list[float] = []

    try:
        for idx, (start_s, end_s) in enumerate(scene_ranges):
            dur = max(0.1, round(end_s - start_s, 3))
            num_samples = max(2, min(12, int(dur * sample_fps), max(2, max_sampled_frames // max(1, len(scene_ranges)))))
            sample_times = np.linspace(start_s + 0.05, max(start_s + 0.06, end_s - 0.05), num_samples)

            brightness_vals, sharpness_vals, motion_vals, std_vals = [], [], [], []
            face_centers_x, face_centers_y = [], []
            scene_colors: list[str] = []
            prev_gray = None
            rep_hash = None

            for t in sample_times:
                cap.set(cv2.CAP_PROP_POS_MSEC, float(t) * 1000.0)
                ok, frame = cap.read()
                if not ok or frame is None:
                    continue
                h, w = frame.shape[:2]
                scale = min(1.0, 480.0 / max(1, max(h, w)))
                if scale < 1.0:
                    frame = cv2.resize(frame, (max(32, int(w * scale)), max(32, int(h * scale))))

                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                bm = float(np.mean(gray))
                shv = float(cv2.Laplacian(gray, cv2.CV_64F).var())
                sdv = float(np.std(gray))
                brightness_vals.append(bm)
                sharpness_vals.append(shv)
                std_vals.append(sdv)
                g_bright.append(bm)
                g_sharp.append(shv)
                g_std.append(sdv)
                g_noise.append(_estimate_noise_mad(gray))
                g_over.append(float(np.mean(gray > 242)))
                g_under.append(float(np.mean(gray < 28)))
                rm, gm, bmc = float(np.mean(frame[:, :, 2])), float(np.mean(frame[:, :, 1])), float(np.mean(frame[:, :, 0]))
                g_rgb.append((rm, gm, bmc))
                if prev_global_bright is not None and (bm - prev_global_bright) > 42.0 and bm > 135.0:
                    flash_timestamps.append(round(float(t), 2))
                prev_global_bright = bm
                if rm > max(120.0, gm * 1.45) and rm > bmc * 1.45:
                    red_alert_timestamps.append(round(float(t), 2))
                gh_t = gray.shape[0]
                if gh_t >= 20:
                    hud_top_busy.append(float(np.std(gray[: max(4, gh_t // 6), :])))
                    hud_bottom_busy.append(float(np.std(gray[gh_t - max(4, gh_t // 6) :, :])))
                if prev_gray is not None:
                    mdiff = float(np.mean(cv2.absdiff(gray, prev_gray)))
                    motion_vals.append(mdiff)
                    if mdiff > 32.0:
                        motion_spikes.append(round(float(t), 2))
                prev_gray = gray
                if rep_hash is None:
                    rep_hash = _dhash(gray)
                    scene_colors = _extract_dominant_colors_rgb(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB), k=3)
                if face_cascade is not None:
                    faces = face_cascade.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=4, minSize=(24, 24))
                    if len(faces) > 0:
                        fx, fy, fw, fh = max(faces, key=lambda b: b[2] * b[3])
                        gh, gw = gray.shape[:2]
                        cx = (fx + fw / 2.0) / max(1, gw)
                        cy = (fy + fh / 2.0) / max(1, gh)
                        face_centers_x.append(cx)
                        face_centers_y.append(cy)
                        face_y_positions.append(cy)
                        if smile_cascade is not None and fh > 20:
                            face_roi = gray[fy + fh // 2 : fy + fh, fx : fx + fw]
                            if face_roi.size > 0:
                                smiles = smile_cascade.detectMultiScale(face_roi, scaleFactor=1.5, minNeighbors=14, minSize=(16, 10))
                                if len(smiles) > 0:
                                    smile_timestamps.append(round(float(t), 2))
                if not face_centers_x:
                    # Fallback saliency centroid for non-face product/object tracking
                    edges = cv2.Canny(gray, 50, 140)
                    ys, xs = np.nonzero(edges)
                    if len(xs) > 40:
                        gh, gw = gray.shape[:2]
                        face_centers_x.append(float(np.mean(xs)) / max(1, gw))
                        face_centers_y.append(float(np.mean(ys)) / max(1, gh))

            avg_bright = round(float(np.mean(brightness_vals)) if brightness_vals else 0.0, 2)
            avg_sharp = round(float(np.mean(sharpness_vals)) if sharpness_vals else 0.0, 2)
            avg_std = float(np.mean(std_vals)) if std_vals else 20.0
            avg_motion = round(float(np.mean(motion_vals)) if motion_vals else 0.0, 2)
            has_face = bool(face_y_positions)
            cx = round(float(np.mean(face_centers_x)) if face_centers_x else 0.5, 3)
            cy = round(float(np.mean(face_centers_y)) if face_centers_y else 0.5, 3)

            is_black = avg_bright < 12.0
            is_dark = avg_bright < 52.0
            is_blurry = avg_std >= 4.0 and avg_sharp < 45.0
            is_shaky = avg_motion > 28.0
            is_dup = _is_duplicate_scene(rep_hash, avg_bright, scene_colors, seen_sigs)

            score = 0.45
            if has_face:
                score += 0.25
            if not is_blurry:
                score += min(0.15, avg_sharp / 1500.0)
            if 55.0 <= avg_bright <= 205.0:
                score += 0.1
            if 2.0 <= avg_motion <= 22.0:
                score += 0.1
            if is_black or is_dup:
                score -= 0.4
            if is_blurry:
                score -= 0.15
            if is_shaky:
                score -= 0.1
            highlight = round(max(0.0, min(1.0, score)), 3)

            all_colors.extend(scene_colors)
            scenes_out.append(
                SceneInsight(
                    scene_index=idx,
                    start_seconds=start_s,
                    end_seconds=end_s,
                    duration_seconds=dur,
                    avg_brightness=avg_bright,
                    avg_sharpness=avg_sharp,
                    motion_score=avg_motion,
                    face_detected=has_face,
                    subject_center_x=cx,
                    subject_center_y=cy,
                    dominant_colors_hex=scene_colors or ["#18181B"],
                    is_dark=is_dark,
                    is_blurry=is_blurry,
                    is_shaky=is_shaky,
                    is_black_frame=is_black,
                    is_duplicate=is_dup,
                    highlight_score=highlight,
                )
            )
    finally:
        cap.release()

    safe_subtitle_zone = "bottom"
    if face_y_positions and float(np.mean(face_y_positions)) > 0.65:
        safe_subtitle_zone = "top"

    avg_shot_dur = round(sum(s.duration_seconds for s in scenes_out) / max(1, len(scenes_out)), 2)
    q_prof = _compute_quality_profile(
        width=width,
        height=height,
        brightness_samples=g_bright,
        sharpness_samples=g_sharp,
        texture_stds=g_std,
        noise_sigmas=g_noise,
        overexposed_ratios=g_over,
        underexposed_ratios=g_under,
        rgb_means=g_rgb,
        shake_info={},
        has_faces=bool(face_y_positions),
    )
    return {
        "duration_seconds": total_duration,
        "width": width,
        "height": height,
        "fps": round(fps, 3),
        "scene_count": len(scenes_out),
        "avg_shot_duration_seconds": avg_shot_dur,
        "safe_subtitle_zone": safe_subtitle_zone,
        "has_faces": bool(face_y_positions),
        "smile_timestamps": sorted(set(smile_timestamps))[:20],
        "color_palette": list(dict.fromkeys(all_colors))[:6],
        "quality_profile": q_prof,
        "gaming_telemetry": {
            "motion_spikes": sorted(set(motion_spikes))[:12],
            "flash_timestamps": sorted(set(flash_timestamps))[:10],
            "red_alert_timestamps": sorted(set(red_alert_timestamps))[:10],
            "dark_ratio": round(sum(1 for b in g_bright if b < 55.0) / max(1, len(g_bright)), 2),
            "hud_safe_zone": "top" if (hud_bottom_busy and hud_top_busy and float(np.mean(hud_bottom_busy)) > float(np.mean(hud_top_busy)) * 1.35) else "bottom",
        },
        "quality_flags": {
            "has_dark_scenes": any(s.is_dark for s in scenes_out),
            "has_blurry_scenes": any(s.is_blurry for s in scenes_out),
            "has_shaky_scenes": any(s.is_shaky for s in scenes_out),
            "has_black_frames": any(s.is_black_frame for s in scenes_out),
            "has_duplicate_scenes": any(s.is_duplicate for s in scenes_out),
            "has_overexposed_scenes": q_prof["needs_highlight_recovery"],
            "has_noisy_scenes": q_prof["needs_denoise"],
            "has_flicker": q_prof["needs_flicker_reduction"],
        },
        "scenes": [asdict(s) for s in scenes_out],
    }
