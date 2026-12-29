"""Durable local async job worker & job execution handlers (crash recovery + bounded concurrency)."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select, update

from av_ai.agents.creative_director import resolve_dimensions
from av_ai.agents.reference_analyzer import extract_reference_style_profile
from av_ai.orchestrator.pipeline import run_autonomous_edit_job
from av_audio.enhancement.audio_enhancer import build_voice_audio_filter_chain
from av_audio.music.procedural_bgm import synthesize_authorized_bgm_wav
from av_backend.config import get_settings
from av_backend.database.models import (
    BrandProfile,
    EditingPlan,
    ExportFile,
    ExternalMediaAsset,
    ProcessingJob,
    Project,
    ProjectConversation,
    ProjectVersion,
    ReferenceStyleProfile,
    SourceMedia,
)
from av_backend.database.session import session_scope
from av_backend.schemas.editing_plan import (
    BackgroundMusicOperation,
    BrollOverlayOperation,
    EditingPlanSchema,
    ExportSpec,
    SoundEffectOperation,
)
from av_backend.services.asset_manager import get_locked_project_asset
from av_backend.services.storage_service import StorageService
from av_video.rendering.renderer import execute_editing_plan
from av_video.subtitles.subtitle_builder import SubtitleSegment, SubtitleWord

logger = logging.getLogger(__name__)


async def _run_export_job(db, job: ProcessingJob) -> None:
    settings = get_settings()
    storage = StorageService()
    payload = job.payload_json or {}
    export_id = payload["export_id"]

    exp_row = await db.scalar(select(ExportFile).where(ExportFile.id == export_id, ExportFile.user_id == job.user_id))
    version = await db.scalar(select(ProjectVersion).where(ProjectVersion.id == exp_row.version_id, ProjectVersion.user_id == job.user_id))
    plan_row = await db.scalar(select(EditingPlan).where(EditingPlan.id == version.plan_id))
    if not exp_row or not version or not plan_row:
        raise ValueError("Export target version or plan missing.")

    exp_row.status = "running"
    job.current_stage = "rendering"
    job.progress_percent = 25.0
    job.stage_message = f"Rendering {exp_row.resolution_label} {exp_row.output_format.upper()} export"
    await db.commit()

    plan = EditingPlanSchema.model_validate(plan_row.plan_json)
    plan.resolution = resolve_dimensions(plan.aspect_ratio, exp_row.resolution_label, source_w=version.width or 1080, source_h=version.height or 1920)
    crf_map = {"standard": 23, "high": 18, "ultra": 15}
    crf = crf_map.get(payload.get("quality", "high"), 18)
    codec_pref = payload.get("codec", "h264")
    if exp_row.output_format == "webm":
        vcodec = "libvpx-vp9"
    elif exp_row.output_format == "gif":
        vcodec = "gif"
    elif codec_pref == "h265" and exp_row.output_format in {"mp4", "mov", "mkv"}:
        vcodec = "libx265"
    else:
        vcodec = "libx264"
    acodec = "libopus" if exp_row.output_format == "webm" else ("pcm_s16le" if exp_row.output_format == "wav" else ("libmp3lame" if exp_row.output_format == "mp3" else "aac"))
    plan.export = ExportSpec(
        format=exp_row.output_format,
        fps=float(exp_row.fps),
        video_codec=vcodec,
        audio_codec=acodec,
        crf=crf,
        custom_bitrate_kbps=payload.get("custom_bitrate_kbps"),
    )

    media_rows = (
        await db.scalars(select(SourceMedia).where(SourceMedia.project_id == exp_row.project_id, SourceMedia.user_id == job.user_id))
    ).all()
    source_paths = {m.id: (storage.resolve_key(m.storage_key), m.media_type, m.analysis_json or {}) for m in media_rows}

    transcript_segments: list[SubtitleSegment] = []
    for m in media_rows:
        for ts in (m.analysis_json or {}).get("transcript", []):
            words = [SubtitleWord(word=w["word"], start=w["start"], end=w["end"]) for w in ts.get("words", [])]
            transcript_segments.append(SubtitleSegment(start=ts["start"], end=ts["end"], text=ts["text"], words=words or None))

    work_dir = storage.resolve_key(f"users/{job.user_id}/work/exp_{export_id}")
    rel_key, out_path = storage.make_output_path(
        job.user_id, "exports", export_id, f"export_{exp_row.resolution_label}.{exp_row.output_format}"
    )

    music_path = None
    for op in plan.operations:
        if isinstance(op, BackgroundMusicOperation):
            if op.external_asset_id:
                ext_row = await db.get(ExternalMediaAsset, op.external_asset_id)
                if ext_row and ext_row.user_id == job.user_id and ext_row.storage_key:
                    cand = storage.resolve_key(ext_row.storage_key)
                    if cand.is_file():
                        music_path = cand
                        break
            if op.source in {"uploaded_audio", "generated_music"}:
                from av_backend.services.cloud_music import resolve_track
                music_path = await resolve_track(db, job.user_id, storage, source_paths, op)
            else:
                locked = await get_locked_project_asset(db, storage, user_id=job.user_id, project_id=exp_row.project_id, role="bgm")
                if locked:
                    music_path = locked[1]
                else:
                    music_path = synthesize_authorized_bgm_wav(work_dir / "exp_bgm.wav", mood=op.mood if op.mood in {"cinematic", "corporate", "ambient", "emotional", "energetic", "relaxing"} else "cinematic", duration_seconds=max(10.0, version.duration_seconds + 2.0))
            break

    sfx_paths: dict[str, Path] = {}
    broll_paths: dict[str, Path] = {}
    for op in plan.operations:
        if isinstance(op, SoundEffectOperation):
            if op.external_asset_id:
                ext_row = await db.get(ExternalMediaAsset, op.external_asset_id)
                if ext_row and ext_row.user_id == job.user_id and ext_row.storage_key:
                    cand = storage.resolve_key(ext_row.storage_key)
                    if cand.is_file():
                        sfx_paths[op.query] = cand
            elif op.source_path and Path(op.source_path).is_file():
                sfx_paths[op.query] = Path(op.source_path)
        elif isinstance(op, BrollOverlayOperation):
            if op.external_asset_id:
                ext_row = await db.get(ExternalMediaAsset, op.external_asset_id)
                if ext_row and ext_row.user_id == job.user_id and ext_row.storage_key:
                    cand = storage.resolve_key(ext_row.storage_key)
                    if cand.is_file():
                        broll_paths[op.keyword] = cand
            elif op.source_path and Path(op.source_path).is_file():
                broll_paths[op.keyword] = Path(op.source_path)

    logo_path = None
    if exp_row.has_watermark:
        project = await db.scalar(select(Project).where(Project.id == exp_row.project_id))
        if project and project.brand_profile_id:
            bp = await db.scalar(select(BrandProfile).where(BrandProfile.id == project.brand_profile_id))
            if bp and bp.logo_storage_key:
                logo_path = storage.resolve_key(bp.logo_storage_key)

    execute_editing_plan(
        plan=plan,
        source_paths=source_paths,
        work_dir=work_dir,
        output_path=out_path,
        subtitle_segments=transcript_segments or None,
        music_file_path=music_path,
        logo_file_path=logo_path,
        sfx_paths=sfx_paths,
        broll_paths=broll_paths,
        audio_filter_chain=build_voice_audio_filter_chain(plan.voice_policy),
        ffmpeg_bin=settings.ffmpeg_path,
        ffprobe_bin=settings.ffprobe_path,
    )

    exp_row.storage_key = rel_key
    storage.sync_output_to_remote(rel_key)
    exp_row.file_size_bytes = out_path.stat().st_size
    exp_row.sha256_checksum = storage.compute_sha256(out_path)
    exp_row.status = "completed"
    exp_row.completed_at = datetime.now(timezone.utc)

    job.status = "completed"
    job.current_stage = "completed"
    job.progress_percent = 100.0
    job.stage_message = "Export completed"
    job.completed_at = datetime.now(timezone.utc)
    job.result_json = {"export_id": export_row_id(exp_row), "file_size_bytes": exp_row.file_size_bytes}
    await db.commit()


def export_row_id(row: ExportFile) -> str:
    return row.id


async def _run_reference_analysis_job(db, job: ProcessingJob) -> None:
    settings = get_settings()
    storage = StorageService()
    payload = job.payload_json or {}
    media_id = payload["media_id"]
    name = payload.get("name", "Reference Style")

    media = await db.scalar(select(SourceMedia).where(SourceMedia.id == media_id, SourceMedia.user_id == job.user_id))
    if not media:
        raise ValueError("Reference media not found.")
    ref_path = storage.resolve_key(media.storage_key)
    work_dir = storage.resolve_key(f"users/{job.user_id}/work/ref_{job.id}")

    job.status = "running"
    job.current_stage = "analyzing_media"
    job.progress_percent = 40.0
    job.stage_message = "Extracting pacing, palette, and style profile from reference video"
    await db.commit()

    style_profile = extract_reference_style_profile(
        ref_path=ref_path,
        work_dir=work_dir,
        ffmpeg_bin=settings.ffmpeg_path,
        ffprobe_bin=settings.ffprobe_path,
    )
    media.analysis_json = style_profile
    media.analysis_status = "completed"

    prof = ReferenceStyleProfile(
        user_id=job.user_id,
        source_media_id=media.id,
        name=name,
        style_profile_json=style_profile,
    )
    db.add(prof)
    await db.flush()

    if job.project_id:
        project = await db.scalar(select(Project).where(Project.id == job.project_id, Project.user_id == job.user_id))
        if project:
            project.reference_style_id = prof.id

    job.status = "completed"
    job.current_stage = "completed"
    job.progress_percent = 100.0
    job.stage_message = "Reference style profile ready"
    job.completed_at = datetime.now(timezone.utc)
    job.result_json = {"reference_style_id": prof.id, "style_profile": style_profile}
    await db.commit()


async def execute_job_by_id(job_id: str) -> None:
    async with session_scope() as db:
        job = await db.scalar(select(ProcessingJob).where(ProcessingJob.id == job_id))
        if not job or job.status == "cancelled":
            return
        try:
            if job.job_type in {"autonomous_edit", "revise"}:
                await run_autonomous_edit_job(db, job)
            elif job.job_type == "export":
                await _run_export_job(db, job)
            elif job.job_type == "analyze_reference":
                await _run_reference_analysis_job(db, job)
            else:
                raise ValueError(f"Unsupported job_type '{job.job_type}'.")
        except Exception as exc:
            logger.exception("ProcessingJob %s failed: %s", job_id, exc)
            await db.rollback()
            async with session_scope() as err_db:
                j = await err_db.scalar(select(ProcessingJob).where(ProcessingJob.id == job_id))
                if j:
                    j.retry_count += 1
                    deterministic_err = isinstance(exc, ValueError)
                    if not deterministic_err and j.retry_count < j.max_retries and j.status != "cancelled":
                        j.status = "queued"
                        j.current_stage = "retrying"
                        j.stage_message = f"Retrying after error (attempt {j.retry_count + 1}/{j.max_retries}): {str(exc)[:180]}"
                        j.error_message = str(exc)
                    else:
                        j.status = "failed"
                        j.current_stage = "failed"
                        j.error_message = str(exc)
                        j.stage_message = f"Processing failed: {str(exc)[:200]}"
                        if j.project_id:
                            p = await err_db.scalar(select(Project).where(Project.id == j.project_id))
                            if p and p.status in {"queued", "processing"}:
                                p.status = "failed"
                            if j.job_type in {"autonomous_edit", "revise"}:
                                err_db.add(
                                    ProjectConversation(
                                        project_id=j.project_id,
                                        user_id=j.user_id,
                                        role="assistant",
                                        message_text=f"Could not complete edit: {str(exc)}",
                                    )
                                )
                        if j.job_type == "export" and (j.payload_json or {}).get("export_id"):
                            ex = await err_db.scalar(select(ExportFile).where(ExportFile.id == j.payload_json["export_id"]))
                            if ex:
                                ex.status = "failed"
                                ex.error_message = str(exc)


class DurableJobCoordinator:
    """Manages local async queue + crash recovery with bounded concurrency."""

    def __init__(self) -> None:
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._task: asyncio.Task | None = None
        self._stop_event = asyncio.Event()
        self._active_jobs: set[str] = set()

    async def start(self) -> None:
        self._stop_event.clear()
        # Recover interrupted jobs from previous crash/restart
        async with session_scope() as db:
            await db.execute(
                update(ProcessingJob)
                .where(ProcessingJob.status == "running")
                .values(status="queued", current_stage="recovering", stage_message="Recovering job after restart")
            )
            queued = (
                await db.scalars(
                    select(ProcessingJob.id)
                    .where(ProcessingJob.status == "queued")
                    .order_by(ProcessingJob.created_at.asc())
                )
            ).all()
        for jid in queued:
            await self.enqueue(jid)
        self._task = asyncio.create_task(self._worker_loop())

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def enqueue(self, job_id: str) -> None:
        settings = get_settings()
        if settings.av_queue_backend == "celery":
            from av_backend.workers.celery_app import process_job_task

            process_job_task.delay(job_id)
            return
        if job_id not in self._active_jobs:
            await self._queue.put(job_id)

    async def _worker_loop(self) -> None:
        settings = get_settings()
        sem = asyncio.Semaphore(settings.av_max_concurrent_renders)
        while not self._stop_event.is_set():
            try:
                job_id = await asyncio.wait_for(self._queue.get(), timeout=1.0)
            except asyncio.TimeoutError:
                continue

            async def _run(jid: str) -> None:
                async with sem:
                    self._active_jobs.add(jid)
                    try:
                        await execute_job_by_id(jid)
                    finally:
                        self._active_jobs.discard(jid)
                        self._queue.task_done()

            asyncio.create_task(_run(job_id))


job_coordinator = DurableJobCoordinator()
