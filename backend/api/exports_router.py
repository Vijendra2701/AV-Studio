"""Export System routes supporting 480p to 4K, 24-60 FPS, MP4/MOV/WebM/MKV/GIF/MP3/WAV/AAC, and Range downloads."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from av_ai.agents.creative_director import resolve_dimensions
from av_backend.api.deps import check_general_rate_limit, stream_file_with_range
from av_backend.authentication.service import bearer_scheme, get_current_user, resolve_media_user_id
from av_backend.database.models import EditingPlan, ExportFile, ProcessingJob, Project, ProjectVersion, User, new_uuid
from av_backend.database.session import get_db
from av_backend.schemas.api_models import ExportRequest, ExportResponse
from av_backend.schemas.editing_plan import EditingPlanSchema
from av_backend.security.signing import build_signed_media_url, verify_media_signature
from av_backend.services.storage_service import StorageService
from av_backend.workers.job_runner import job_coordinator

router = APIRouter(prefix="/api/v1/exports", tags=["Exports"])

BITRATE_KBPS_MAP = {
    "480p": 1800,
    "720p": 4000,
    "1080p": 8000,
    "1440p": 16000,
    "4k": 32000,
}


def _to_export_response(ex: ExportFile, base_url: str) -> ExportResponse:
    dl = (
        build_signed_media_url(base_url, f"/api/v1/exports/{ex.id}/download", ex.id, ex.user_id)
        if ex.storage_key and ex.status == "completed"
        else None
    )
    return ExportResponse(
        id=ex.id,
        project_id=ex.project_id,
        version_id=ex.version_id,
        resolution_label=ex.resolution_label,
        width=ex.width,
        height=ex.height,
        fps=ex.fps,
        output_format=ex.output_format,
        bitrate_kbps=ex.bitrate_kbps,
        estimated_size_bytes=ex.estimated_size_bytes,
        file_size_bytes=ex.file_size_bytes,
        sha256_checksum=ex.sha256_checksum,
        status=ex.status,
        download_url=dl,
        error_message=ex.error_message,
        created_at=ex.created_at,
        completed_at=ex.completed_at,
    )


@router.post("", response_model=ExportResponse, status_code=status.HTTP_202_ACCEPTED)
async def create_export(
    payload: ExportRequest,
    request: Request,
    _: None = Depends(check_general_rate_limit),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ExportResponse:
    version = await db.scalar(
        select(ProjectVersion).where(ProjectVersion.id == payload.version_id, ProjectVersion.user_id == user.id)
    )
    if not version:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Version not found.")
    plan_row = await db.scalar(select(EditingPlan).where(EditingPlan.id == version.plan_id))
    aspect_ratio = "9:16"
    if plan_row:
        aspect_ratio = EditingPlanSchema.model_validate(plan_row.plan_json).aspect_ratio

    res_spec = resolve_dimensions(aspect_ratio, payload.resolution, source_w=version.width or 1080, source_h=version.height or 1920)
    q_mult = {"standard": 0.75, "high": 1.0, "ultra": 1.35}[payload.quality]
    eff_fps = float(payload.fps) if payload.fps > 0 else float(version.fps or 30.0)
    if payload.format in {"mp3", "aac"}:
        bitrate_kbps = 192
    elif payload.format == "wav":
        bitrate_kbps = 1536
    elif payload.custom_bitrate_kbps is not None:
        bitrate_kbps = payload.custom_bitrate_kbps
    else:
        bitrate_kbps = int(BITRATE_KBPS_MAP[payload.resolution] * q_mult * (eff_fps / 30.0) ** 0.5)

    est_bytes = int((bitrate_kbps * 1000 / 8) * max(1.0, version.duration_seconds))

    if payload.format in {"mp3", "wav", "aac"}:
        vcodec = "none"
    elif payload.format == "webm":
        vcodec = "libvpx-vp9"
    elif payload.codec == "h265" and payload.format in {"mp4", "mov", "mkv"}:
        vcodec = "libx265"
    else:
        vcodec = "libx264"

    export_id = new_uuid()
    ex = ExportFile(
        id=export_id,
        user_id=user.id,
        project_id=version.project_id,
        version_id=version.id,
        resolution_label=payload.resolution,
        width=res_spec.width,
        height=res_spec.height,
        fps=float(payload.fps),
        output_format=payload.format,
        video_codec=vcodec,
        audio_codec="aac" if payload.format in {"mp4", "mov", "mkv", "aac"} else payload.format,
        bitrate_kbps=bitrate_kbps,
        has_watermark=payload.include_brand_watermark,
        estimated_size_bytes=est_bytes,
        status="queued",
    )
    db.add(ex)

    job = ProcessingJob(
        id=new_uuid(),
        user_id=user.id,
        project_id=version.project_id,
        job_type="export",
        status="queued",
        current_stage="queued",
        progress_percent=5.0,
        stage_message=f"Queued {payload.resolution} {payload.format.upper()} ({payload.codec.upper()}) export",
        payload_json={
            "export_id": export_id,
            "quality": payload.quality,
            "codec": payload.codec,
            "custom_bitrate_kbps": payload.custom_bitrate_kbps,
        },
    )
    db.add(job)
    await db.commit()
    await db.refresh(ex)
    await job_coordinator.enqueue(job.id)
    return _to_export_response(ex, str(request.base_url))


@router.get("/project/{project_id}", response_model=list[ExportResponse])
async def list_project_exports(
    project_id: str,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ExportResponse]:
    rows = (
        await db.scalars(
            select(ExportFile)
            .where(ExportFile.project_id == project_id, ExportFile.user_id == user.id)
            .order_by(ExportFile.created_at.desc())
        )
    ).all()
    base = str(request.base_url)
    return [_to_export_response(ex, base) for ex in rows]


@router.get("/{export_id}", response_model=ExportResponse)
async def get_export(
    export_id: str,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ExportResponse:
    ex = await db.scalar(select(ExportFile).where(ExportFile.id == export_id, ExportFile.user_id == user.id))
    if not ex:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Export not found.")
    return _to_export_response(ex, str(request.base_url))


@router.get("/{export_id}/download")
async def download_export(
    export_id: str,
    request: Request,
    uid: str | None = Query(default=None),
    exp: int | None = Query(default=None),
    sig: str | None = Query(default=None),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
):
    user_id = await resolve_media_user_id(export_id, request, uid, exp, sig, credentials, db)

    ex = await db.scalar(select(ExportFile).where(ExportFile.id == export_id, ExportFile.user_id == user_id))
    if not ex or not ex.storage_key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Export file not ready.")
    path = StorageService().resolve_key(ex.storage_key)
    mime_map = {
        "mp4": "video/mp4",
        "mov": "video/quicktime",
        "webm": "video/webm",
        "mkv": "video/x-matroska",
        "gif": "image/gif",
        "mp3": "audio/mpeg",
        "wav": "audio/wav",
        "aac": "audio/aac",
    }
    return stream_file_with_range(
        request,
        path,
        mime_map.get(ex.output_format, "application/octet-stream"),
        f"AVStudio_{ex.resolution_label}.{ex.output_format}",
    )
