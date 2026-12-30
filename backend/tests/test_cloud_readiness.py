"""Cloud deployment readiness tests: PostgreSQL URL normalization, PORT env, S3 hydration, and prod security."""

from __future__ import annotations

from pathlib import Path

import pytest

from av_backend.config import Settings, get_settings, normalize_database_url
from av_backend.services.storage_service import StorageService


def test_normalize_database_url_for_cloud_postgres():
    assert normalize_database_url("postgres://u:p@host/db?sslmode=require") == "postgresql+psycopg://u:p@host/db?sslmode=require"
    assert normalize_database_url("postgresql://u:p@host/db") == "postgresql+psycopg://u:p@host/db"
    assert normalize_database_url("sqlite+aiosqlite:///./dev.db") == "sqlite+aiosqlite:///./dev.db"


def test_production_safety_blocks_dev_secrets():
    s = Settings(av_env="production")
    with pytest.raises(RuntimeError):
        s.validate_production_safety()

    safe = Settings(
        av_env="production",
        av_jwt_secret_key="a" * 64,
        av_media_signing_secret="b" * 64,
        av_dev_expose_verification_tokens=False,
    )
    safe.validate_production_safety()


def test_storage_service_s3_hydration_fallback(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AV_STORAGE_BACKEND", "s3")
    monkeypatch.setenv("AV_STORAGE_ROOT", str(tmp_path))
    monkeypatch.setenv("AV_S3_ENDPOINT_URL", "https://r2.example.com")
    monkeypatch.setenv("AV_S3_ACCESS_KEY", "test_key")
    monkeypatch.setenv("AV_S3_SECRET_KEY", "test_secret")
    monkeypatch.setenv("AV_S3_BUCKET", "av-bucket")
    get_settings.cache_clear()

    svc = StorageService()

    class FakeS3:
        def download_file(self, bucket, key, filename):
            assert bucket == "av-bucket"
            Path(filename).write_bytes(b"hydrated-mp4-bytes")

    monkeypatch.setattr(svc, "_s3_client", lambda: FakeS3())
    resolved = svc.resolve_key("users/u1/versions/v1_render.mp4", hydrate_from_remote=True)
    assert resolved.read_bytes() == b"hydrated-mp4-bytes"
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_health_get_and_head_for_cold_start_wake(test_app):
    _app, client, _tmp = test_app
    root_get = await client.get("/")
    assert root_get.status_code == 200
    assert root_get.json()["status"] == "ok"
    assert root_get.json()["health_url"] == "/api/v1/system/health"
    root_head = await client.head("/")
    assert root_head.status_code == 200

    g = await client.get("/api/v1/system/health")
    assert g.status_code == 200
    assert g.json()["status"] == "ok"
    h = await client.head("/api/v1/system/health")
    assert h.status_code == 200
