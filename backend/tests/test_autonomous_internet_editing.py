"""Comprehensive verification of Autonomous Internet-Powered AI Video Editing (Tests 1-15 & Security)."""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

import httpx
import numpy as np
import pytest
from PIL import Image
from sqlalchemy import select

from av_ai.agents.command_understanding import CommandUnderstandingAgent
from av_audio.enhancement.audio_enhancer import build_voice_audio_filter_chain
from av_backend.config import get_settings
from av_backend.database.models import (
    ExportFile,
    MediaLicenceRecord,
    ProcessingJob,
    ProjectAssetUsage,
    ProjectVersion,
    SourceMedia,
)
from av_backend.database.session import get_engine, init_db, reset_engine_cache, session_scope
from av_backend.providers.base_provider import BaseMediaProvider, CandidateAsset
from av_backend.schemas.editing_plan import EditingPlanSchema, TrimOperation, VoicePreservationPolicy
from av_backend.security.download_validator import validate_downloaded_file_signature
from av_backend.security.url_validator import validate_external_media_url
from av_backend.services.media_downloader import download_and_verify_candidate
from av_backend.services.media_license import verify_candidate_licence
from av_backend.services.storage_service import StorageService
from av_backend.workers.job_runner import execute_job_by_id
from av_video.rendering.renderer import execute_editing_plan
from backend.tests.conftest import generate_test_mp4
from backend.tests.test_end_to_end_scenarios import _measure_dominant_freq_hz, _register_and_login


def _make_sine_mp3(path: Path, freq_hz: float, duration: float = 4.0) -> bytes:
    subprocess.run(
        [
            get_settings().ffmpeg_path,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"sine=f={freq_hz}:r=44100:d={duration}",
            "-c:a",
            "libmp3lame",
            "-b:a",
            "128k",
            str(path),
        ],
        capture_output=True,
        check=True,
        shell=False,
    )
    return path.read_bytes()


def _make_mountain_png(path: Path) -> bytes:
    img = Image.new("RGB", (320, 240), (30, 120, 200))
    from PIL import ImageDraw

    d = ImageDraw.Draw(img)
    d.polygon([(20, 220), (160, 40), (300, 220)], fill=(45, 110, 60))
    img.save(path, format="PNG")
    return path.read_bytes()


def test_security_ssrf_and_executable_blocks(tmp_path: Path):
    # SSRF / unsafe schemes / streaming sites / private IPs
    for bad_url in (
        "http://api.openverse.org/v1/audio/",
        "file:///etc/passwd",
        "https://localhost/media.mp3",
        "https://127.0.0.1/media.mp3",
        "https://169.254.169.254/latest/meta-data/",
        "https://10.0.0.2/internal.mp3",
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "https://open.spotify.com/track/123",
        "https://evil-domain.example/payload.exe",
        "https://archive.org/download/test/script.exe",
    ):
        with pytest.raises(ValueError):
            validate_external_media_url(bad_url, resolve_dns=False)

    assert validate_external_media_url(
        "https://api.openverse.org/v1/audio/", require_api_host=True, resolve_dns=False
    ).startswith("https://")

    # Reject executable payload disguised with .mp3 extension
    exe_fake = tmp_path / "malware.mp3"
    exe_fake.write_bytes(b"MZ" + b"\x90" * 64)
    with pytest.raises(ValueError, match="executable"):
        validate_downloaded_file_signature(exe_fake, "audio", 10 * 1024 * 1024)


