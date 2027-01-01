"""Project lifecycle, autonomous editing trigger, conversational revisions, versions, and feedback routes."""

from __future__ import annotations

import logging
from collections import Counter
from pathlib import Path
import shutil

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import delete, select
from typing import Literal
from sqlalchemy.ext.asyncio import AsyncSession

from av_ai.agents.command_understanding import detect_command_language
from av_ai.agents.memory_agent import learn_from_approved_plan
from av_ai.agents.youtube_assistant import generate_youtube_content_package
from av_backend.api.deps import check_general_rate_limit, stream_file_with_range
from av_backend.authentication.service import bearer_scheme, get_current_user, record_audit, resolve_media_user_id
from av_backend.config import get_settings
from av_backend.database.models import (
    BrandProfile,
    SourceMedia, UploadSession, ExportFile,
    EditingPlan,
    Feedback,
    ProcessingJob,
    Project,
    ProjectConversation,
    ProjectRevisionCursor,
    ProjectVersion,
    User,
    YouTubeContentPackage,
    YouTubeThumbnailVariant,
    new_uuid,
)
from av_backend.database.session import get_db
from av_backend.schemas.api_models import (
    ConversationMessageResponse,
    EditInstructionRequest,
    FeedbackRequest,
    MediaLicenceRecordResponse,
    ProcessingJobResponse,
    ProjectCleanupRequest,
    ProjectCreateRequest,
    ProjectResponse,
    ProjectVersionResponse,
    ThumbnailVariantResponse,
    VersionCompareResponse,
    YouTubeContentPackageResponse,
)
from av_backend.schemas.editing_plan import EditingPlanSchema
from av_backend.security.signing import build_signed_media_url, verify_media_signature
from av_backend.services.asset_manager import (
    get_project_sources_and_licences,
    prune_unreferenced_external_assets,
)
from av_backend.services.storage_accounting import recompute_user_storage_bytes
from av_backend.services.storage_service import StorageService
from av_backend.workers.job_runner import job_coordinator
from av_video.subtitles.subtitle_builder import SubtitleSegment

router = APIRouter(prefix="/api/v1/projects", tags=["Projects"])
logger = logging.getLogger(__name__)


def _to_project_response(p: Project) -> ProjectResponse:
    return ProjectResponse(
        id=p.id,
        title=p.title,
        description=p.description,
        status=p.status,
        target_platform=p.target_platform,
        aspect_ratio=p.aspect_ratio,
        brand_profile_id=p.brand_profile_id,
        reference_style_id=p.reference_style_id,
        active_version_id=p.active_version_id,
        created_at=p.created_at,
        updated_at=p.updated_at,
    )


def _to_version_response(v: ProjectVersion, base_url: str, plan_json: dict | None = None) -> ProjectVersionResponse:
    preview_url = build_signed_media_url(base_url, f"/api/v1/projects/{v.project_id}/versions/{v.id}/stream", v.id, v.user_id)
    thumb_url = (
        build_signed_media_url(base_url, f"/api/v1/projects/{v.project_id}/versions/{v.id}/thumbnail", v.id, v.user_id)
        if v.preview_thumbnail_key
        else None
    )
    srt_url = (
        build_signed_media_url(base_url, f"/api/v1/projects/{v.project_id}/versions/{v.id}/subtitles/srt", v.id, v.user_id)
        if v.subtitle_srt_key
        else None
    )
    vtt_url = (
        build_signed_media_url(base_url, f"/api/v1/projects/{v.project_id}/versions/{v.id}/subtitles/vtt", v.id, v.user_id)
        if v.subtitle_vtt_key
        else None
    )
    return ProjectVersionResponse(
        id=v.id,
        project_id=v.project_id,
        version_number=v.version_number,
        duration_seconds=v.duration_seconds,
        width=v.width,
        height=v.height,
        fps=v.fps,
        has_audio=v.has_audio,
        original_voice_preserved=v.original_voice_preserved,
        qa_passed=v.qa_passed,
        qa_report_json=v.qa_report_json,
        is_approved=v.is_approved,
        change_summary=v.change_summary,
        preview_url=preview_url,
        thumbnail_url=thumb_url,
        srt_url=srt_url,
        vtt_url=vtt_url,
        plan_json=plan_json,
        created_at=v.created_at,
    )


