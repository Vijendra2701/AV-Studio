"""Section 10 Reference Video Style Analyzer (non-copyright-copying style extraction)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from av_audio.analysis.audio_analyzer import analyze_audio_stream
from av_video.analysis.video_analyzer import analyze_video_content


def extract_reference_style_profile(
    ref_path: Path,
    work_dir: Path,
    ffmpeg_bin: str = "ffmpeg",
    ffprobe_bin: str = "ffprobe",
) -> dict[str, Any]:
    """
    Analyze a reference video's editing pace, shot duration, color palette, brightness/contrast,
    and beat rhythm to construct a reusable style profile without copying source assets or audio.
    """
    video_info = analyze_video_content(ref_path, sample_fps=1.5, max_sampled_frames=120, ffmpeg_bin=ffmpeg_bin, ffprobe_bin=ffprobe_bin)
    audio_info = analyze_audio_stream(ref_path, work_dir=work_dir, ffmpeg_bin=ffmpeg_bin, ffprobe_bin=ffprobe_bin)

    avg_shot = float(video_info.get("avg_shot_duration_seconds") or 3.0)
    if avg_shot <= 1.8:
        pacing = "fast_energetic"
        transition_style = "whip_pan"
        transition_duration = 0.25
    elif avg_shot <= 3.8:
        pacing = "modern_dynamic"
        transition_style = "cross_dissolve"
        transition_duration = 0.45
    else:
        pacing = "calm_cinematic"
        transition_style = "fade"
        transition_duration = 0.65

    scenes = video_info.get("scenes", [])
    mean_brightness = sum(s.get("avg_brightness", 110) for s in scenes) / max(1, len(scenes))
    mean_motion = sum(s.get("motion_score", 5) for s in scenes) / max(1, len(scenes))

    if mean_brightness < 85:
        color_preset = "moody_contrast"
    elif mean_brightness > 145:
        color_preset = "vibrant_social"
    else:
        color_preset = "cinematic_warm"

    beats = audio_info.get("beat_timestamps", [])
    music_mood = "energetic" if len(beats) > 18 or pacing == "fast_energetic" else "cinematic"

    w = video_info.get("width") or 1080
    h = video_info.get("height") or 1920
    aspect_ratio = "9:16" if h > w else ("1:1" if w == h else "16:9")

    return {
        "pacing": pacing,
        "avg_shot_duration_seconds": avg_shot,
        "recommended_transition_style": transition_style,
        "recommended_transition_duration": transition_duration,
        "recommended_color_preset": color_preset,
        "color_palette": video_info.get("color_palette", []),
        "caption_position": video_info.get("safe_subtitle_zone", "bottom"),
        "recommended_music_mood": music_mood,
        "camera_motion_intensity": round(mean_motion, 2),
        "aspect_ratio": aspect_ratio,
        "copyright_safe_mode": True,
    }
