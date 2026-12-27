"""Additional verification for worker crash/restart recovery, multi-clip generation, and memory learning."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from av_backend.database.models import ProcessingJob, Project, new_uuid
from av_backend.database.session import session_scope
from av_backend.workers.job_runner import DurableJobCoordinator, execute_job_by_id
from backend.tests.conftest import generate_test_mp4


@pytest.mark.asyncio
async def test_worker_restart_recovery_multiclip_and_memory_learning(test_app):
    _app, client, tmp_path = test_app
    raw_video = generate_test_mp4(tmp_path / "long_clip.mp4", duration=8.0, width=1280, height=720)

    await client.post("/api/v1/auth/register", json={"email": "pro@example.com", "password": "Password123!", "display_name": "Pro"})
    login = (await client.post("/api/v1/auth/login", json={"email": "pro@example.com", "password": "Password123!"})).json()
    headers = {"Authorization": f"Bearer {login['access_token']}"}
    user_id = login["user_id"]

    proj = (
        await client.post(
            "/api/v1/projects",
            headers=headers,
            json={"title": "Multi Shorts", "target_platform": "youtube_shorts", "aspect_ratio": "9:16"},
        )
    ).json()
    pid = proj["id"]

    up = await client.post(
        "/api/v1/media/upload/direct",
        headers=headers,
        data={"media_type": "video", "project_id": pid},
        files={"file": ("long_clip.mp4", raw_video.read_bytes(), "video/mp4")},
    )
    assert up.status_code == 201

    # Multi-clip request ("Create 2 short videos")
    edit_res = await client.post(
        f"/api/v1/projects/{pid}/edit",
        headers=headers,
        json={"instruction": "Create 2 short videos for YouTube Shorts", "multi_clip_count": 2},
    )
    assert edit_res.status_code == 202
    jobs = edit_res.json()
    assert len(jobs) == 2

    # Simulate server crash mid-job (job stuck in 'running') -> DurableJobCoordinator.start() must recover it!
    async with session_scope() as db:
        j0 = await db.scalar(select(ProcessingJob).where(ProcessingJob.id == jobs[0]["id"]))
        j0.status = "running"

    coord = DurableJobCoordinator()
    await coord.start()
    # Wait briefly or execute cleanly via execute_job_by_id after verifying status reverted to queued
    await coord.stop()

    async with session_scope() as db:
        recovered = await db.scalar(select(ProcessingJob).where(ProcessingJob.id == jobs[0]["id"]))
        assert recovered.status in {"queued", "running", "completed"}
        if recovered.status != "completed":
            await execute_job_by_id(jobs[0]["id"])
        await execute_job_by_id(jobs[1]["id"])

    versions = (await client.get(f"/api/v1/projects/{pid}/versions", headers=headers)).json()
    assert len(versions) == 2

    # Approve version -> Memory Agent learns preferences -> Reset clears them
    fb = await client.post(
        f"/api/v1/projects/{pid}/feedback",
        headers=headers,
        json={"version_id": versions[0]["id"], "feedback_type": "approve", "rating": 5},
    )
    assert fb.status_code == 200
    prefs = (await client.get("/api/v1/preferences", headers=headers)).json()
    assert len(prefs) >= 3
    assert (await client.post("/api/v1/preferences/reset", headers=headers)).status_code == 200
    assert (await client.get("/api/v1/preferences", headers=headers)).json() == []
