"""Real-time user storage accounting, safe cleanup, and complete user data wipe helpers."""

from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from av_backend.authentication.service import record_audit
from av_backend.database.models import (
    AIGeneratedAsset,
    AuditEvent,
    BrandProfile,
    EditingOperation,
    EditingPlan,
    ExportFile,
    ExternalMediaAsset,
    Feedback,
    InternetSearchRequest,
    MediaLicenceRecord,
    ProcessingJob,
    Project,
    ProjectAssetUsage,
    ProjectConversation,
    ProjectRevisionCursor,
    ProjectVersion,
    ReferenceStyleProfile,
    SourceMedia,
    UploadSession,
    User,
    UserPreference,
    UserSession,
    VoiceProfile,
    YouTubeContentPackage,
    YouTubeThumbnailVariant,
)
from av_backend.security.validation import safe_join_under_root
from av_backend.services.storage_service import StorageService

logger = logging.getLogger(__name__)

VALID_STORAGE_CATEGORIES = {
    "uploaded_videos",
    "uploaded_images",
    "uploaded_audio",
    "ai_generated_media",
    "edited_videos",
    "failed_project_files",
    "temporary_files",
    "cache",
    "unused_storage",
    "all_storage",
}


@dataclass
class ActiveLocks:
    active_project_ids: set[str]
    active_job_ids: set[str]
    active_upload_ids: set[str]
    active_keys: set[str]


async def get_active_locks(db: AsyncSession, user_id: str) -> ActiveLocks:
    """Identify every active rendering job, active upload, and project currently locked in flight."""
    active_jobs = (
        await db.scalars(
            select(ProcessingJob).where(
                ProcessingJob.user_id == user_id,
                ProcessingJob.status.in_(["running", "queued"]),
            )
        )
    ).all()
    active_uploads = (
        await db.scalars(
            select(UploadSession).where(
                UploadSession.user_id == user_id,
                UploadSession.status == "active",
            )
        )
    ).all()
    active_project_ids: set[str] = {j.project_id for j in active_jobs if j.project_id} | {
        u.project_id for u in active_uploads if u.project_id
    }
    active_job_ids: set[str] = {j.id for j in active_jobs}
    active_upload_ids: set[str] = {u.id for u in active_uploads}
    active_keys: set[str] = set()
    if active_project_ids:
        for row in (
            await db.scalars(
                select(SourceMedia).where(
                    SourceMedia.user_id == user_id,
                    SourceMedia.project_id.in_(active_project_ids),
                )
            )
        ).all():
            for k in (row.storage_key, row.thumbnail_storage_key, row.proxy_storage_key):
                if k:
                    active_keys.add(k)
    return ActiveLocks(
        active_project_ids=active_project_ids,
        active_job_ids=active_job_ids,
        active_upload_ids=active_upload_ids,
        active_keys=active_keys,
    )


def _key_size_bytes(storage: StorageService, key: str | None, fallback_bytes: int = 0) -> int:
    if not key:
        return 0
    try:
        p = storage.resolve_key(key, hydrate_from_remote=False)
        if p.is_file():
            return int(p.stat().st_size)
    except Exception:
        pass
    return max(0, int(fallback_bytes or 0))


def _dir_size_and_count(path: Path) -> tuple[int, int]:
    if not path.is_dir():
        return 0, 0
    total_b = 0
    count = 0
    try:
        for item in path.rglob("*"):
            if item.is_file():
                count += 1
                total_b += item.stat().st_size
    except OSError:
        pass
    return total_b, count


def _unlink_keys(storage: StorageService, keys: set[str]) -> None:
    for k in keys:
        storage.delete_key(k)


def _rmtree_dirs(dirs: list[Path]) -> None:
    for d in dirs:
        try:
            if d.is_dir():
                shutil.rmtree(d, ignore_errors=True)
        except Exception:
            pass


