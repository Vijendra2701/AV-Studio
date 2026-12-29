"""Comprehensive tests for the Professional Autonomous YouTube Video Editing Engine (v1.0.5)."""

from __future__ import annotations

import subprocess
import wave
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from sqlalchemy import select

from av_ai.agents.broll_agent import extract_broll_cues
from av_ai.agents.command_understanding import CommandUnderstandingAgent, ParsedCommandIntent
from av_ai.agents.creative_director import resolve_dimensions
from av_ai.agents.multicam_tutorial_agent import (
    build_multicam_and_tutorial_plan,
    compute_audio_sync_offset_seconds,
)
from av_ai.agents.retention_agent import plan_retention_edits
from av_ai.agents.style_presets import EDITING_STYLE_CATALOG, resolve_editing_style
from av_ai.agents.youtube_assistant import generate_youtube_content_package
from av_ai.agents.youtube_director import build_youtube_structure
from av_audio.analysis.audio_analyzer import (
    analyze_audio_stream,
    compute_clean_speech_spans,
    detect_filler_and_repeat_spans,
)
from av_audio.enhancement.audio_enhancer import build_voice_audio_filter_chain
from av_backend.config import get_settings
from av_backend.database.models import ProcessingJob, SourceMedia
from av_backend.database.session import session_scope
from av_backend.schemas.editing_plan import (
    CameraMotionOperation,
    ColorGradeOperation,
    EditingPlanSchema,
    ExportSpec,
    GenerateSubtitlesOperation,
    MemeEffectOperation,
    MotionGraphicOperation,
    PrivacyBlurOperation,
    TransitionOperation,
    TrimOperation,
    VoicePreservationPolicy,
)
from av_backend.services.sound_search import synthesize_sfx_or_ambience_wav
from av_backend.workers.job_runner import execute_job_by_id
from av_video.analysis.inspector import probe_media
from av_video.effects.filter_builder import COLOR_PRESET_PARAMS, build_enhancement_filters
from av_video.graphics.motion_graphics import render_motion_graphic_png
from av_video.rendering.renderer import execute_editing_plan
from av_video.subtitles.subtitle_builder import SubtitleSegment, filter_and_translate_segments
from av_video.transitions import SAFE_XFADE_MAP
from backend.tests.conftest import generate_test_mp4
from backend.tests.test_end_to_end_scenarios import _register_and_login


def _make_pulsed_mp4(path: Path, pulse_at: float = 1.5, duration: float = 4.0) -> Path:
    """Create an MP4 with a distinct audio burst at `pulse_at` seconds for sync cross-correlation tests."""
    ffmpeg = get_settings().ffmpeg_path
    sr = 16000
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    sig = 0.05 * np.sin(2 * np.pi * 220.0 * t)
    mask = (t >= pulse_at) & (t < pulse_at + 0.35)
    sig[mask] = 0.75 * np.sin(2 * np.pi * 880.0 * t[mask])
    pcm = (np.clip(sig, -1.0, 1.0) * 32767).astype(np.int16)
    wav = path.with_suffix(".sync.wav")
    with wave.open(str(wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())

    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"testsrc=size=320x240:rate=24:duration={duration}",
            "-i",
            str(wav),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(path),
        ],
        capture_output=True,
        check=True,
        shell=False,
    )
    wav.unlink(missing_ok=True)
    return path


