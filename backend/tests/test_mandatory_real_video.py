"""Mandatory Real Media Validation Tests for Duration Preservation, YouTube Features, Thumbnails, and Idempotency (Section 14)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from PIL import Image
from sqlalchemy import select

from av_ai.agents.command_understanding import CommandUnderstandingAgent
from av_backend.config import get_settings
from av_backend.database.models import ProcessingJob, ProjectVersion
from av_backend.database.session import session_scope
from av_backend.schemas.editing_plan import EditingPlanSchema, TrimOperation
from av_backend.workers.job_runner import execute_job_by_id
from av_video.analysis.inspector import probe_media
from av_video.quality_checks.qa_inspector import inspect_rendered_video
from backend.tests.conftest import generate_test_mp4
from backend.tests.test_end_to_end_scenarios import _measure_dominant_freq_hz, _register_and_login


def _make_quiet_ambient_mp4(path: Path, duration: float = 9.0, width: int = 720, height: int = 1280) -> Path:
    """Create a 9-second MP4 with soft ambient audio (below -35dB) where false silence removal would ruin duration."""
    ffmpeg = get_settings().ffmpeg_path
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"testsrc=size={width}x{height}:rate=24:duration={duration}",
            "-f",
            "lavfi",
            "-i",
            f"sine=f=220:r=44100:d={duration}",
            "-af",
            "volume=0.008",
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
    return path


async def _upload_video(client, headers, project_id: str, path: Path) -> str:
    raw_bytes = path.read_bytes()
    init_res = await client.post(
        "/api/v1/media/upload/init",
        headers=headers,
        json={
            "project_id": project_id,
            "media_type": "video",
            "filename": path.name,
            "mime_type": "video/mp4",
            "total_size_bytes": len(raw_bytes),
            "chunk_size_bytes": max(65536, len(raw_bytes)),
        },
    )
    assert init_res.status_code == 200
    uid = init_res.json()["upload_id"]
    put_res = await client.put(
        f"/api/v1/media/upload/{uid}/chunk?chunk_index=0",
        headers=headers,
        files={"file": (path.name, raw_bytes, "application/octet-stream")},
    )
    assert put_res.status_code == 200
    comp = await client.post(f"/api/v1/media/upload/{uid}/complete", headers=headers)
    assert comp.status_code == 200
    return comp.json()["id"]


@pytest.mark.asyncio
async def test_duration_bug_regression_parsers():
    agent = CommandUnderstandingAgent()

    # Substring words like 'thumbnail', 'documentary', 'human', 'tum' must NEVER trigger filler/hum/silence removal!
    i1 = await agent.parse("Create a professional thumbnail and documentary style video for my channel", has_existing_plan=False)
    assert i1.filler_removal_requested is False
    assert i1.remove_silence is False
    assert i1.hum_removal is False
    assert i1.preserve_duration is True
    assert i1.target_duration_seconds is None

    # Saying 'uploaded a 9-second video' or 'add subscribe at 2 seconds' must NEVER shrink video to 9s or 2s!
    i2 = await agent.parse("I uploaded a 9-second video. Add subscribe at 2 seconds and edit cleanly.", has_existing_plan=False)
    assert i2.target_duration_seconds is None
    assert i2.preserve_duration is True

    # Saying 'Remove the first 2 seconds' sets remove_first_seconds=2.0, NOT target_duration_seconds=2.0!
    i3 = await agent.parse("Remove the first 2 seconds and add subtitles", has_existing_plan=False)
    assert i3.remove_first_seconds == 2.0
    assert i3.target_duration_seconds is None

    # Explicit shortening request sets target_duration_seconds=15.0
    i4 = await agent.parse("Create a 15-second highlight from this video", has_existing_plan=False)
    assert i4.target_duration_seconds == 15.0
    assert i4.preserve_duration is False


@pytest.mark.asyncio
async def test_mandatory_real_videos_tests_1_to_5_and_11_12(test_app):
    _app, client, tmp_path = test_app
    headers, _ = await _register_and_login(client, "realtester@example.com")

    # TEST 1 & TEST 2 & TEST 5 & TEST 11 & TEST 12 on a 9-second portrait video with soft audio + original aspect ratio
    proj9 = (
        await client.post(
            "/api/v1/projects",
            headers=headers,
            json={"title": "Nine Second Test", "target_platform": "youtube_video", "aspect_ratio": "original"},
        )
    ).json()
    p9_id = proj9["id"]
    src9 = _make_quiet_ambient_mp4(tmp_path / "clip9s.mp4", duration=9.0, width=720, height=1280)
    await _upload_video(client, headers, p9_id, src9)

    # Idempotency check: duplicate client_request_id must return the same job without duplicating render work
    e1_a = await client.post(
        f"/api/v1/projects/{p9_id}/edit",
        headers=headers,
        json={
            "instruction": "Edit this video professionally for YouTube",
            "internet_search_enabled": False,
            "client_request_id": "req-9s-yt-001",
        },
    )
    e1_b = await client.post(
        f"/api/v1/projects/{p9_id}/edit",
        headers=headers,
        json={
            "instruction": "Edit this video professionally for YouTube",
            "internet_search_enabled": False,
            "client_request_id": "req-9s-yt-001",
        },
    )
    assert e1_a.status_code == 202 and e1_b.status_code == 202
    assert e1_a.json()[0]["id"] == e1_b.json()[0]["id"]

    await execute_job_by_id(e1_a.json()[0]["id"])
    v1_list = (await client.get(f"/api/v1/projects/{p9_id}/versions", headers=headers)).json()
    assert len(v1_list) == 1
    v1 = v1_list[0]
    # TEST 1 Expected: ~9 seconds retained AND original portrait aspect ratio preserved (width < height)
    assert 8.4 <= v1["duration_seconds"] <= 9.6, f"Expected ~9s, got {v1['duration_seconds']}"
    assert v1["width"] < v1["height"], f"Original portrait AR broken: {v1['width']}x{v1['height']}"
    assert v1["qa_passed"] is True

    # TEST 11 Expected: 3 downloadable YouTube thumbnail variations
    yt_pkg = (await client.get(f"/api/v1/projects/{p9_id}/youtube-assistant", headers=headers)).json()
    assert len(yt_pkg["thumbnail_variants"]) == 3
    for tv in yt_pkg["thumbnail_variants"]:
        rel = "/" + tv["url"].split("/api/", 1)[1]
        img_resp = await client.get("/api/" + rel.lstrip("/"))
        assert img_resp.status_code == 200 and img_resp.content[:2] == b"\xff\xd8"

    # TEST 2: Add subscribe button and bell animation on complete 9-second clip
    e2 = await client.post(
        f"/api/v1/projects/{p9_id}/edit",
        headers=headers,
        json={"instruction": "Add subscribe button and notification bell animation without cutting it", "internet_search_enabled": False},
    )
    assert e2.status_code == 202
    await execute_job_by_id(e2.json()[0]["id"])
    v2 = (await client.get(f"/api/v1/projects/{p9_id}/versions", headers=headers)).json()[0]
    assert 8.4 <= v2["duration_seconds"] <= 9.6

    # TEST 5 & TEST 12: Conversational "Only change my voice" (audible voice transform, duration ~9s preserved)
    proj_voice = (
        await client.post(
            "/api/v1/projects",
            headers=headers,
            json={"title": "Voice Only Preservation", "target_platform": "youtube_video", "aspect_ratio": "original"},
        )
    ).json()
    pv_id = proj_voice["id"]
    src_voice = generate_test_mp4(tmp_path / "voice9s.mp4", duration=9.0, width=640, height=360)
    await _upload_video(client, headers, pv_id, src_voice)
    ev1 = await client.post(
        f"/api/v1/projects/{pv_id}/edit",
        headers=headers,
        json={"instruction": "Only change my voice deeper and keep everything else same", "internet_search_enabled": False},
    )
    await execute_job_by_id(ev1.json()[0]["id"])
    vv1 = (await client.get(f"/api/v1/projects/{pv_id}/versions", headers=headers)).json()[0]
    assert 8.4 <= vv1["duration_seconds"] <= 9.6
    assert vv1["original_voice_preserved"] is False
    # Verify actual audible frequency drop vs raw 165Hz input
    async with session_scope() as db:
        pv_row = await db.get(ProjectVersion, vv1["id"])
        assert pv_row is not None
        out_path = Path(get_settings().av_storage_root) / pv_row.output_storage_key
    freq_out = _measure_dominant_freq_hz(out_path, get_settings().ffmpeg_path)
    assert freq_out < 152.0

    # TEST 3: 30-second video -> background music without shortening video
    proj30 = (
        await client.post(
            "/api/v1/projects",
            headers=headers,
            json={"title": "Thirty Second Test", "target_platform": "youtube_video", "aspect_ratio": "16:9"},
        )
    ).json()
    p30_id = proj30["id"]
    src30 = generate_test_mp4(tmp_path / "clip30s.mp4", duration=30.0, width=640, height=360)
    await _upload_video(client, headers, p30_id, src30)
    e30 = await client.post(
        f"/api/v1/projects/{p30_id}/edit",
        headers=headers,
        json={"instruction": "Add background music without changing my voice", "internet_search_enabled": False},
    )
    await execute_job_by_id(e30.json()[0]["id"])
    v30 = (await client.get(f"/api/v1/projects/{p30_id}/versions", headers=headers)).json()[0]
    assert 29.0 <= v30["duration_seconds"] <= 31.0
    assert v30["original_voice_preserved"] is True

    # TEST 4: 40-second video -> explicit 15-second highlight when shortening IS requested
    proj60 = (
        await client.post(
            "/api/v1/projects",
            headers=headers,
            json={"title": "Highlight Test", "target_platform": "youtube_shorts", "aspect_ratio": "9:16"},
        )
    ).json()
    p60_id = proj60["id"]
    src40 = generate_test_mp4(tmp_path / "clip40s.mp4", duration=40.0, width=640, height=360)
    await _upload_video(client, headers, p60_id, src40)
    e15 = await client.post(
        f"/api/v1/projects/{p60_id}/edit",
        headers=headers,
        json={"instruction": "Create a 15-second highlight", "internet_search_enabled": False},
    )
    await execute_job_by_id(e15.json()[0]["id"])
    v15 = (await client.get(f"/api/v1/projects/{p60_id}/versions", headers=headers)).json()[0]
    assert 13.5 <= v15["duration_seconds"] <= 16.5

    # QA inspector directly catches unexpected truncation (e.g., 9.0s expected vs 2.0s rendered output)
    short_bad = generate_test_mp4(tmp_path / "bad_2s.mp4", duration=2.0, width=720, height=1280)
    qa_bad = inspect_rendered_video(
        short_bad,
        EditingPlanSchema(
            project_id="qa_t",
            instruction="Edit 9s video",
            expected_duration_seconds=9.0,
            operations=[TrimOperation(source_id="x", start_seconds=0.0, end_seconds=9.0)],
        ),
        ffmpeg_bin=get_settings().ffmpeg_path,
        ffprobe_bin=get_settings().ffprobe_path,
    )
    assert not qa_bad.passed
    assert any(i["code"] == "unexpected_duration_truncation" for i in qa_bad.issues)

    # Check app-update endpoint structure
    upd = await client.get("/api/v1/system/app-update")
    assert upd.status_code == 200
    assert "expected_signing_sha256" in upd.json()
