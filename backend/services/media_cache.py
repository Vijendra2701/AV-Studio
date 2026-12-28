"""Verified external media asset cache lookup & SHA-256 deduplication per user."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from av_backend.database.models import ExternalMediaAsset
from av_backend.services.storage_service import StorageService


async def find_cached_asset(
    db: AsyncSession,
    storage: StorageService,
    *,
    user_id: str,
    provider_name: str,
    external_id: str,
) -> tuple[ExternalMediaAsset, Path] | None:
    row = await db.scalar(
        select(ExternalMediaAsset).where(
            ExternalMediaAsset.user_id == user_id,
            ExternalMediaAsset.provider_name == provider_name,
            ExternalMediaAsset.external_id == external_id,
            ExternalMediaAsset.download_status == "verified",
        )
    )
    if not row or not row.storage_key:
        return None
    path = storage.resolve_key(row.storage_key)
    if not path.is_file() or path.stat().st_size <= 0:
        return None
    return row, path


async def find_cached_by_sha256(
    db: AsyncSession,
    storage: StorageService,
    *,
    user_id: str,
    sha256_checksum: str,
) -> tuple[ExternalMediaAsset, Path] | None:
    row = await db.scalar(
        select(ExternalMediaAsset).where(
            ExternalMediaAsset.user_id == user_id,
            ExternalMediaAsset.sha256_checksum == sha256_checksum,
            ExternalMediaAsset.download_status == "verified",
        )
    )
    if not row or not row.storage_key:
        return None
    path = storage.resolve_key(row.storage_key)
    if not path.is_file():
        return None
    return row, path
