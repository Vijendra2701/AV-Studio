"""Project-scoped external asset locking, licence listing, and safe deletion manager (Section 4 & 17)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from av_backend.database.models import (
    ExternalMediaAsset,
    MediaLicenceRecord,
    ProjectAssetUsage,
    new_uuid,
)
from av_backend.services.media_license import LicenceVerificationResult
from av_backend.services.storage_service import StorageService


async def lock_project_asset(
    db: AsyncSession,
    *,
    user_id: str,
    project_id: str,
    external_asset_id: str,
    licence_record_id: str | None,
    role: str,
    version_id: str | None = None,
    ts_start: float | None = None,
    ts_end: float | None = None,
) -> ProjectAssetUsage:
    """Attach & lock an external asset to a project so later searches never swap it unexpectedly."""
    existing = await db.scalar(
        select(ProjectAssetUsage).where(
            ProjectAssetUsage.project_id == project_id,
            ProjectAssetUsage.user_id == user_id,
            ProjectAssetUsage.role == role,
            ProjectAssetUsage.external_asset_id == external_asset_id,
        )
    )
    if existing:
        if version_id:
            existing.version_id = version_id
        existing.locked_for_project = True
        await db.flush()
        return existing

    # Replace prior lock for same single-slot role (e.g., bgm) only when explicitly updated
    if role == "bgm":
        await db.execute(
            delete(ProjectAssetUsage).where(
                ProjectAssetUsage.project_id == project_id,
                ProjectAssetUsage.user_id == user_id,
                ProjectAssetUsage.role == "bgm",
            )
        )

    usage = ProjectAssetUsage(
        project_id=project_id,
        user_id=user_id,
        external_asset_id=external_asset_id,
        licence_record_id=licence_record_id,
        role=role,
        locked_for_project=True,
        version_id=version_id,
        timestamp_start=ts_start,
        timestamp_end=ts_end,
    )
    db.add(usage)
    await db.flush()
    return usage


async def get_locked_project_asset(
    db: AsyncSession,
    storage: StorageService,
    *,
    user_id: str,
    project_id: str,
    role: str,
) -> tuple[ExternalMediaAsset, Path, MediaLicenceRecord | None] | None:
    usage = await db.scalar(
        select(ProjectAssetUsage)
        .where(
            ProjectAssetUsage.project_id == project_id,
            ProjectAssetUsage.user_id == user_id,
            ProjectAssetUsage.role == role,
            ProjectAssetUsage.locked_for_project.is_(True),
        )
        .order_by(ProjectAssetUsage.created_at.desc())
    )
    if not usage:
        return None
    asset = await db.get(ExternalMediaAsset, usage.external_asset_id)
    if not asset or asset.user_id != user_id or not asset.storage_key:
        return None
    path = storage.resolve_key(asset.storage_key)
    if not path.is_file() or path.stat().st_size <= 0:
        return None
    lic = await db.get(MediaLicenceRecord, usage.licence_record_id) if usage.licence_record_id else None
    return asset, path, lic


async def register_internal_substitution_asset(
    db: AsyncSession,
    storage: StorageService,
    *,
    user_id: str,
    project_id: str,
    role: str,
    title: str,
    media_type: str,
    file_path: Path,
    mime_type: str,
    note: str,
) -> tuple[ExternalMediaAsset, Path, MediaLicenceRecord]:
    """Store an original internal CC0 procedural generation cleanly & record substitution metadata."""
    asset_id = new_uuid()
    rel_key, sha256, stored_size = storage.store_verified_file(
        source_path=file_path,
        user_id=user_id,
        category="external_cache",
        filename=file_path.name,
        asset_id=asset_id,
    )
    final_path = storage.resolve_key(rel_key)
    asset = ExternalMediaAsset(
        id=asset_id,
        user_id=user_id,
        provider_name="av_studio_procedural",
        external_id=f"proc_{asset_id}",
        title=title[:320],
        media_type=media_type,
        mime_type=mime_type,
        source_url="https://github.com/Vijendra2701/AV-Studio",
        download_url="internal://procedural",
        storage_key=rel_key,
        sha256_checksum=sha256,
        file_size_bytes=stored_size,
        download_status="verified",
        metadata_json={"substituted": True},
    )
    db.add(asset)
    await db.flush()

    lic = MediaLicenceRecord(
        external_asset_id=asset.id,
        user_id=user_id,
        project_id=project_id,
        asset_name=title[:320],
        creator="AV Studio Procedural Engine",
        original_url="https://github.com/Vijendra2701/AV-Studio",
        download_source="av_studio_procedural",
        licence_url="https://creativecommons.org/publicdomain/zero/1.0/",
        licence_type="internal_procedural_cc0",
        verification_status="substituted",
        verification_date=datetime.now(timezone.utc),
        file_checksum=sha256,
        usage_permissions_json={
            "commercial_use": True,
            "modification_allowed": True,
            "attribution_required": False,
            "composition_cleared": True,
            "recording_cleared": True,
        },
        notes=note,
    )
    db.add(lic)
    await db.flush()
    await lock_project_asset(
        db,
        user_id=user_id,
        project_id=project_id,
        external_asset_id=asset.id,
        licence_record_id=lic.id,
        role=role,
    )
    return asset, final_path, lic


async def get_project_sources_and_licences(
    db: AsyncSession,
    *,
    user_id: str,
    project_id: str,
) -> list[dict[str, Any]]:
    rows = (
        await db.scalars(
            select(MediaLicenceRecord)
            .where(MediaLicenceRecord.project_id == project_id, MediaLicenceRecord.user_id == user_id)
            .order_by(MediaLicenceRecord.created_at.desc())
        )
    ).all()
    return [
        {
            "id": r.id,
            "asset_id": r.external_asset_id,
            "asset_name": r.asset_name,
            "creator": r.creator,
            "original_url": r.original_url,
            "download_source": r.download_source,
            "licence_url": r.licence_url,
            "licence_type": r.licence_type,
            "verification_status": r.verification_status,
            "verification_date": r.verification_date,
            "file_checksum": r.file_checksum,
            "usage_permissions": r.usage_permissions_json,
            "project_id": r.project_id,
            "notes": r.notes,
        }
        for r in rows
    ]


async def prune_unreferenced_external_assets(
    db: AsyncSession,
    storage: StorageService,
    *,
    user_id: str,
) -> int:
    """Safely remove external asset cache files ONLY if zero active projects still reference them."""
    assets = (
        await db.scalars(select(ExternalMediaAsset).where(ExternalMediaAsset.user_id == user_id))
    ).all()
    removed = 0
    for asset in assets:
        ref_count = await db.scalar(
            select(func.count(ProjectAssetUsage.id)).where(ProjectAssetUsage.external_asset_id == asset.id)
        )
        if int(ref_count or 0) == 0:
            key = asset.storage_key
            await db.delete(asset)
            if key:
                storage.delete_key(key)
            removed += 1
    return removed