async def _collect_all_referenced_keys(db: AsyncSession, user_id: str) -> set[str]:
    refs: set[str] = set()
    for row in (await db.scalars(select(SourceMedia).where(SourceMedia.user_id == user_id))).all():
        for k in (row.storage_key, row.thumbnail_storage_key, row.proxy_storage_key):
            if k:
                refs.add(k)
    for row in (await db.scalars(select(ProjectVersion).where(ProjectVersion.user_id == user_id))).all():
        for k in (row.output_storage_key, row.preview_thumbnail_key, row.subtitle_srt_key, row.subtitle_vtt_key):
            if k:
                refs.add(k)
    for row in (await db.scalars(select(ExportFile).where(ExportFile.user_id == user_id))).all():
        if row.storage_key:
            refs.add(row.storage_key)
    for row in (await db.scalars(select(AIGeneratedAsset).where(AIGeneratedAsset.user_id == user_id))).all():
        if row.storage_key:
            refs.add(row.storage_key)
    for row in (await db.scalars(select(ExternalMediaAsset).where(ExternalMediaAsset.user_id == user_id))).all():
        if row.storage_key:
            refs.add(row.storage_key)
    for row in (await db.scalars(select(BrandProfile).where(BrandProfile.user_id == user_id))).all():
        if row.logo_storage_key:
            refs.add(row.logo_storage_key)
    for row in (await db.scalars(select(VoiceProfile).where(VoiceProfile.user_id == user_id))).all():
        for k in (row.sample_audio_key, row.embedding_storage_key):
            if k:
                refs.add(k)
    for row in (await db.scalars(select(YouTubeContentPackage).where(YouTubeContentPackage.user_id == user_id))).all():
        if row.thumbnail_storage_key:
            refs.add(row.thumbnail_storage_key)
    for row in (await db.scalars(select(YouTubeThumbnailVariant).where(YouTubeThumbnailVariant.user_id == user_id))).all():
        if row.storage_key:
            refs.add(row.storage_key)
    return refs


def _find_orphan_disk_files(storage: StorageService, user_id: str, referenced_keys: set[str], active_job_ids: set[str]) -> list[tuple[Path, int]]:
    orphans: list[tuple[Path, int]] = []
    try:
        user_dir = safe_join_under_root(storage.root, "users", user_id)
    except ValueError:
        return orphans
    if not user_dir.is_dir():
        return orphans
    for item in user_dir.rglob("*"):
        if not item.is_file():
            continue
        try:
            rel = item.relative_to(storage.root).as_posix()
        except ValueError:
            continue
        parts = Path(rel).parts
        # Exclude active work directories (users/{uid}/work/{job_id}/...)
        if len(parts) >= 4 and parts[2] == "work" and parts[3] in active_job_ids:
            continue
        if len(parts) >= 3 and parts[2] == "work":
            # Work artifacts belong under temporary_files rather than orphaned user media
            continue
        if rel not in referenced_keys:
            orphans.append((item, int(item.stat().st_size)))
    return orphans