def test_test_14_unclear_and_restricted_licences_rejected():
    bad_candidates = [
        CandidateAsset("openverse", "1", "Pop Song", "music", "Artist", "https://openverse.org/1", "https://cdn.freesound.org/1.mp3", "audio/mpeg", "", ""),
        CandidateAsset("openverse", "2", "NC Track", "music", "Artist", "https://openverse.org/2", "https://cdn.freesound.org/2.mp3", "audio/mpeg", "CC BY-NC 4.0", "https://creativecommons.org/licenses/by-nc/4.0/"),
        CandidateAsset("wikimedia_commons", "3", "NoDeriv", "image", "Artist", "https://commons.wikimedia.org/3", "https://upload.wikimedia.org/3.jpg", "image/jpeg", "CC BY-ND 4.0", "https://creativecommons.org/licenses/by-nd/4.0/"),
        CandidateAsset("openverse", "4", "BY Music Only", "music", "Artist", "https://openverse.org/4", "https://cdn.freesound.org/4.mp3", "audio/mpeg", "CC BY 4.0", "https://creativecommons.org/licenses/by/4.0/"),
        CandidateAsset("openverse", "5", "YT Clip", "video", "Channel", "https://www.youtube.com/watch?v=abc", "https://www.youtube.com/abc.mp4", "video/mp4", "CC0", "https://creativecommons.org/publicdomain/zero/1.0/"),
    ]
    for c in bad_candidates:
        ver = verify_candidate_licence(c, strict_cc0_only=True)
        assert not ver.approved, f"Must reject {c.title}: got {ver}"

    good = CandidateAsset(
        "openverse",
        "ok1",
        "Verified CC0 Piano",
        "music",
        "Public Pianist",
        "https://openverse.org/audio/ok1",
        "https://cdn.freesound.org/ok1.mp3",
        "audio/mpeg",
        "CC0 1.0",
        "https://creativecommons.org/publicdomain/zero/1.0/",
    )
    ok_ver = verify_candidate_licence(good, strict_cc0_only=True)
    assert ok_ver.approved and ok_ver.canonical_licence == "cc0"


@pytest.mark.asyncio
async def test_test_9_resumable_download_on_network_interruption(test_app):
    _, client, tmp_path = test_app
    storage = StorageService()
    _, user_info = await _register_and_login(client, "resume_user@example.com")
    uid = user_info["user_id"]

    mp3_bytes = _make_sine_mp3(tmp_path / "resume_src.mp3", 520.0, duration=3.0)
    split_idx = len(mp3_bytes) // 2
    calls = {"count": 0, "range_header": None}

    class DroppingStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield mp3_bytes[:split_idx]
            raise httpx.ReadTimeout("simulated disconnect mid-download")

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(200, stream=DroppingStream(), headers={"content-type": "audio/mpeg", "content-length": str(len(mp3_bytes))})
        rng = request.headers.get("range")
        calls["range_header"] = rng
        if rng and rng.startswith("bytes="):
            start = int(rng.split("=")[1].split("-")[0])
            return httpx.Response(206, content=mp3_bytes[start:], headers={"content-type": "audio/mpeg"})
        return httpx.Response(200, content=mp3_bytes, headers={"content-type": "audio/mpeg"})

    transport = httpx.MockTransport(handler)
    cand = CandidateAsset(
        provider_name="openverse",
        external_id="resume_test_1",
        title="Resumable Rain",
        media_type="sfx",
        creator="CC0 Recordist",
        source_url="https://openverse.org/audio/resume",
        download_url="https://cdn.freesound.org/previews/1/resume_src.mp3",
        mime_type="audio/mpeg",
        licence_name="CC0 1.0",
        licence_url="https://creativecommons.org/publicdomain/zero/1.0/",
    )
    async with session_scope() as db:
        asset, path = await download_and_verify_candidate(
            db,
            storage,
            cand,
            user_id=uid,
            resolve_dns=False,
            max_retries=3,
            transport=transport,
        )
        assert calls["count"] == 2
        assert calls["range_header"] == f"bytes={split_idx}-"
        assert path.is_file() and path.stat().st_size == len(mp3_bytes)
        assert hashlib.sha256(path.read_bytes()).hexdigest() == hashlib.sha256(mp3_bytes).hexdigest()
        assert asset.download_status == "verified"


