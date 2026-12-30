"""Comprehensive real-media tests for Camera Stabilization, Quality Enhancement, and Multi-Timestamp Editing (v1.0.8)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np
import pytest
from sqlalchemy import select

from av_ai.agents.command_understanding import CommandUnderstandingAgent
from av_ai.agents.creative_director import direct_creative_plan
from av_ai.agents.editing_planner import build_editing_plan
from av_ai.agents.timeline_parser import parse_timed_and_context_edits
from av_backend.config import get_settings
from av_backend.database.models import ProcessingJob, ProjectVersion
from av_backend.database.session import session_scope
from av_backend.schemas.editing_plan import (
    BackgroundMusicOperation,
    CameraMotionOperation,
    FreezeFrameOperation,
    MemeEffectOperation,
    MotionGraphicOperation,
    TextOverlayOperation,
    TimedAudioAdjustmentOperation,
    TransformOperation,
    TransitionOperation,
    TrimOperation,
)
from av_backend.workers.job_runner import execute_job_by_id
from av_video.analysis.inspector import probe_media
from av_video.analysis.video_analyzer import analyze_video_content
from av_video.effects.stabilizer import analyze_camera_shake
from av_video.quality_checks.qa_inspector import _decode_audio_rms_and_centroid, _extract_frame_rgb
from backend.tests.test_end_to_end_scenarios import _register_and_login
from backend.tests.test_mandatory_real_video import _upload_video


def _generate_textured_shaky_mp4(path: Path, duration: float = 5.0, shaky: bool = True) -> Path:
    """Create a rich high-detail textured camera scene (grid + blocks) with either handheld shake or steady tripod crop."""
    ffmpeg = get_settings().ffmpeg_path
    from PIL import Image, ImageDraw
    bg_png = path.with_suffix(".bg.png")
    img = Image.new("RGB", (880, 720), (32, 42, 68))
    draw = ImageDraw.Draw(img)
    for y in range(0, 720, 40):
        for x in range(0, 880, 40):
            if ((x // 40) + (y // 40)) % 2 == 0:
                draw.rectangle([x, y, x + 32, y + 32], fill=(215, 225, 245))
            else:
                draw.ellipse([x + 6, y + 6, x + 30, y + 30], fill=(124, 58, 237))
    img.save(bg_png)
    crop_expr = (
        "crop=640:480:'120+24*sin(t*22)+14*cos(t*31)':'120+20*cos(t*25)+12*sin(t*19)'"
        if shaky
        else "crop=640:480:120:120"
    )
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-loop",
            "1",
            "-t",
            f"{duration:.2f}",
            "-i",
            str(bg_png),
            "-f",
            "lavfi",
            "-i",
            f"sine=f=320:r=44100:d={duration}",
            "-vf",
            f"fps=24,{crop_expr},format=yuv420p",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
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
    bg_png.unlink(missing_ok=True)
    return path


def _generate_lowlight_blurry_mp4(path: Path, duration: float = 4.0, dark: bool = True, blur: bool = True) -> Path:
    """Create genuinely dark and/or blurred textured MP4 via FFmpeg."""
    ffmpeg = get_settings().ffmpeg_path
    vf_parts = ["scale=640:360"]
    if dark:
        vf_parts.append("eq=brightness=-0.52:contrast=0.55:gamma=0.60")
        vf_parts.append("noise=alls=10:allf=t")
    if blur:
        vf_parts.append("gblur=sigma=4.0")
    vf_parts.append("format=yuv420p")
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"testsrc2=size=640x360:rate=24:duration={duration}",
            "-f",
            "lavfi",
            "-i",
            f"sine=f=240:r=44100:d={duration}",
            "-vf",
            ",".join(vf_parts),
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-c:a",
            "aac",
            "-shortest",
            str(path),
        ],
        capture_output=True,
        check=True,
        shell=False,
    )
    return path


def _measure_luma_and_sharpness(video_path: Path, timestamp: float = 1.5) -> tuple[float, float]:
    proc = subprocess.run(
        [
            get_settings().ffmpeg_path,
            "-loglevel",
            "error",
            "-ss",
            f"{timestamp:.2f}",
            "-i",
            str(video_path),
            "-frames:v",
            "1",
            "-vf",
            "scale=640:360,format=rgb24",
            "-f",
            "rawvideo",
            "-",
        ],
        capture_output=True,
        timeout=30,
        shell=False,
    )
    assert proc.returncode == 0 and len(proc.stdout) == 640 * 360 * 3
    arr = np.frombuffer(proc.stdout, dtype=np.uint8).astype(np.float32).reshape((360, 640, 3))
    gray = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    mean_luma = float(np.mean(gray))
    lap = (
        -4.0 * gray[1:-1, 1:-1]
        + gray[:-2, 1:-1]
        + gray[2:, 1:-1]
        + gray[1:-1, :-2]
        + gray[1:-1, 2:]
    )
    sharpness = float(np.var(lap))
    return mean_luma, sharpness


def test_camera_shake_detection_and_stable_skip(tmp_path: Path):
    ffmpeg = get_settings().ffmpeg_path
    ffprobe = get_settings().ffprobe_path

    shaky_vid = _generate_textured_shaky_mp4(tmp_path / "shaky.mp4", duration=4.0, shaky=True)
    stable_vid = _generate_textured_shaky_mp4(tmp_path / "stable.mp4", duration=4.0, shaky=False)

    shaky_info = analyze_camera_shake(shaky_vid, max_frames=48, ffmpeg_bin=ffmpeg, ffprobe_bin=ffprobe)
    stable_info = analyze_camera_shake(stable_vid, max_frames=48, ffmpeg_bin=ffmpeg, ffprobe_bin=ffprobe)

    assert shaky_info["is_shaky"] is True
    assert shaky_info["shake_score"] > stable_info["shake_score"]
    assert shaky_info["recommended_level"] in {"low", "medium", "high", "maximum"}
    assert stable_info["is_shaky"] is False
    assert stable_info["recommended_level"] == "none"


@pytest.mark.asyncio
async def test_e2e_stabilization_and_quality_enhancement_auto_and_modes(test_app, tmp_path: Path):
    _, client, storage_dir = test_app
    headers, _ = await _register_and_login(client, "stab_user@example.com")

    # 1. Shaky footage with default stabilization_mode="auto" -> must actually stabilize
    p_res = await client.post("/api/v1/projects", headers=headers, json={"title": "Shaky Auto", "target_platform": "youtube_video", "aspect_ratio": "original"})
    assert p_res.status_code == 201
    pid = p_res.json()["id"]

    shaky_path = _generate_textured_shaky_mp4(tmp_path / "shaky_e2e.mp4", duration=4.0, shaky=True)
    await _upload_video(client, headers, pid, shaky_path)

    edit_res = await client.post(
        f"/api/v1/projects/{pid}/edit",
        headers=headers,
        json={
            "instruction": "Cleanly edit and keep complete duration",
            "stabilization_mode": "auto",
            "quality_enhancement_mode": "auto",
        },
    )
    assert edit_res.status_code == 202
    job_id = edit_res.json()[0]["id"]
    await execute_job_by_id(job_id)

    async with session_scope() as db:
        job = await db.get(ProcessingJob, job_id)
        assert job and job.status == "completed", f"Failed: {job.error_message if job else 'missing'}"
        ver = await db.scalar(select(ProjectVersion).where(ProjectVersion.project_id == pid).order_by(ProjectVersion.version_number.desc()))
        assert ver is not None
        out_vid = storage_dir / "storage" / ver.output_storage_key
        assert out_vid.is_file()
        assert abs(ver.duration_seconds - 4.0) <= 0.65
        metrics = (ver.qa_report_json or {}).get("metrics") or {}
        if "source_shake_score" in metrics and "output_shake_score" in metrics:
            assert metrics["output_shake_score"] <= metrics["source_shake_score"]

    # 2. Low-light footage with quality_enhancement_mode="auto" -> brighter output
    p2_res = await client.post("/api/v1/projects", headers=headers, json={"title": "Dark Enhance", "target_platform": "youtube_video", "aspect_ratio": "original"})
    assert p2_res.status_code == 201
    pid2 = p2_res.json()["id"]
    dark_path = _generate_lowlight_blurry_mp4(tmp_path / "dark_only.mp4", duration=4.0, dark=True, blur=False)
    in_luma, _ = _measure_luma_and_sharpness(dark_path, 1.5)

    dark_diag = analyze_video_content(dark_path, ffmpeg_bin=get_settings().ffmpeg_path, ffprobe_bin=get_settings().ffprobe_path)
    assert dark_diag["quality_profile"]["needs_low_light"] is True

    await _upload_video(client, headers, pid2, dark_path)
    e2_res = await client.post(
        f"/api/v1/projects/{pid2}/edit",
        headers=headers,
        json={
            "instruction": "Enhance low light video quality cleanly",
            "stabilization_mode": "off",
            "quality_enhancement_mode": "auto",
        },
    )
    assert e2_res.status_code == 202
    job2_id = e2_res.json()[0]["id"]
    await execute_job_by_id(job2_id)

    async with session_scope() as db:
        j2 = await db.get(ProcessingJob, job2_id)
        assert j2 and j2.status == "completed", f"Failed: {j2.error_message if j2 else 'missing'}"
        v2 = await db.scalar(select(ProjectVersion).where(ProjectVersion.project_id == pid2).order_by(ProjectVersion.version_number.desc()))
        assert v2 is not None
        out2 = storage_dir / "storage" / v2.output_storage_key
        out_luma, _ = _measure_luma_and_sharpness(out2, 1.5)
        assert out_luma > in_luma + 8.0, f"Low-light boost failed: in={in_luma:.1f} out={out_luma:.1f}"

    # 3. Blurry footage with quality_enhancement_mode="high" -> measurably sharper edges
    p3_res = await client.post("/api/v1/projects", headers=headers, json={"title": "Blurry Enhance", "target_platform": "youtube_video", "aspect_ratio": "original"})
    assert p3_res.status_code == 201
    pid3 = p3_res.json()["id"]
    blur_path = _generate_lowlight_blurry_mp4(tmp_path / "blur_only.mp4", duration=4.0, dark=False, blur=True)
    _, in_sharp = _measure_luma_and_sharpness(blur_path, 1.5)
    blur_diag = analyze_video_content(blur_path, ffmpeg_bin=get_settings().ffmpeg_path, ffprobe_bin=get_settings().ffprobe_path)
    assert blur_diag["quality_profile"]["needs_deblur"] is True

    await _upload_video(client, headers, pid3, blur_path)
    e3_res = await client.post(
        f"/api/v1/projects/{pid3}/edit",
        headers=headers,
        json={
            "instruction": "Sharpen blurry video clearly",
            "stabilization_mode": "off",
            "quality_enhancement_mode": "high",
        },
    )
    assert e3_res.status_code == 202
    job3_id = e3_res.json()[0]["id"]
    await execute_job_by_id(job3_id)

    async with session_scope() as db:
        j3 = await db.get(ProcessingJob, job3_id)
        assert j3 and j3.status == "completed", f"Failed: {j3.error_message if j3 else 'missing'}"
        v3 = await db.scalar(select(ProjectVersion).where(ProjectVersion.project_id == pid3).order_by(ProjectVersion.version_number.desc()))
        assert v3 is not None
        out3 = storage_dir / "storage" / v3.output_storage_key
        _, out_sharp = _measure_luma_and_sharpness(out3, 1.5)
        assert out_sharp > in_sharp * 1.15, f"De-blur sharpening failed: in={in_sharp:.1f} out={out_sharp:.1f}"


@pytest.mark.asyncio
async def test_9s_timed_subscribe_preserves_full_duration_and_timing(test_app, tmp_path: Path):
    """Uploading 9s video + 'At 2 seconds add subscribe' MUST produce ~9s video with overlay ONLY around 2s-5s."""
    _, client, storage_dir = test_app
    headers, _ = await _register_and_login(client, "sub9s@example.com")

    p_res = await client.post("/api/v1/projects", headers=headers, json={"title": "9s Timed Sub", "target_platform": "youtube_video", "aspect_ratio": "original"})
    assert p_res.status_code == 201
    pid = p_res.json()["id"]
    vid_9s = _generate_textured_shaky_mp4(tmp_path / "clean_9s.mp4", duration=9.0, shaky=False)
    await _upload_video(client, headers, pid, vid_9s)

    e_res = await client.post(
        f"/api/v1/projects/{pid}/edit",
        headers=headers,
        json={
            "instruction": "At 2 seconds add a Subscribe button animation",
            "stabilization_mode": "off",
            "quality_enhancement_mode": "off",
        },
    )
    assert e_res.status_code == 202
    job_id = e_res.json()[0]["id"]
    await execute_job_by_id(job_id)

    async with session_scope() as db:
        job = await db.get(ProcessingJob, job_id)
        assert job and job.status == "completed", f"Job error: {job.error_message if job else 'missing'}"
        ver = await db.scalar(select(ProjectVersion).where(ProjectVersion.project_id == pid).order_by(ProjectVersion.version_number.desc()))
        assert ver is not None
        assert 8.4 <= ver.duration_seconds <= 9.5, f"9s video length violated: {ver.duration_seconds}"
        out_vid = storage_dir / "storage" / ver.output_storage_key
        ffmpeg = get_settings().ffmpeg_path

        # Measure visual difference vs raw frame at t=0.8s (before subscribe), t=2.7s (during subscribe), t=7.2s (after subscribe)
        mad_before = float(np.mean(np.abs(_extract_frame_rgb(out_vid, 0.8, ffmpeg) - _extract_frame_rgb(vid_9s, 0.8, ffmpeg))))
        mad_during = float(np.mean(np.abs(_extract_frame_rgb(out_vid, 2.7, ffmpeg) - _extract_frame_rgb(vid_9s, 2.7, ffmpeg))))
        mad_after = float(np.mean(np.abs(_extract_frame_rgb(out_vid, 7.2, ffmpeg) - _extract_frame_rgb(vid_9s, 7.2, ffmpeg))))
        assert mad_during > mad_before + 1.5, f"Subscribe CTA didn't render prominently at 2.7s (before={mad_before:.2f}, during={mad_during:.2f})"
        assert mad_during > mad_after + 1.5, f"Subscribe CTA didn't disappear after end time (during={mad_during:.2f}, after={mad_after:.2f})"


@pytest.mark.asyncio
async def test_e2e_timed_audio_mute_range_and_cut_with_freeze(test_app, tmp_path: Path):
    """Mute audio strictly between 3s and 6s while preserving [0..3s] and [6..9s] audio; also test cut+freeze sync."""
    _, client, storage_dir = test_app
    headers, _ = await _register_and_login(client, "timed_audio@example.com")
    ffmpeg = get_settings().ffmpeg_path

    # 1. Mute strictly in [3..6s] on a 9s video
    p1 = await client.post("/api/v1/projects", headers=headers, json={"title": "Mute 3-6", "target_platform": "youtube_video", "aspect_ratio": "original"})
    pid1 = p1.json()["id"]
    src_9s = _generate_textured_shaky_mp4(tmp_path / "voice_9s.mp4", duration=9.0, shaky=False)
    await _upload_video(client, headers, pid1, src_9s)

    e1 = await client.post(
        f"/api/v1/projects/{pid1}/edit",
        headers=headers,
        json={
            "instruction": "Mute audio between 3 and 6 seconds",
            "stabilization_mode": "off",
            "quality_enhancement_mode": "off",
        },
    )
    assert e1.status_code == 202
    job1 = e1.json()[0]["id"]
    await execute_job_by_id(job1)

    async with session_scope() as db:
        j1 = await db.get(ProcessingJob, job1)
        assert j1 and j1.status == "completed", f"Failed: {j1.error_message if j1 else 'missing'}"
        v1 = await db.scalar(select(ProjectVersion).where(ProjectVersion.project_id == pid1).order_by(ProjectVersion.version_number.desc()))
        assert 8.4 <= v1.duration_seconds <= 9.5
        out1 = storage_dir / "storage" / v1.output_storage_key
        rms_before, _ = _decode_audio_rms_and_centroid(out1, ffmpeg, start_seconds=0.5, duration_seconds=2.0)
        rms_muted, _ = _decode_audio_rms_and_centroid(out1, ffmpeg, start_seconds=3.4, duration_seconds=2.0)
        rms_after, _ = _decode_audio_rms_and_centroid(out1, ffmpeg, start_seconds=6.4, duration_seconds=2.0)
        assert rms_before > 0.02, f"Audio before mute lost: {rms_before}"
        assert rms_muted < 0.004, f"Mute window 3..6s still loud: {rms_muted}"
        assert rms_after > 0.02, f"Audio after mute lost: {rms_after}"

    # 2. Cut [2..4s] (-2s) + Freeze at 6s for 2s (+2s) on 8s clip => ~8s output playable
    p2 = await client.post("/api/v1/projects", headers=headers, json={"title": "Cut+Freeze", "target_platform": "youtube_video", "aspect_ratio": "original"})
    pid2 = p2.json()["id"]
    src_8s = _generate_textured_shaky_mp4(tmp_path / "cut_freeze_8s.mp4", duration=8.0, shaky=False)
    await _upload_video(client, headers, pid2, src_8s)

    e2 = await client.post(
        f"/api/v1/projects/{pid2}/edit",
        headers=headers,
        json={
            "instruction": "Remove the video between 00:02 and 00:04, freeze the frame at 6 seconds for 2 seconds",
            "stabilization_mode": "off",
            "quality_enhancement_mode": "off",
        },
    )
    job2 = e2.json()[0]["id"]
    await execute_job_by_id(job2)

    async with session_scope() as db:
        j2 = await db.get(ProcessingJob, job2)
        assert j2 and j2.status == "completed", f"Cut+freeze failed: {j2.error_message if j2 else 'missing'}"
        v2 = await db.scalar(select(ProjectVersion).where(ProjectVersion.project_id == pid2).order_by(ProjectVersion.version_number.desc()))
        assert 7.4 <= v2.duration_seconds <= 8.6, f"Expected 8s net (8-2+2), got {v2.duration_seconds}"


@pytest.mark.asyncio
async def test_multi_timestamp_compound_cursor_context_and_bounds():
    agent = CommandUnderstandingAgent()

    # 1. Compound 6-operation command over 25s clip — zero leaks, zero duplicate subscribe, zero duration shrink!
    cmd = (
        "At 2 seconds add animated text, at 5 seconds add a subscribe animation, "
        "from 7 to 10 seconds zoom into my face, at 12 seconds add a transition, "
        "from 15 to 20 seconds add emotional background music, and during the last 3 seconds add an outro."
    )
    intent = await agent.parse(cmd, has_existing_plan=False, stabilization_mode="auto", quality_enhancement_mode="auto")
    assert intent.target_duration_seconds is None
    assert intent.preserve_duration is True
    assert intent.music_requested is None  # Strictly scoped to 15..20s!

    fake_analysis = {
        "has_faces": True,
        "duration_seconds": 25.0,
        "quality_flags": {"has_shaky_scenes": False, "has_dark_scenes": False, "has_blurry_scenes": False},
        "stabilization_profile": {"is_shaky": False, "recommended_level": "none", "shake_score": 0.03},
        "quality_profile": {"overall_quality": "high", "needs_denoise": False, "needs_deblur": False, "needs_low_light": False},
        "scenes": [{"start_seconds": 0.0, "end_seconds": 12.0, "subject_center_x": 0.45, "subject_center_y": 0.42},
                   {"start_seconds": 12.0, "end_seconds": 25.0, "subject_center_x": 0.52, "subject_center_y": 0.44}],
        "smile_timestamps": [3.5],
        "transcript": [
            {
                "start": 1.0,
                "end": 6.0,
                "text": "please subscribe to see our product price",
                "words": [
                    {"word": "subscribe", "start": 2.4, "end": 2.9},
                    {"word": "product", "start": 4.2, "end": 4.7},
                    {"word": "price", "start": 5.2, "end": 5.6},
                ],
            }
        ],
    }
    media_items = [{"id": "m1", "media_type": "video", "duration_seconds": 25.0, "width": 1280, "height": 720, "analysis_json": fake_analysis}]
    direction = direct_creative_plan(intent, [fake_analysis], brand_profile={"name": "TechChannel"})
    assert direction.stabilize is False  # Already stable source skipped in Auto!

    plan, _ = build_editing_plan("proj-1", intent, direction, media_items, brand_profile={"name": "TechChannel"})
    txt_ops = [o for o in plan.operations if isinstance(o, TextOverlayOperation)]
    sub_ops = [o for o in plan.operations if isinstance(o, MotionGraphicOperation) and o.graphic_kind == "subscribe_cta"]
    outro_ops = [o for o in plan.operations if isinstance(o, MotionGraphicOperation) and o.graphic_kind == "end_screen"]
    cam_ops = [o for o in plan.operations if isinstance(o, CameraMotionOperation)]
    tr_ops = [o for o in plan.operations if isinstance(o, TransitionOperation) and o.at_seconds is not None]
    bgm_ops = [o for o in plan.operations if isinstance(o, BackgroundMusicOperation)]

    assert any(abs(o.start_seconds - 2.0) < 0.05 for o in txt_ops)
    assert len(sub_ops) == 1 and abs(sub_ops[0].start_seconds - 5.0) < 0.05  # Single subscribe, not duplicated!
    assert len(outro_ops) == 1 and abs(outro_ops[0].start_seconds - 22.0) < 0.1
    assert any(abs(o.at_seconds - 7.0) < 0.05 and abs(o.duration_seconds - 3.0) < 0.1 for o in cam_ops)
    assert any(abs(o.at_seconds - 12.0) < 0.05 for o in tr_ops)
    assert len(bgm_ops) == 1 and abs(bgm_ops[0].start_seconds - 15.0) < 0.05 and abs((bgm_ops[0].end_seconds or 0) - 20.0) < 0.05

    # 2. Playback cursor capture ('Yahan meme lagao aur is time par video zoom karo')
    td_cursor = parse_timed_and_context_edits(
        instruction="Yahan meme lagao aur is time par video zoom karo",
        media_analyses=[fake_analysis],
        total_duration=25.0,
        current_playback_seconds=11.4,
    )
    assert any(abs(m.at_seconds - 11.4) < 0.05 for m in td_cursor.meme_ops)

    # 3. Context-based speech + smile + scene change triggers
    td_ctx = parse_timed_and_context_edits(
        instruction=(
            "When I say subscribe show the subscribe animation, "
            "whenever I mention the price display animated price text, "
            "when I smile add a funny effect, "
            "when the scene changes add a smooth transition"
        ),
        media_analyses=[fake_analysis],
        total_duration=25.0,
    )
    assert any(g.graphic_kind == "subscribe_cta" and abs(g.start_seconds - 2.4) < 0.1 for g in td_ctx.motion_graphics)
    assert any("Price" in t.text and abs(t.start_seconds - 5.2) < 0.1 for t in td_ctx.text_ops)
    assert any(abs(m.at_seconds - 3.5) < 0.1 for m in td_ctx.meme_ops)
    assert any(abs((t.at_seconds or 0) - 12.0) < 0.1 for t in td_ctx.transitions)

    # 4. Invalid timestamp beyond duration must raise clear ValueError
    with pytest.raises(ValueError, match="exceeds video duration"):
        parse_timed_and_context_edits(
            instruction="At 45 seconds add animated text",
            media_analyses=[fake_analysis],
            total_duration=9.0,
        )

    # 5. Range stabilization ONLY + timed pitch shift keeps global audio original
    intent_r = await agent.parse(
        "Apply stabilisation only between 5 and 15 seconds, change my voice pitch from 8 to 12 seconds, from 2 to 6 seconds apply slow motion",
        has_existing_plan=False,
    )
    assert intent_r.stabilize is False
    assert intent_r.speed_multiplier is None
    assert intent_r.audio_choice in {None, "original"}
    plan_r, _ = build_editing_plan("proj-r", intent_r, direct_creative_plan(intent_r, [fake_analysis]), media_items)
    tr_op_r = next(o for o in plan_r.operations if isinstance(o, TransformOperation))
    assert tr_op_r.stabilize is False
    assert len(tr_op_r.stabilize_ranges) == 1
    assert any(isinstance(o, TimedAudioAdjustmentOperation) and o.action == "pitch_shift" for o in plan_r.operations)
    assert any(isinstance(o, TrimOperation) and abs(o.speed - 0.5) < 0.05 for o in plan_r.operations)
