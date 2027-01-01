"""Text overlay PNG card renderer (Devanagari & multilingual safe) + full FFmpeg plan renderer."""

from __future__ import annotations

import logging
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from PIL import Image, ImageDraw, ImageFont

from av_backend.schemas.editing_plan import (
    BackgroundMusicOperation,
    BrollOverlayOperation,
    CameraMotionOperation,
    ColorGradeOperation,
    EditingPlanSchema,
    FreezeFrameOperation,
    KeyframeAnimationOperation,
    LogoOverlayOperation,
    MemeEffectOperation,
    MotionGraphicOperation,
    PictureInPictureOperation,
    PrivacyBlurOperation,
    SoundEffectOperation,
    SplitScreenOperation,
    TextOverlayOperation,
    TimedAudioAdjustmentOperation,
    TimedVideoAdjustmentOperation,
    TransformOperation,
    TransitionOperation,
    TrimOperation,
    VideoEnhancementOperation,
)
from av_backend.services.meme_service import render_reaction_sticker_png
from av_video.analysis.inspector import probe_media
from av_video.effects.filter_builder import (
    build_color_grade_filters,
    build_enhancement_filters,
    build_keyframe_motion_filters,
    build_scale_pad_or_reframe,
    build_timed_video_adjustment_filters,
    build_transform_filters,
)
from av_video.effects.stabilizer import STABILIZATION_PRESETS, render_stabilized_source_clip
from av_video.graphics.motion_graphics import (
    render_motion_graphic_png,
    engagement_frames,
)
from av_video.subtitles.subtitle_builder import (
    SubtitleSegment,
    clip_segments_to_duration,
    filter_and_translate_segments,
    write_ass,
    write_srt,
    write_vtt,
)
from av_video.transitions import resolve_xfade_name

logger = logging.getLogger(__name__)


def _find_unicode_font() -> str | None:
    """Locate a Unicode-capable font supporting Latin + Devanagari across Windows/Linux."""
    candidates = [
        r"C:\Windows\Fonts\Nirmala.ttf",
        r"C:\Windows\Fonts\NirmalaB.ttf",
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]
    for c in candidates:
        if Path(c).is_file():
            return c
    return None


def _hex_to_rgba(hex_str: str | None, default_alpha: int = 230) -> tuple[int, int, int, int]:
    if not hex_str:
        return (9, 9, 11, default_alpha)
    clean = hex_str.strip().lstrip("#")
    if len(clean) == 8:
        return (int(clean[0:2], 16), int(clean[2:4], 16), int(clean[4:6], 16), int(clean[6:8], 16))
    if len(clean) == 6:
        return (int(clean[0:2], 16), int(clean[2:4], 16), int(clean[4:6], 16), default_alpha)
    return (255, 255, 255, default_alpha)


