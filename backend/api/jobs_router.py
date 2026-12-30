"""Background job status, crash-resilient recovery listing, SSE live progress, and cancellation."""

from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from av_backend.authentication.service import get_current_user
from av_backend.database.models import ProcessingJob, Project, User
from av_backend.database.session import get_db, session_scope
from av_backend.schemas.api_models import ProcessingJobResponse

router = APIRouter(prefix="/api/v1/jobs", tags=["Jobs"])


def _to_job_response(j: ProcessingJob) -> ProcessingJobResponse:
    return ProcessingJobResponse(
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


@router.get("", response_model=list[ProcessingJobResponse])
async def list_jobs(
    project_id: str | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ProcessingJobResponse]:
    stmt = select(ProcessingJob).where(ProcessingJob.user_id == user.id)
    if project_id:
        stmt = stmt.where(ProcessingJob.project_id == project_id)
    rows = (await db.scalars(stmt.order_by(ProcessingJob.created_at.desc()).limit(50))).all()
    return [_to_job_response(j) for j in rows]


@router.get("/{job_id}", response_model=ProcessingJobResponse)
async def get_job(
    job_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProcessingJobResponse:
    job = await db.scalar(select(ProcessingJob).where(ProcessingJob.id == job_id, ProcessingJob.user_id == user.id))
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")
    return _to_job_response(job)


@router.post("/{job_id}/cancel", response_model=ProcessingJobResponse)
async def cancel_job(
    job_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProcessingJobResponse:
    job = await db.scalar(select(ProcessingJob).where(ProcessingJob.id == job_id, ProcessingJob.user_id == user.id))
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")
    if job.status in {"queued", "running"}:
        job.status = "cancelled"
        job.current_stage = "cancelled"
        job.stage_message = "Cancelled by user"
        if job.project_id:
            proj = await db.scalar(select(Project).where(Project.id == job.project_id, Project.user_id == user.id))
            if proj and proj.status in {"processing", "queued", "draft"}:
                proj.status = "cancelled"
        await db.commit()
        await db.refresh(job)
    return _to_job_response(job)


@router.get("/{job_id}/events")
async def stream_job_progress(
    job_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    job = await db.scalar(select(ProcessingJob).where(ProcessingJob.id == job_id, ProcessingJob.user_id == user.id))
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")

    async def event_stream():
        last_signature = None
        for _ in range(900):
            async with session_scope() as sdb:
                current = await sdb.scalar(
                    select(ProcessingJob).where(ProcessingJob.id == job_id, ProcessingJob.user_id == user.id)
                )
                if not current:
                    break
                sig = (current.status, current.current_stage, current.progress_percent, current.stage_message)
                if sig != last_signature:
                    last_signature = sig
                    payload = _to_job_response(current).model_dump(mode="json")
                    yield f"event: progress\ndata: {json.dumps(payload)}\n\n"
                if current.status in {"completed", "failed", "cancelled"}:
                    break
            await asyncio.sleep(0.5)

    return StreamingResponse(event_stream(), media_type="text/event-stream")
