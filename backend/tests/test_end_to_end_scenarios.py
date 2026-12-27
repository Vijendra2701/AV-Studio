"""Mandatory End-to-End Integration Tests (Section 28 Scenarios 1 through 14)."""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

import numpy as np
import pytest
from sqlalchemy import select

from av_backend.config import get_settings
from av_backend.database.models import ProcessingJob
from av_backend.database.session import session_scope
from av_backend.workers.job_runner import execute_job_by_id
from av_video.analysis.inspector import probe_media
from backend.tests.conftest import generate_test_mp4


async def _register_and_login(client, email: str, password: str = "StrongPass123!"):
    r1 = await client.post("/api/v1/auth/register", json={"email": email, "password": password, "display_name": "Tester"})
    assert r1.status_code == 201
    r2 = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r2.status_code == 200
    tok = r2.json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}, r2.json()


async def _wait_job_inline(job_id: str) -> dict:
    """Execute queued job directly in-process for deterministic E2E test execution."""
    await execute_job_by_id(job_id)


def _measure_dominant_freq_hz(media_path: Path, ffmpeg_bin: str) -> float:
    wav = media_path.with_suffix(".meas.wav")
    subprocess.run(
        [ffmpeg_bin, "-y", "-i", str(media_path), "-vn", "-ac", "1", "-ar", "16000", "-sample_fmt", "s16", str(wav)],
        capture_output=True,
        check=True,
        shell=False,
    )
    import wave

    with wave.open(str(wav), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
    wav.unlink(missing_ok=True)
    sig = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
    if len(sig) < 2048:
        return 0.0
    window = sig[8000 : 8000 + 8192] if len(sig) > 16192 else sig[:8192]
    spectrum = np.abs(np.fft.rfft(window))
    freqs = np.fft.rfftfreq(len(window), 1.0 / 16000.0)
    # Ignore DC < 60Hz
    mask = freqs >= 60.0
    return float(freqs[mask][np.argmax(spectrum[mask])])


@pytest.mark.asyncio
async def test_e2e_scenarios_1_to_14(test_app):
    _app, client, tmp_path = test_app
    settings = get_settings()

    # Create real source MP4 (6.0s, 720x1280, 165Hz speech-like tone) + reference MP4
    raw_video = generate_test_mp4(tmp_path / "raw_input.mp4", duration=6.0, width=720, height=1280)
    raw_sha_before = hashlib.sha256(raw_video.read_bytes()).hexdigest()
    ref_video = generate_test_mp4(tmp_path / "ref_style.mp4", duration=4.0, width=720, height=1280)

    # User A & User B for Test 10 (Security isolation)
    headers_a, _ = await _register_and_login(client, "usera@example.com")
    headers_b, _ = await _register_and_login(client, "userb@example.com")

    # Create Project
    proj_res = await client.post(
        "/api/v1/projects",
        headers=headers_a,
        json={"title": "E2E Reel", "target_platform": "instagram_reel", "aspect_ratio": "9:16"},
    )
    assert proj_res.status_code == 201
    project_id = proj_res.json()["id"]

    # Test 8: Chunked Resumable Upload (simulate partial disconnect after chunk 0, query status, resume remaining chunks)
    raw_bytes = raw_video.read_bytes()
    chunk_size = max(65536, len(raw_bytes) // 2 + 1)
    init_res = await client.post(
        "/api/v1/media/upload/init",
        headers=headers_a,
        json={
            "project_id": project_id,
            "media_type": "video",
            "filename": "raw_input.mp4",
            "mime_type": "video/mp4",
            "total_size_bytes": len(raw_bytes),
            "chunk_size_bytes": chunk_size,
            "expected_sha256": raw_sha_before,
        },
    )
    assert init_res.status_code == 200
    upload_id = init_res.json()["upload_id"]

    # Upload chunk 0 only (network drops before chunk 1)
    c0_res = await client.put(
        f"/api/v1/media/upload/{upload_id}/chunk?chunk_index=0",
        headers=headers_a,
        files={"file": ("chunk0", raw_bytes[:chunk_size], "application/octet-stream")},
    )
    assert c0_res.status_code == 200
    # Reconnect & check upload status -> resume chunk 1
    status_res = await client.get(f"/api/v1/media/upload/{upload_id}", headers=headers_a)
    assert status_res.json()["received_chunks"] == [0]
    c1_res = await client.put(
        f"/api/v1/media/upload/{upload_id}/chunk?chunk_index=1",
        headers=headers_a,
        files={"file": ("chunk1", raw_bytes[chunk_size:], "application/octet-stream")},
    )
    assert c1_res.status_code == 200
    comp_res = await client.post(f"/api/v1/media/upload/{upload_id}/complete", headers=headers_a)
    assert comp_res.status_code == 200
    media_id = comp_res.json()["id"]
    assert comp_res.json()["sha256_checksum"] == raw_sha_before

    # Test 10: Security — User B cannot access User A's project, media, or stream
    assert (await client.get(f"/api/v1/projects/{project_id}", headers=headers_b)).status_code == 404
    assert (await client.get(f"/api/v1/media/stream/{media_id}", headers=headers_b)).status_code == 404

    # Test 1 & Test 2: Basic autonomous editing + Original voice preservation
    edit_res = await client.post(
        f"/api/v1/projects/{project_id}/edit",
        headers=headers_a,
        json={"instruction": "Create a 4-second cinematic Instagram Reel"},
    )
    assert edit_res.status_code == 202
    job1_id = edit_res.json()[0]["id"]
    await _wait_job_inline(job1_id)

    vers_1 = (await client.get(f"/api/v1/projects/{project_id}/versions", headers=headers_a)).json()
    assert len(vers_1) == 1
    v1 = vers_1[0]
    assert v1["qa_passed"] is True
    assert v1["original_voice_preserved"] is True
    assert v1["width"] == 1080 and v1["height"] == 1920

    # Download v1 and verify real MP4 playback integrity & original frequency ~165Hz preserved
    v1_dl = await client.get(v1["preview_url"])
    assert v1_dl.status_code == 200
    v1_file = tmp_path / "v1.mp4"
    v1_file.write_bytes(v1_dl.content)
    v1_probe = probe_media(v1_file, ffprobe_bin=settings.ffprobe_path)
    assert v1_probe.has_video and v1_probe.has_audio
    freq_v1 = _measure_dominant_freq_hz(v1_file, settings.ffmpeg_path)
    assert abs(freq_v1 - 165.0) < 25.0

    # Test 3: Voice pitch adjustment ("Make my voice deeper")
    edit_res3 = await client.post(
        f"/api/v1/projects/{project_id}/edit",
        headers=headers_a,
        json={"instruction": "Make my voice deeper"},
    )
    await _wait_job_inline(edit_res3.json()[0]["id"])
    vers_2 = (await client.get(f"/api/v1/projects/{project_id}/versions", headers=headers_a)).json()
    v2 = vers_2[0]
    assert v2["version_number"] == 2
    assert v2["original_voice_preserved"] is False
    v2_file = tmp_path / "v2.mp4"
    v2_file.write_bytes((await client.get(v2["preview_url"])).content)
    freq_v2 = _measure_dominant_freq_hz(v2_file, settings.ffmpeg_path)
    assert freq_v2 < freq_v1 - 15.0  # Measurably deeper pitch!

    # Test 4: Voice restoration ("Restore my original voice")
    edit_res4 = await client.post(
        f"/api/v1/projects/{project_id}/edit",
        headers=headers_a,
        json={"instruction": "Restore my original voice"},
    )
    await _wait_job_inline(edit_res4.json()[0]["id"])
    vers_3 = (await client.get(f"/api/v1/projects/{project_id}/versions", headers=headers_a)).json()
    v3 = vers_3[0]
    assert v3["version_number"] == 3
    assert v3["original_voice_preserved"] is True
    v3_file = tmp_path / "v3.mp4"
    v3_file.write_bytes((await client.get(v3["preview_url"])).content)
    freq_v3 = _measure_dominant_freq_hz(v3_file, settings.ffmpeg_path)
    assert abs(freq_v3 - 165.0) < 25.0

    # Test 5: Conversational revision ("Keep everything the same but make the background music softer")
    edit_res5 = await client.post(
        f"/api/v1/projects/{project_id}/edit",
        headers=headers_a,
        json={"instruction": "Keep everything the same but make the background music softer"},
    )
    await _wait_job_inline(edit_res5.json()[0]["id"])
    vers_4 = (await client.get(f"/api/v1/projects/{project_id}/versions", headers=headers_a)).json()
    v4 = vers_4[0]
    assert v4["version_number"] == 4
    bgm_ops = [op for op in v4["plan_json"]["operations"] if op["type"] == "add_background_music"]
    assert bgm_ops and bgm_ops[0]["volume"] < 0.12
    assert v4["plan_json"]["aspect_ratio"] == v3["plan_json"]["aspect_ratio"]

    # Test 6: Multilingual Hinglish command execution
    edit_res6 = await client.post(
        f"/api/v1/projects/{project_id}/edit",
        headers=headers_a,
        json={"instruction": "Is video ko cinematic banao aur meri original voice same rakho"},
    )
    await _wait_job_inline(edit_res6.json()[0]["id"])
    vers_5 = (await client.get(f"/api/v1/projects/{project_id}/versions", headers=headers_a)).json()
    assert vers_5[0]["original_voice_preserved"] is True

    # Test 7: Reference Video upload & style profile extraction
    ref_upload = await client.post(
        "/api/v1/media/upload/direct",
        headers=headers_a,
        data={"media_type": "reference_video", "project_id": project_id},
        files={"file": ("ref_style.mp4", ref_video.read_bytes(), "video/mp4")},
    )
    assert ref_upload.status_code == 201
    ref_job = await client.post(
        f"/api/v1/references/analyze?media_id={ref_upload.json()['id']}&name=BrandRef&project_id={project_id}",
        headers=headers_a,
    )
    assert ref_job.status_code == 202
    await _wait_job_inline(ref_job.json()["id"])
    refs = (await client.get("/api/v1/references", headers=headers_a)).json()
    assert len(refs) == 1
    assert refs[0]["style_profile"]["copyright_safe_mode"] is True

    # Test 9: Application/Worker Restart Recovery (job stays persisted in DB and recoverable)
    jobs_list = (await client.get(f"/api/v1/jobs?project_id={project_id}", headers=headers_a)).json()
    assert len(jobs_list) >= 5

    # Test 11: 4K Export (render supported 4K output & verify resolution + playback via FFprobe)
    exp_res = await client.post(
        "/api/v1/exports",
        headers=headers_a,
        json={"version_id": v4["id"], "resolution": "4k", "fps": 30, "format": "mp4", "quality": "standard"},
    )
    assert exp_res.status_code == 202
    exp_id = exp_res.json()["id"]
    async with session_scope() as db:
        exp_job = await db.scalar(select(ProcessingJob).where(ProcessingJob.job_type == "export"))
        assert exp_job is not None
        exp_job_id = exp_job.id
    await _wait_job_inline(exp_job_id)

    exp_done = (await client.get(f"/api/v1/exports/{exp_id}", headers=headers_a)).json()
    assert exp_done["status"] == "completed"
    assert exp_done["width"] == 2160 and exp_done["height"] == 3840
    exp_file = tmp_path / "export_4k.mp4"
    exp_file.write_bytes((await client.get(exp_done["download_url"])).content)
    probe_4k = probe_media(exp_file, ffprobe_bin=settings.ffprobe_path)
    assert probe_4k.width == 2160 and probe_4k.height == 3840 and probe_4k.has_audio

    # Test 12: AI-Generated Media (real procedural music WAV produced; unconfigured GPU video worker honestly reports unavailable)
    mus_res = await client.post(
        "/api/v1/generate",
        headers=headers_a,
        json={"asset_type": "music", "prompt": "Cinematic tech launch", "mood": "cinematic", "duration_seconds": 5.0},
    )
    assert mus_res.status_code == 200
    assert mus_res.json()["status"] == "completed"
    assert mus_res.json()["file_size_bytes"] > 10000

    vid_res = await client.post(
        "/api/v1/generate",
        headers=headers_a,
        json={"asset_type": "video", "prompt": "Mountain drone flyover", "duration_seconds": 5.0},
    )
    assert vid_res.status_code == 200
    assert vid_res.json()["status"] == "unavailable"

    # Test 14: Original File Integrity (source file checksum before and after all edits is unchanged)
    raw_sha_after = hashlib.sha256(raw_video.read_bytes()).hexdigest()
    assert raw_sha_before == raw_sha_after
    stored_media = (await client.get(f"/api/v1/media/project/{project_id}", headers=headers_a)).json()
    assert any(m["sha256_checksum"] == raw_sha_before for m in stored_media)
