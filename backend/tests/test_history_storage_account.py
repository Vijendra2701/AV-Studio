"""Tests for Project History bulk management, Storage breakdown & cleanup, Account management, and Deletion Safety."""

from __future__ import annotations

import pytest
from sqlalchemy import func, select

from av_backend.database.models import (
    AIGeneratedAsset,
    BrandProfile,
    ExportFile,
    ExternalMediaAsset,
    Feedback,
    ProcessingJob,
    Project,
    ProjectConversation,
    ProjectVersion,
    ReferenceStyleProfile,
    SourceMedia,
    UploadSession,
    User,
    UserPreference,
    UserSession,
    VoiceProfile,
)
from av_backend.database.session import session_scope
from av_backend.services.storage_service import StorageService
from backend.tests.test_end_to_end_scenarios import _register_and_login


@pytest.mark.asyncio
async def test_project_history_bulk_status_filters_and_active_protection(test_app):
    _, client, _ = test_app
    owner_headers, owner_tok = await _register_and_login(client, "hist_owner@example.com")
    other_headers, _ = await _register_and_login(client, "hist_other@example.com")
    owner_id = owner_tok["user_id"]

    async def make_proj(headers, title):
        r = await client.post("/api/v1/projects", headers=headers, json={"title": title})
        assert r.status_code == 201
        return r.json()["id"]

    p_done = await make_proj(owner_headers, "Done")
    p_fail = await make_proj(owner_headers, "Failed")
    p_cancel = await make_proj(owner_headers, "Cancelled")
    p_active = await make_proj(owner_headers, "Active")
    p_other = await make_proj(other_headers, "Foreign")

    storage = StorageService()
    async with session_scope() as db:
        (await db.get(Project, p_done)).status = "completed"
        (await db.get(Project, p_fail)).status = "failed"
        (await db.get(Project, p_cancel)).status = "cancelled"
        (await db.get(Project, p_active)).status = "processing"
        for pid, tag in ((p_done, "done.mp4"), (p_fail, "fail.mp4"), (p_cancel, "cancel.mp4")):
            k, sha, sz = storage.store_bytes(b"X" * 4096, owner_id, "sources", tag, pid)
            db.add(SourceMedia(
                user_id=owner_id, project_id=pid, media_type="video", original_filename=tag,
                mime_type="video/mp4", file_size_bytes=sz, sha256_checksum=sha, storage_key=k,
            ))
            db.add(ProjectConversation(user_id=owner_id, project_id=pid, role="user", message_text="msg"))
        db.add(ProcessingJob(user_id=owner_id, project_id=p_active, job_type="edit", status="running"))
        await db.commit()

    # 1. Dry-run preview of "failed" reports exact counts without deleting
    prev = await client.post("/api/v1/projects/cleanup", headers=owner_headers, json={"scope": "failed", "action": "delete_projects", "dry_run": True})
    assert prev.status_code == 200
    pd = prev.json()
    assert pd["affected_projects"] == 1 and pd["affected_files"] == 1 and pd["recoverable_bytes"] >= 4096
    assert (await client.get(f"/api/v1/projects/{p_fail}", headers=owner_headers)).status_code == 200

    # 2. Delete all failed + all cancelled
    d_fail = await client.post("/api/v1/projects/cleanup", headers=owner_headers, json={"scope": "failed", "action": "delete_projects"})
    assert d_fail.status_code == 200 and d_fail.json()["affected_projects"] == 1
    d_cancel = await client.post("/api/v1/projects/cleanup", headers=owner_headers, json={"scope": "cancelled", "action": "delete_projects"})
    assert d_cancel.status_code == 200 and d_cancel.json()["affected_projects"] == 1

    # 3. Bulk clear ALL skips active job cleanly for delete_projects while deleting completed
    d_all = await client.post("/api/v1/projects/cleanup", headers=owner_headers, json={"scope": "all", "action": "delete_projects"})
    assert d_all.status_code == 200
    ad = d_all.json()
    assert ad["affected_projects"] == 1
    assert ad["skipped_active_count"] == 1

    # Active project and other user's project remain intact
    remaining = (await client.get("/api/v1/projects", headers=owner_headers)).json()
    assert [p["id"] for p in remaining] == [p_active]
    assert (await client.get(f"/api/v1/projects/{p_other}", headers=other_headers)).status_code == 200