@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
async def create_project(
    payload: ProjectCreateRequest,
    _: None = Depends(check_general_rate_limit),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProjectResponse:
    proj = Project(
        user_id=user.id,
        title=payload.title.strip(),
        description=payload.description,
        target_platform=payload.target_platform,
        aspect_ratio=payload.aspect_ratio,
        brand_profile_id=payload.brand_profile_id,
    )
    db.add(proj)
    await db.flush()
    await record_audit(db, "project.create", "project", user_id=user.id, resource_id=proj.id)
    await db.commit()
    await db.refresh(proj)
    return _to_project_response(proj)


@router.get("", response_model=list[ProjectResponse])
async def list_projects(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ProjectResponse]:
    rows = (
        await db.scalars(select(Project).where(Project.user_id == user.id).order_by(Project.updated_at.desc()))
    ).all()
    return [_to_project_response(p) for p in rows]


@router.get("/{project_id}", response_model=ProjectResponse)
async def get_project(
    project_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProjectResponse:
    proj = await db.scalar(select(Project).where(Project.id == project_id, Project.user_id == user.id))
    if not proj:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")
    return _to_project_response(proj)


async def _remove_selected(db, user_id, ids, history_only):
    # Act only on the exact IDs shown in the confirmation, never a wildcard.
    ids = set(ids)
    if not ids or len(ids) > 10000:
        raise HTTPException(400, "Select projects first.")
    owned = set((await db.scalars(select(Project.id).where(
        Project.user_id == user_id, Project.id.in_(ids)).with_for_update())).all())
    if owned != ids:
        raise HTTPException(404, "Project list changed. Refresh and try again.")
    active = await db.scalar(select(ProcessingJob.id).where(
        ProcessingJob.project_id.in_(ids), ProcessingJob.status.in_(["running", "queued"])).limit(1))
    if active:
        raise HTTPException(409, "Wait for active edits and exports to finish.")
    if history_only:
        await db.execute(delete(ProjectConversation).where(
            ProjectConversation.user_id == user_id, ProjectConversation.project_id.in_(ids)))
        await record_audit(db, "conversation.clear", "project", user_id=user_id, details={"count": len(ids)})
        await db.commit()
        return {"deleted": True}

    storage = StorageService()
    keys = set()
    recoverable_bytes = 0
    for model, fields in (
        (SourceMedia, ("storage_key", "thumbnail_storage_key", "proxy_storage_key")),
        (ProjectVersion, ("output_storage_key", "preview_thumbnail_key", "subtitle_srt_key", "subtitle_vtt_key")),
        (ExportFile, ("storage_key",)),
        (YouTubeContentPackage, ("thumbnail_storage_key",)),
        (YouTubeThumbnailVariant, ("storage_key",)),
    ):
        rows = (await db.scalars(select(model).where(
            model.project_id.in_(ids), model.user_id == user_id))).all()
        for row in rows:
            for field in fields:
                key = getattr(row, field)
                if key and key.startswith(f"users/{user_id}/"):
                    if key not in keys:
                        keys.add(key)
                        p = storage.resolve_key(key, hydrate_from_remote=False)
                        if p.is_file():
                            recoverable_bytes += int(p.stat().st_size)
    uploads = (await db.scalars(select(UploadSession).where(
        UploadSession.user_id == user_id, UploadSession.project_id.in_(ids)))).all()
    for upload in uploads:
        if upload.status == "active":
            raise HTTPException(409, "An upload is still active.")
    job_rows = (await db.scalars(select(ProcessingJob.id).where(
        ProcessingJob.user_id == user_id, ProcessingJob.project_id.in_(ids)))).all()
    await record_audit(db, "project.delete", "project", user_id=user_id,
                       resource_id=next(iter(ids)) if len(ids) == 1 else None,
                       details={"count": len(ids)})
    await db.execute(delete(Project).where(Project.user_id == user_id, Project.id.in_(ids)))
    await db.flush()
    await prune_unreferenced_external_assets(db, storage, user_id=user_id)
    user_row = await db.get(User, user_id)
    await db.commit()
    # File keys are unique per asset. Only release files after database commit.
    for key in keys:
        storage.delete_key(key)
    for jid in job_rows:
        try:
            wdir = storage.root / "users" / user_id / "work" / jid
            if wdir.is_dir():
                shutil.rmtree(wdir, ignore_errors=True)
        except OSError:
            pass
    if user_row is not None:
        await recompute_user_storage_bytes(db, storage, user_row)
        await db.commit()
    return {"deleted": True, "affected_projects": len(ids), "affected_files": len(keys), "recoverable_bytes": recoverable_bytes}


@router.post("/cleanup")
async def cleanup_projects(
    payload: ProjectCleanupRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Preview (dry_run) or safely clean up failed, completed, cancelled, selected, or all projects/chats."""
    stmt = select(Project).where(Project.user_id == user.id)
    if payload.scope == "selected":
        if not payload.project_ids:
            return {
                "scope": payload.scope, "action": payload.action, "dry_run": payload.dry_run,
                "affected_projects": 0, "affected_files": 0, "recoverable_bytes": 0,
                "skipped_active_count": 0, "deleted": False, "project_ids": [],
            }
        stmt = stmt.where(Project.id.in_(set(payload.project_ids)))
    elif payload.scope in {"failed", "completed", "cancelled"}:
        stmt = stmt.where(Project.status == payload.scope)

    candidates = (await db.scalars(stmt)).all()
    if not candidates:
        return {
            "scope": payload.scope, "action": payload.action, "dry_run": payload.dry_run,
            "affected_projects": 0, "affected_files": 0, "recoverable_bytes": 0,
            "skipped_active_count": 0, "deleted": False, "project_ids": [],
        }

    cand_ids = {p.id for p in candidates}
    active_job_pids = set(
        (await db.scalars(select(ProcessingJob.project_id).where(
            ProcessingJob.user_id == user.id,
            ProcessingJob.project_id.in_(cand_ids),
            ProcessingJob.status.in_(["running", "queued"]),
        ))).all()
    )
    active_up_pids = set(
        (await db.scalars(select(UploadSession.project_id).where(
            UploadSession.user_id == user.id,
            UploadSession.project_id.in_(cand_ids),
            UploadSession.status == "active",
        ))).all()
    )
    protected = active_job_pids | active_up_pids
    eligible_ids = [p.id for p in candidates if p.id not in protected]
    skipped_active = len(cand_ids & protected)

    if not eligible_ids:
        if payload.dry_run:
            return {
                "scope": payload.scope, "action": payload.action, "dry_run": True,
                "affected_projects": 0, "affected_files": 0, "recoverable_bytes": 0,
                "skipped_active_count": skipped_active, "deleted": False, "project_ids": [],
            }
        raise HTTPException(409, "All matching projects currently have active jobs or uploads running.")

    storage = StorageService()
    file_count = 0
    rec_bytes = 0
    if payload.action == "delete_projects":
        seen_k: set[str] = set()
        for model, fields in (
            (SourceMedia, ("storage_key", "thumbnail_storage_key", "proxy_storage_key")),
            (ProjectVersion, ("output_storage_key", "preview_thumbnail_key", "subtitle_srt_key", "subtitle_vtt_key")),
            (ExportFile, ("storage_key",)),
            (YouTubeContentPackage, ("thumbnail_storage_key",)),
            (YouTubeThumbnailVariant, ("storage_key",)),
        ):
            rows = (await db.scalars(select(model).where(
                model.project_id.in_(eligible_ids), model.user_id == user.id))).all()
            for r in rows:
                for field in fields:
                    k = getattr(r, field)
                    if k and k not in seen_k:
                        seen_k.add(k)
                        file_count += 1
                        p = storage.resolve_key(k, hydrate_from_remote=False)
                        if p.is_file():
                            rec_bytes += int(p.stat().st_size)

    if payload.dry_run:
        return {
            "scope": payload.scope,
            "action": payload.action,
            "dry_run": True,
            "affected_projects": len(eligible_ids),
            "affected_files": file_count,
            "recoverable_bytes": rec_bytes,
            "skipped_active_count": skipped_active,
            "deleted": False,
            "project_ids": eligible_ids,
        }

    res = await _remove_selected(db, user.id, eligible_ids, payload.action == "clear_chats")
    return {
        "scope": payload.scope,
        "action": payload.action,
        "dry_run": False,
        "affected_projects": len(eligible_ids),
        "affected_files": res.get("affected_files", file_count),
        "recoverable_bytes": res.get("recoverable_bytes", rec_bytes),
        "skipped_active_count": skipped_active,
        "deleted": True,
        "project_ids": eligible_ids,
    }


@router.post("/manage/{action}")
async def manage_projects(
    action: Literal["clear-chats", "delete-projects"],
    project_ids: list[str],
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await _remove_selected(db, user.id, project_ids, action == "clear-chats")


@router.delete("/{project_id}")
async def delete_project(
    project_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await _remove_selected(db, user.id, [project_id], False)


@router.post("/{project_id}/edit", response_model=list[ProcessingJobResponse], status_code=status.HTTP_202_ACCEPTED)
async def start_autonomous_edit(
    project_id: str,
    payload: EditInstructionRequest,
    _: None = Depends(check_general_rate_limit),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ProcessingJobResponse]:
    proj = await db.scalar(select(Project).where(Project.id == project_id, Project.user_id == user.id))
    if not proj:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")

    if payload.brand_profile_id:
        proj.brand_profile_id = payload.brand_profile_id
    if payload.reference_style_id:
        proj.reference_style_id = payload.reference_style_id
    if payload.target_platform:
        proj.target_platform = payload.target_platform
    if payload.aspect_ratio:
        proj.aspect_ratio = payload.aspect_ratio

    # Idempotent submission check: prevent duplicate concurrent or completed jobs on mobile retries/reconnects
    if payload.client_request_id:
        recent_jobs = (
            await db.scalars(
                select(ProcessingJob)
                .where(
                    ProcessingJob.project_id == proj.id,
                    ProcessingJob.user_id == user.id,
                    ProcessingJob.status.in_(["queued", "running", "completed"]),
                )
                .order_by(ProcessingJob.created_at.desc())
                .limit(30)
            )
        ).all()
        matching_req = [
            j for j in recent_jobs
            if (j.payload_json or {}).get("client_request_id") == payload.client_request_id
        ]
        if matching_req:
            logger.info(
                "edit_submit_idempotent_hit project=%s client_request_id=%s job_id=%s status=%s",
                proj.id, payload.client_request_id, matching_req[0].id, matching_req[0].status,
            )
            return [
                ProcessingJobResponse(
                    id=j.id, project_id=j.project_id, job_type=j.job_type, status=j.status,
                    current_stage=j.current_stage, progress_percent=j.progress_percent, stage_message=j.stage_message,
                    result_json=j.result_json, error_message=j.error_message, retry_count=j.retry_count,
                    created_at=j.created_at, updated_at=j.updated_at, completed_at=j.completed_at,
                )
                for j in matching_req
            ]

    active_jobs = (
        await db.scalars(
            select(ProcessingJob)
            .where(
                ProcessingJob.project_id == proj.id,
                ProcessingJob.user_id == user.id,
                ProcessingJob.status.in_(["queued", "running"]),
            )
            .order_by(ProcessingJob.created_at.desc())
        )
    ).all()
    if active_jobs:
        same_active = [j for j in active_jobs if (j.payload_json or {}).get("instruction") == payload.instruction]
        if same_active:
            logger.info("edit_submit_active_dedup project=%s job_id=%s", proj.id, same_active[0].id)
            return [
                ProcessingJobResponse(
                    id=j.id, project_id=j.project_id, job_type=j.job_type, status=j.status,
                    current_stage=j.current_stage, progress_percent=j.progress_percent, stage_message=j.stage_message,
                    result_json=j.result_json, error_message=j.error_message, retry_count=j.retry_count,
                    created_at=j.created_at, updated_at=j.updated_at, completed_at=j.completed_at,
                )
                for j in same_active
            ]

    lang = detect_command_language(payload.instruction)
    db.add(
        ProjectConversation(
            project_id=proj.id,
            user_id=user.id,
            role="user",
            message_text=payload.instruction,
            input_mode=payload.input_mode,
            detected_language=lang,
        )
    )

    clip_count = payload.multi_clip_count or 1
    jobs_created: list[ProcessingJob] = []
    job_type = "revise" if proj.active_version_id and clip_count == 1 else "autonomous_edit"

    for idx in range(clip_count):
        instr = payload.instruction if clip_count == 1 else f"{payload.instruction} (Short clip highlight #{idx + 1})"
        job = ProcessingJob(
            id=new_uuid(),
            user_id=user.id,
            project_id=proj.id,
            job_type=job_type,
            status="queued",
            current_stage="queued",
            progress_percent=5.0,
            stage_message="Queued for autonomous AI editing",
            payload_json={
                "instruction": instr,
                "target_platform": payload.target_platform or proj.target_platform,
                "aspect_ratio": payload.aspect_ratio or proj.aspect_ratio,
                "brand_profile_id": payload.brand_profile_id or proj.brand_profile_id,
                "reference_style_id": payload.reference_style_id or proj.reference_style_id,
                "force_fresh": clip_count > 1,
                "internet_search_enabled": payload.internet_search_enabled,
                "strict_cc0_only": payload.strict_cc0_only,
                "auto_select_media": payload.auto_select_media,
                "preserve_original_voice": payload.preserve_original_voice,
                "auto_sync_media": payload.auto_sync_media,
                "audio_preference": payload.audio_preference,
                "editing_style": payload.editing_style,
                "generate_youtube_package": payload.generate_youtube_package,
                "stabilization_mode": payload.stabilization_mode,
                "quality_enhancement_mode": payload.quality_enhancement_mode,
                "current_playback_seconds": payload.current_playback_seconds,
                "selected_start_seconds": payload.selected_start_seconds,
                "selected_end_seconds": payload.selected_end_seconds,
                "client_request_id": payload.client_request_id,
            },
        )
        db.add(job)
        jobs_created.append(job)

    proj.status = "queued"
    await db.commit()
    for j in jobs_created:
        await db.refresh(j)
        logger.info(
            "edit_job_created project=%s job_id=%s client_request_id=%s",
            proj.id, j.id, payload.client_request_id,
        )
        await job_coordinator.enqueue(j.id)

    return [
        ProcessingJobResponse(
            id=j.id,
            project_id=j.project_id,
            job_type=j.job_type,
            status=j.status,
            current_stage=j.current_stage,
            progress_percent=j.progress_percent,
            stage_message=j.stage_message,
            result_json=j.result_json,
            error_message=j.error_message,
            retry_count=j.retry_count,
            created_at=j.created_at,
            updated_at=j.updated_at,
            completed_at=j.completed_at,
        )
        for j in jobs_created
    ]


@router.get("/{project_id}/versions", response_model=list[ProjectVersionResponse])
async def list_versions(
    project_id: str,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ProjectVersionResponse]:
    rows = (
        await db.scalars(
            select(ProjectVersion)
            .where(ProjectVersion.project_id == project_id, ProjectVersion.user_id == user.id)
            .order_by(ProjectVersion.version_number.desc())
        )
    ).all()
    base = str(request.base_url)
    out: list[ProjectVersionResponse] = []
    for v in rows:
        p = await db.scalar(select(EditingPlan).where(EditingPlan.id == v.plan_id))
        out.append(_to_version_response(v, base, p.plan_json if p else None))
    return out


@router.post("/{project_id}/versions/{version_id}/restore", response_model=ProjectResponse)
async def restore_version(
    project_id: str,
    version_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProjectResponse:
    proj = await db.scalar(select(Project).where(Project.id == project_id, Project.user_id == user.id))
    ver = await db.scalar(select(ProjectVersion).where(ProjectVersion.id == version_id, ProjectVersion.project_id == project_id, ProjectVersion.user_id == user.id))
    if not proj or not ver:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project or version not found.")
    proj.active_version_id = ver.id
    cursor = await _ensure_revision_cursor(db, proj, user.id)
    stack = list(cursor.undo_stack_json or [])
    if not stack or stack[-1] != ver.id:
        stack.append(ver.id)
        cursor.undo_stack_json = stack[-40:]
    cursor.redo_stack_json = []
    db.add(
        ProjectConversation(
            project_id=proj.id,
            user_id=user.id,
            role="assistant",
            message_text=f"Restored Version {ver.version_number} as active version.",
            version_id=ver.id,
        )
    )
    await db.commit()
    await db.refresh(proj)
    return _to_project_response(proj)


@router.post("/{project_id}/feedback")
async def submit_feedback(
    project_id: str,
    payload: FeedbackRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    ver = await db.scalar(
        select(ProjectVersion).where(
            ProjectVersion.id == payload.version_id,
            ProjectVersion.project_id == project_id,
            ProjectVersion.user_id == user.id,
        )
    )
    if not ver:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Version not found.")

    if payload.feedback_type == "approve":
        ver.is_approved = True
        plan_row = await db.scalar(select(EditingPlan).where(EditingPlan.id == ver.plan_id))
        if plan_row:
            plan_obj = EditingPlanSchema.model_validate(plan_row.plan_json)
            await learn_from_approved_plan(db, user.id, project_id, ver.id, plan_obj, rating=payload.rating or 5)
    else:
        db.add(
            Feedback(
                user_id=user.id,
                project_id=project_id,
                version_id=ver.id,
                feedback_type=payload.feedback_type,
                rating=payload.rating,
                notes=payload.notes,
            )
        )
    await db.commit()
    return {"recorded": True, "feedback_type": payload.feedback_type}


@router.get("/{project_id}/conversation", response_model=list[ConversationMessageResponse])
async def get_conversation(
    project_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ConversationMessageResponse]:
    rows = (
        await db.scalars(
            select(ProjectConversation)
            .where(ProjectConversation.project_id == project_id, ProjectConversation.user_id == user.id)
            .order_by(ProjectConversation.created_at.asc())
        )
    ).all()
    return [
        ConversationMessageResponse(
            id=r.id,
            role=r.role,
            message_text=r.message_text,
            input_mode=r.input_mode,
            detected_language=r.detected_language,
            version_id=r.version_id,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.get("/{project_id}/licences", response_model=list[MediaLicenceRecordResponse])
async def get_project_licences(
    project_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[MediaLicenceRecordResponse]:
    proj = await db.scalar(select(Project).where(Project.id == project_id, Project.user_id == user.id))
    if not proj:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")
    rows = await get_project_sources_and_licences(db, user_id=user.id, project_id=proj.id)
    return [MediaLicenceRecordResponse(**row) for row in rows]


@router.get("/{project_id}/versions/{version_id}/stream")
async def stream_version_output(
    project_id: str,
    version_id: str,
    request: Request,
    uid: str | None = Query(default=None),
    exp: int | None = Query(default=None),
    sig: str | None = Query(default=None),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
):
    user_id = await resolve_media_user_id(version_id, request, uid, exp, sig, credentials, db)

    ver = await db.scalar(
        select(ProjectVersion).where(
            ProjectVersion.id == version_id, ProjectVersion.project_id == project_id, ProjectVersion.user_id == user_id
        )
    )
    if not ver:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Version not found.")
    path = StorageService().resolve_key(ver.output_storage_key)
    return stream_file_with_range(request, path, ver.output_mime_type, f"av_studio_v{ver.version_number}.mp4")


@router.get("/{project_id}/versions/{version_id}/thumbnail")
async def get_version_thumbnail(
    project_id: str,
    version_id: str,
    request: Request,
    uid: str | None = Query(default=None),
    exp: int | None = Query(default=None),
    sig: str | None = Query(default=None),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
):
    user_id = await resolve_media_user_id(version_id, request, uid, exp, sig, credentials, db)

    ver = await db.scalar(
        select(ProjectVersion).where(
            ProjectVersion.id == version_id, ProjectVersion.project_id == project_id, ProjectVersion.user_id == user_id
        )
    )
    if not ver or not ver.preview_thumbnail_key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thumbnail not found.")
    path = StorageService().resolve_key(ver.preview_thumbnail_key)
    return stream_file_with_range(request, path, "image/jpeg")


@router.get("/{project_id}/versions/{version_id}/subtitles/{fmt}")
async def download_subtitles(
    project_id: str,
    version_id: str,
    fmt: str,
    request: Request,
    uid: str | None = Query(default=None),
    exp: int | None = Query(default=None),
    sig: str | None = Query(default=None),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
):
    if fmt not in {"srt", "vtt"}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Supported subtitle formats: srt, vtt.")
    user_id = await resolve_media_user_id(version_id, request, uid, exp, sig, credentials, db)

    ver = await db.scalar(
        select(ProjectVersion).where(
            ProjectVersion.id == version_id, ProjectVersion.project_id == project_id, ProjectVersion.user_id == user_id
        )
    )
    if not ver:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Version not found.")
    key = ver.subtitle_srt_key if fmt == "srt" else ver.subtitle_vtt_key
    if not key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Subtitles not available for this version.")
    path = StorageService().resolve_key(key)
    mime = "application/x-subrip" if fmt == "srt" else "text/vtt"
    return stream_file_with_range(request, path, mime, f"subtitles.{fmt}")


async def _ensure_revision_cursor(db: AsyncSession, proj: Project, user_id: str) -> ProjectRevisionCursor:
    cursor = await db.get(ProjectRevisionCursor, proj.id)
    if cursor:
        return cursor
    versions = (
        await db.scalars(
            select(ProjectVersion.id)
            .where(ProjectVersion.project_id == proj.id, ProjectVersion.user_id == user_id)
            .order_by(ProjectVersion.version_number.asc())
        )
    ).all()
    cursor = ProjectRevisionCursor(
        project_id=proj.id,
        user_id=user_id,
        undo_stack_json=list(versions),
        redo_stack_json=[],
    )
    db.add(cursor)
    await db.flush()
    return cursor


@router.post("/{project_id}/undo", response_model=ProjectResponse)
async def undo_project_version(
    project_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProjectResponse:
    proj = await db.scalar(select(Project).where(Project.id == project_id, Project.user_id == user.id))
    if not proj:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")
    cursor = await _ensure_revision_cursor(db, proj, user.id)
    undo_stack = list(cursor.undo_stack_json or [])
    redo_stack = list(cursor.redo_stack_json or [])
    if len(undo_stack) <= 1:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No earlier version available to undo.")
    current_vid = undo_stack.pop()
    target_ver = None
    while undo_stack:
        cand_id = undo_stack[-1]
        cand = await db.scalar(
            select(ProjectVersion).where(
                ProjectVersion.id == cand_id, ProjectVersion.project_id == proj.id, ProjectVersion.user_id == user.id
            )
        )
        if cand:
            target_ver = cand
            break
        undo_stack.pop()
    if not target_ver:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Previous version no longer exists.")

    redo_stack.append(current_vid)
    cursor.undo_stack_json = undo_stack
    cursor.redo_stack_json = redo_stack[-40:]
    proj.active_version_id = target_ver.id
    db.add(
        ProjectConversation(
            project_id=proj.id,
            user_id=user.id,
            role="assistant",
            message_text=f"Undid last change — active preview is now Version {target_ver.version_number}.",
            version_id=target_ver.id,
        )
    )
    await db.commit()
    await db.refresh(proj)
    return _to_project_response(proj)


@router.post("/{project_id}/redo", response_model=ProjectResponse)
async def redo_project_version(
    project_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProjectResponse:
    proj = await db.scalar(select(Project).where(Project.id == project_id, Project.user_id == user.id))
    if not proj:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")
    cursor = await _ensure_revision_cursor(db, proj, user.id)
    undo_stack = list(cursor.undo_stack_json or [])
    redo_stack = list(cursor.redo_stack_json or [])
    target_ver = None
    while redo_stack:
        cand_id = redo_stack.pop()
        cand = await db.scalar(
            select(ProjectVersion).where(
                ProjectVersion.id == cand_id, ProjectVersion.project_id == proj.id, ProjectVersion.user_id == user.id
            )
        )
        if cand:
            target_ver = cand
            break
    if not target_ver:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nothing to redo.")

    undo_stack.append(target_ver.id)
    cursor.undo_stack_json = undo_stack[-40:]
    cursor.redo_stack_json = redo_stack
    proj.active_version_id = target_ver.id
    db.add(
        ProjectConversation(
            project_id=proj.id,
            user_id=user.id,
            role="assistant",
            message_text=f"Redid edit — active preview restored to Version {target_ver.version_number}.",
            version_id=target_ver.id,
        )
    )
    await db.commit()
    await db.refresh(proj)
    return _to_project_response(proj)


@router.post("/{project_id}/restore-original", response_model=ProjectResponse)
async def restore_original_media(
    project_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProjectResponse:
    proj = await db.scalar(select(Project).where(Project.id == project_id, Project.user_id == user.id))
    if not proj:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")
    cursor = await _ensure_revision_cursor(db, proj, user.id)
    if proj.active_version_id:
        redo = list(cursor.redo_stack_json or [])
        if not redo or redo[-1] != proj.active_version_id:
            redo.append(proj.active_version_id)
        cursor.redo_stack_json = redo[-40:]
    proj.active_version_id = None
    proj.status = "draft"
    db.add(
        ProjectConversation(
            project_id=proj.id,
            user_id=user.id,
            role="assistant",
            message_text="Restored project to unedited original media. Next edit will start fresh from source footage.",
        )
    )
    await db.commit()
    await db.refresh(proj)
    return _to_project_response(proj)


@router.delete("/{project_id}/versions/{version_id}")
async def delete_project_version(
    project_id: str,
    version_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    proj = await db.scalar(select(Project).where(Project.id == project_id, Project.user_id == user.id))
    ver = await db.scalar(
        select(ProjectVersion).where(
            ProjectVersion.id == version_id, ProjectVersion.project_id == project_id, ProjectVersion.user_id == user.id
        )
    )
    if not proj or not ver:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project or version not found.")

    active_export = await db.scalar(
        select(ExportFile.id).where(ExportFile.version_id == ver.id, ExportFile.status.in_(["queued", "running"])).limit(1)
    )
    if active_export:
        raise HTTPException(status_code=409, detail="Wait for active export of this version to complete.")

    keys: set[str] = set()
    for field in ("output_storage_key", "preview_thumbnail_key", "subtitle_srt_key", "subtitle_vtt_key"):
        val = getattr(ver, field)
        if val and val.startswith(f"users/{user.id}/"):
            keys.add(val)

    yt_pkgs = (
        await db.scalars(
            select(YouTubeContentPackage).where(
                YouTubeContentPackage.version_id == ver.id, YouTubeContentPackage.user_id == user.id
            )
        )
    ).all()
    for pkg in yt_pkgs:
        if pkg.thumbnail_storage_key and pkg.thumbnail_storage_key.startswith(f"users/{user.id}/"):
            keys.add(pkg.thumbnail_storage_key)

    yt_vars = (
        await db.scalars(
            select(YouTubeThumbnailVariant).where(
                YouTubeThumbnailVariant.project_id == proj.id,
                YouTubeThumbnailVariant.user_id == user.id,
                YouTubeThumbnailVariant.package_id.in_([p.id for p in yt_pkgs] or ["__none__"]),
            )
        )
    ).all()
    for vrow in yt_vars:
        if vrow.storage_key and vrow.storage_key.startswith(f"users/{user.id}/"):
            keys.add(vrow.storage_key)

    cursor = await db.get(ProjectRevisionCursor, proj.id)
    if cursor:
        cursor.undo_stack_json = [v for v in (cursor.undo_stack_json or []) if v != ver.id]
        cursor.redo_stack_json = [v for v in (cursor.redo_stack_json or []) if v != ver.id]

    if proj.active_version_id == ver.id:
        fallback = await db.scalar(
            select(ProjectVersion)
            .where(ProjectVersion.project_id == proj.id, ProjectVersion.user_id == user.id, ProjectVersion.id != ver.id)
            .order_by(ProjectVersion.version_number.desc())
            .limit(1)
        )
        proj.active_version_id = fallback.id if fallback else None

    await db.delete(ver)
    await db.commit()
    storage = StorageService()
    for k in keys:
        storage.delete_key(k)
    return {"deleted": version_id, "active_version_id": proj.active_version_id}


def _op_summary_tokens(plan_json: dict | None) -> Counter[str]:
    if not plan_json:
        return Counter()
    tokens: list[str] = []
    for op in plan_json.get("operations", []):
        op_type = str(op.get("type", "op"))
        detail = (
            op.get("preset")
            or op.get("style")
            or op.get("graphic_kind")
            or op.get("effect")
            or op.get("query")
            or op.get("keyword")
            or op.get("role")
            or ""
        )
        tokens.append(f"{op_type}:{detail}" if detail else op_type)
    return Counter(tokens)


@router.get("/{project_id}/versions/compare", response_model=VersionCompareResponse)
async def compare_versions(
    project_id: str,
    version_a: str = Query(...),
    version_b: str = Query(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> VersionCompareResponse:
    ver_a = await db.scalar(
        select(ProjectVersion).where(
            ProjectVersion.id == version_a, ProjectVersion.project_id == project_id, ProjectVersion.user_id == user.id
        )
    )
    ver_b = await db.scalar(
        select(ProjectVersion).where(
            ProjectVersion.id == version_b, ProjectVersion.project_id == project_id, ProjectVersion.user_id == user.id
        )
    )
    if not ver_a or not ver_b:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Both versions must exist in this project.")

    plan_a = await db.scalar(select(EditingPlan).where(EditingPlan.id == ver_a.plan_id))
    plan_b = await db.scalar(select(EditingPlan).where(EditingPlan.id == ver_b.plan_id))
    tok_a = _op_summary_tokens(plan_a.plan_json if plan_a else None)
    tok_b = _op_summary_tokens(plan_b.plan_json if plan_b else None)

    return VersionCompareResponse(
        project_id=project_id,
        version_a=ver_a.version_number,
        version_b=ver_b.version_number,
        duration_diff_seconds=round(ver_b.duration_seconds - ver_a.duration_seconds, 3),
        resolution_a=f"{ver_a.width}x{ver_a.height}",
        resolution_b=f"{ver_b.width}x{ver_b.height}",
        operations_added=sorted((tok_b - tok_a).elements()),
        operations_removed=sorted((tok_a - tok_b).elements()),
        voice_preserved_a=ver_a.original_voice_preserved,
        voice_preserved_b=ver_b.original_voice_preserved,
        qa_passed_a=ver_a.qa_passed,
        qa_passed_b=ver_b.qa_passed,
    )


@router.post("/{project_id}/duplicate", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
async def duplicate_project(
    project_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProjectResponse:
    proj = await db.scalar(select(Project).where(Project.id == project_id, Project.user_id == user.id))
    if not proj:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")

    storage = StorageService()
    new_proj_id = new_uuid()
    new_proj = Project(
        id=new_proj_id,
        user_id=user.id,
        title=f"{proj.title} (Copy)"[:200],
        description=proj.description,
        status="draft",
        target_platform=proj.target_platform,
        aspect_ratio=proj.aspect_ratio,
        brand_profile_id=proj.brand_profile_id,
        reference_style_id=proj.reference_style_id,
    )
    db.add(new_proj)
    await db.flush()

    media_rows = (
        await db.scalars(
            select(SourceMedia)
            .where(SourceMedia.project_id == proj.id, SourceMedia.user_id == user.id)
            .order_by(SourceMedia.created_at.asc())
        )
    ).all()
    for src in media_rows:
        src_path = storage.resolve_key(src.storage_key)
        if not src_path.is_file():
            continue
        new_media_id = new_uuid()
        new_key, fsize, sha = storage.store_verified_file(
            src_path, user.id, src.media_type, src.original_filename, new_media_id
        )
        new_thumb_key: str | None = None
        if src.thumbnail_storage_key:
            tp = storage.resolve_key(src.thumbnail_storage_key)
            if tp.is_file():
                new_thumb_key, _, _ = storage.store_verified_file(tp, user.id, "thumbnails", "thumb.jpg", new_media_id)

        db.add(
            SourceMedia(
                id=new_media_id,
                user_id=user.id,
                project_id=new_proj_id,
                media_type=src.media_type,
                original_filename=src.original_filename,
                mime_type=src.mime_type,
                file_size_bytes=fsize,
                sha256_checksum=sha,
                storage_key=new_key,
                thumbnail_storage_key=new_thumb_key,
                duration_seconds=src.duration_seconds,
                width=src.width,
                height=src.height,
                fps=src.fps,
                has_audio=src.has_audio,
                sample_rate=src.sample_rate,
                channels=src.channels,
                codec_name=src.codec_name,
                metadata_json=dict(src.metadata_json or {}),
                analysis_json=dict(src.analysis_json or {}),
                analysis_status=src.analysis_status,
                is_immutable=True,
            )
        )

    await db.commit()
    await db.refresh(new_proj)
    return _to_project_response(new_proj)


@router.get("/{project_id}/youtube-assistant", response_model=YouTubeContentPackageResponse)
async def get_youtube_assistant_package(
    project_id: str,
    request: Request,
    version_id: str | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> YouTubeContentPackageResponse:
    proj = await db.scalar(select(Project).where(Project.id == project_id, Project.user_id == user.id))
    if not proj:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")

    target_vid = version_id or proj.active_version_id
    pkg = None
    if target_vid:
        pkg = await db.scalar(
            select(YouTubeContentPackage)
            .where(
                YouTubeContentPackage.project_id == proj.id,
                YouTubeContentPackage.user_id == user.id,
                YouTubeContentPackage.version_id == target_vid,
            )
            .order_by(YouTubeContentPackage.created_at.desc())
        )
    if not pkg:
        pkg = await db.scalar(
            select(YouTubeContentPackage)
            .where(YouTubeContentPackage.project_id == proj.id, YouTubeContentPackage.user_id == user.id)
            .order_by(YouTubeContentPackage.created_at.desc())
        )

    if not pkg:
        # Lazily synthesize grounded YouTube metadata from the active rendered version
        ver = await db.scalar(
            select(ProjectVersion).where(
                ProjectVersion.project_id == proj.id,
                ProjectVersion.user_id == user.id,
                *( [ProjectVersion.id == target_vid] if target_vid else [] ),
            ).order_by(ProjectVersion.version_number.desc())
        )
        if not ver:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Render a video version first to generate a YouTube Content Assistant package.",
            )
        storage = StorageService()
        settings = get_settings()
        ver_path = storage.resolve_key(ver.output_storage_key)
        plan_row = await db.scalar(select(EditingPlan).where(EditingPlan.id == ver.plan_id))
        chapters = list((plan_row.plan_json or {}).get("chapters", [])) if plan_row else []
        instruction = plan_row.instruction_text if plan_row else (proj.description or proj.title)

        media_rows = (
            await db.scalars(select(SourceMedia).where(SourceMedia.project_id == proj.id, SourceMedia.user_id == user.id))
        ).all()
        segs = [
            SubtitleSegment(start=float(ts.get("start", 0.0)), end=float(ts.get("end", 0.0)), text=str(ts.get("text", "")))
            for m in media_rows
            for ts in (m.analysis_json or {}).get("transcript", [])
        ]
        brand_dict = None
        if proj.brand_profile_id:
            bp = await db.scalar(select(BrandProfile).where(BrandProfile.id == proj.brand_profile_id, BrandProfile.user_id == user.id))
            if bp:
                brand_dict = {"name": bp.name, "website": bp.website, "accent_color": bp.accent_color}

        work_dir = storage.resolve_key(f"users/{user.id}/work/yt_{ver.id}")
        work_dir.mkdir(parents=True, exist_ok=True)
        try:
            yt_data = generate_youtube_content_package(
                project_title=proj.title,
                instruction=instruction,
                rendered_video_path=ver_path,
                work_dir=work_dir,
                duration_seconds=ver.duration_seconds,
                chapters=chapters,
                transcript_segments=segs,
                brand_profile=brand_dict,
                media_analyses=[m.analysis_json for m in media_rows if m.analysis_json],
                ffmpeg_bin=settings.ffmpeg_path,
                gaming_profile=(plan_row.plan_json or {}).get("gaming_profile") if plan_row else None,
            )
            yt_thumb_key = ver.preview_thumbnail_key
            cand_thumb = yt_data.get("thumbnail_path")
            if cand_thumb and Path(cand_thumb).is_file():
                yt_thumb_key, _, _ = storage.store_verified_file(
                    Path(cand_thumb), user.id, "yt_thumbnails", "yt_thumbnail.jpg", ver.id
                )
            pkg = YouTubeContentPackage(
                project_id=proj.id,
                user_id=user.id,
                version_id=ver.id,
                titles_json=yt_data["titles"],
                description=yt_data["description"],
                seo_keywords_json=yt_data["seo_keywords"],
                hashtags_json=yt_data["hashtags"],
                chapters_json=yt_data["chapters"],
                summary=yt_data["summary"],
                transcript_text=yt_data["transcript_text"],
                pinned_comment=yt_data["pinned_comment"],
                thumbnail_text=yt_data["thumbnail_text"],
                thumbnail_suggestions_json=yt_data["thumbnail_suggestions"],
                thumbnail_storage_key=yt_thumb_key,
                shorts_suggestions_json=yt_data["shorts_suggestions"],
                social_captions_json=yt_data["social_captions"],
            )
            db.add(pkg)
            await db.flush()
            for v_idx, tv in enumerate(yt_data.get("thumbnail_variants") or []):
                vp = Path(tv["path"])
                if vp.is_file():
                    vkey, _, _ = storage.store_verified_file(
                        vp, user.id, "yt_thumbnails", f"variant_{v_idx}_{tv['style']}.jpg", ver.id
                    )
                    db.add(
                        YouTubeThumbnailVariant(
                            package_id=pkg.id,
                            project_id=proj.id,
                            user_id=user.id,
                            style=tv["style"],
                            label=tv["label"],
                            storage_key=vkey,
                        )
                    )
            await db.commit()
            await db.refresh(pkg)
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

    base = str(request.base_url).rstrip("/")
    thumb_url = (
        build_signed_media_url(
            base, f"/api/v1/projects/{proj.id}/youtube-assistant/{pkg.id}/thumbnail", pkg.id, user.id
        )
        if pkg.thumbnail_storage_key
        else None
    )
    variant_rows = (
        await db.scalars(
            select(YouTubeThumbnailVariant)
            .where(YouTubeThumbnailVariant.package_id == pkg.id, YouTubeThumbnailVariant.user_id == user.id)
            .order_by(YouTubeThumbnailVariant.created_at.asc())
        )
    ).all()
    variant_dtos = [
        ThumbnailVariantResponse(
            style=vr.style,
            label=vr.label,
            url=f"{build_signed_media_url(base, f'/api/v1/projects/{proj.id}/youtube-assistant/{pkg.id}/thumbnail', pkg.id, user.id)}&style={vr.style}",
        )
        for vr in variant_rows
    ]
    return YouTubeContentPackageResponse(
        id=pkg.id,
        project_id=pkg.project_id,
        version_id=pkg.version_id,
        titles=pkg.titles_json,
        description=pkg.description,
        seo_keywords=pkg.seo_keywords_json,
        hashtags=pkg.hashtags_json,
        chapters=pkg.chapters_json,
        summary=pkg.summary,
        transcript_text=pkg.transcript_text,
        pinned_comment=pkg.pinned_comment,
        thumbnail_text=pkg.thumbnail_text,
        thumbnail_suggestions=pkg.thumbnail_suggestions_json,
        thumbnail_url=thumb_url,
        thumbnail_variants=variant_dtos,
        shorts_suggestions=pkg.shorts_suggestions_json,
        social_captions=pkg.social_captions_json,
        created_at=pkg.created_at,
    )


@router.get("/{project_id}/youtube-assistant/{package_id}/thumbnail")
async def get_youtube_package_thumbnail(
    project_id: str,
    package_id: str,
    request: Request,
    style: str | None = Query(default=None),
    uid: str | None = Query(default=None),
    exp: int | None = Query(default=None),
    sig: str | None = Query(default=None),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
):
    user_id = await resolve_media_user_id(package_id, request, uid, exp, sig, credentials, db)
    if style:
        var_row = await db.scalar(
            select(YouTubeThumbnailVariant).where(
                YouTubeThumbnailVariant.package_id == package_id,
                YouTubeThumbnailVariant.project_id == project_id,
                YouTubeThumbnailVariant.user_id == user_id,
                YouTubeThumbnailVariant.style == style,
            )
        )
        if var_row and var_row.storage_key:
            path = StorageService().resolve_key(var_row.storage_key)
            return stream_file_with_range(request, path, "image/jpeg", f"thumbnail_{style}.jpg")
    pkg = await db.scalar(
        select(YouTubeContentPackage).where(
            YouTubeContentPackage.id == package_id,
            YouTubeContentPackage.project_id == project_id,
            YouTubeContentPackage.user_id == user_id,
        )
    )
    if not pkg or not pkg.thumbnail_storage_key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thumbnail not found.")
    path = StorageService().resolve_key(pkg.thumbnail_storage_key)
    return stream_file_with_range(request, path, "image/jpeg", "thumbnail.jpg")
