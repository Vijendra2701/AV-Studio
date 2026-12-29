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
        return _analyze_with_cv2(file_path, total_duration, width, height, fps, sample_fps, max_sampled_frames)

    return _analyze_with_ffmpeg_numpy(
        file_path, total_duration, width, height, fps, sample_fps, max_sampled_frames, ffmpeg_bin, ffprobe_bin
    )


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

    for idx, (start_s, end_s) in enumerate(scene_ranges):
        dur = max(0.1, round(end_s - start_s, 3))
        frames_in_scene = [rgb for t, rgb in sampled if start_s <= t <= end_s]
        if not frames_in_scene and sampled:
            frames_in_scene = [sampled[min(len(sampled) - 1, idx)][1]]

        bright_vals, sharp_vals, motion_vals = [], [], []
        prev_gray = None
        rep_hash = None
        scene_colors: list[str] = []

        for rgb in frames_in_scene:
            gray = (0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]).astype(np.uint8)
            bright_vals.append(float(np.mean(gray)))
            sharp_vals.append(_laplacian_variance(gray))
            if prev_gray is not None:
                motion_vals.append(float(np.mean(np.abs(gray.astype(np.float32) - prev_gray.astype(np.float32)))))
            prev_gray = gray
            if rep_hash is None:
                rep_hash = _dhash(gray)
                scene_colors = _extract_dominant_colors_rgb(rgb, k=3)

        avg_bright = round(float(np.mean(bright_vals)) if bright_vals else 100.0, 2)
        avg_sharp = round(float(np.mean(sharp_vals)) if sharp_vals else 100.0, 2)
        avg_motion = round(float(np.mean(motion_vals)) if motion_vals else 0.0, 2)
        is_black = avg_bright < 12.0
        is_dark = avg_bright < 52.0
        is_blurry = avg_sharp < 35.0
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
    return {
        "duration_seconds": total_duration,
        "width": width,
        "height": height,
        "fps": round(fps, 3),
        "scene_count": len(scenes_out),
        "avg_shot_duration_seconds": avg_shot_dur,
        "safe_subtitle_zone": "bottom",
        "has_faces": False,
        "color_palette": list(dict.fromkeys(all_colors))[:6],
        "quality_flags": {
            "has_dark_scenes": any(s.is_dark for s in scenes_out),
            "has_blurry_scenes": any(s.is_blurry for s in scenes_out),
            "has_shaky_scenes": any(s.is_shaky for s in scenes_out),
            "has_black_frames": any(s.is_black_frame for s in scenes_out),
            "has_duplicate_scenes": any(s.is_duplicate for s in scenes_out),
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

    cap = cv2.VideoCapture(str(file_path))
    scenes_out: list[SceneInsight] = []
    seen_sigs: list[tuple[int, float, str]] = []
    all_colors: list[str] = []
    face_y_positions: list[float] = []

    try:
        for idx, (start_s, end_s) in enumerate(scene_ranges):
            dur = max(0.1, round(end_s - start_s, 3))
            num_samples = max(2, min(12, int(dur * sample_fps), max(2, max_sampled_frames // max(1, len(scene_ranges)))))
            sample_times = np.linspace(start_s + 0.05, max(start_s + 0.06, end_s - 0.05), num_samples)

            brightness_vals, sharpness_vals, motion_vals = [], [], []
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
                brightness_vals.append(float(np.mean(gray)))
                sharpness_vals.append(float(cv2.Laplacian(gray, cv2.CV_64F).var()))
                if prev_gray is not None:
                    motion_vals.append(float(np.mean(cv2.absdiff(gray, prev_gray))))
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

            avg_bright = round(float(np.mean(brightness_vals)) if brightness_vals else 0.0, 2)
            avg_sharp = round(float(np.mean(sharpness_vals)) if sharpness_vals else 0.0, 2)
            avg_motion = round(float(np.mean(motion_vals)) if motion_vals else 0.0, 2)
            has_face = len(face_centers_x) > 0
            cx = round(float(np.mean(face_centers_x)) if face_centers_x else 0.5, 3)
            cy = round(float(np.mean(face_centers_y)) if face_centers_y else 0.5, 3)

            is_black = avg_bright < 12.0
            is_dark = avg_bright < 52.0
            is_blurry = avg_sharp < 45.0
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
    return {
        "duration_seconds": total_duration,
        "width": width,
        "height": height,
        "fps": round(fps, 3),
        "scene_count": len(scenes_out),
        "avg_shot_duration_seconds": avg_shot_dur,
        "safe_subtitle_zone": safe_subtitle_zone,
        "has_faces": bool(face_y_positions),
        "color_palette": list(dict.fromkeys(all_colors))[:6],
        "quality_flags": {
            "has_dark_scenes": any(s.is_dark for s in scenes_out),
            "has_blurry_scenes": any(s.is_blurry for s in scenes_out),
            "has_shaky_scenes": any(s.is_shaky for s in scenes_out),
            "has_black_frames": any(s.is_black_frame for s in scenes_out),
            "has_duplicate_scenes": any(s.is_duplicate for s in scenes_out),
        },
        "scenes": [asdict(s) for s in scenes_out],
    }
