"""Regression tests for once-only upload, lost confirmation recovery, job deduplication, and 9s/30s/60s real edits."""

from __future__ import annotations

import hashlib

import pytest
from sqlalchemy import func, select

from av_backend.config import get_settings
from av_backend.database.models import ProcessingJob, SourceMedia
from av_backend.database.session import session_scope
from av_backend.workers.job_runner import execute_job_by_id
from av_video.analysis.inspector import probe_media
from backend.tests.conftest import generate_test_mp4


async def _login_user(client, email: str):
    r1 = await client.post("/api/v1/auth/register", json={"email": email, "password": "StrongPass123!", "display_name": "Uploader"})
    assert r1.status_code == 201
    r2 = await client.post("/api/v1/auth/login", json={"email": email, "password": "StrongPass123!"})
    assert r2.status_code == 200
    return {"Authorization": f"Bearer {r2.json()['access_token']}"}


@pytest.mark.asyncio
async def test_upload_only_once_lost_confirmation_and_durations_9s_30s_60s(test_app):
    _app, client, tmp_path = test_app
    settings = get_settings()
    headers = await _login_user(client, "onceonly@example.com")

    # 1. Real 9-second video staged with extensionless filename (exact v1.0.6 regression case)
    vid_9s = generate_test_mp4(tmp_path / "source_9s.mp4", duration=9.0, width=720, height=1280)
    raw_bytes = vid_9s.read_bytes()
    sha9 = hashlib.sha256(raw_bytes).hexdigest()

    proj = await client.post(
        "/api/v1/projects",
        headers=headers,
        json={"title": "Once Only 9s", "target_platform": "youtube_video", "aspect_ratio": "original"},
    )
    assert proj.status_code == 201
    pid = proj.json()["id"]

    # Chunked upload init with extensionless staged filename ("media_0_1766999")
    chunk_size = max(65536, len(raw_bytes) // 2 + 1)
    init1 = await client.post(
        "/api/v1/media/upload/init",
        headers=headers,
        json={
            "project_id": pid,
            "media_type": "video",
            "filename": "media_0_1766999",
            "mime_type": "video/mp4",
            "total_size_bytes": len(raw_bytes),
            "chunk_size_bytes": chunk_size,
            "expected_sha256": sha9,
        },
    )
    assert init1.status_code == 200
    uid = init1.json()["upload_id"]
    assert init1.json()["status"] == "active"

    # Re-calling init before chunks finish resumes the exact same upload_id
    init1_dup = await client.post(
        "/api/v1/media/upload/init",
        headers=headers,
        json={
            "project_id": pid,
            "media_type": "video",
            "filename": "media_0_1766999",
            "mime_type": "video/mp4",
            "total_size_bytes": len(raw_bytes),
            "chunk_size_bytes": chunk_size,
            "expected_sha256": sha9,
        },
    )
    assert init1_dup.status_code == 200
    assert init1_dup.json()["upload_id"] == uid

    c0 = await client.put(
        f"/api/v1/media/upload/{uid}/chunk?chunk_index=0",
        headers=headers,
        files={"file": ("media_0_1766999", raw_bytes[:chunk_size], "application/octet-stream")},
    )
    assert c0.status_code == 200
    c1 = await client.put(
        f"/api/v1/media/upload/{uid}/chunk?chunk_index=1",
        headers=headers,
        files={"file": ("media_0_1766999", raw_bytes[chunk_size:], "application/octet-stream")},
    )
    assert c1.status_code == 200
    assert c1.json()["received_chunks"] == [0, 1]

    # Complete upload (previously threw HTTP 400: Extension '' is not allowed!)
    comp1 = await client.post(f"/api/v1/media/upload/{uid}/complete", headers=headers)
    assert comp1.status_code == 200, comp1.text
    media_id = comp1.json()["id"]
    assert comp1.json()["sha256_checksum"] == sha9
    assert comp1.json()["original_filename"].endswith(".mp4")

    # Simulate LOST /complete HTTP response:
    # a) Polling GET /upload/{uid} recovers completed media without re-upload
    status_after = await client.get(f"/api/v1/media/upload/{uid}", headers=headers)
    assert status_after.status_code == 200
    assert status_after.json()["status"] == "completed"
    assert status_after.json()["source_media_id"] == media_id
    assert status_after.json()["media"]["id"] == media_id

    # b) Re-calling POST /upload/{uid}/complete is idempotent and returns the same media_id
    comp_retry = await client.post(f"/api/v1/media/upload/{uid}/complete", headers=headers)
    assert comp_retry.status_code == 200
    assert comp_retry.json()["id"] == media_id

    # c) Re-calling POST /upload/init with same sha256 returns already completed media (0 re-uploads)
    init_after = await client.post(
        "/api/v1/media/upload/init",
        headers=headers,
        json={
            "project_id": pid,
            "media_type": "video",
            "filename": "source_9s.mp4",
            "mime_type": "video/mp4",
            "total_size_bytes": len(raw_bytes),
            "chunk_size_bytes": chunk_size,
            "expected_sha256": sha9,
        },
    )
    assert init_after.status_code == 200
    assert init_after.json()["status"] == "completed"
    assert init_after.json()["media"]["id"] == media_id

    # Verify exactly 1 SourceMedia row in DB
    async with session_scope() as db:
        media_cnt = await db.scalar(select(func.count()).select_from(SourceMedia).where(SourceMedia.project_id == pid))
        assert media_cnt == 1

    # Idempotent editing job submission with client_request_id
    req_id = "worker-once-only-req-9s"
    edit1 = await client.post(
        f"/api/v1/projects/{pid}/edit",
        headers=headers,
        json={"instruction": "Edit this video professionally with subtitles", "client_request_id": req_id},
    )
    assert edit1.status_code == 202
    job_id = edit1.json()[0]["id"]

    # Repeated tap / lost response retry before execution finishes -> same job_id
    edit1_dup = await client.post(
        f"/api/v1/projects/{pid}/edit",
        headers=headers,
        json={"instruction": "Edit this video professionally with subtitles", "client_request_id": req_id},
    )
    assert edit1_dup.status_code == 202
    assert edit1_dup.json()[0]["id"] == job_id

    # Execute single editing job
    await execute_job_by_id(job_id)
    j_done = (await client.get(f"/api/v1/jobs/{job_id}", headers=headers)).json()
    assert j_done["status"] == "completed"

    # Retrying with same client_request_id EVEN AFTER completion still returns same completed job_id
    edit1_after = await client.post(
        f"/api/v1/projects/{pid}/edit",
        headers=headers,
        json={"instruction": "Edit this video professionally with subtitles", "client_request_id": req_id},
    )
    assert edit1_after.json()[0]["id"] == job_id

    vers = (await client.get(f"/api/v1/projects/{pid}/versions", headers=headers)).json()
    assert len(vers) == 1
    assert 8.3 <= vers[0]["duration_seconds"] <= 9.6
    out_9s = tmp_path / "out_9s.mp4"
    out_9s.write_bytes((await client.get(vers[0]["preview_url"])).content)
    p9 = probe_media(out_9s, ffprobe_bin=settings.ffprobe_path)
    assert p9.has_video and p9.has_audio

    # Conversational follow-up command reuses existing SourceMedia without re-uploading
    edit2 = await client.post(
        f"/api/v1/projects/{pid}/edit",
        headers=headers,
        json={"instruction": "Add warm cinematic glow", "client_request_id": "followup-9s-req"},
    )
    assert edit2.status_code == 202
    await execute_job_by_id(edit2.json()[0]["id"])
    async with session_scope() as db:
        media_cnt_after = await db.scalar(select(func.count()).select_from(SourceMedia).where(SourceMedia.project_id == pid))
        jobs_cnt = await db.scalar(select(func.count()).select_from(ProcessingJob).where(ProcessingJob.project_id == pid))
        assert media_cnt_after == 1
        assert jobs_cnt == 2

    # 2. Verify 30s and 60s uploads & duration preservation
    for dur_s in (30.0, 60.0):
        clip = generate_test_mp4(tmp_path / f"src_{int(dur_s)}s.mp4", duration=dur_s, width=640, height=360)
        cb = clip.read_bytes()
        csha = hashlib.sha256(cb).hexdigest()
        pr = await client.post(
            "/api/v1/projects",
            headers=headers,
            json={"title": f"Test {int(dur_s)}s", "target_platform": "youtube_video", "aspect_ratio": "original"},
        )
        assert pr.status_code == 201
        cpid = pr.json()["id"]
        in_r = await client.post(
            "/api/v1/media/upload/init",
            headers=headers,
            json={
                "project_id": cpid,
                "media_type": "video",
                "filename": f"clip_{int(dur_s)}s.mp4",
                "mime_type": "video/mp4",
                "total_size_bytes": len(cb),
                "chunk_size_bytes": len(cb),
                "expected_sha256": csha,
            },
        )
        assert in_r.status_code == 200
        cuid = in_r.json()["upload_id"]
        await client.put(
            f"/api/v1/media/upload/{cuid}/chunk?chunk_index=0",
            headers=headers,
            files={"file": (f"clip_{int(dur_s)}s.mp4", cb, "application/octet-stream")},
        )
        done_m = await client.post(f"/api/v1/media/upload/{cuid}/complete", headers=headers)
        assert done_m.status_code == 200
        ed = await client.post(
            f"/api/v1/projects/{cpid}/edit",
            headers=headers,
            json={"instruction": "Keep full video and enhance colors", "client_request_id": f"req-{int(dur_s)}"},
        )
        assert ed.status_code == 202
        await execute_job_by_id(ed.json()[0]["id"])
        cv = (await client.get(f"/api/v1/projects/{cpid}/versions", headers=headers)).json()
        assert len(cv) == 1
        assert abs(cv[0]["duration_seconds"] - dur_s) <= 1.2