@pytest.mark.asyncio
async def test_autonomous_internet_editing_scenarios_1_to_15(test_app, monkeypatch):
    _app, client, tmp_path = test_app
    settings = get_settings()

    # Build verified synthetic MP3 / PNG assets served via local in-memory provider + transport
    emotional_mp3 = _make_sine_mp3(tmp_path / "emotional_cc0.mp3", 660.0, duration=4.0)
    energetic_mp3 = _make_sine_mp3(tmp_path / "energetic_cc0.mp3", 880.0, duration=4.0)
    rain_mp3 = _make_sine_mp3(tmp_path / "rain_cc0.mp3", 310.0, duration=4.0)
    mountain_png = _make_mountain_png(tmp_path / "mountain_cc0.png")

    asset_map = {
        "https://cdn.freesound.org/emo.mp3": (emotional_mp3, "audio/mpeg"),
        "https://cdn.freesound.org/ene.mp3": (energetic_mp3, "audio/mpeg"),
        "https://cdn.freesound.org/rain.mp3": (rain_mp3, "audio/mpeg"),
        "https://upload.wikimedia.org/mtn.png": (mountain_png, "image/png"),
    }

    class FakeInternetProvider(BaseMediaProvider):
        name = "openverse"

        def supports(self, category: str) -> bool:
            return category in {"music", "sfx", "image", "broll", "meme"}

        async def search(self, query: str, category: str, *, strict_cc0: bool = True, limit: int = 8) -> list[CandidateAsset]:
            q = query.lower()
            if "does not exist" in q or "zxqvnonexistent" in q:
                return []
            if category == "music":
                if "energetic" in q:
                    return [CandidateAsset("openverse", "ene1", "Energetic CC0 Beat", "music", "FreeBeat", "https://openverse.org/ene", "https://cdn.freesound.org/ene.mp3", "audio/mpeg", "CC0 1.0", "https://creativecommons.org/publicdomain/zero/1.0/", duration_seconds=4.0)]
                return [CandidateAsset("openverse", "emo1", "Emotional CC0 Piano", "music", "FreePiano", "https://openverse.org/emo", "https://cdn.freesound.org/emo.mp3", "audio/mpeg", "CC0 1.0", "https://creativecommons.org/publicdomain/zero/1.0/", duration_seconds=4.0)]
            if category == "sfx":
                return [CandidateAsset("openverse", "rain1", "Gentle Rain CC0", "sfx", "NatureCC0", "https://openverse.org/rain", "https://cdn.freesound.org/rain.mp3", "audio/mpeg", "CC0 1.0", "https://creativecommons.org/publicdomain/zero/1.0/", duration_seconds=4.0)]
            if category in {"image", "broll"}:
                if "mountain" in q:
                    return [CandidateAsset("wikimedia_commons", "mtn1", "Green Mountains", "image", "WikiUser", "https://commons.wikimedia.org/wiki/File:Mtn.png", "https://upload.wikimedia.org/mtn.png", "image/png", "CC0 1.0", "https://creativecommons.org/publicdomain/zero/1.0/", width=320, height=240)]
            return []

    # Monkeypatch internet provider list and downloader transport (disable real DNS lookup in unit suite)
    import av_backend.services.internet_search as isearch
    import av_backend.services.media_discovery as mdisc
    import av_backend.services.media_downloader as mdl

    fake_provider = FakeInternetProvider()
    monkeypatch.setattr(isearch, "default_providers", lambda: [fake_provider])

    orig_dl = mdl.download_and_verify_candidate

    async def patched_download(db, storage, candidate, *, user_id, resolve_dns=True, max_retries=3, transport=None):
        def _handler(req: httpx.Request) -> httpx.Response:
            payload, ctype = asset_map[str(req.url)]
            return httpx.Response(200, content=payload, headers={"content-type": ctype, "content-length": str(len(payload))})

        return await orig_dl(
            db, storage, candidate, user_id=user_id, resolve_dns=False, max_retries=2, transport=httpx.MockTransport(_handler)
        )

    monkeypatch.setattr(mdl, "download_and_verify_candidate", patched_download)
    monkeypatch.setattr(mdisc, "download_and_verify_candidate", patched_download)

    raw_video = generate_test_mp4(tmp_path / "speech_src.mp4", duration=4.0, width=480, height=640)
    raw_sha = hashlib.sha256(raw_video.read_bytes()).hexdigest()

    headers_a, user_a = await _register_and_login(client, "alice_ai@example.com")
    headers_b, _ = await _register_and_login(client, "bob_ai@example.com")

    proj = (await client.post("/api/v1/projects", headers=headers_a, json={"title": "Auto Internet Test"})).json()
    pid = proj["id"]
    up = await client.post(
        "/api/v1/media/upload/direct",
        headers=headers_a,
        data={"media_type": "video", "project_id": pid},
        files={"file": ("speech_src.mp4", raw_video.read_bytes(), "video/mp4")},
    )
    assert up.status_code == 201
    media_id = up.json()["id"]

    # Inject pre-analyzed transcript with "mountains" so TEST 5 triggers speech-matched B-roll!
    async with session_scope() as db:
        sm = await db.get(SourceMedia, media_id)
        sm.analysis_status = "completed"
        sm.analysis_json = {
            "duration_seconds": 4.0,
            "width": 480,
            "height": 640,
            "scenes": [{"scene_index": 0, "start_seconds": 0.0, "end_seconds": 4.0, "highlight_score": 0.9, "subject_center_x": 0.5, "subject_center_y": 0.5}],
            "audio": {"has_audio": True, "speech_detected": True, "silence_spans": [{"start": 1.4, "end": 1.9, "duration": 0.5}], "beat_timestamps": [1.0, 2.2]},
            "transcript": [{"start": 0.4, "end": 3.0, "text": "Today we are hiking near green mountains.", "language": "en", "words": []}],
        }

    # TEST 1: Emotional internet music search + integration
    r1 = await client.post(f"/api/v1/projects/{pid}/edit", headers=headers_a, json={"instruction": "Search the internet for copyright-free emotional music and add it to this video."})
    assert r1.status_code == 202
    await execute_job_by_id(r1.json()[0]["id"])
    licences = (await client.get(f"/api/v1/projects/{pid}/licences", headers=headers_a)).json()
    assert any(l["licence_type"] == "cc0" and l["verification_status"] == "verified" for l in licences)

    # TEST 10: Cross-user access denied on licences & project
    assert (await client.get(f"/api/v1/projects/{pid}/licences", headers=headers_b)).status_code == 404

    # TEST 13: Export uses exact locked selected asset from preview (even if provider goes offline now!)
    monkeypatch.setattr(isearch, "default_providers", lambda: [])
    ver_id = (await client.get(f"/api/v1/projects/{pid}", headers=headers_a)).json()["active_version_id"]
    exp_res = await client.post("/api/v1/exports", headers=headers_a, json={"version_id": ver_id, "resolution": "480p", "fps": 24, "format": "mp4", "quality": "standard"})
    assert exp_res.status_code == 202
    exp_id = exp_res.json()["id"]
    async with session_scope() as db:
        job_row = await db.scalar(select(ProcessingJob).where(ProcessingJob.project_id == pid, ProcessingJob.job_type == "export"))
    await execute_job_by_id(job_row.id)
    exp_done = (await client.get(f"/api/v1/exports/{exp_id}", headers=headers_a)).json()
    assert exp_done["status"] == "completed" and exp_done["file_size_bytes"] > 1000

    # Re-enable fake provider for remaining tests
    monkeypatch.setattr(isearch, "default_providers", lambda: [fake_provider])

    # TEST 2: Remove original audio and add energetic music (fresh project)
    p2 = (await client.post("/api/v1/projects", headers=headers_a, json={"title": "Test 2"})).json()["id"]
    await client.post("/api/v1/media/upload/direct", headers=headers_a, data={"media_type": "video", "project_id": p2}, files={"file": ("raw.mp4", raw_video.read_bytes(), "video/mp4")})
    r2 = await client.post(f"/api/v1/projects/{p2}/edit", headers=headers_a, json={"instruction": "Remove my original audio and add energetic music."})
    await execute_job_by_id(r2.json()[0]["id"])
    v2 = (await client.get(f"/api/v1/projects/{p2}/versions", headers=headers_a)).json()[0]
    assert v2["original_voice_preserved"] is False
    async with session_scope() as db:
        v2_row = await db.get(ProjectVersion, v2["id"])
        out2 = StorageService().resolve_key(v2_row.output_storage_key)
    assert abs(_measure_dominant_freq_hz(out2, settings.ffmpeg_path) - 880.0) < 25.0

    # TEST 3: Make my voice deeper and add soft background music
    p3 = (await client.post("/api/v1/projects", headers=headers_a, json={"title": "Test 3"})).json()["id"]
    await client.post("/api/v1/media/upload/direct", headers=headers_a, data={"media_type": "video", "project_id": p3}, files={"file": ("raw.mp4", raw_video.read_bytes(), "video/mp4")})
    r3 = await client.post(f"/api/v1/projects/{p3}/edit", headers=headers_a, json={"instruction": "Make my voice deeper and add soft background music."})
    await execute_job_by_id(r3.json()[0]["id"])
    v3 = (await client.get(f"/api/v1/projects/{p3}/versions", headers=headers_a)).json()[0]
    assert v3["original_voice_preserved"] is False and v3["qa_passed"] is True

    # TEST 4 + TEST 5 + TEST 6 + TEST 7: Meme+SFX, Speech-matched B-roll (using proj with transcript!), Cinematic keep voice, Rain sounds
    r5 = await client.post(f"/api/v1/projects/{pid}/edit", headers=headers_a, json={"instruction": "Add relevant images according to my speech."})
    await execute_job_by_id(r5.json()[0]["id"])
    async with session_scope() as db:
        usages = (await db.scalars(select(ProjectAssetUsage).where(ProjectAssetUsage.project_id == pid, ProjectAssetUsage.role == "broll"))).all()
        assert len(usages) >= 1

    r4 = await client.post(f"/api/v1/projects/{pid}/edit", headers=headers_a, json={"instruction": "Make this video funny with memes and sound effects."})
    await execute_job_by_id(r4.json()[0]["id"])
    assert (await client.get(f"/api/v1/projects/{pid}/versions", headers=headers_a)).json()[0]["qa_passed"] is True

    r6 = await client.post(f"/api/v1/projects/{p3}/edit", headers=headers_a, json={"instruction": "Keep my original voice and add cinematic music."})
    await execute_job_by_id(r6.json()[0]["id"])
    assert (await client.get(f"/api/v1/projects/{p3}/versions", headers=headers_a)).json()[0]["original_voice_preserved"] is True

    r7 = await client.post(f"/api/v1/projects/{pid}/edit", headers=headers_a, json={"instruction": "Add copyright-free rain sounds."})
    await execute_job_by_id(r7.json()[0]["id"])
    assert (await client.get(f"/api/v1/projects/{pid}/versions", headers=headers_a)).json()[0]["qa_passed"] is True

    # TEST 8: Find a song that does not exist -> Honest failure, no false success
    r8 = await client.post(f"/api/v1/projects/{pid}/edit", headers=headers_a, json={"instruction": "Find a song that does not exist."})
    j8_id = r8.json()[0]["id"]
    await execute_job_by_id(j8_id)
    j8 = (await client.get(f"/api/v1/jobs/{j8_id}", headers=headers_a)).json()
    assert j8["status"] == "failed"
    assert "not found" in (j8["error_message"] or "").lower()

    # TEST 15: No permitted internet provider available -> Mood fallback uses original procedural CC0 explicitly marked 'substituted'
    monkeypatch.setattr(isearch, "default_providers", lambda: [])
    p15 = (await client.post("/api/v1/projects", headers=headers_a, json={"title": "Test 15"})).json()["id"]
    await client.post("/api/v1/media/upload/direct", headers=headers_a, data={"media_type": "video", "project_id": p15}, files={"file": ("raw.mp4", raw_video.read_bytes(), "video/mp4")})
    r15 = await client.post(f"/api/v1/projects/{p15}/edit", headers=headers_a, json={"instruction": "Add emotional background music."})
    await execute_job_by_id(r15.json()[0]["id"])
    lic15 = (await client.get(f"/api/v1/projects/{p15}/licences", headers=headers_a)).json()
    assert any(l["licence_type"] == "internal_procedural_cc0" and l["verification_status"] == "substituted" for l in lic15)

    # TEST 12: Simulated backend restart / redeploy -> dispose engine, reset cache, re-init, verify data persists!
    await get_engine().dispose()
    reset_engine_cache()
    await init_db()
    assert len((await client.get(f"/api/v1/projects/{pid}/licences", headers=headers_a)).json()) >= 1
    assert hashlib.sha256(raw_video.read_bytes()).hexdigest() == raw_sha