async def summarize_user_storage(
    db: AsyncSession,
    storage: StorageService,
    user: User,
    *,
    sync_user_column: bool = True,
) -> dict[str, Any]:
    """Compute live category-wise storage breakdown and total bytes for user."""
    locks = await get_active_locks(db, user.id)
    seen_total_keys: set[str] = set()
    total_used_bytes = 0

    def _add_unique_key(key: str | None, fallback: int = 0) -> int:
        nonlocal total_used_bytes
        if not key or key in seen_total_keys:
            return 0
        seen_total_keys.add(key)
        sz = _key_size_bytes(storage, key, fallback_bytes=fallback)
        total_used_bytes += sz
        return sz

    # 1. Uploaded Media (videos, images, audio)
    vid_bytes, vid_count = 0, 0
    img_bytes, img_count = 0, 0
    aud_bytes, aud_count = 0, 0
    src_rows = (await db.scalars(select(SourceMedia).where(SourceMedia.user_id == user.id))).all()
    for m in src_rows:
        sz = _add_unique_key(m.storage_key, m.file_size_bytes)
        sz += _add_unique_key(m.thumbnail_storage_key, 0)
        sz += _add_unique_key(m.proxy_storage_key, 0)
        if m.media_type in {"video", "reference_video"}:
            vid_bytes += sz
            vid_count += 1
        elif m.media_type == "image":
            img_bytes += sz
            img_count += 1
        else:
            aud_bytes += sz
            aud_count += 1

    # 2. AI-Generated & External Cached Media
    ai_bytes, ai_count = 0, 0
    for a in (await db.scalars(select(AIGeneratedAsset).where(AIGeneratedAsset.user_id == user.id))).all():
        if a.storage_key:
            ai_bytes += _add_unique_key(a.storage_key, a.file_size_bytes)
            ai_count += 1
    for ea in (await db.scalars(select(ExternalMediaAsset).where(ExternalMediaAsset.user_id == user.id))).all():
        if ea.storage_key:
            ai_bytes += _add_unique_key(ea.storage_key, ea.file_size_bytes)
            ai_count += 1

    # 3. Edited Videos, Thumbnails, Subtitles & Exports
    ed_bytes, ed_count = 0, 0
    ver_rows = (await db.scalars(select(ProjectVersion).where(ProjectVersion.user_id == user.id))).all()
    for v in ver_rows:
        b = _add_unique_key(v.output_storage_key, v.output_size_bytes)
        b += _add_unique_key(v.preview_thumbnail_key, 0)
        b += _add_unique_key(v.subtitle_srt_key, 0)
        b += _add_unique_key(v.subtitle_vtt_key, 0)
        if b > 0 or v.output_storage_key:
            ed_bytes += b
            ed_count += 1
    exp_rows = (await db.scalars(select(ExportFile).where(ExportFile.user_id == user.id))).all()
    for ex in exp_rows:
        if ex.storage_key:
            ed_bytes += _add_unique_key(ex.storage_key, ex.file_size_bytes)
            ed_count += 1
    for pkg in (await db.scalars(select(YouTubeContentPackage).where(YouTubeContentPackage.user_id == user.id))).all():
        if pkg.thumbnail_storage_key:
            ed_bytes += _add_unique_key(pkg.thumbnail_storage_key, 0)
    for var in (await db.scalars(select(YouTubeThumbnailVariant).where(YouTubeThumbnailVariant.user_id == user.id))).all():
        if var.storage_key:
            ed_bytes += _add_unique_key(var.storage_key, 0)

    # 4. Brand logos & voice samples (counted toward quota)
    for bp in (await db.scalars(select(BrandProfile).where(BrandProfile.user_id == user.id))).all():
        _add_unique_key(bp.logo_storage_key, 0)
    for vp in (await db.scalars(select(VoiceProfile).where(VoiceProfile.user_id == user.id))).all():
        _add_unique_key(vp.sample_audio_key, 0)
        _add_unique_key(vp.embedding_storage_key, 0)

    # 5. Failed / Cancelled project files subset (already inside uploaded/edited OR work dirs)
    failed_proj_ids = {
        p.id
        for p in (
            await db.scalars(
                select(Project).where(
                    Project.user_id == user.id,
                    Project.status.in_(["failed", "cancelled"]),
                )
            )
        ).all()
    }
    fail_bytes, fail_count = 0, 0
    if failed_proj_ids:
        for m in src_rows:
            if m.project_id in failed_proj_ids:
                fail_bytes += _key_size_bytes(storage, m.storage_key, m.file_size_bytes)
                fail_count += 1
        for v in ver_rows:
            if v.project_id in failed_proj_ids:
                fail_bytes += _key_size_bytes(storage, v.output_storage_key, v.output_size_bytes)
                fail_count += 1
        for ex in exp_rows:
            if ex.project_id in failed_proj_ids or ex.status == "failed":
                fail_bytes += _key_size_bytes(storage, ex.storage_key, ex.file_size_bytes)
                fail_count += 1

    # 6. Temporary working dirs & chunked temp uploads (excluding active jobs/uploads)
    temp_bytes, temp_count = 0, 0
    try:
        work_root = safe_join_under_root(storage.root, "users", user.id, "work")
        if work_root.is_dir():
            for child in work_root.iterdir():
                if child.is_dir() and child.name not in locks.active_job_ids:
                    b, c = _dir_size_and_count(child)
                    temp_bytes += b
                    temp_count += max(1 if b > 0 else 0, c)
    except ValueError:
        pass
    try:
        tmp_up_root = safe_join_under_root(storage.root, "tmp_uploads", user.id)
        if tmp_up_root.is_dir():
            for child in tmp_up_root.iterdir():
                if child.is_dir() and child.name not in locks.active_upload_ids:
                    b, c = _dir_size_and_count(child)
                    temp_bytes += b
                    temp_count += max(1 if b > 0 else 0, c)
    except ValueError:
        pass
    total_used_bytes += temp_bytes

    # 7. Unused storage (orphaned files on disk + unreferenced external assets)
    all_refs = await _collect_all_referenced_keys(db, user.id)
    orphans = _find_orphan_disk_files(storage, user.id, all_refs, locks.active_job_ids)
    unused_bytes = sum(sz for _, sz in orphans)
    unused_count = len(orphans)
    total_used_bytes += unused_bytes
    for ea in (await db.scalars(select(ExternalMediaAsset).where(ExternalMediaAsset.user_id == user.id))).all():
        used_cnt = await db.scalar(
            select(func.count(ProjectAssetUsage.id)).where(ProjectAssetUsage.external_asset_id == ea.id)
        )
        if int(used_cnt or 0) == 0:
            unused_bytes += _key_size_bytes(storage, ea.storage_key, ea.file_size_bytes)
            unused_count += 1

    # 8. Cache (reclaimable thumbnails/proxies/temp + unreferenced external assets)
    cache_bytes = temp_bytes
    cache_count = temp_count
    for m in src_rows:
        if m.thumbnail_storage_key:
            cache_bytes += _key_size_bytes(storage, m.thumbnail_storage_key, 0)
            cache_count += 1
        if m.proxy_storage_key:
            cache_bytes += _key_size_bytes(storage, m.proxy_storage_key, 0)
            cache_count += 1

    if sync_user_column and user.storage_used_bytes != total_used_bytes:
        user.storage_used_bytes = total_used_bytes
        await db.flush()

    quota = max(1, int(user.storage_quota_bytes))
    remaining = max(0, quota - total_used_bytes)
    return {
        "total_quota_bytes": quota,
        "used_bytes": total_used_bytes,
        "remaining_bytes": remaining,
        "active_jobs_count": len(locks.active_job_ids) + len(locks.active_upload_ids),
        "categories": [
            {"key": "uploaded_videos", "label": "Uploaded Videos", "file_count": vid_count, "bytes": vid_bytes},
            {"key": "uploaded_images", "label": "Uploaded Images", "file_count": img_count, "bytes": img_bytes},
            {"key": "uploaded_audio", "label": "Uploaded Audio", "file_count": aud_count, "bytes": aud_bytes},
            {"key": "ai_generated_media", "label": "AI-Generated & Cached Media", "file_count": ai_count, "bytes": ai_bytes},
            {"key": "edited_videos", "label": "Edited Videos & Exports", "file_count": ed_count, "bytes": ed_bytes},
            {"key": "failed_project_files", "label": "Failed Project Files", "file_count": fail_count, "bytes": fail_bytes},
            {"key": "temporary_files", "label": "Temporary Files", "file_count": temp_count, "bytes": temp_bytes},
            {"key": "cache", "label": "Application Cache", "file_count": cache_count, "bytes": cache_bytes},
            {"key": "unused_storage", "label": "Unused Storage", "file_count": unused_count, "bytes": unused_bytes},
        ],
    }