@pytest.mark.asyncio
async def test_storage_management_summary_and_all_10_clean_categories(test_app):
    _, client, _ = test_app
    headers, tok = await _register_and_login(client, "stor_user@example.com")
    other_headers, other_tok = await _register_and_login(client, "stor_other@example.com")
    uid = tok["user_id"]

    p_ok = (await client.post("/api/v1/projects", headers=headers, json={"title": "Main"})).json()["id"]
    p_fail = (await client.post("/api/v1/projects", headers=headers, json={"title": "Fail"})).json()["id"]
    p_active = (await client.post("/api/v1/projects", headers=headers, json={"title": "Running"})).json()["id"]

    storage = StorageService()
    tracked_paths = []
    async with session_scope() as db:
        (await db.get(Project, p_fail)).status = "failed"
        (await db.get(Project, p_active)).status = "processing"
        db.add(ProcessingJob(id="active-job-1", user_id=uid, project_id=p_active, job_type="edit", status="running"))

        kv, sv, bv = storage.store_bytes(b"V" * 2048, uid, "sources", "v.mp4", "mv1")
        ki, si, bi = storage.store_bytes(b"I" * 1024, uid, "sources", "i.png", "mi1")
        ka, sa, ba = storage.store_bytes(b"A" * 1024, uid, "sources", "a.mp3", "ma1")
        kact, sact, bact = storage.store_bytes(b"Q" * 1024, uid, "sources", "act.mp4", "mact")
        tracked_paths.extend([storage.resolve_key(kv), storage.resolve_key(ki), storage.resolve_key(ka)])

        db.add_all([
            SourceMedia(user_id=uid, project_id=p_ok, media_type="video", original_filename="v.mp4", mime_type="video/mp4", file_size_bytes=bv, sha256_checksum=sv, storage_key=kv),
            SourceMedia(user_id=uid, project_id=p_ok, media_type="image", original_filename="i.png", mime_type="image/png", file_size_bytes=bi, sha256_checksum=si, storage_key=ki),
            SourceMedia(user_id=uid, project_id=p_ok, media_type="audio", original_filename="a.mp3", mime_type="audio/mp3", file_size_bytes=ba, sha256_checksum=sa, storage_key=ka),
            SourceMedia(user_id=uid, project_id=p_active, media_type="video", original_filename="act.mp4", mime_type="video/mp4", file_size_bytes=bact, sha256_checksum=sact, storage_key=kact),
        ])

        kg, sg, bg = storage.store_bytes(b"G" * 1500, uid, "generated", "gen.png", "ga1")
        db.add(AIGeneratedAsset(user_id=uid, project_id=p_ok, asset_type="image", provider_name="modal", model_name="sd", prompt_text="p", storage_key=kg, file_size_bytes=bg))
        ke, se, be = storage.store_bytes(b"E" * 3000, uid, "exports", "out.mp4", "ex1")
        db.add(ExternalMediaAsset(user_id=uid, provider_name="openverse", external_id="ext1", title="ext", media_type="image", source_url="https://x", download_url="https://x", storage_key=storage.store_bytes(b"X" * 512, uid, "cache", "ext.png", "ea1")[0], file_size_bytes=512))

        from av_backend.database.models import EditingPlan
        plan = EditingPlan(id="plan1", project_id=p_ok, user_id=uid, instruction_text="edit", parsed_intent_json={}, plan_json={})
        db.add(plan)
        await db.flush()
        kv_out, _, bv_out = storage.store_bytes(b"R" * 2500, uid, "versions", "render.mp4", "pv1")
        db.add(ProjectVersion(id="ver1", project_id=p_ok, user_id=uid, version_number=1, plan_id="plan1", output_storage_key=kv_out, output_size_bytes=bv_out, output_sha256="ab"*32, duration_seconds=5.0, width=720, height=1280, fps=30.0))
        await db.flush()
        db.add(ExportFile(project_id=p_ok, user_id=uid, version_id="ver1", resolution_label="1080p", width=720, height=1280, fps=30.0, output_format="mp4", storage_key=ke, file_size_bytes=be, status="completed"))

        # Failed project source + inactive temp work dir + orphan file
        kf, sf, bf = storage.store_bytes(b"F" * 900, uid, "sources", "fail.mp4", "mf1")
        db.add(SourceMedia(user_id=uid, project_id=p_fail, media_type="video", original_filename="fail.mp4", mime_type="video/mp4", file_size_bytes=bf, sha256_checksum=sf, storage_key=kf))
        tmp_old = storage.root / "users" / uid / "work" / "old-job"
        tmp_old.mkdir(parents=True, exist_ok=True)
        (tmp_old / "tmp.raw").write_bytes(b"T" * 1200)
        tmp_act = storage.root / "users" / uid / "work" / "active-job-1"
        tmp_act.mkdir(parents=True, exist_ok=True)
        (tmp_act / "keep.raw").write_bytes(b"K" * 600)
        orphan = storage.root / "users" / uid / "misc" / "orphan.bin"
        orphan.parent.mkdir(parents=True, exist_ok=True)
        (orphan).write_bytes(b"O" * 800)
        await db.commit()

    sum_res = await client.get("/api/v1/storage/summary", headers=headers)
    assert sum_res.status_code == 200
    s0 = sum_res.json()
    assert s0["used_bytes"] > 10000
    assert s0["active_jobs_count"] >= 1
    assert len(s0["categories"]) == 9

    for cat in (
        "failed_project_files",
        "temporary_files",
        "unused_storage",
        "ai_generated_media",
        "edited_videos",
        "uploaded_videos",
        "uploaded_images",
        "uploaded_audio",
        "cache",
    ):
        prev = await client.post("/api/v1/storage/clean", headers=headers, json={"category": cat, "dry_run": True})
        assert prev.status_code == 200 and prev.json()["dry_run"] is True
        act = await client.post("/api/v1/storage/clean", headers=headers, json={"category": cat, "dry_run": False})
        assert act.status_code == 200 and act.json()["cleared"] is True

    # Active work dir & active project video MUST STILL EXIST because active job was protected!
    assert (storage.root / "users" / uid / "work" / "active-job-1" / "keep.raw").is_file()
    assert storage.resolve_key(kact).is_file()
    for p_del in tracked_paths:
        assert not p_del.exists()

    # After marking active job completed, clean all_storage drops used_bytes to 0
    async with session_scope() as db:
        (await db.get(ProcessingJob, "active-job-1")).status = "completed"
        await db.commit()
    final_clean = await client.post("/api/v1/storage/clean", headers=headers, json={"category": "all_storage", "dry_run": False})
    assert final_clean.status_code == 200
    assert final_clean.json()["summary"]["used_bytes"] == 0
    # Other user untouched
    other_sum = await client.get("/api/v1/storage/summary", headers=other_headers)
    assert other_sum.status_code == 200 and other_tok["user_id"] != uid