def render_overlay_card_png(
    op: TextOverlayOperation,
    frame_w: int,
    frame_h: int,
    out_path: Path,
) -> tuple[Path, int, int]:
    """Render anti-aliased RGBA title/lower-third/CTA pill card via Pillow."""
    font_path = _find_unicode_font()
    font_size = max(26, int(min(frame_w, frame_h) * (0.044 if op.role in {"intro_hook", "title"} else 0.034)))
    font = ImageFont.truetype(font_path, font_size) if font_path else ImageFont.load_default()

    # Wrap text so it never overflows horizontal safe area
    max_text_w = int(frame_w * 0.78)
    dummy = Image.new("RGBA", (frame_w, 200), (0, 0, 0, 0))
    draw = ImageDraw.Draw(dummy)

    words = op.text.strip().split()
    lines: list[str] = []
    current = ""
    for w in words:
        trial = f"{current} {w}".strip()
        bbox = draw.textbbox((0, 0), trial, font=font)
        if bbox[2] - bbox[0] <= max_text_w or not current:
            current = trial
        else:
            lines.append(current)
            current = w
    if current:
        lines.append(current)

    line_heights = []
    max_line_w = 0
    for ln in lines:
        bb = draw.textbbox((0, 0), ln, font=font)
        max_line_w = max(max_line_w, bb[2] - bb[0])
        line_heights.append(max(font_size, bb[3] - bb[1]))

    pad_x = int(font_size * 0.85)
    pad_y = int(font_size * 0.55)
    gap = int(font_size * 0.25)
    card_w = min(frame_w - 40, max_line_w + pad_x * 2)
    card_h = sum(line_heights) + gap * max(0, len(lines) - 1) + pad_y * 2

    img = Image.new("RGBA", (card_w, card_h), (0, 0, 0, 0))
    cdraw = ImageDraw.Draw(img)
    bg_rgba = _hex_to_rgba(op.background_color, 210)
    fg_rgba = _hex_to_rgba(op.font_color, 255)
    cdraw.rounded_rectangle([(0, 0), (card_w - 1, card_h - 1)], radius=max(12, font_size // 2), fill=bg_rgba)

    y = pad_y
    for ln, lh in zip(lines, line_heights):
        bb = cdraw.textbbox((0, 0), ln, font=font)
        lw = bb[2] - bb[0]
        x = (card_w - lw) // 2
        cdraw.text((x, y), ln, font=font, fill=fg_rgba)
        y += lh + gap

    img.save(out_path, format="PNG")

    x_pos = (frame_w - card_w) // 2
    if op.position == "top_center":
        y_pos = int(frame_h * 0.08)
    elif op.position == "center":
        y_pos = (frame_h - card_h) // 2
    else:
        y_pos = int(frame_h * 0.72)
    return out_path, max(0, x_pos), max(0, y_pos)


@dataclass
class RenderOutput:
    video_path: Path
    duration_seconds: float
    width: int
    height: int
    fps: float
    has_audio: bool
    srt_path: Path | None = None
    vtt_path: Path | None = None


def _apply_freeze_frames(
    merged_path: Path,
    freeze_ops: list[FreezeFrameOperation],
    work_dir: Path,
    target_fps: float,
    ffmpeg_bin: str,
    ffprobe_bin: str,
) -> tuple[Path, float]:
    """Insert frame-accurate frozen hold frames with matching silence while keeping speech/video in sync."""
    cur_path = merged_path
    cur_probe = probe_media(cur_path, ffprobe_bin=ffprobe_bin)
    cur_dur = float(cur_probe.duration_seconds or 0.0)
    if cur_dur <= 0.2:
        return cur_path, cur_dur

    for fi, fop in enumerate(sorted(freeze_ops, key=lambda x: x.at_seconds)[:4]):
        at_t = max(0.05, min(cur_dur - 0.05, float(fop.at_seconds)))
        fdur = max(0.3, min(10.0, float(fop.duration_seconds)))
        still_png = work_dir / f"freeze_frame_{fi}.png"
        _run_ffmpeg(
            [ffmpeg_bin, "-y", "-ss", f"{at_t:.3f}", "-i", str(cur_path), "-frames:v", "1", "-q:v", "2", str(still_png)],
            cwd=work_dir,
        )
        out_f = work_dir / f"merged_frozen_{fi}.mp4"
        fps_str = f"{max(24.0, target_fps):.2f}"
        parts: list[str] = []
        concat_labels: list[str] = []
        has_pre = at_t > 0.08
        has_post = cur_dur - at_t > 0.08
        parts.append(f"[1:v]fps={fps_str},format=yuv420p,setsar=1,trim=0:{fdur:.3f},setpts=PTS-STARTPTS[fv]")
        parts.append(f"anullsrc=channel_layout=stereo:sample_rate=48000,atrim=0:{fdur:.3f},asetpts=PTS-STARTPTS[fa]")
        if has_pre:
            parts.append(f"[0:v]trim=0:{at_t:.3f},setpts=PTS-STARTPTS[v_pre]")
            parts.append(f"[0:a]atrim=0:{at_t:.3f},asetpts=PTS-STARTPTS[a_pre]")
            concat_labels.extend(["[v_pre]", "[a_pre]"])
        concat_labels.extend(["[fv]", "[fa]"])
        if has_post:
            parts.append(f"[0:v]trim={at_t:.3f}:{cur_dur:.3f},setpts=PTS-STARTPTS[v_post]")
            parts.append(f"[0:a]atrim={at_t:.3f}:{cur_dur:.3f},asetpts=PTS-STARTPTS[a_post]")
            concat_labels.extend(["[v_post]", "[a_post]"])
        seg_n = len(concat_labels) // 2
        parts.append(f"{''.join(concat_labels)}concat=n={seg_n}:v=1:a=1[v_frz][a_frz]")
        _run_ffmpeg(
            [
                ffmpeg_bin,
                "-y",
                "-i",
                str(cur_path),
                "-loop",
                "1",
                "-t",
                f"{fdur:.3f}",
                "-i",
                str(still_png),
                "-filter_complex",
                ";".join(parts),
                "-map",
                "[v_frz]",
                "-map",
                "[a_frz]",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-ar",
                "48000",
                "-ac",
                "2",
                str(out_f),
            ],
            cwd=work_dir,
        )
        cur_path = out_f
        p_new = probe_media(cur_path, ffprobe_bin=ffprobe_bin)
        cur_dur = float(p_new.duration_seconds or (cur_dur + fdur))
    return cur_path, cur_dur


def _run_ffmpeg(cmd: list[str], cwd: Path, timeout_sec: int = 900) -> None:
    logger.info("Executing FFmpeg command (%d args) in %s", len(cmd), cwd.name)
    proc = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout_sec, shell=False)
    if proc.returncode != 0:
        tail = "\n".join((proc.stderr or "").splitlines()[-25:])
        raise RuntimeError(f"FFmpeg render failed (code {proc.returncode}): {tail}")


def execute_editing_plan(
    plan: EditingPlanSchema,
    source_paths: dict[str, tuple[Path, str, dict[str, Any]]],  # id -> (path, media_type, analysis_dict)
    work_dir: Path,
    output_path: Path,
    subtitle_segments: list[SubtitleSegment] | None = None,
    music_file_path: Path | None = None,
    logo_file_path: Path | None = None,
    sfx_paths: dict[str, Path] | None = None,
    broll_paths: dict[str, Path] | None = None,
    audio_filter_chain: str | None = None,
    ffmpeg_bin: str = "ffmpeg",
    ffprobe_bin: str = "ffprobe",
    progress_cb: Callable[[float, str], None] | None = None,
) -> RenderOutput:
    """
    Compile validated EditingPlanSchema into real allowlisted FFmpeg operations
    and produce an actual playable media file.
    """
    work_dir.mkdir(parents=True, exist_ok=True)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    target_w = plan.resolution.width
    target_h = plan.resolution.height
    raw_fps = plan.export.fps

    trim_ops = [op for op in plan.operations if isinstance(op, TrimOperation)]
    if not trim_ops:
        raise ValueError("Editing plan contains no source clips to render.")

    transform_ops = [op for op in plan.operations if isinstance(op, TransformOperation)]
    color_ops = [op for op in plan.operations if isinstance(op, ColorGradeOperation)]
    enhance_ops = [op for op in plan.operations if isinstance(op, VideoEnhancementOperation)]
    keyframe_ops = [op for op in plan.operations if isinstance(op, KeyframeAnimationOperation)]
    transition_ops = [op for op in plan.operations if isinstance(op, TransitionOperation)]
    freeze_ops = sorted([op for op in plan.operations if isinstance(op, FreezeFrameOperation)], key=lambda x: x.at_seconds)
    timed_video_ops = [op for op in plan.operations if isinstance(op, TimedVideoAdjustmentOperation)]
    timed_audio_ops = [op for op in plan.operations if isinstance(op, TimedAudioAdjustmentOperation)]
    text_ops = [op for op in plan.operations if isinstance(op, TextOverlayOperation)]
    logo_ops = [op for op in plan.operations if isinstance(op, LogoOverlayOperation)]
    music_ops = [op for op in plan.operations if isinstance(op, BackgroundMusicOperation)]
    sfx_ops = [op for op in plan.operations if isinstance(op, SoundEffectOperation)]
    broll_ops = [op for op in plan.operations if isinstance(op, BrollOverlayOperation)]
    meme_ops = [op for op in plan.operations if isinstance(op, MemeEffectOperation)]
    mg_ops = [op for op in plan.operations if isinstance(op, MotionGraphicOperation)]
    cam_ops = [op for op in plan.operations if isinstance(op, CameraMotionOperation)]
    blur_ops = [op for op in plan.operations if isinstance(op, PrivacyBlurOperation)]
    source_audio = plan.voice_policy.source_audio
    if source_audio != "include" and not plan.voice_policy.voice_modification_requested:
        raise ValueError("Suppressing source audio requires explicit approval.")
    if source_audio == "replace":
        if not music_ops:
            raise ValueError("Replacement soundtrack operation missing.")
        if not music_file_path or not music_file_path.is_file():
            track = source_paths.get(music_ops[0].source_id) if music_ops[0].source_id else None
            if not track or not track[0].is_file():
                raise ValueError("The selected replacement track is missing. Attach it again.")
            music_file_path = track[0]
    if source_audio == "mute":
        music_ops = []
        sfx_ops = []
    heard_source = False
    pip_ops = [op for op in plan.operations if isinstance(op, PictureInPictureOperation)]
    split_ops = [op for op in plan.operations if isinstance(op, SplitScreenOperation)]
    sub_ops = [op for op in plan.operations if op.type == "generate_subtitles"]

    # Stage 1: Normalize each trimmed segment into intermediate TS/MP4 segment
    # Keeping segment files avoids massive filter_complex RAM spikes on 8 GB hardware.
    segment_paths: list[Path] = []
    segment_durations: list[float] = []

    for idx, clip in enumerate(trim_ops):
        if progress_cb:
            progress_cb(10.0 + (idx / max(1, len(trim_ops))) * 35.0, f"Rendering clip {idx + 1}/{len(trim_ops)}")

        if clip.source_id not in source_paths:
            raise ValueError(f"Unknown source_id '{clip.source_id}' in editing plan.")
        src_path, media_type, analysis = source_paths[clip.source_id]
        probe = probe_media(src_path, ffprobe_bin=ffprobe_bin)
        target_fps = raw_fps if raw_fps > 0 else float(probe.fps or 30.0)

        seg_dur = round(max(0.2, (clip.end_seconds - clip.start_seconds) / clip.speed), 3)
        seg_out = work_dir / f"seg_{idx:03d}.mp4"

        # Smart reframe coordinates from video analysis
        scenes = analysis.get("scenes", [])
        cx, cy = 0.5, 0.5
        if scenes:
            matching = [s for s in scenes if s.get("end_seconds", 0) >= clip.start_seconds and s.get("start_seconds", 0) <= clip.end_seconds]
            if matching:
                cx = float(matching[0].get("subject_center_x", 0.5))
                cy = float(matching[0].get("subject_center_y", 0.5))

        smart_reframe = any(t.smart_reframe_face_track for t in transform_ops)

        # Prioritize genuine two-pass Vid.stab camera stabilization BEFORE creative effects & scaling
        effective_src = src_path
        effective_start = clip.start_seconds
        raw_dur = max(0.2, clip.end_seconds - clip.start_seconds)
        used_vidstab = False
        stab_op = next(
            (t for t in transform_ops if t.stabilize and t.stabilization_strength not in {"none", "off"} and not t.stabilize_ranges),
            None,
        )
        if stab_op is not None and media_type == "video":
            stab_clip_out = work_dir / f"stab_src_{idx:03d}.mp4"
            stab_res = render_stabilized_source_clip(
                src_path=src_path,
                dst_path=stab_clip_out,
                start_seconds=clip.start_seconds,
                raw_duration=raw_dur,
                level=stab_op.stabilization_strength if stab_op.stabilization_strength != "none" else "medium",
                work_dir=work_dir,
                ffmpeg_bin=ffmpeg_bin,
            )
            if stab_res and stab_res.is_file():
                effective_src = stab_res
                effective_start = 0.0
                used_vidstab = True

        vfilters: list[str] = []
        if media_type == "image":
            # Convert static image to timed video clip with optional Ken Burns motion
            vfilters.extend(build_scale_pad_or_reframe(target_w, target_h, probe.width, probe.height, smart_reframe=True))
            kf = keyframe_ops[0] if keyframe_ops else KeyframeAnimationOperation(effect="ken_burns_zoom_in")
            vfilters.extend(build_keyframe_motion_filters(kf, target_w, target_h, target_fps, seg_dur))
            for enh in enhance_ops:
                vfilters.extend(build_enhancement_filters(enh, ffmpeg_bin=ffmpeg_bin))
        else:
            for t in transform_ops:
                vfilters.extend(build_transform_filters(t, probe.width, probe.height, skip_inline_deshake=used_vidstab))
            # Denoise, deblur, low-light boost & WB run on native pixels BEFORE Lanczos upscaling
            for enh in enhance_ops:
                vfilters.extend(build_enhancement_filters(enh, ffmpeg_bin=ffmpeg_bin))
            vfilters.extend(build_scale_pad_or_reframe(target_w, target_h, probe.width, probe.height, smart_reframe, cx, cy))
            if clip.reverse:
                vfilters.append("reverse")
            if abs(clip.speed - 1.0) > 0.01:
                vfilters.append(f"setpts={1.0 / clip.speed:.4f}*PTS")
            vfilters.append(f"fps={target_fps:.2f}")

        for cg in color_ops:
            vfilters.extend(build_color_grade_filters(cg))
        vfilters.append("format=yuv420p")

        vf_str = ",".join(vfilters)

        if media_type == "image":
            cmd = [
                ffmpeg_bin,
                "-y",
                "-loop",
                "1",
                "-t",
                f"{seg_dur:.3f}",
                "-i",
                str(src_path),
                "-f",
                "lavfi",
                "-t",
                f"{seg_dur:.3f}",
                "-i",
                "anullsrc=channel_layout=stereo:sample_rate=48000",
                "-vf",
                vf_str,
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "18",
                "-c:a",
                "aac",
                "-ar",
                "48000",
                "-ac",
                "2",
                "-shortest",
                str(seg_out),
            ]
        else:
            raw_dur = max(0.2, clip.end_seconds - clip.start_seconds)
            afilters: list[str] = []
            if probe.has_audio and source_audio == "include":
                heard_source = True
                if clip.reverse:
                    afilters.append("areverse")
                if abs(clip.speed - 1.0) > 0.01:
                    # Chain atempo within [0.5..2.0] bounds
                    spd = clip.speed
                    while spd > 2.0:
                        afilters.append("atempo=2.0")
                        spd /= 2.0
                    while spd < 0.5:
                        afilters.append("atempo=0.5")
                        spd /= 0.5
                    afilters.append(f"atempo={spd:.4f}")
                if audio_filter_chain and not plan.voice_policy.restore_original_voice:
                    afilters.append(audio_filter_chain)
                afilters.append(f"aresample=48000:async=1,apad=whole_dur={seg_dur:.3f},atrim=0:{seg_dur:.3f},asetpts=PTS-STARTPTS")
                cmd = [
                    ffmpeg_bin,
                    "-y",
                    "-ss",
                    f"{effective_start:.3f}",
                    "-t",
                    f"{raw_dur:.3f}",
                    "-i",
                    str(effective_src),
                    "-vf",
                    vf_str,
                    "-af",
                    ",".join(afilters),
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-crf",
                    "18",
                    "-c:a",
                    "aac",
                    "-ar",
                    "48000",
                    "-ac",
                    "2",
                    str(seg_out),
                ]
            else:
                cmd = [
                    ffmpeg_bin,
                    "-y",
                    "-ss",
                    f"{effective_start:.3f}",
                    "-t",
                    f"{raw_dur:.3f}",
                    "-i",
                    str(effective_src),
                    "-f",
                    "lavfi",
                    "-t",
                    f"{seg_dur:.3f}",
                    "-i",
                    "anullsrc=channel_layout=stereo:sample_rate=48000",
                    "-vf",
                    vf_str,
                    "-map",
                    "0:v:0",
                    "-map",
                    "1:a:0",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-crf",
                    "18",
                    "-c:a",
                    "aac",
                    "-ar",
                    "48000",
                    "-ac",
                    "2",
                    "-shortest",
                    str(seg_out),
                ]

        _run_ffmpeg(cmd, cwd=work_dir)
        seg_probe = probe_media(seg_out, ffprobe_bin=ffprobe_bin)
        segment_paths.append(seg_out)
        segment_durations.append(seg_probe.duration_seconds or seg_dur)

    # Stage 2: Merge / Transition segments into base timeline
    if progress_cb:
        progress_cb(52.0, "Stitching clips and transitions")

    boundary_transitions = [op for op in transition_ops if op.at_seconds is None]
    timed_transitions = [op for op in transition_ops if op.at_seconds is not None]

    merged_path = work_dir / "merged_base.mp4"
    if len(segment_paths) == 1:
        merged_path = segment_paths[0]
    elif boundary_transitions:
        # Chain xfade + acrossfade sequentially
        inputs: list[str] = []
        for sp in segment_paths:
            inputs.extend(["-i", str(sp)])
        filter_parts: list[str] = []
        for n in range(len(segment_paths)):
            filter_parts.append(f"[{n}:v]setpts=PTS-STARTPTS,fps={target_fps:.4f}[segment{n}]")
        cur_v = "[segment0]"
        cur_a = "[0:a]"
        accum_dur = segment_durations[0]
        by_boundary = {tr.between_clip_index: tr for tr in boundary_transitions}
        for i in range(1, len(segment_paths)):
            tr = by_boundary.get(i - 1)
            if tr is None:
                # Speed splits without a transition must not inherit the next fade.
                filter_parts.append(f"{cur_v}[segment{i}]concat=n=2:v=1:a=0,fps={target_fps:.4f}[v{i}]")
                filter_parts.append(f"{cur_a}[{i}:a]concat=n=2:v=0:a=1[a{i}]")
                cur_v, cur_a = f"[v{i}]", f"[a{i}]"
                accum_dur += segment_durations[i]
                continue
            tr_name = resolve_xfade_name(tr.style)
            tr_dur = min(tr.duration_seconds, max(0.05, min(accum_dur, segment_durations[i]) * 0.4))
            audio_tr_dur = min(tr_dur + 0.35, min(accum_dur, segment_durations[i]) * 0.45) if tr.style in {"j_cut", "l_cut", "audio_crossfade"} else tr_dur
            offset = max(0.05, accum_dur - tr_dur)
            out_v = f"[v{i}]"
            out_a = f"[a{i}]"
            filter_parts.append(f"{cur_v}[segment{i}]xfade=transition={tr_name}:duration={tr_dur:.3f}:offset={offset:.3f}{out_v}")
            filter_parts.append(f"{cur_a}[{i}:a]acrossfade=d={audio_tr_dur:.3f}{out_a}")
            cur_v = out_v
            cur_a = out_a
            accum_dur = offset + segment_durations[i]

        cmd = [
            ffmpeg_bin,
            "-y",
            *inputs,
            "-filter_complex",
            ";".join(filter_parts),
            "-map",
            cur_v,
            "-map",
            cur_a,
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "18",
            "-c:a",
            "aac",
            "-ar",
            "48000",
            "-ac",
            "2",
            str(merged_path),
        ]
        _run_ffmpeg(cmd, cwd=work_dir)
    else:
        concat_file = work_dir / "concat.txt"
        concat_file.write_text(
            "\n".join(f"file '{p.name}'" for p in segment_paths),
            encoding="utf-8",
        )
        cmd = [
            ffmpeg_bin,
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            concat_file.name,
            "-c",
            "copy",
            str(merged_path),
        ]
        _run_ffmpeg(cmd, cwd=work_dir)

    base_probe = probe_media(merged_path, ffprobe_bin=ffprobe_bin)
    total_dur = base_probe.duration_seconds or sum(segment_durations)

    # Stage 2.5: Freeze frames inserted at requested timestamps while keeping audio/video synced
    if freeze_ops:
        fps_eff = raw_fps if raw_fps > 0 else float(base_probe.fps or 30.0)
        merged_path, total_dur = _apply_freeze_frames(
            merged_path, freeze_ops, work_dir, fps_eff, ffmpeg_bin, ffprobe_bin
        )

    # Stage 3: Compositing (Split screen / PIP / Range Stab / Timed Video / Overlays / Subtitles / Audio)
    if progress_cb:
        progress_cb(70.0, "Compositing overlays, subtitles, and audio mix")

    inputs = ["-i", str(merged_path)]
    next_idx = 1
    filter_parts = []
    cur_v = "[0:v]"
    cur_a = "[0:a]"
    target_fps = raw_fps if raw_fps > 0 else float(base_probe.fps or 30.0)

    # Range-only Stabilization ("Apply stabilisation only between 5 and 15 seconds")
    for t_op in transform_ops:
        for sri, sr in enumerate(t_op.stabilize_ranges[:4]):
            s0 = max(0.0, min(total_dur - 0.2, sr.start_seconds))
            s1 = min(total_dur, max(s0 + 0.2, sr.end_seconds))
            r_span = s1 - s0
            if r_span < 0.2:
                continue
            range_stab_out = work_dir / f"range_stab_{sri}.mp4"
            res_rs = render_stabilized_source_clip(
                src_path=merged_path,
                dst_path=range_stab_out,
                start_seconds=s0,
                raw_duration=r_span,
                level=sr.level if sr.level in STABILIZATION_PRESETS else "high",
                work_dir=work_dir,
                ffmpeg_bin=ffmpeg_bin,
            )
            if res_rs and res_rs.is_file():
                inputs.extend(["-i", str(res_rs)])
                rsi = next_idx
                next_idx += 1
                filter_parts.append(f"[{rsi}:v]setpts=PTS-STARTPTS+{s0:.3f}/TB[rsv_{sri}]")
                filter_parts.append(f"{cur_v}[rsv_{sri}]overlay=0:0:eof_action=pass:repeatlast=0:enable='between(t,{s0:.3f},{s1:.3f})'[v_rstab_{sri}]")
                cur_v = f"[v_rstab_{sri}]"
            else:
                preset = STABILIZATION_PRESETS.get(sr.level, STABILIZATION_PRESETS["high"])
                filter_parts.append(f"{cur_v}split=2[rsm_{sri}][rss_{sri}]")
                filter_parts.append(f"[rss_{sri}]deshake=rx={preset['deshake_rx']}:ry={preset['deshake_ry']}[rsd_{sri}]")
                filter_parts.append(f"[rsm_{sri}][rsd_{sri}]overlay=0:0:enable='between(t,{s0:.3f},{s1:.3f})'[v_rstab_{sri}]")
                cur_v = f"[v_rstab_{sri}]"

    # Timed Video Quality Adjustments ("Improve brightness from 10 to 20 seconds")
    for tvi, vop in enumerate(timed_video_ops[:6]):
        s0 = max(0.0, min(total_dur - 0.1, vop.start_seconds))
        s1 = min(total_dur, max(s0 + 0.15, vop.end_seconds))
        t_filters = build_timed_video_adjustment_filters(vop, ffmpeg_bin=ffmpeg_bin)
        if t_filters:
            filter_parts.append(f"{cur_v}split=2[tvm_{tvi}][tve_{tvi}]")
            filter_parts.append(f"[tve_{tvi}]{','.join(t_filters)}[tvo_{tvi}]")
            filter_parts.append(f"[tvm_{tvi}][tvo_{tvi}]overlay=0:0:enable='between(t,{s0:.3f},{s1:.3f})'[v_tv_{tvi}]")
            cur_v = f"[v_tv_{tvi}]"

    # Localized Transitions at Exact Timestamps ("Add a transition at 12 seconds")
    for lti, ltr in enumerate(timed_transitions[:6]):
        at_s = max(0.1, min(total_dur - 0.1, ltr.at_seconds or 1.0))
        half_d = max(0.15, min(1.0, ltr.duration_seconds * 0.5))
        t0 = max(0.0, at_s - half_d)
        t1 = min(total_dur, at_s + half_d)
        st_name = (ltr.style or "cross_dissolve").lower()
        filter_parts.append(f"{cur_v}split=2[ltm_{lti}][lte_{lti}]")
        if "flash" in st_name or "white" in st_name:
            f_str = "eq=brightness=0.38:contrast=0.88"
        elif "fade" in st_name or "black" in st_name:
            f_str = "eq=brightness=-0.42:contrast=0.85"
        elif "glitch" in st_name:
            f_str = "rgbashift=rh=10:bh=-10,eq=saturation=1.25"
        elif "zoom" in st_name or "whip" in st_name:
            f_str = f"crop=iw*0.85:ih*0.85:(iw-ow)/2:(ih-oh)/2,scale={target_w}:{target_h}:flags=lanczos"
        else:
            f_str = "gblur=sigma=5,eq=brightness=0.06:contrast=1.08"
        filter_parts.append(f"[lte_{lti}]{f_str}[lto_{lti}]")
        filter_parts.append(f"[ltm_{lti}][lto_{lti}]overlay=0:0:enable='between(t,{t0:.3f},{t1:.3f})'[v_ltr_{lti}]")
        cur_v = f"[v_ltr_{lti}]"

    # Optional Split-screen
    if split_ops and split_ops[0].secondary_source_id in source_paths:
        sec_path, _, _ = source_paths[split_ops[0].secondary_source_id]
        inputs.extend(["-i", str(sec_path)])
        si = next_idx
        next_idx += 1
        if split_ops[0].layout == "horizontal":
            half_w = (target_w // 2) // 2 * 2
            filter_parts.append(f"{cur_v}scale={half_w}:{target_h}:force_original_aspect_ratio=increase,crop={half_w}:{target_h}[spl_l]")
            filter_parts.append(f"[{si}:v]scale={half_w}:{target_h}:force_original_aspect_ratio=increase,crop={half_w}:{target_h}[spl_r]")
            filter_parts.append("[spl_l][spl_r]hstack=inputs=2[v_split]")
        else:
            half_h = (target_h // 2) // 2 * 2
            filter_parts.append(f"{cur_v}scale={target_w}:{half_h}:force_original_aspect_ratio=increase,crop={target_w}:{half_h}[spl_t]")
            filter_parts.append(f"[{si}:v]scale={target_w}:{half_h}:force_original_aspect_ratio=increase,crop={target_w}:{half_h}[spl_b]")
            filter_parts.append("[spl_t][spl_b]vstack=inputs=2[v_split]")
        cur_v = "[v_split]"

    # Optional Picture-in-Picture
    for pi_idx, pip in enumerate(pip_ops[:2]):
        if pip.overlay_source_id not in source_paths:
            continue
        pip_path, _, _ = source_paths[pip.overlay_source_id]
        inputs.extend(["-i", str(pip_path)])
        si = next_idx
        next_idx += 1
        pip_w = max(120, int(target_w * pip.scale_ratio) // 2 * 2)
        margin = max(24, int(min(target_w, target_h) * 0.04))
        pos_expr = {
            "top_left": f"{margin}:{margin}",
            "top_right": f"W-w-{margin}:{margin}",
            "bottom_left": f"{margin}:H-h-{margin}",
            "bottom_right": f"W-w-{margin}:H-h-{margin}",
        }[pip.position]
        end_t = pip.end_seconds if pip.end_seconds else total_dur
        filter_parts.append(f"[{si}:v]scale={pip_w}:-2[pip_s_{pi_idx}]")
        filter_parts.append(f"{cur_v}[pip_s_{pi_idx}]overlay={pos_expr}:enable='between(t,{pip.start_seconds:.2f},{end_t:.2f})'[v_pip_{pi_idx}]")
        cur_v = f"[v_pip_{pi_idx}]"

    # Optional Subtitles (burned ASS + SRT/VTT files exported alongside)
    srt_path: Path | None = None
    vtt_path: Path | None = None
    if sub_ops and subtitle_segments:
        clipped_subs = clip_segments_to_duration(subtitle_segments, total_dur)
        if clipped_subs:
            sub_cfg = sub_ops[0]
            clipped_subs = filter_and_translate_segments(
                clipped_subs,
                translate_to=sub_cfg.translate_to,
                important_only=(sub_cfg.style == "important_only"),
                important_keywords=sub_cfg.important_keywords,
                add_emoji=(sub_cfg.style == "emoji_captions"),
            )
            srt_path = write_srt(clipped_subs, work_dir / "subtitles.srt")
            vtt_path = write_vtt(clipped_subs, work_dir / "subtitles.vtt")
            if sub_cfg.burn_in:
                pos = "bottom" if sub_cfg.position == "auto_safe" else sub_cfg.position
                if sub_cfg.position == "auto_safe":
                    first_src_analysis = source_paths[trim_ops[0].source_id][2]
                    pos = first_src_analysis.get("safe_subtitle_zone", "bottom")
                write_ass(
                    clipped_subs,
                    work_dir / "subtitles.ass",
                    play_res_x=target_w,
                    play_res_y=target_h,
                    style_name=sub_cfg.style,
                    position=pos,
                    font_family=sub_cfg.font_family,
                    font_size=sub_cfg.font_size,
                    primary_color=sub_cfg.primary_color,
                    highlight_color=sub_cfg.highlight_color,
                    outline_color=sub_cfg.outline_color,
                    important_keywords=sub_cfg.important_keywords,
                    include_speaker_labels=sub_cfg.include_speaker_labels,
                )
                filter_parts.append(f"{cur_v}ass=subtitles.ass[v_sub]")
                cur_v = "[v_sub]"

    # Optional Text Overlay Cards (Pillow PNG RGBA overlay)
    for ti, top in enumerate(text_ops[:8]):
        card_png, cx, cy = render_overlay_card_png(top, target_w, target_h, work_dir / f"card_{ti}.png")
        inputs.extend(["-loop", "1", "-t", f"{total_dur:.3f}", "-i", card_png.name])
        si = next_idx
        next_idx += 1
        end_clamped = min(total_dur, max(top.start_seconds + 0.3, top.end_seconds))
        filter_parts.append(
            f"{cur_v}[{si}:v]overlay={cx}:{cy}:enable='between(t,{top.start_seconds:.2f},{end_clamped:.2f})'[v_txt_{ti}]"
        )
        cur_v = f"[v_txt_{ti}]"

    # Optional Autonomous Internet B-Roll / Speech-Matched Images & Videos
    for bi, bop in enumerate(broll_ops[:4]):
        bpath = Path(bop.source_path) if bop.source_path else ((broll_paths or {}).get(bop.keyword) if broll_paths else None)
        if not bpath or not bpath.is_file():
            continue
        start_t = max(0.0, min(bop.start_seconds, max(0.1, total_dur - 0.3)))
        end_t = max(start_t + 0.3, min(bop.end_seconds, total_dur))
        span_t = max(0.3, end_t - start_t)
        if bop.media_type == "video":
            inputs.extend(["-stream_loop", "-1", "-t", f"{span_t:.3f}", "-i", str(bpath)])
        else:
            inputs.extend(["-loop", "1", "-t", f"{total_dur:.3f}", "-i", str(bpath)])
        si = next_idx
        next_idx += 1
        if bop.mode == "cutaway":
            v_expr = f"[{si}:v]scale={target_w}:{target_h}:force_original_aspect_ratio=increase,crop={target_w}:{target_h},setsar=1"
            if bop.media_type == "video":
                v_expr += f",setpts=PTS-STARTPTS+{start_t:.3f}/TB"
            filter_parts.append(f"{v_expr}[broll_s_{bi}]")
            filter_parts.append(f"{cur_v}[broll_s_{bi}]overlay=0:0:enable='between(t,{start_t:.2f},{end_t:.2f})'[v_br_{bi}]")
        else:
            box_w = max(140, int(target_w * bop.scale_ratio) // 2 * 2)
            box_h = max(100, int(box_w * 0.75) // 2 * 2)
            margin = max(20, int(min(target_w, target_h) * 0.04))
            pos_expr = {
                "top_left": f"{margin}:{margin}",
                "top_right": f"W-w-{margin}:{margin}",
                "bottom_left": f"{margin}:H-h-{margin}",
                "bottom_right": f"W-w-{margin}:H-h-{margin}",
                "center": "(W-w)/2:(H-h)/2",
            }.get(bop.position, f"W-w-{margin}:{margin}")
            v_expr = f"[{si}:v]scale={box_w}:{box_h}:force_original_aspect_ratio=increase,crop={box_w}:{box_h},setsar=1"
            if bop.media_type == "video":
                v_expr += f",setpts=PTS-STARTPTS+{start_t:.3f}/TB"
            filter_parts.append(f"{v_expr}[broll_s_{bi}]")
            filter_parts.append(f"{cur_v}[broll_s_{bi}]overlay={pos_expr}:enable='between(t,{start_t:.2f},{end_t:.2f})'[v_br_{bi}]")
        cur_v = f"[v_br_{bi}]"

    # Optional Meme / Comedy Effects (Reaction Stickers, Zoom Punches, Camera Shake, Dramatic B&W)
    for mi, mop in enumerate(meme_ops[:4]):
        st = max(0.0, min(mop.at_seconds, max(0.1, total_dur - 0.3)))
        en = max(st + 0.3, min(st + mop.duration_seconds, total_dur))
        if mop.effect_type == "reaction_sticker":
            sticker_png = render_reaction_sticker_png(work_dir / f"meme_sticker_{mi}.png", mop.caption or "WHAT?!")
            inputs.extend(["-loop", "1", "-t", f"{total_dur:.3f}", "-i", sticker_png.name])
            si = next_idx
            next_idx += 1
            stk_w = max(160, int(target_w * 0.52) // 2 * 2)
            filter_parts.append(f"[{si}:v]scale={stk_w}:-1,format=rgba[stk_{mi}]")
            filter_parts.append(
                f"{cur_v}[stk_{mi}]overlay=(W-w)/2:H*0.14:enable='between(t,{st:.2f},{en:.2f})'[v_meme_{mi}]"
            )
            cur_v = f"[v_meme_{mi}]"
        elif mop.effect_type == "zoom_punch":
            filter_parts.append(f"{cur_v}split=2[vm_{mi}][vz_{mi}]")
            filter_parts.append(
                f"[vz_{mi}]crop=iw*0.80:ih*0.80:(iw-ow)/2:(ih-oh)/2,scale={target_w}:{target_h}:flags=lanczos[vzp_{mi}]"
            )
            filter_parts.append(f"[vm_{mi}][vzp_{mi}]overlay=0:0:enable='between(t,{st:.2f},{en:.2f})'[v_meme_{mi}]")
            cur_v = f"[v_meme_{mi}]"
        elif mop.effect_type == "camera_shake":
            filter_parts.append(f"{cur_v}split=2[vm_{mi}][vs_{mi}]")
            filter_parts.append(
                f"[vs_{mi}]crop=iw*0.92:ih*0.92:'(iw-ow)/2+10*sin(t*36)':'(ih-oh)/2+10*cos(t*44)',scale={target_w}:{target_h}[vsh_{mi}]"
            )
            filter_parts.append(f"[vm_{mi}][vsh_{mi}]overlay=0:0:enable='between(t,{st:.2f},{en:.2f})'[v_meme_{mi}]")
            cur_v = f"[v_meme_{mi}]"
        elif mop.effect_type in {"dramatic_bw", "freeze_reaction"}:
            filter_parts.append(f"{cur_v}split=2[vm_{mi}][vb_{mi}]")
            filter_parts.append(f"[vb_{mi}]hue=s=0,eq=contrast=1.24[vbw_{mi}]")
            filter_parts.append(f"[vm_{mi}][vbw_{mi}]overlay=0:0:enable='between(t,{st:.2f},{en:.2f})'[v_meme_{mi}]")
            cur_v = f"[v_meme_{mi}]"
        elif mop.effect_type == "headshot_flash":
            filter_parts.append(f"{cur_v}split=2[vm_{mi}][vf_{mi}]")
            filter_parts.append(
                f"[vf_{mi}]eq=brightness=0.22:contrast=1.22:saturation=1.28,"
                f"crop=iw*0.92:ih*0.92:'(iw-ow)/2+8*sin(t*48)':'(ih-oh)/2+8*cos(t*52)',scale={target_w}:{target_h}:flags=lanczos[vfout_{mi}]"
            )
            filter_parts.append(f"[vm_{mi}][vfout_{mi}]overlay=0:0:enable='between(t,{st:.2f},{en:.2f})'[v_meme_{mi}]")
            cur_v = f"[v_meme_{mi}]"
        elif mop.effect_type == "glitch_pulse":
            filter_parts.append(f"{cur_v}split=2[vm_{mi}][vg_{mi}]")
            filter_parts.append(f"[vg_{mi}]rgbashift=rh=9:bh=-9:rv=2:bv=-2,eq=saturation=1.22:contrast=1.12[vgout_{mi}]")
            filter_parts.append(f"[vm_{mi}][vgout_{mi}]overlay=0:0:enable='between(t,{st:.2f},{en:.2f})'[v_meme_{mi}]")
            cur_v = f"[v_meme_{mi}]"

    # Optional Camera Motion & Dynamic Retention Zooms (punch-in, cursor zoom, handheld)
    for ci, cop in enumerate(cam_ops[:6]):
        st = max(0.0, min(cop.at_seconds, max(0.1, total_dur - 0.3)))
        en = max(st + 0.3, min(st + cop.duration_seconds, total_dur))
        inv = 1.0 / max(1.05, min(1.8, cop.intensity))
        fx = max(0.15, min(0.85, cop.focus_x))
        fy = max(0.15, min(0.85, cop.focus_y))
        if cop.effect == "handheld":
            filter_parts.append(f"{cur_v}split=2[cm_{ci}][cs_{ci}]")
            filter_parts.append(
                f"[cs_{ci}]crop=iw*0.94:ih*0.94:'(iw-ow)/2+6*sin(t*14)':'(ih-oh)/2+5*cos(t*11)',scale={target_w}:{target_h}:flags=lanczos[cm_out_{ci}]"
            )
            filter_parts.append(f"[cm_{ci}][cm_out_{ci}]overlay=0:0:enable='between(t,{st:.2f},{en:.2f})'[v_cam_{ci}]")
        else:
            filter_parts.append(f"{cur_v}split=2[cm_{ci}][cz_{ci}]")
            crop_expr = (
                f"crop='trunc(iw*{inv:.3f}/2)*2':'trunc(ih*{inv:.3f}/2)*2':"
                f"'max(0,min(iw-ow,iw*{fx:.3f}-ow/2))':'max(0,min(ih-oh,ih*{fy:.3f}-oh/2))',"
                f"scale={target_w}:{target_h}:flags=lanczos"
            )
            filter_parts.append(f"[cz_{ci}]{crop_expr}[cm_out_{ci}]")
            filter_parts.append(f"[cm_{ci}][cm_out_{ci}]overlay=0:0:enable='between(t,{st:.2f},{en:.2f})'[v_cam_{ci}]")
        cur_v = f"[v_cam_{ci}]"

    # Optional Privacy Blur & Background Blur (faces / passwords / sensitive regions)
    for bi_p, pop in enumerate(blur_ops[:4]):
        st = max(0.0, min(pop.start_seconds, max(0.1, total_dur - 0.2)))
        en = min(total_dur, pop.end_seconds if pop.end_seconds else total_dur)
        if en <= st + 0.1:
            continue
        if pop.mode in {"background_blur", "background_replace"}:
            cw = max(120, int(target_w * 0.72) // 2 * 2)
            ch = max(120, int(target_h * 0.78) // 2 * 2)
            cx = (target_w - cw) // 2
            cy = (target_h - ch) // 2
            filter_parts.append(f"{cur_v}split=2[bg_raw_{bi_p}][fg_raw_{bi_p}]")
            if pop.mode == "background_replace":
                filter_parts.append(
                    f"[bg_raw_{bi_p}]gblur=sigma=20,eq=brightness=-0.05:saturation=0.25,"
                    f"drawbox=x=0:y=0:w=iw:h=ih:color=#1E1B4B@0.55:t=fill[bg_bl_{bi_p}]"
                )
            else:
                filter_parts.append(f"[bg_raw_{bi_p}]boxblur=16:2[bg_bl_{bi_p}]")
            filter_parts.append(f"[fg_raw_{bi_p}]crop={cw}:{ch}:{cx}:{cy}[fg_c_{bi_p}]")
            filter_parts.append(f"[bg_bl_{bi_p}][fg_c_{bi_p}]overlay={cx}:{cy}:enable='between(t,{st:.2f},{en:.2f})'[v_priv_{bi_p}]")
            cur_v = f"[v_priv_{bi_p}]"
        else:
            bx = max(0.0, min(0.85, pop.box_x))
            by = max(0.0, min(0.85, pop.box_y))
            bw = max(64, int(target_w * max(0.08, min(0.9, pop.box_w))) // 2 * 2)
            bh = max(48, int(target_h * max(0.08, min(0.9, pop.box_h))) // 2 * 2)
            px = max(0, min(target_w - bw, int(target_w * bx)))
            py = max(0, min(target_h - bh, int(target_h * by)))
            filter_parts.append(f"{cur_v}split=2[pm_{bi_p}][pb_{bi_p}]")
            filter_parts.append(f"[pb_{bi_p}]crop={bw}:{bh}:{px}:{py},boxblur=18:2[pbl_{bi_p}]")
            filter_parts.append(f"[pm_{bi_p}][pbl_{bi_p}]overlay={px}:{py}:enable='between(t,{st:.2f},{en:.2f})'[v_priv_{bi_p}]")
            cur_v = f"[v_priv_{bi_p}]"

    # Optional Motion Graphics (Progress Bar, Lower Thirds, Chapters, Subscribe/End Screen, QR, Charts)
    for gi, mop in enumerate(mg_ops[:8]):
        st = max(0.0, min(mop.start_seconds, max(0.1, total_dur - 0.2)))
        en = max(st + 0.3, min(mop.end_seconds, total_dur))
        if mop.graphic_kind == "progress_bar":
            color_hex = mop.accent_color if mop.accent_color.startswith("#") else "#A78BFA"
            filter_parts.append(
                f"{cur_v}drawbox=x=0:y=ih-8:w='iw*min(1,t/{max(0.5, total_dur):.3f})':h=8:color={color_hex}@0.92:t=fill[v_mg_{gi}]"
            )
            cur_v = f"[v_mg_{gi}]"
            continue
        if mop.graphic_kind in {"subscribe_cta", "bell_cta", "like_comment_share"}:
            engagement_frames(mop, target_w, target_h, work_dir, gi, en-st)
            inputs.extend(["-framerate", "24", "-i", f"cta{gi}_%03d.png"])
            filter_parts.append(f"[{next_idx}:v]setpts=PTS-STARTPTS+{st:.4f}/TB[cta{gi}]")
            next_idx += 1
            x = "W-w-W*0.05" if mop.position.endswith("right") else "(W-w)/2"
            y = "H*0.08" if mop.position.startswith("top") else "H-h-H*0.21"
            filter_parts.append(f"{cur_v}[cta{gi}]overlay=x='{x}':y='{y}':eof_action=pass:repeatlast=0:enable='between(t,{st:.4f},{en:.4f})'[v_mg_{gi}]")
            cur_v = f"[v_mg_{gi}]"
            continue
        mg_png, gx, gy = render_motion_graphic_png(mop, target_w, target_h, work_dir / f"mg_{gi}.png")
        inputs.extend(["-loop", "1", "-t", f"{total_dur:.3f}", "-i", mg_png.name])
        si = next_idx
        next_idx += 1
        x_expr = gx if mop.animation != "slide_left" else f"if(lt(t-{st:.2f},0.35),W-((W-({gx}))*(t-{st:.2f})/0.35),{gx})"
        filter_parts.append(f"{cur_v}[{si}:v]overlay=x='{x_expr}':y='{gy}':enable='between(t,{st:.2f},{en:.2f})'[v_mg_{gi}]")
        cur_v = f"[v_mg_{gi}]"

    # Optional Logo / User-requested Brand Watermark (with optional timestamp bounds)
    if logo_ops and logo_file_path and logo_file_path.is_file():
        for li, lop in enumerate(logo_ops[:3]):
            inputs.extend(["-loop", "1", "-t", f"{total_dur:.3f}", "-i", str(logo_file_path)])
            si = next_idx
            next_idx += 1
            logo_w = max(48, int(target_w * lop.scale_width_ratio) // 2 * 2)
            margin = max(20, int(min(target_w, target_h) * 0.035))
            pos_expr = {
                "top_left": f"{margin}:{margin}",
                "top_right": f"W-w-{margin}:{margin}",
                "bottom_left": f"{margin}:H-h-{margin}",
                "bottom_right": f"W-w-{margin}:H-h-{margin}",
            }[lop.position]
            filter_parts.append(
                f"[{si}:v]scale={logo_w}:-1,format=rgba,colorchannelmixer=aa={lop.opacity:.2f}[logo_s_{li}]"
            )
            if lop.start_seconds > 0 or lop.end_seconds is not None:
                l_end = min(total_dur, lop.end_seconds if lop.end_seconds is not None else total_dur)
                filter_parts.append(f"{cur_v}[logo_s_{li}]overlay={pos_expr}:enable='between(t,{lop.start_seconds:.2f},{l_end:.2f})'[v_logo_{li}]")
            else:
                filter_parts.append(f"{cur_v}[logo_s_{li}]overlay={pos_expr}[v_logo_{li}]")
            cur_v = f"[v_logo_{li}]"

    timed_pitch_ops = [op for op in timed_audio_ops if op.action == "pitch_shift" and abs(op.pitch_semitones) > 0.05] if source_audio == "include" else []
    if (abs(plan.voice_policy.pitch_semitones) > 0.01 or timed_pitch_ops) and not heard_source:
        raise ValueError("No source audio found to change. Select a video with sound.")

    # Timed Voice Adjustments (mute ranges & segment-scoped pitch shifting)
    mute_ops = [op for op in timed_audio_ops if op.action == "mute"]
    for mi_a, mop_a in enumerate(mute_ops[:6]):
        mst = max(0.0, min(total_dur - 0.05, mop_a.start_seconds))
        men = min(total_dur, max(mst + 0.05, mop_a.end_seconds))
        filter_parts.append(f"{cur_a}volume=enable='between(t,{mst:.3f},{men:.3f})':volume=0[a_tmute_{mi_a}]")
        cur_a = f"[a_tmute_{mi_a}]"

    for pi_a, pop_a in enumerate(timed_pitch_ops[:3]):
        pst = max(0.0, min(total_dur - 0.1, pop_a.start_seconds))
        pen = min(total_dur, max(pst + 0.1, pop_a.end_seconds))
        ratio = 2.0 ** (pop_a.pitch_semitones / 12.0)
        comp = max(0.5, min(2.0, 1.0 / ratio))
        seg_labels: list[str] = []
        split_labels: list[str] = []
        has_pre = pst > 0.04
        has_post = (total_dur - pen) > 0.04
        n_parts = 1 + (1 if has_pre else 0) + (1 if has_post else 0)
        if has_pre:
            split_labels.append(f"[apre_{pi_a}]")
        split_labels.append(f"[apmid_{pi_a}]")
        if has_post:
            split_labels.append(f"[apost_{pi_a}]")
        filter_parts.append(f"{cur_a}asplit={n_parts}{''.join(split_labels)}")
        if has_pre:
            filter_parts.append(f"[apre_{pi_a}]atrim=0:{pst:.3f},asetpts=PTS-STARTPTS[aspre_{pi_a}]")
            seg_labels.append(f"[aspre_{pi_a}]")
        filter_parts.append(
            f"[apmid_{pi_a}]atrim={pst:.3f}:{pen:.3f},asetpts=PTS-STARTPTS,"
            f"asetrate={int(round(48000 * ratio))},aresample=48000,atempo={comp:.4f}[asmid_{pi_a}]"
        )
        seg_labels.append(f"[asmid_{pi_a}]")
        if has_post:
            filter_parts.append(f"[apost_{pi_a}]atrim={pen:.3f}:{total_dur:.3f},asetpts=PTS-STARTPTS[aspost_{pi_a}]")
            seg_labels.append(f"[aspost_{pi_a}]")
        filter_parts.append(
            f"{''.join(seg_labels)}concat=n={len(seg_labels)}:v=0:a=1,apad=whole_dur={total_dur:.3f},atrim=0:{total_dur:.3f},asetpts=PTS-STARTPTS[a_tpitch_{pi_a}]"
        )
        cur_a = f"[a_tpitch_{pi_a}]"

    # Background Music (supports full-video track OR multiple timestamped cues + speech-ducking cues)
    duck_boost_ops = [op for op in timed_audio_ops if op.action in {"duck_music", "boost_music"}]
    if music_ops and music_file_path and music_file_path.is_file():
        for mi_idx, mop in enumerate(music_ops[:4]):
            m_st = max(0.0, min(total_dur - 0.1, mop.start_seconds))
            m_en = min(total_dur, mop.end_seconds if mop.end_seconds is not None else total_dur)
            cue_dur = max(0.2, m_en - m_st)
            fade_in = min(mop.fade_in_seconds, cue_dur * 0.35)
            fade_out = min(mop.fade_out_seconds, cue_dur * 0.35)
            fade_out_start = max(0.0, cue_dur - fade_out)
            delay_ms = int(round(m_st * 1000))
            inputs.extend(["-stream_loop", "-1", "-t", f"{cue_dur + 0.25:.3f}", "-i", str(music_file_path)])
            si = next_idx
            next_idx += 1
            music_chain = (
                f"[{si}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{cue_dur:.3f},asetpts=PTS-STARTPTS,"
                f"afade=t=in:st=0:d={fade_in:.2f},"
                f"afade=t=out:st={fade_out_start:.2f}:d={fade_out:.2f},"
                f"volume={mop.volume:.3f}"
            )
            if delay_ms > 0:
                music_chain += f",adelay={delay_ms}|{delay_ms}"
            music_chain += f",apad=whole_dur={total_dur:.3f},atrim=0:{total_dur:.3f},asetpts=PTS-STARTPTS"
            for db_op in duck_boost_ops:
                ds = max(0.0, min(total_dur - 0.05, db_op.start_seconds))
                de = min(total_dur, max(ds + 0.05, db_op.end_seconds))
                music_chain += f",volume=enable='between(t,{ds:.3f},{de:.3f})':volume={db_op.volume_factor:.3f}"
            music_chain += f"[bgm_{mi_idx}]"
            filter_parts.append(music_chain)
            if source_audio == "replace" and mi_idx == 0:
                filter_parts.append(f"[bgm_{mi_idx}]anull[a_mix_{mi_idx}]")
            elif mop.duck_under_speech and source_audio != "replace":
                filter_parts.append(f"{cur_a}asplit=2[voice_main_{mi_idx}][voice_sc_{mi_idx}]")
                filter_parts.append(f"[bgm_{mi_idx}][voice_sc_{mi_idx}]sidechaincompress=threshold=0.03:ratio=6:attack=80:release=450[bgm_ducked_{mi_idx}]")
                filter_parts.append(f"[voice_main_{mi_idx}][bgm_ducked_{mi_idx}]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[a_mix_{mi_idx}]")
            else:
                filter_parts.append(f"{cur_a}[bgm_{mi_idx}]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[a_mix_{mi_idx}]")
            cur_a = f"[a_mix_{mi_idx}]"

    # Optional Sound Effects & Environmental Ambience (rain, comedy SFX, whoosh, etc.)
    for sfi, sop in enumerate(sfx_ops[:5]):
        spath = Path(sop.source_path) if sop.source_path else ((sfx_paths or {}).get(sop.query) if sfx_paths else None)
        if not spath or not spath.is_file():
            continue
        clip_dur = min(total_dur - sop.start_seconds, sop.duration_seconds) if sop.loop else sop.duration_seconds
        clip_dur = max(0.25, clip_dur)
        if sop.loop:
            inputs.extend(["-stream_loop", "-1", "-t", f"{clip_dur + 0.25:.3f}", "-i", str(spath)])
        else:
            inputs.extend(["-i", str(spath)])
        si = next_idx
        next_idx += 1
        delay_ms = max(0, int(round(sop.start_seconds * 1000)))
        chain = (
            f"[{si}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{clip_dur:.3f},asetpts=PTS-STARTPTS,"
            f"afade=t=in:st=0:d=0.08,volume={sop.volume:.3f}"
        )
        if delay_ms > 0:
            chain += f",adelay={delay_ms}|{delay_ms}"
        chain += f"[sfx_{sfi}]"
        filter_parts.append(chain)
        filter_parts.append(f"{cur_a}[sfx_{sfi}]amix=inputs=2:duration=first:dropout_transition=1:normalize=0,alimiter=limit=0.92[a_sfx_{sfi}]")
        cur_a = f"[a_sfx_{sfi}]"

    # Final container & codec encode
    v_map = cur_v if cur_v != "[0:v]" else "0:v:0"
    a_map = cur_a if cur_a != "[0:a]" else "0:a:0"
    fmt = plan.export.format
    if fmt in {"mp3", "wav", "aac"}:
        # Audio-only export
        cmd = [ffmpeg_bin, "-y", *inputs]
        if filter_parts:
            cmd.extend(["-filter_complex", ";".join(filter_parts), "-map", a_map])
        else:
            cmd.extend(["-map", "0:a:0"])
        if fmt == "mp3":
            cmd.extend(["-c:a", "libmp3lame", "-b:a", f"{plan.export.audio_bitrate_kbps}k"])
        elif fmt == "wav":
            cmd.extend(["-c:a", "pcm_s16le"])
        else:
            cmd.extend(["-c:a", "aac", "-b:a", f"{plan.export.audio_bitrate_kbps}k"])
        cmd.append(str(output_path))
    elif fmt == "gif":
        cmd = [ffmpeg_bin, "-y", *inputs]
        if filter_parts:
            filter_parts.append(f"{cur_v}fps={min(15.0, target_fps):.1f},scale={min(720, target_w)}:-1:flags=lanczos[v_gif]")
            cmd.extend(["-filter_complex", ";".join(filter_parts), "-map", "[v_gif]", str(output_path)])
        else:
            cmd.extend(["-vf", f"fps={min(15.0, target_fps):.1f},scale={min(720, target_w)}:-1:flags=lanczos", str(output_path)])
    else:
        vcodec = plan.export.video_codec
        acodec = "libopus" if fmt == "webm" else plan.export.audio_codec
        if fmt == "webm" and vcodec not in {"libvpx-vp9"}:
            vcodec = "libvpx-vp9"
        cmd = [ffmpeg_bin, "-y", *inputs]
        if filter_parts:
            cmd.extend(["-filter_complex", ";".join(filter_parts), "-map", v_map, "-map", a_map])
        else:
            cmd.extend(["-map", "0:v:0", "-map", "0:a:0"])
        cmd.extend(["-c:v", vcodec])
        if vcodec in {"libx264", "libx265"}:
            if plan.export.custom_bitrate_kbps:
                kbps = plan.export.custom_bitrate_kbps
                cmd.extend(["-preset", "fast", "-b:v", f"{kbps}k", "-maxrate", f"{int(kbps * 1.2)}k", "-bufsize", f"{kbps * 2}k", "-pix_fmt", "yuv420p"])
            else:
                cmd.extend(["-preset", "fast", "-crf", str(plan.export.crf), "-pix_fmt", "yuv420p"])
        elif vcodec == "libvpx-vp9":
            cmd.extend(["-b:v", f"{plan.export.custom_bitrate_kbps}k" if plan.export.custom_bitrate_kbps else "0", "-crf", str(max(24, plan.export.crf + 6)), "-deadline", "realtime"])
        cmd.extend(["-c:a", acodec, "-b:a", f"{plan.export.audio_bitrate_kbps}k"])
        if fmt in {"mp4", "mov"}:
            cmd.extend(["-movflags", "+faststart"])
        cmd.append(str(output_path))

    if progress_cb:
        progress_cb(85.0, "Encoding final output")
    _run_ffmpeg(cmd, cwd=work_dir)

    final_probe = probe_media(output_path, ffprobe_bin=ffprobe_bin)
    if progress_cb:
        progress_cb(95.0, "Render complete")

    return RenderOutput(
        video_path=output_path,
        duration_seconds=final_probe.duration_seconds or total_dur,
        width=final_probe.width or target_w,
        height=final_probe.height or target_h,
        fps=final_probe.fps or target_fps,
        has_audio=final_probe.has_audio,
        srt_path=srt_path,
        vtt_path=vtt_path,
    )
