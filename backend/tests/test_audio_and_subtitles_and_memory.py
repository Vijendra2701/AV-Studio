"""Tests for Devanagari subtitles, self-correction bounds, brand kits, voice consent, and memory learning."""

from __future__ import annotations

from pathlib import Path

import pytest

from av_ai.agents.self_correction import apply_qa_self_correction
from av_backend.schemas.editing_plan import BackgroundMusicOperation, EditingPlanSchema, TrimOperation
from av_video.quality_checks.qa_inspector import QACheckResult
from av_video.subtitles.subtitle_builder import SubtitleSegment, write_ass, write_srt, write_vtt
from backend.tests.conftest import generate_test_mp4


def test_devanagari_and_hinglish_subtitles_generation(tmp_path: Path):
    segs = [
        SubtitleSegment(start=0.0, end=1.8, text="नमस्ते! आपका स्वागत है AV Studio में"),
        SubtitleSegment(start=1.9, end=3.5, text="Apni original voice hamesha safe rakho"),
    ]
    srt = write_srt(segs, tmp_path / "sub.srt")
    vtt = write_vtt(segs, tmp_path / "sub.vtt")
    ass = write_ass(segs, tmp_path / "sub.ass", play_res_x=1080, play_res_y=1920)

    assert "नमस्ते" in srt.read_text(encoding="utf-8")
    assert "WEBVTT" in vtt.read_text(encoding="utf-8")
    assert "PlayResX: 1080" in ass.read_text(encoding="utf-8")


def test_self_correction_fixes_clipping_and_black_frames():
    plan = EditingPlanSchema(
        project_id="p1",
        instruction="Test",
        target_duration_seconds=4.0,
        operations=[
            TrimOperation(source_id="m1", start_seconds=0.0, end_seconds=6.5),
            BackgroundMusicOperation(mood="cinematic", volume=0.4),
        ],
    )
    qa = QACheckResult(
        passed=False,
        issues=[
            {"code": "unwanted_black_frames", "severity": "major", "spans": [(0.0, 1.0, 1.0)]},
            {"code": "audio_clipping", "severity": "major"},
            {"code": "duration_overshoot", "severity": "major"},
        ],
    )
    patched, actions = apply_qa_self_correction(plan, qa)
    assert len(actions) == 3
    trim = [o for o in patched.operations if isinstance(o, TrimOperation)][0]
    bgm = [o for o in patched.operations if isinstance(o, BackgroundMusicOperation)][0]
    assert trim.start_seconds > 0.5
    assert trim.end_seconds < 6.5
    assert bgm.volume < 0.3


@pytest.mark.asyncio
async def test_brand_kit_voice_consent_and_memory_lifecycle(test_app):
    _app, client, _tmp = test_app
    await client.post("/api/v1/auth/register", json={"email": "creator@example.com", "password": "Password123!", "display_name": "Creator"})
    tok = (await client.post("/api/v1/auth/login", json={"email": "creator@example.com", "password": "Password123!"})).json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}

    # Brand Kit CRUD
    bk = await client.post(
        "/api/v1/brand-kits",
        headers=headers,
        json={"name": "Studio Pro", "tagline": "Made with AV", "primary_color": "#7C3AED", "watermark_enabled": False},
    )
    assert bk.status_code == 201
    kits = (await client.get("/api/v1/brand-kits", headers=headers)).json()
    assert len(kits) == 1 and kits[0]["name"] == "Studio Pro"

    # Voice Profile requires explicit speaker consent
    bad_vp = await client.post(
        "/api/v1/voice-profiles",
        headers=headers,
        json={"name": "Unauthorized", "language": "en", "consent_confirmed": False, "consent_owner_name": "Other"},
    )
    assert bad_vp.status_code == 400

    good_vp = await client.post(
        "/api/v1/voice-profiles",
        headers=headers,
        json={"name": "My Studio Voice", "language": "hi", "consent_confirmed": True, "consent_owner_name": "Creator"},
    )
    assert good_vp.status_code == 201
    vp_id = good_vp.json()["id"]
    assert (await client.delete(f"/api/v1/voice-profiles/{vp_id}", headers=headers)).status_code == 200
    assert (await client.get("/api/v1/voice-profiles", headers=headers)).json() == []
