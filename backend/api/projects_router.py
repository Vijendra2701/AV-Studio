"""Project lifecycle, autonomous editing trigger, conversational revisions, versions, and feedback routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import delete, select
from typing import Literal
from sqlalchemy.ext.asyncio import AsyncSession

from av_ai.agents.command_understanding import detect_command_language
from av_ai.agents.memory_agent import learn_from_approved_plan
from av_backend.api.deps import check_general_rate_limit, stream_file_with_range
from av_backend.authentication.service import bearer_scheme, get_current_user, record_audit, resolve_media_user_id
from av_backend.database.models import (
    SourceMedia, UploadSession, ExportFile,
    EditingPlan,
    Feedback,
    ProcessingJob,
    Project,
    ProjectConversation,
    ProjectVersion,
    User,
    new_uuid,
)
from av_backend.database.session import get_db
from av_backend.schemas.api_models import (
    ConversationMessageResponse,
    EditInstructionRequest,
    FeedbackRequest,
    MediaLicenceRecordResponse,
    ProcessingJobResponse,
    ProjectCreateRequest,
    ProjectResponse,
    ProjectVersionResponse,
)
from av_backend.schemas.editing_plan import EditingPlanSchema
from av_backend.security.signing import build_signed_media_url, verify_media_signature
from av_backend.services.asset_manager import (
    get_project_sources_and_licences,
    prune_unreferenced_external_assets,
)
from av_backend.services.storage_service import StorageService
from av_backend.workers.job_runner import job_coordinator

router = APIRouter(prefix="/api/v1/projects", tags=["Projects"])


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
    for model, fields in (
        (SourceMedia, ("storage_key", "thumbnail_storage_key", "proxy_storage_key")),
        (ProjectVersion, ("output_storage_key", "preview_thumbnail_key", "subtitle_srt_key", "subtitle_vtt_key")),
        (ExportFile, ("storage_key",)),
    ):
        rows = (await db.scalars(select(model).where(
            model.project_id.in_(ids), model.user_id == user_id))).all()
        for row in rows:
            for field in fields:
                key = getattr(row, field)
                if key and key.startswith(f"users/{user_id}/"):
                    keys.add(key)
    uploads = (await db.scalars(select(UploadSession).where(
        UploadSession.user_id == user_id, UploadSession.project_id.in_(ids)))).all()
    for upload in uploads:
        if upload.status == "active":
            raise HTTPException(409, "An upload is still active.")
    await record_audit(db, "project.delete", "project", user_id=user_id,
                       resource_id=next(iter(ids)) if len(ids) == 1 else None,
                       details={"count": len(ids)})
    await db.execute(delete(Project).where(Project.user_id == user_id, Project.id.in_(ids)))
    await db.flush()
    await prune_unreferenced_external_assets(db, storage, user_id=user_id)
    await db.commit()
    # File keys are unique per asset. Only release files after database commit.
    for key in keys:
        storage.delete_key(key)
    return {"deleted": True}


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
            },
        )
        db.add(job)
        jobs_created.append(job)

    proj.status = "queued"
    await db.commit()
    for j in jobs_created:
        await db.refresh(j)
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