async def recompute_user_storage_bytes(db: AsyncSession, storage: StorageService, user: User) -> int:
    summary = await summarize_user_storage(db, storage, user, sync_user_column=True)
    return int(summary["used_bytes"])


async def clean_storage_category(
    db: AsyncSession,
    storage: StorageService,
    user: User,
    category: str,
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Safely dry-run or execute targeted storage cleanup while protecting active jobs."""
    if category not in VALID_STORAGE_CATEGORIES:
        raise ValueError(f"Unsupported storage category '{category}'.")

    locks = await get_active_locks(db, user.id)
    keys_to_delete: set[str] = set()
    dirs_to_delete: list[Path] = []
    files_to_unlink: list[Path] = []
    affected_project_ids: set[str] = set()
    affected_files = 0
    recoverable_bytes = 0
    skipped_active = 0

    def _stage_key(k: str | None, fallback: int = 0) -> None:
        nonlocal affected_files, recoverable_bytes, skipped_active
        if not k:
            return
        if k in locks.active_keys:
            skipped_active += 1
            return
        if k not in keys_to_delete:
            keys_to_delete.add(k)
            affected_files += 1
            recoverable_bytes += _key_size_bytes(storage, k, fallback)

    # Helper selectors
    if category in {"uploaded_videos", "uploaded_images", "uploaded_audio", "all_storage"}:
        wanted_types = (
            {"video", "reference_video", "image", "audio"}
            if category == "all_storage"
            else (
                {"video", "reference_video"}
                if category == "uploaded_videos"
                else ({"image"} if category == "uploaded_images" else {"audio"})
            )
        )
        rows = (
            await db.scalars(
                select(SourceMedia).where(SourceMedia.user_id == user.id, SourceMedia.media_type.in_(wanted_types))
            )
        ).all()
        del_media_ids: list[str] = []
        for m in rows:
            if m.project_id and m.project_id in locks.active_project_ids:
                skipped_active += 1
                continue
            if m.project_id:
                affected_project_ids.add(m.project_id)
            _stage_key(m.storage_key, m.file_size_bytes)
            _stage_key(m.thumbnail_storage_key, 0)
            _stage_key(m.proxy_storage_key, 0)
            del_media_ids.append(m.id)
        if not dry_run and del_media_ids:
            await db.execute(delete(SourceMedia).where(SourceMedia.user_id == user.id, SourceMedia.id.in_(del_media_ids)))

    if category in {"ai_generated_media", "all_storage"}:
        gen_rows = (await db.scalars(select(AIGeneratedAsset).where(AIGeneratedAsset.user_id == user.id))).all()
        del_gen_ids: list[str] = []
        for g in gen_rows:
            if g.project_id and g.project_id in locks.active_project_ids:
                skipped_active += 1
                continue
            if g.project_id:
                affected_project_ids.add(g.project_id)
            _stage_key(g.storage_key, g.file_size_bytes)
            del_gen_ids.append(g.id)
        if not dry_run and del_gen_ids:
            await db.execute(delete(AIGeneratedAsset).where(AIGeneratedAsset.user_id == user.id, AIGeneratedAsset.id.in_(del_gen_ids)))

        ext_rows = (await db.scalars(select(ExternalMediaAsset).where(ExternalMediaAsset.user_id == user.id))).all()
        del_ext_ids: list[str] = []
        for ea in ext_rows:
            in_active_proj = await db.scalar(
                select(ProjectAssetUsage.id).where(
                    ProjectAssetUsage.external_asset_id == ea.id,
                    ProjectAssetUsage.project_id.in_(locks.active_project_ids or {"__none__"}),
                )
            )
            if in_active_proj:
                skipped_active += 1
                continue
            _stage_key(ea.storage_key, ea.file_size_bytes)
            del_ext_ids.append(ea.id)
        if not dry_run and del_ext_ids:
            await db.execute(delete(ProjectAssetUsage).where(ProjectAssetUsage.user_id == user.id, ProjectAssetUsage.external_asset_id.in_(del_ext_ids)))
            await db.execute(delete(MediaLicenceRecord).where(MediaLicenceRecord.user_id == user.id, MediaLicenceRecord.external_asset_id.in_(del_ext_ids)))
            await db.execute(delete(ExternalMediaAsset).where(ExternalMediaAsset.user_id == user.id, ExternalMediaAsset.id.in_(del_ext_ids)))

    if category in {"edited_videos", "all_storage"}:
        ver_rows = (await db.scalars(select(ProjectVersion).where(ProjectVersion.user_id == user.id))).all()
        del_ver_ids: list[str] = []
        reset_proj_ids: set[str] = set()
        for v in ver_rows:
            if v.project_id in locks.active_project_ids:
                skipped_active += 1
                continue
            affected_project_ids.add(v.project_id)
            reset_proj_ids.add(v.project_id)
            _stage_key(v.output_storage_key, v.output_size_bytes)
            _stage_key(v.preview_thumbnail_key, 0)
            _stage_key(v.subtitle_srt_key, 0)
            _stage_key(v.subtitle_vtt_key, 0)
            del_ver_ids.append(v.id)
        exp_rows = (await db.scalars(select(ExportFile).where(ExportFile.user_id == user.id))).all()
        del_exp_ids: list[str] = []
        for ex in exp_rows:
            if ex.project_id in locks.active_project_ids:
                skipped_active += 1
                continue
            affected_project_ids.add(ex.project_id)
            _stage_key(ex.storage_key, ex.file_size_bytes)
            del_exp_ids.append(ex.id)
        yt_pkgs = (await db.scalars(select(YouTubeContentPackage).where(YouTubeContentPackage.user_id == user.id))).all()
        for pkg in yt_pkgs:
            if pkg.project_id not in locks.active_project_ids:
                _stage_key(pkg.thumbnail_storage_key, 0)
        yt_vars = (await db.scalars(select(YouTubeThumbnailVariant).where(YouTubeThumbnailVariant.user_id == user.id))).all()
        for var in yt_vars:
            if var.project_id not in locks.active_project_ids:
                _stage_key(var.storage_key, 0)

        if not dry_run:
            if del_exp_ids:
                await db.execute(delete(ExportFile).where(ExportFile.user_id == user.id, ExportFile.id.in_(del_exp_ids)))
            if del_ver_ids:
                await db.execute(delete(YouTubeThumbnailVariant).where(YouTubeThumbnailVariant.user_id == user.id, YouTubeThumbnailVariant.project_id.in_(reset_proj_ids)))
                await db.execute(delete(YouTubeContentPackage).where(YouTubeContentPackage.user_id == user.id, YouTubeContentPackage.project_id.in_(reset_proj_ids)))
                await db.execute(delete(Feedback).where(Feedback.user_id == user.id, Feedback.version_id.in_(del_ver_ids)))
                await db.execute(update(ProjectConversation).where(ProjectConversation.user_id == user.id, ProjectConversation.version_id.in_(del_ver_ids)).values(version_id=None))
                await db.execute(update(ProjectAssetUsage).where(ProjectAssetUsage.user_id == user.id, ProjectAssetUsage.version_id.in_(del_ver_ids)).values(version_id=None))
                await db.execute(delete(ProjectRevisionCursor).where(ProjectRevisionCursor.user_id == user.id, ProjectRevisionCursor.project_id.in_(reset_proj_ids)))
                await db.execute(update(Project).where(Project.user_id == user.id, Project.id.in_(reset_proj_ids)).values(active_version_id=None))
                await db.execute(delete(ProjectVersion).where(ProjectVersion.user_id == user.id, ProjectVersion.id.in_(del_ver_ids)))

    if category == "failed_project_files":
        fail_projects = (
            await db.scalars(
                select(Project).where(
                    Project.user_id == user.id,
                    Project.status.in_(["failed", "cancelled"]),
                )
            )
        ).all()
        fail_pids = {p.id for p in fail_projects if p.id not in locks.active_project_ids}
        affected_project_ids |= fail_pids
        if fail_pids:
            for m in (await db.scalars(select(SourceMedia).where(SourceMedia.user_id == user.id, SourceMedia.project_id.in_(fail_pids)))).all():
                _stage_key(m.storage_key, m.file_size_bytes)
                _stage_key(m.thumbnail_storage_key, 0)
                _stage_key(m.proxy_storage_key, 0)
            for v in (await db.scalars(select(ProjectVersion).where(ProjectVersion.user_id == user.id, ProjectVersion.project_id.in_(fail_pids)))).all():
                _stage_key(v.output_storage_key, v.output_size_bytes)
                _stage_key(v.preview_thumbnail_key, 0)
                _stage_key(v.subtitle_srt_key, 0)
                _stage_key(v.subtitle_vtt_key, 0)
            for ex in (await db.scalars(select(ExportFile).where(ExportFile.user_id == user.id, ExportFile.project_id.in_(fail_pids)))).all():
                _stage_key(ex.storage_key, ex.file_size_bytes)
            for fj in (await db.scalars(select(ProcessingJob).where(ProcessingJob.user_id == user.id, ProcessingJob.project_id.in_(fail_pids), ProcessingJob.status.in_(["failed", "cancelled"])))).all():
                try:
                    wdir = safe_join_under_root(storage.root, "users", user.id, "work", fj.id)
                    if wdir.is_dir():
                        b, c = _dir_size_and_count(wdir)
                        dirs_to_delete.append(wdir)
                        recoverable_bytes += b
                        affected_files += max(1 if b > 0 else 0, c)
                except ValueError:
                    pass
            if not dry_run:
                await db.execute(delete(ExportFile).where(ExportFile.user_id == user.id, ExportFile.project_id.in_(fail_pids)))
                await db.execute(update(Project).where(Project.user_id == user.id, Project.id.in_(fail_pids)).values(active_version_id=None))
                await db.execute(delete(ProjectVersion).where(ProjectVersion.user_id == user.id, ProjectVersion.project_id.in_(fail_pids)))
                await db.execute(delete(SourceMedia).where(SourceMedia.user_id == user.id, SourceMedia.project_id.in_(fail_pids)))

    if category in {"temporary_files", "cache", "all_storage"}:
        try:
            work_root = safe_join_under_root(storage.root, "users", user.id, "work")
            if work_root.is_dir():
                for child in work_root.iterdir():
                    if child.is_dir():
                        if child.name in locks.active_job_ids:
                            skipped_active += 1
                        else:
                            b, c = _dir_size_and_count(child)
                            dirs_to_delete.append(child)
                            recoverable_bytes += b
                            affected_files += max(1 if b > 0 else 0, c)
        except ValueError:
            pass
        try:
            tmp_up_root = safe_join_under_root(storage.root, "tmp_uploads", user.id)
            if tmp_up_root.is_dir():
                for child in tmp_up_root.iterdir():
                    if child.is_dir():
                        if child.name in locks.active_upload_ids:
                            skipped_active += 1
                        else:
                            b, c = _dir_size_and_count(child)
                            dirs_to_delete.append(child)
                            recoverable_bytes += b
                            affected_files += max(1 if b > 0 else 0, c)
        except ValueError:
            pass
        if not dry_run:
            await db.execute(
                delete(UploadSession).where(UploadSession.user_id == user.id, UploadSession.status != "active")
            )

    if category == "cache":
        # Reclaim cached proxies/thumbnails & unreferenced internet assets without destroying primary uploads/videos
        for m in (await db.scalars(select(SourceMedia).where(SourceMedia.user_id == user.id))).all():
            if m.project_id and m.project_id in locks.active_project_ids:
                continue
            _stage_key(m.thumbnail_storage_key, 0)
            _stage_key(m.proxy_storage_key, 0)
            if not dry_run:
                m.thumbnail_storage_key = None
                m.proxy_storage_key = None
        for ea in (await db.scalars(select(ExternalMediaAsset).where(ExternalMediaAsset.user_id == user.id))).all():
            ref_c = await db.scalar(select(func.count(ProjectAssetUsage.id)).where(ProjectAssetUsage.external_asset_id == ea.id))
            if int(ref_c or 0) == 0:
                _stage_key(ea.storage_key, ea.file_size_bytes)
                if not dry_run:
                    await db.delete(ea)

    if category in {"unused_storage", "all_storage"}:
        all_refs = await _collect_all_referenced_keys(db, user.id)
        for orphan_p, sz in _find_orphan_disk_files(storage, user.id, all_refs, locks.active_job_ids):
            files_to_unlink.append(orphan_p)
            affected_files += 1
            recoverable_bytes += sz
        for ea in (await db.scalars(select(ExternalMediaAsset).where(ExternalMediaAsset.user_id == user.id))).all():
            ref_c = await db.scalar(select(func.count(ProjectAssetUsage.id)).where(ProjectAssetUsage.external_asset_id == ea.id))
            if int(ref_c or 0) == 0:
                _stage_key(ea.storage_key, ea.file_size_bytes)
                if not dry_run:
                    await db.delete(ea)
        if not dry_run:
            await db.execute(delete(UploadSession).where(UploadSession.user_id == user.id, UploadSession.status != "active"))

    if not dry_run:
        await record_audit(
            db,
            "storage.clean",
            "storage",
            user_id=user.id,
            details={"category": category, "affected_files": affected_files, "recoverable_bytes": recoverable_bytes},
        )
        await db.commit()
        _unlink_keys(storage, keys_to_delete)
        _rmtree_dirs(dirs_to_delete)
        for fp in files_to_unlink:
            try:
                fp.unlink(missing_ok=True)
            except OSError:
                pass
        await recompute_user_storage_bytes(db, storage, user)
        await db.commit()

    summary = await summarize_user_storage(db, storage, user, sync_user_column=not dry_run)
    return {
        "category": category,
        "dry_run": dry_run,
        "cleared": not dry_run,
        "affected_files": affected_files,
        "affected_projects": len(affected_project_ids),
        "recoverable_bytes": recoverable_bytes,
        "skipped_active_count": skipped_active,
        "summary": summary,
    }


async def wipe_all_user_records(
    db: AsyncSession,
    storage: StorageService,
    user: User,
    *,
    delete_user: bool,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Delete ALL projects, uploads, generated files, memory, voice profiles, brand kits, and optionally the user account."""
    locks = await get_active_locks(db, user.id)
    summary = await summarize_user_storage(db, storage, user, sync_user_column=False)
    proj_count = int(
        await db.scalar(select(func.count(Project.id)).where(Project.user_id == user.id)) or 0
    )
    active_count = len(locks.active_job_ids) + len(locks.active_upload_ids)
    file_count = sum(int(c["file_count"]) for c in summary["categories"] if c["key"] not in {"failed_project_files", "cache"})

    if dry_run:
        return {
            "dry_run": True,
            "deleted": False,
            "affected_projects": proj_count,
            "affected_files": file_count,
            "recoverable_bytes": int(summary["used_bytes"]),
            "active_jobs_count": active_count,
        }

    if active_count > 0:
        from fastapi import HTTPException
        raise HTTPException(
            status_code=409,
            detail=f"{active_count} active job(s)/upload(s) still running. Wait or cancel active tasks before deleting.",
        )

    # Explicit dependency-ordered cleanup (safe on SQLite AND PostgreSQL)
    await db.execute(delete(YouTubeThumbnailVariant).where(YouTubeThumbnailVariant.user_id == user.id))
    await db.execute(delete(YouTubeContentPackage).where(YouTubeContentPackage.user_id == user.id))
    await db.execute(delete(ExportFile).where(ExportFile.user_id == user.id))
    await db.execute(delete(Feedback).where(Feedback.user_id == user.id))
    await db.execute(delete(ProjectConversation).where(ProjectConversation.user_id == user.id))
    await db.execute(delete(ProjectRevisionCursor).where(ProjectRevisionCursor.user_id == user.id))
    await db.execute(delete(ProjectAssetUsage).where(ProjectAssetUsage.user_id == user.id))
    await db.execute(delete(MediaLicenceRecord).where(MediaLicenceRecord.user_id == user.id))
    await db.execute(delete(ExternalMediaAsset).where(ExternalMediaAsset.user_id == user.id))
    await db.execute(delete(InternetSearchRequest).where(InternetSearchRequest.user_id == user.id))
    await db.execute(delete(AIGeneratedAsset).where(AIGeneratedAsset.user_id == user.id))
    await db.execute(delete(ProjectVersion).where(ProjectVersion.user_id == user.id))
    plan_ids = list((await db.scalars(select(EditingPlan.id).where(EditingPlan.user_id == user.id))).all())
    if plan_ids:
        await db.execute(delete(EditingOperation).where(EditingOperation.plan_id.in_(plan_ids)))
    await db.execute(delete(EditingPlan).where(EditingPlan.user_id == user.id))
    await db.execute(delete(ProcessingJob).where(ProcessingJob.user_id == user.id))
    await db.execute(delete(UploadSession).where(UploadSession.user_id == user.id))
    await db.execute(delete(SourceMedia).where(SourceMedia.user_id == user.id))
    await db.execute(delete(Project).where(Project.user_id == user.id))
    await db.execute(delete(BrandProfile).where(BrandProfile.user_id == user.id))
    await db.execute(delete(VoiceProfile).where(VoiceProfile.user_id == user.id))
    await db.execute(delete(UserPreference).where(UserPreference.user_id == user.id))
    await db.execute(delete(ReferenceStyleProfile).where(ReferenceStyleProfile.user_id == user.id))

    if delete_user:
        await db.execute(delete(UserSession).where(UserSession.user_id == user.id))
        await db.execute(update(AuditEvent).where(AuditEvent.user_id == user.id).values(user_id=None))
        await db.delete(user)
    else:
        user.storage_used_bytes = 0
        await record_audit(
            db,
            "auth.personal_data_deleted",
            "user",
            user_id=user.id,
            resource_id=user.id,
            details={"affected_projects": proj_count, "recoverable_bytes": int(summary["used_bytes"])},
        )

    await db.commit()
    storage.delete_user_tree(user.id)
    return {
        "dry_run": False,
        "deleted": True,
        "affected_projects": proj_count,
        "affected_files": file_count,
        "recoverable_bytes": int(summary["used_bytes"]),
        "active_jobs_count": 0,
    }