@pytest.mark.asyncio
async def test_account_management_password_reauth_and_isolation(test_app):
    _, client, _ = test_app
    headers_a, tok_a = await _register_and_login(client, "acct_a@example.com", "OldPass123!")
    headers_b, _ = await _register_and_login(client, "acct_b@example.com", "OtherPass123!")
    uid_a = tok_a["user_id"]

    # 1. Edit profile & language
    prof = await client.patch("/api/v1/auth/profile", headers=headers_a, json={"display_name": "Vijay Editor", "preferred_language": "hi"})
    assert prof.status_code == 200 and prof.json()["display_name"] == "Vijay Editor" and prof.json()["preferred_language"] == "hi"

    # 2. Change password (wrong current fails with 401, right succeeds)
    bad_pw = await client.post("/api/v1/auth/change-password", headers=headers_a, json={"current_password": "Wrong", "new_password": "NewPass456!"})
    assert bad_pw.status_code == 401
    ok_pw = await client.post("/api/v1/auth/change-password", headers=headers_a, json={"current_password": "OldPass123!", "new_password": "NewPass456!"})
    assert ok_pw.status_code == 200

    # 3. AI memory clear + Personal data wipe keeping account intact
    await client.post("/api/v1/projects", headers=headers_a, json={"title": "Keep Me Check"})
    await client.post("/api/v1/projects", headers=headers_b, json={"title": "User B Project"})
    async with session_scope() as db:
        db.add(UserPreference(user_id=uid_a, category="style", key="pacing", value_json={"value": "fast"}))
        db.add(ReferenceStyleProfile(user_id=uid_a, name="Ref1", style_profile_json={}))
        db.add(VoiceProfile(user_id=uid_a, name="Voice1", language="en", consent_confirmed=True, consent_owner_name="Vijay"))
        db.add(BrandProfile(user_id=uid_a, name="Brand1"))
        await db.commit()

    mem_p = await client.post("/api/v1/memory/clear?dry_run=true", headers=headers_a)
    assert mem_p.status_code == 200 and mem_p.json()["affected_records"] == 2
    mem_c = await client.post("/api/v1/memory/clear?dry_run=false", headers=headers_a)
    assert mem_c.status_code == 200 and mem_c.json()["cleared"] is True

    wipe_p = await client.post("/api/v1/auth/delete-personal-data", headers=headers_a, json={"dry_run": True})
    assert wipe_p.status_code == 200 and wipe_p.json()["affected_projects"] == 1
    wipe_do = await client.post("/api/v1/auth/delete-personal-data", headers=headers_a, json={"dry_run": False})
    assert wipe_do.status_code == 200 and wipe_do.json()["deleted"] is True
    assert (await client.get("/api/v1/auth/me", headers=headers_a)).status_code == 200  # Account still alive!
    assert (await client.get("/api/v1/projects", headers=headers_a)).json() == []

    # 4. Logout from all devices invalidates active token immediately
    assert (await client.post("/api/v1/auth/logout-all", headers=headers_a)).status_code == 200
    assert (await client.get("/api/v1/auth/me", headers=headers_a)).status_code == 401

    # Re-login with NEW password
    rel = await client.post("/api/v1/auth/login", json={"email": "acct_a@example.com", "password": "NewPass456!"})
    assert rel.status_code == 200
    headers_a2 = {"Authorization": f"Bearer {rel.json()['access_token']}"}

    # 5. Permanent account deletion MUST enforce password re-authentication
    bad_del = await client.post("/api/v1/auth/account/delete", headers=headers_a2, json={"password": "WrongPassword", "dry_run": False})
    assert bad_del.status_code == 401
    good_del = await client.post("/api/v1/auth/account/delete", headers=headers_a2, json={"password": "NewPass456!", "dry_run": False})
    assert good_del.status_code == 200 and good_del.json()["deleted"] is True

    # User A cannot log in or use token; User B's project is completely untouched!
    assert (await client.get("/api/v1/auth/me", headers=headers_a2)).status_code == 401
    assert (await client.post("/api/v1/auth/login", json={"email": "acct_a@example.com", "password": "NewPass456!"})).status_code == 401
    assert len((await client.get("/api/v1/projects", headers=headers_b)).json()) == 1