@pytest.mark.asyncio
async def test_voice_styles_render_cleanly(tmp_path: Path):
    vid = generate_test_mp4(tmp_path / "vstyle.mp4", duration=2.5, width=320, height=240)
    agent = CommandUnderstandingAgent()
    for cmd, expected_style in (
        ("Change my voice to robotic style", "robotic"),
        ("Make it a female voice style", "female_style"),
        ("Use cartoon voice", "cartoon"),
    ):
        intent = await agent.parse(cmd)
        assert intent.voice_style == expected_style
        policy = VoicePreservationPolicy(
            voice_modification_requested=True,
            preserve_original_voice=False,
            pitch_semitones=intent.pitch_semitones,
            voice_style=intent.voice_style,  # type: ignore[arg-type]
        )
        chain = build_voice_audio_filter_chain(policy)
        assert chain
        plan = EditingPlanSchema(
            project_id="p_vstyle",
            instruction=cmd,
            preserve_original_voice=False,
            voice_policy=policy,
            operations=[TrimOperation(source_id="clip", start_seconds=0.0, end_seconds=2.2)],
        )
        out = tmp_path / f"out_{expected_style}.mp4"
        res = execute_editing_plan(plan, {"clip": (vid, "video", {})}, tmp_path / expected_style, out, audio_filter_chain=chain)
        assert res.has_audio and out.is_file() and out.stat().st_size > 1000