def _make_60hz_hum_wav(path: Path, duration: float = 2.0) -> Path:
    sr = 16000
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    sig = 0.25 * np.sin(2 * np.pi * 60.0 * t) + 0.25 * np.sin(2 * np.pi * 220.0 * t)
    pcm = (np.clip(sig, -1.0, 1.0) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return path


def test_all_30_editing_styles_and_transitions_and_color_presets():
    assert len(EDITING_STYLE_CATALOG) == 30
    required_ids = {
        "professional_youtube",
        "cinematic",
        "educational",
        "documentary",
        "talking_head",
        "podcast",
        "interview",
        "funny_meme",
        "gaming",
        "travel_vlog",
        "daily_vlog",
        "tech_review",
        "product_review",
        "product_ad",
        "luxury_ad",
        "corporate",
        "wedding",
        "motivational",
        "storytelling",
        "news",
        "tutorial",
        "fitness",
        "food_cooking",
        "fashion",
        "real_estate",
        "business_finance",
        "youtube_shorts",
        "instagram_reels",
        "minimal_professional",
        "auto_ai_director",
    }
    assert set(EDITING_STYLE_CATALOG.keys()) == required_ids

    # Auto AI director resolution from instruction + platform
    yt_prof = resolve_editing_style("auto_ai_director", "youtube_video", "Make a tech review about smartphones", [])
    assert yt_prof.style_id == "tech_review"

    ad_prof = resolve_editing_style("auto_ai_director", "instagram_reel", "Luxury gold watch commercial ad", [])
    assert ad_prof.style_id == "luxury_ad"

    # Expanded transitions & color presets
    for tr in ("dip_to_black", "dip_to_white", "whip_pan", "light_leak", "film_burn", "j_cut", "l_cut", "match_cut", "jump_cut"):
        assert tr in SAFE_XFADE_MAP

    for cp in ("teal_orange", "bright_youtube", "luxury", "dark_cinematic", "documentary", "travel", "wedding", "product_ad"):
        assert cp in COLOR_PRESET_PARAMS


def test_filler_repeat_detection_audio_dsp_and_30_sfx(tmp_path: Path):
    transcript = [
        {"start": 0.0, "end": 0.4, "text": "um", "words": [{"word": "um", "start": 0.0, "end": 0.35}]},
        {"start": 0.5, "end": 2.0, "text": "Welcome to the video", "words": []},
        {"start": 2.1, "end": 3.2, "text": "Welcome to the video", "words": []},
        {"start": 3.4, "end": 4.2, "text": "Let us learn editing", "words": []},
    ]
    filler_res = detect_filler_and_repeat_spans(transcript)
    assert len(filler_res["filler_spans"]) == 1
    assert len(filler_res["repeat_spans"]) == 1

    kept = compute_clean_speech_spans(
        total_duration=5.0,
        silence_spans=[{"start": 4.4, "end": 5.0}],
        cut_spans=filler_res["filler_spans"] + filler_res["repeat_spans"],
        min_keep_dur=0.5,
    )
    assert len(kept) >= 1
    # Filler (0.0-0.4) and duplicate sentence (2.1-3.2) are excised cleanly
    assert all(not (s <= 0.2 <= e) for s, e in kept)
    assert all(not (s <= 2.6 <= e) for s, e in kept)

    # Hum detection + wind/hum/isolation filter chain
    hum_wav = _make_60hz_hum_wav(tmp_path / "hum60.wav")
    diag = analyze_audio_stream(hum_wav, work_dir=tmp_path, ffmpeg_bin=get_settings().ffmpeg_path, ffprobe_bin=get_settings().ffprobe_path)
    assert diag["hum_detected"] is True

    fc = build_voice_audio_filter_chain(
        VoicePreservationPolicy(wind_reduction=True, hum_removal=True, voice_isolation=True)
    )
    assert fc is not None and "bandreject=f=60" in fc and "highpass=f=125" in fc and "highpass=f=95" in fc

    # Expanded 30-category SFX synthesis
    for q in ("whoosh transition", "suspense riser", "bass impact", "heartbeat", "notification bell", "keyboard typing", "rain sound", "cartoon boing"):
        sfx_path = synthesize_sfx_or_ambience_wav(tmp_path / f"{q.replace(' ', '_')}.wav", effect_kind=q, duration_seconds=0.8)
        assert sfx_path.is_file() and sfx_path.stat().st_size > 1000


def test_graphics_qr_retention_broll_subtitles_and_multicam_sync(tmp_path: Path):
    # Real QR code graphic & lower third PNG generation
    qr_png, _, _ = render_motion_graphic_png(
        MotionGraphicOperation(
            graphic_kind="qr_card",
            title="Scan Website",
            subtitle="avstudio.ai",
            url_for_qr="https://github.com/Vijendra2701/AV-Studio",
        ),
        720,
        1280,
        tmp_path / "qr.png",
    )
    assert qr_png.is_file()
    with Image.open(qr_png) as im:
        assert im.mode == "RGBA" and im.size[0] >= 150

    lt_png, _, _ = render_motion_graphic_png(
        MotionGraphicOperation(
            graphic_kind="subscribe_cta",
            title="AV Studio Creator",
            subtitle="Subscribe for weekly guides",
        ),
        1280,
        720,
        tmp_path / "lower.png",
    )
    assert lt_png.is_file()

    # Audio cross-correlation sync offset measurement between two cameras
    cam_a = _make_pulsed_mp4(tmp_path / "cam_a.mp4", pulse_at=1.0, duration=4.0)
    cam_b = _make_pulsed_mp4(tmp_path / "cam_b.mp4", pulse_at=1.5, duration=4.0)
    offset = compute_audio_sync_offset_seconds(cam_a, cam_b, tmp_path, ffmpeg_bin=get_settings().ffmpeg_path)
    # cam_a pulse at 1.0s vs cam_b pulse at 1.5s => lag near -0.5s
    assert abs(offset - (-0.5)) <= 0.15

    # Subtitle polish + translation + important-only filter
    segs = [
        SubtitleSegment(start=0.0, end=1.2, text="hello creator"),
        SubtitleSegment(start=1.3, end=3.0, text="important money secret tip for your business today"),
    ]
    tr = filter_and_translate_segments(segs, translate_to="hi", important_only=True, add_emoji=True)
    assert any("पैसा" in s.text or "महत्वपूर्ण" in s.text for s in tr)

    # End-to-end FFmpeg render of YouTube structure + retention + camera zoom + privacy blur + freeze reaction
    yt_intent = ParsedCommandIntent(
        raw_instruction="Create a YouTube tutorial with chapters, subscribe button, like and share, end screen, progress bar, and blur password",
        detected_language="en",
        is_revision=False,
        revision_scope="full",
        editing_style="professional_youtube",
        youtube_mode=True,
    )
    yt = build_youtube_structure(
        intent=yt_intent,
        media_analyses=[
            {
                "transcript": [
                    {"start": 0.2, "end": 2.5, "text": "Step 1 technology setup"},
                    {"start": 3.0, "end": 6.0, "text": "Core architecture breakdown"},
                ]
            }
        ],
        total_duration=10.5,
        brand_profile={"name": "TechChannel", "website": "https://example.org", "accent_color": "#7C3AED"},
        youtube_mode=True,
    )
    assert len(yt.chapters) >= 2 and len(yt.graphics) >= 2

    ret_cameras, ret_graphics, _ret_sfx = plan_retention_edits(
        style=EDITING_STYLE_CATALOG["professional_youtube"],
        media_analyses=[],
        total_duration=4.0,
        accent_color="#7C3AED",
        explicit_retention=True,
    )
    assert any(op.effect in {"fast_punch_in", "dynamic_zoom"} for op in ret_cameras)

    plan = EditingPlanSchema(
        project_id="yt_render_test",
        instruction="Full render test with graphics, camera zoom, privacy blur, teal_orange, and original FPS",
        creative_style="professional_youtube",
        editing_style="professional_youtube",
        target_platform="youtube_video",
        aspect_ratio="16:9",
        resolution=resolve_dimensions("16:9", "480p"),
        youtube_mode=True,
        chapters=yt.chapters,
        operations=[
            TrimOperation(source_id="src_a", start_seconds=0.0, end_seconds=4.0),
            ColorGradeOperation(preset="teal_orange", saturation=1.15),
            *yt.graphics[:2],
            *ret_graphics,
            *ret_cameras,
            PrivacyBlurOperation(mode="sensitive_region", box_x=0.25, box_y=0.40, box_w=0.45, box_h=0.18),
            MemeEffectOperation(effect="freeze_reaction", at_seconds=2.5, duration_seconds=0.5),
            GenerateSubtitlesOperation(style="youtube_shorts", highlight_color="#FACC15", important_keywords=["technology"]),
        ],
        export=ExportSpec(format="mp4", fps=0.0, crf=24),
    )

    out_mp4 = tmp_path / "rendered_yt.mp4"
    res = execute_editing_plan(
        plan=plan,
        source_paths={"src_a": (cam_a, "video", {"safe_subtitle_zone": "bottom"})},
        work_dir=tmp_path / "work",
        output_path=out_mp4,
        subtitle_segments=segs,
        ffmpeg_bin=get_settings().ffmpeg_path,
        ffprobe_bin=get_settings().ffprobe_path,
    )
    assert out_mp4.is_file() and res.width == 852 and res.height == 480 and abs(res.fps - 24.0) < 0.2
    probe = probe_media(out_mp4, ffprobe_bin=get_settings().ffprobe_path)
    assert probe.has_video and probe.duration_seconds >= 3.2

    # Grounded YouTube Content Assistant package + thumbnail
    yt_pkg = generate_youtube_content_package(
        project_title="Technology Setup Guide",
        instruction=plan.instruction,
        rendered_video_path=out_mp4,
        work_dir=tmp_path / "yt_pkg",
        duration_seconds=res.duration_seconds,
        chapters=yt.chapters,
        transcript_segments=segs,
        brand_profile={"name": "TechChannel", "website": "https://example.org", "accent_color": "#7C3AED"},
        ffmpeg_bin=get_settings().ffmpeg_path,
    )
    assert len(yt_pkg["titles"]) >= 2 and "Chapters:" in yt_pkg["description"]
    assert yt_pkg["thumbnail_path"] and Path(yt_pkg["thumbnail_path"]).is_file()


@pytest.mark.asyncio
async def test_command_parser_style_filler_and_broll_topics():
    agent = CommandUnderstandingAgent()
    intent = await agent.parse(
        "Create a professional YouTube tech review video, remove um uh filler words, add yellow captions translated to hindi, remove black borders, blur password, and fix wind noise",
        has_existing_plan=False,
    )
    assert intent.editing_style == "tech_review"
    assert intent.youtube_mode is True
    assert intent.filler_removal_requested is True
    assert intent.subtitle_translate_to == "hi"
    assert intent.subtitle_highlight_color == "#FACC15"
    assert intent.remove_black_borders is True
    assert intent.wind_reduction is True

    broll_ops = extract_broll_cues(intent, [{"transcript": [{"start": 0.5, "end": 2.5, "text": "Investing money in AI technology and mountain travel"}]}], 6.0)
    assert any("finance" in op.keyword or "technology" in op.keyword or "mountain" in op.keyword for op in broll_ops)


@pytest.mark.asyncio
async def test_e2e_youtube_assistant_undo_redo_compare_duplicate_and_export(test_app):
    _app, client, tmp_path = test_app
    headers, _ = await _register_and_login(client, "ytcreator@example.com")

    # Capabilities check includes 30 styles + youtube_assistant_enabled
    cap_res = await client.get("/api/v1/system/capabilities")
    assert cap_res.status_code == 200
    assert cap_res.json()["editing_styles_count"] == 30
    assert cap_res.json()["youtube_assistant_enabled"] is True

    # Create Brand Kit with website for QR & thumbnail accent
    brand_res = await client.post(
        "/api/v1/brand-kits",
        headers=headers,
        json={"name": "CreatorLab", "tagline": "Learn Fast", "website": "https://creatorlab.example", "accent_color": "#7C3AED"},
    )
    assert brand_res.status_code == 201
    brand_id = brand_res.json()["id"]

    # Create Project & Upload video
    proj_res = await client.post(
        "/api/v1/projects",
        headers=headers,
        json={"title": "YouTube Guide", "target_platform": "youtube_video", "aspect_ratio": "16:9", "brand_profile_id": brand_id},
    )
    assert proj_res.status_code == 201
    project_id = proj_res.json()["id"]

    raw_mp4 = generate_test_mp4(tmp_path / "creator_clip.mp4", duration=6.0, width=640, height=360)
    raw_bytes = raw_mp4.read_bytes()
    init_res = await client.post(
        "/api/v1/media/upload/init",
        headers=headers,
        json={
            "project_id": project_id,
            "media_type": "video",
            "filename": "creator_clip.mp4",
            "mime_type": "video/mp4",
            "total_size_bytes": len(raw_bytes),
            "chunk_size_bytes": max(65536, len(raw_bytes)),
        },
    )
    assert init_res.status_code == 200
    upload_id = init_res.json()["upload_id"]
    up_res = await client.put(
        f"/api/v1/media/upload/{upload_id}/chunk?chunk_index=0",
        headers=headers,
        files={"file": ("creator_clip.mp4", raw_bytes, "application/octet-stream")},
    )
    assert up_res.status_code == 200
    comp_res = await client.post(f"/api/v1/media/upload/{upload_id}/complete", headers=headers)
    assert comp_res.status_code == 200

    # Version 1: Professional YouTube edit with SEO package
    edit1 = await client.post(
        f"/api/v1/projects/{project_id}/edit",
        headers=headers,
        json={
            "instruction": "Create a professional YouTube video with chapters, bright youtube colors, subscribe button, and progress bar",
            "target_platform": "youtube_video",
            "aspect_ratio": "16:9",
            "editing_style": "professional_youtube",
            "generate_youtube_package": True,
            "internet_search_enabled": False,
        },
    )
    assert edit1.status_code == 202
    job1_id = edit1.json()[0]["id"]
    await execute_job_by_id(job1_id)

    # Fetch YouTube Content Assistant Package & signed JPEG thumbnail
    yt_res = await client.get(f"/api/v1/projects/{project_id}/youtube-assistant", headers=headers)
    assert yt_res.status_code == 200
    yt_body = yt_res.json()
    assert len(yt_body["titles"]) >= 2 and yt_body["chapters"]
    assert yt_body["thumbnail_url"]
    thumb_path_part = "/" + yt_body["thumbnail_url"].split("/api/", 1)[1]
    thumb_dl = await client.get("/api/" + thumb_path_part.lstrip("/"))
    assert thumb_dl.status_code == 200 and thumb_dl.content[:2] == b"\xff\xd8"

    # Version 2: Conversational revision (teal_orange + deeper voice)
    edit2 = await client.post(
        f"/api/v1/projects/{project_id}/edit",
        headers=headers,
        json={
            "instruction": "Apply teal and orange color grading and keep everything else the same",
            "target_platform": "youtube_video",
            "aspect_ratio": "16:9",
            "internet_search_enabled": False,
        },
    )
    assert edit2.status_code == 202
    await execute_job_by_id(edit2.json()[0]["id"])

    vers = (await client.get(f"/api/v1/projects/{project_id}/versions", headers=headers)).json()
    assert len(vers) == 2
    v1_id, v2_id = vers[1]["id"], vers[0]["id"]

    # Compare Versions v1 -> v2
    cmp_res = await client.get(
        f"/api/v1/projects/{project_id}/versions/compare",
        params={"version_a": v1_id, "version_b": v2_id},
        headers=headers,
    )
    assert cmp_res.status_code == 200
    assert cmp_res.json()["version_a"] == 1 and cmp_res.json()["version_b"] == 2

    # Undo -> back to v1, Redo -> forward to v2
    undo_res = await client.post(f"/api/v1/projects/{project_id}/undo", headers=headers)
    assert undo_res.status_code == 200 and undo_res.json()["active_version_id"] == v1_id

    redo_res = await client.post(f"/api/v1/projects/{project_id}/redo", headers=headers)
    assert redo_res.status_code == 200 and redo_res.json()["active_version_id"] == v2_id

    # Export v2 with original FPS (0), custom bitrate 2500 kbps, and H.265 when supported by FFmpeg
    exp_codec = "h265" if cap_res.json().get("h265_supported") else "h264"
    exp_res = await client.post(
        "/api/v1/exports",
        headers=headers,
        json={
            "version_id": v2_id,
            "resolution": "480p",
            "fps": 0,
            "format": "mp4",
            "quality": "high",
            "codec": exp_codec,
            "custom_bitrate_kbps": 2500,
        },
    )
    assert exp_res.status_code == 202
    export_id = exp_res.json()["id"]
    async with session_scope() as db:
        exp_job = await db.scalar(select(ProcessingJob).where(ProcessingJob.job_type == "export").order_by(ProcessingJob.created_at.desc()))
        assert exp_job is not None
        exp_job_id = exp_job.id
    await execute_job_by_id(exp_job_id)

    exp_list = (await client.get(f"/api/v1/exports/project/{project_id}", headers=headers)).json()
    done_exp = next(e for e in exp_list if e["id"] == export_id)
    assert done_exp["status"] == "completed" and done_exp["bitrate_kbps"] == 2500 and done_exp["file_size_bytes"] > 1000

    # Duplicate Project -> isolated copy owns independent SourceMedia
    dup_res = await client.post(f"/api/v1/projects/{project_id}/duplicate", headers=headers)
    assert dup_res.status_code == 201
    dup_id = dup_res.json()["id"]
    assert dup_id != project_id

    # Delete individual version v1 without hurting active v2
    del_v1 = await client.delete(f"/api/v1/projects/{project_id}/versions/{v1_id}", headers=headers)
    assert del_v1.status_code == 200
    assert del_v1.json()["active_version_id"] == v2_id

    # Restore original media view
    orig_res = await client.post(f"/api/v1/projects/{project_id}/restore-original", headers=headers)
    assert orig_res.status_code == 200 and orig_res.json()["active_version_id"] is None

    # Deleting original project leaves duplicated project's SourceMedia intact on disk
    del_orig = await client.delete(f"/api/v1/projects/{project_id}", headers=headers)
    assert del_orig.status_code == 200
    async with session_scope() as db:
        dup_media = await db.scalar(select(SourceMedia).where(SourceMedia.project_id == dup_id))
        assert dup_media is not None
        assert get_settings().av_storage_root
        assert (Path(get_settings().av_storage_root) / dup_media.storage_key).is_file()
