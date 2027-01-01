"""Comprehensive unit & real-video rendering tests for the AI YouTube Gaming Video Editing Engine."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from av_ai.agents.command_understanding import CommandUnderstandingAgent
from av_ai.agents.creative_director import direct_creative_plan
from av_ai.agents.editing_planner import build_editing_plan
from av_ai.agents.gaming_director import (
    GAMING_STYLE_PROFILES,
    build_gaming_edit_plan_elements,
    classify_game_and_category,
    detect_gameplay_events,
)
from av_ai.agents.style_presets import EDITING_STYLE_CATALOG
from av_ai.agents.youtube_assistant import generate_youtube_content_package
from av_audio.music.procedural_bgm import MOOD_CONFIGS, synthesize_authorized_bgm_wav
from av_backend.config import get_settings
from av_backend.schemas.editing_plan import (
    EditingPlanSchema,
    ExportSpec,
    GenerateSubtitlesOperation,
    MemeEffectOperation,
    MotionGraphicOperation,
    TrimOperation,
)
from av_backend.services.sound_search import synthesize_sfx_or_ambience_wav
from av_video.analysis.inspector import probe_media
from av_video.analysis.video_analyzer import analyze_video_content
from av_video.rendering.renderer import execute_editing_plan
from av_video.subtitles.subtitle_builder import SubtitleSegment, SubtitleWord, write_ass
from backend.tests.conftest import _generate_synthetic_speech_like_wav


def _make_gameplay_mp4(out_path: Path, duration: float = 15.0, fps: int = 60, width: int = 640, height: int = 360) -> Path:
    ffmpeg = get_settings().ffmpeg_path
    wav = out_path.with_suffix(".wav")
    _generate_synthetic_speech_like_wav(wav, duration=duration, freq_hz=175.0)
    t1 = round(duration * 0.4, 2)
    t2 = round(duration * 0.3, 2)
    t3 = round(duration - t1 - t2, 2)
    cmd = [
        ffmpeg, "-y",
        "-f", "lavfi", "-i", f"color=c=#1D4ED8:s={width}x{height}:d={t1}:r={fps}",
        "-f", "lavfi", "-i", f"color=c=#DC2626:s={width}x{height}:d={t2}:r={fps}",
        "-f", "lavfi", "-i", f"color=c=#0F172A:s={width}x{height}:d={t3}:r={fps}",
        "-i", str(wav),
        "-filter_complex", "[0:v][1:v][2:v]concat=n=3:v=1:a=0,format=yuv420p[v]",
        "-map", "[v]", "-map", "3:a",
        "-c:v", "libx264", "-preset", "ultrafast",
        "-c:a", "aac", "-ar", "48000", "-shortest",
        str(out_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=90, shell=False)
    wav.unlink(missing_ok=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr)
    return out_path


def test_game_classification_and_all_ten_gaming_styles():
    assert len(EDITING_STYLE_CATALOG) == 30
    assert len(GAMING_STYLE_PROFILES) == 10
    expected_styles = {
        "professional_gameplay", "funny_gaming", "cinematic_gaming", "competitive_gaming",
        "gaming_highlights", "horror_gaming", "gaming_walkthrough", "gaming_montage",
        "story_based_gaming", "gaming_commentary",
    }
    assert set(GAMING_STYLE_PROFILES.keys()) == expected_styles

    assert classify_game_and_category("BGMI erangel clutch chicken dinner", [], "")["game"] == "BGMI"
    assert classify_game_and_category("Free Fire one tap booyah bermuda", [], "")["game"] == "Free Fire"
    assert classify_game_and_category("GTA V heist mission los santos", [], "")["game"] == "GTA"
    assert classify_game_and_category("Minecraft survival creeper diamond", [], "")["game"] == "Minecraft"
    assert classify_game_and_category("Valorant ranked ace vandal clutch", [], "")["game"] == "Valorant"
    assert classify_game_and_category("Horror game scary jumpscare bhoot", [], "")["game"] == "Horror"
    assert classify_game_and_category("Forza racing drift nitro lap", [], "")["game"] == "Racing"


@pytest.mark.asyncio
async def test_gaming_preservation_no_autostab_and_grounded_events():
    cmd = CommandUnderstandingAgent()
    intent = await cmd.parse(
        "Edit this BGMI competitive gaming video with Hinglish subtitles and keep original voice",
        has_existing_plan=False,
        explicit_editing_style="gaming",
    )
    assert intent.gaming_mode is True
    assert intent.gaming_style == "competitive_gaming"
    assert intent.game_title == "BGMI"
    assert intent.preserve_duration is True
    assert intent.target_duration_seconds is None

    quiet_analysis = {
        "duration_seconds": 30.0,
        "width": 1280,
        "height": 720,
        "fps": 60.0,
        "quality_flags": {"has_shaky_scenes": True},
        "stabilization_profile": {"shake_score": 0.48, "is_shaky": True, "recommended_level": "high"},
        "quality_profile": {"overall_quality": "high", "needs_denoise": False, "needs_deblur": False, "needs_low_light": False, "needs_highlight_recovery": False, "needs_flicker_reduction": False},
        "transcript": [
            {"start": 4.0, "end": 6.0, "text": "Are bhai one tap headshot op bolte"},
            {"start": 16.0, "end": 18.0, "text": "Chicken dinner victory jeet gaye"},
        ],
    }
    direction = direct_creative_plan(intent, [quiet_analysis])
    assert direction.gaming_mode is True
    assert direction.stabilize is False
    assert direction.stabilization_strength == "none"

    plan, _ = build_editing_plan(
        project_id="pgame",
        intent=intent,
        direction=direction,
        media_items=[{"id": "m1", "media_type": "video", "original_filename": "bgmi.mp4", "duration_seconds": 30.0, "width": 1280, "height": 720, "analysis_json": quiet_analysis}],
    )
    assert plan.gaming_mode is True
    assert plan.preserve_duration is True
    assert plan.export.fps == 0.0
    assert plan.voice_policy.voice_isolation is False
    assert plan.voice_policy.preserve_original_voice is True
    assert 29.0 <= (plan.expected_duration_seconds or 0.0) <= 31.0
    assert any(getattr(op, "graphic_kind", "") == "gaming_intro" for op in plan.operations)
    assert any(getattr(op, "graphic_kind", "") == "kill_counter" for op in plan.operations)
    assert any(getattr(op, "graphic_kind", "") == "achievement_badge" for op in plan.operations)
    assert any(getattr(op, "graphic_kind", "") == "gaming_outro" for op in plan.operations)
    assert plan.gaming_profile["end_screen_window_seconds"] >= 5.0

    empty_events = detect_gameplay_events([{"duration_seconds": 20.0, "transcript": [], "gaming_telemetry": {}, "audio": {}}], 20.0)
    assert not any(e.event_type in {"kill", "headshot", "victory"} for e in empty_events)


def test_gaming_audio_subtitles_render_thumbnails_and_seo_15s_60fps(tmp_path: Path):
    settings = get_settings()
    src = _make_gameplay_mp4(tmp_path / "bgmi_15s_60fps.mp4", duration=15.0, fps=60, width=640, height=360)
    analysis = analyze_video_content(src, ffmpeg_bin=settings.ffmpeg_path, ffprobe_bin=settings.ffprobe_path)
    assert "gaming_telemetry" in analysis
    assert analysis["gaming_telemetry"]["red_alert_timestamps"]

    for mood in ("gaming", "action", "suspense", "horror", "victory", "comedy"):
        assert mood in MOOD_CONFIGS
    bgm = synthesize_authorized_bgm_wav(tmp_path / "g_bgm.wav", mood="action", duration_seconds=6.0)
    assert bgm.is_file() and bgm.stat().st_size > 10000
    for fx in ("headshot impact", "kill ping", "glitch burst", "jumpscare horror sting"):
        sp = synthesize_sfx_or_ambience_wav(tmp_path / f"{fx.replace(' ', '_')}.wav", effect_kind=fx, duration_seconds=0.8)
        assert sp.is_file() and sp.stat().st_size > 5000

    segs = [
        SubtitleSegment(
            start=1.0, end=4.0, text="Are bhai headshot OP bolte!",
            words=[
                SubtitleWord("Are", 1.0, 1.4), SubtitleWord("bhai", 1.4, 1.9),
                SubtitleWord("headshot", 1.9, 2.7), SubtitleWord("OP", 2.7, 3.2),
                SubtitleWord("bolte!", 3.2, 4.0),
            ],
        )
    ]
    ass_path = write_ass(segs, tmp_path / "gaming.ass", play_res_x=640, play_res_y=360, style_name="gaming_neon")
    assert "HEADSHOT" in ass_path.read_text(encoding="utf-8")

    bundle = build_gaming_edit_plan_elements(
        instruction="Funny Gaming BGMI highlight video with Hinglish reactions",
        gaming_style_hint="funny_gaming",
        media_analyses=[{**analysis, "transcript": [{"start": 5.5, "end": 7.5, "text": "are bhai headshot funny fail"}]}],
        total_duration=15.0,
        brand_profile={"name": "ProGamerIN", "accent_color": "#22D3EE"},
    )
    out_mp4 = tmp_path / "bgmi_edited.mp4"
    plan = EditingPlanSchema(
        project_id="pg_render",
        instruction="Edit BGMI 15s gaming clip",
        editing_style="gaming",
        gaming_mode=True,
        gaming_profile=bundle.gaming_profile,
        aspect_ratio="original",
        resolution={"width": 640, "height": 360, "label": "480p"},
        export=ExportSpec(fps=0.0),
        expected_duration_seconds=15.0,
        operations=[
            TrimOperation(source_id="s1", start_seconds=0.0, end_seconds=15.0),
            GenerateSubtitlesOperation(style="gaming_neon", position="bottom"),
            MemeEffectOperation(effect_type="headshot_flash", caption="HEADSHOT!", at_seconds=5.5, duration_seconds=0.8),
            MotionGraphicOperation(graphic_kind="gaming_intro", title="PROGAMERIN", subtitle="BGMI • HIGHLIGHTS", start_seconds=0.2, end_seconds=2.4, position="top_left"),
            MotionGraphicOperation(graphic_kind="like_comment_share", title="Drop a Like!", items=["like"], start_seconds=3.5, end_seconds=5.8, position="bottom_right"),
            MotionGraphicOperation(graphic_kind="gaming_outro", title="GG • THANKS FOR WATCHING", subtitle="End Screen Area", start_seconds=12.0, end_seconds=14.9, position="full"),
        ],
    )
    render_out = execute_editing_plan(
        plan=plan,
        source_paths={"s1": (src, "video", analysis)},
        work_dir=tmp_path / "work",
        output_path=out_mp4,
        subtitle_segments=segs,
        ffmpeg_bin=settings.ffmpeg_path,
        ffprobe_bin=settings.ffprobe_path,
    )
    p = probe_media(out_mp4, ffprobe_bin=settings.ffprobe_path)
    assert p.has_video and p.has_audio
    assert 14.3 <= p.duration_seconds <= 15.7, f"Expected ~15s preserved, got {p.duration_seconds}"
    assert p.fps >= 58.0, f"Expected original 60 FPS preserved, got {p.fps}"
    assert render_out.srt_path and render_out.srt_path.is_file()

    yt_pkg = generate_youtube_content_package(
        project_title="BGMI Ranked Match",
        instruction="BGMI highlights with Hindi commentary",
        rendered_video_path=out_mp4,
        work_dir=tmp_path / "yt",
        duration_seconds=p.duration_seconds,
        chapters=bundle.chapters,
        transcript_segments=segs,
        brand_profile={"name": "ProGamerIN", "accent_color": "#22D3EE"},
        media_analyses=[analysis],
        ffmpeg_bin=settings.ffmpeg_path,
        gaming_profile=bundle.gaming_profile,
    )
    assert len(yt_pkg["titles"]) == 5
    assert len(yt_pkg["thumbnail_variants"]) == 3
    assert [v["style"] for v in yt_pkg["thumbnail_variants"]] == ["gaming_bold", "gaming_minimal", "gaming_cinematic"]
    assert all(Path(v["path"]).is_file() and Path(v["path"]).read_bytes()[:2] == b"\xff\xd8" for v in yt_pkg["thumbnail_variants"])
    assert "BGMI" in yt_pkg["titles"][0]
    assert yt_pkg["pinned_comment"]
