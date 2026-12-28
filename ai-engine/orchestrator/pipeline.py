"""Central Autonomous AI Orchestration Pipeline connecting all 9 agents + video/audio engines."""

from __future__ import annotations

import logging
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from av_ai.agents.command_understanding import CommandUnderstandingAgent
from av_ai.agents.creative_director import direct_creative_plan
from av_ai.agents.editing_planner import build_editing_plan
from av_ai.agents.memory_agent import get_active_user_preferences
from av_ai.agents.self_correction import apply_qa_self_correction
from av_ai.validation.plan_validator import validate_editing_plan
from av_audio.analysis.audio_analyzer import analyze_audio_stream, transcribe_audio_if_available
from av_audio.enhancement.audio_enhancer import build_voice_audio_filter_chain
from av_audio.music.procedural_bgm import synthesize_authorized_bgm_wav
from av_backend.config import get_settings
from av_backend.database.models import (
    BrandProfile,
    EditingOperation,
    EditingPlan,
    ProcessingJob,
    Project,
    ProjectConversation,
    ProjectVersion,
    ReferenceStyleProfile,
    SourceMedia,
    new_uuid,
)
from av_backend.schemas.editing_plan import BackgroundMusicOperation, EditingPlanSchema, GenerateSubtitlesOperation
from av_backend.services.storage_service import StorageService
from av_video.analysis.inspector import extract_thumbnail
from av_video.analysis.video_analyzer import analyze_video_content
from av_video.quality_checks.qa_inspector import inspect_rendered_video
from av_video.rendering.renderer import execute_editing_plan
from av_video.subtitles.subtitle_builder import SubtitleSegment, SubtitleWord

logger = logging.getLogger(__name__)


async def _update_job(
    db: AsyncSession,
    job: ProcessingJob,
    stage: str,
    progress: float | None,
    message: str,
    status: str = "running",
) -> None:
    job.status = status
    job.current_stage = stage
    job.progress_percent = progress
    job.stage_message = message
    job.updated_at = datetime.now(timezone.utc)
    await db.commit()


async def run_autonomous_edit_job(db: AsyncSession, job: ProcessingJob) -> None:
    """
    Execute complete autonomous AI editing workflow for a ProcessingJob:
    Analyze Media -> Understand Command -> Creative Plan -> Validate -> Render -> QA -> Self-Correct -> Version.
    """
    settings = get_settings()
    storage = StorageService()
    payload = job.payload_json or {}
    project_id = job.project_id
    user_id = job.user_id

    project = await db.scalar(select(Project).where(Project.id == project_id, Project.user_id == user_id))
    if not project:
        raise ValueError("Project not found or unauthorized.")

    project.status = "processing"
    job.started_at = job.started_at or datetime.now(timezone.utc)
    await _update_job(db, job, "analyzing_media", 10.0, "Analyzing uploaded video and audio tracks")

    media_rows = (
        await db.scalars(
            select(SourceMedia)
            .where(SourceMedia.project_id == project.id, SourceMedia.user_id == user_id)
            .order_by(SourceMedia.created_at.asc())
        )
    ).all()
    if not media_rows:
        raise ValueError("Project has no uploaded media files to edit.")

    work_dir = storage.resolve_key(f"users/{user_id}/work/{job.id}")
    work_dir.mkdir(parents=True, exist_ok=True)

    try:
        # 1. Media Analysis (cached per SourceMedia so revisions skip re-analysis!)
        media_dicts: list[dict[str, Any]] = []
        source_paths: dict[str, tuple[Path, str, dict[str, Any]]] = {}
        owned_durations: dict[str, float] = {}
        transcript_segments: list[SubtitleSegment] = []

        for m in media_rows:
            if m.media_type == "reference_video":
                continue
            src_path = storage.resolve_key(m.storage_key)
            if not src_path.is_file():
                raise FileNotFoundError(f"Source file missing: {m.original_filename}")

            if m.analysis_status != "completed" or not m.analysis_json:
                analysis: dict[str, Any] = {}
                if m.media_type == "video":
                    analysis = analyze_video_content(
                        src_path, ffmpeg_bin=settings.ffmpeg_path, ffprobe_bin=settings.ffprobe_path
                    )
                    audio_diag = analyze_audio_stream(
                        src_path, work_dir=work_dir, ffmpeg_bin=settings.ffmpeg_path, ffprobe_bin=settings.ffprobe_path
                    )
                    analysis["audio"] = audio_diag
                    segs, asr_lang, asr_note = transcribe_audio_if_available(
                        src_path,
                        work_dir=work_dir,
                        model_size=settings.av_asr_model,
                        device=settings.av_asr_device,
                        compute_type=settings.av_asr_compute_type,
                        ffmpeg_bin=settings.ffmpeg_path,
                    )
                    analysis["transcript"] = [
                        {"start": s.start, "end": s.end, "text": s.text, "language": s.language, "words": s.words}
                        for s in segs
                    ]
                    analysis["asr_language"] = asr_lang
                    if asr_note:
                        analysis["asr_note"] = asr_note
                elif m.media_type == "audio":
                    analysis = {"audio": analyze_audio_stream(src_path, work_dir, settings.ffmpeg_path, settings.ffprobe_path)}
                m.analysis_json = analysis
                m.analysis_status = "completed"
                await db.commit()

            for ts in m.analysis_json.get("transcript", []):
                words = [SubtitleWord(word=w["word"], start=w["start"], end=w["end"]) for w in ts.get("words", [])]
                transcript_segments.append(
                    SubtitleSegment(start=ts["start"], end=ts["end"], text=ts["text"], words=words or None)
                )

            source_paths[m.id] = (src_path, m.media_type, m.analysis_json)
            owned_durations[m.id] = float(m.duration_seconds or m.analysis_json.get("duration_seconds") or 0.0)
            media_dicts.append(
                {
                    "id": m.id,
                    "media_type": m.media_type,
                    "original_filename": m.original_filename,
                    "duration_seconds": m.duration_seconds,
                    "width": m.width,
                    "height": m.height,
                    "analysis_json": m.analysis_json,
                }
            )

        # 2. Command Understanding
        await _update_job(db, job, "understanding_instructions", 25.0, "Understanding editing instructions")
        instruction_text = str(payload.get("instruction", "Create an engaging video edit"))
        prior_plan_obj: EditingPlanSchema | None = None
        ancestor_plan_obj: EditingPlanSchema | None = None
        parent_version_id = project.active_version_id

        if project.active_version_id:
            active_ver = await db.scalar(select(ProjectVersion).where(ProjectVersion.id == project.active_version_id))
            if active_ver:
                active_plan_row = await db.scalar(select(EditingPlan).where(EditingPlan.id == active_ver.plan_id))
                if active_plan_row:
                    prior_plan_obj = EditingPlanSchema.model_validate(active_plan_row.plan_json)
                if active_ver.parent_version_id:
                    anc_ver = await db.scalar(select(ProjectVersion).where(ProjectVersion.id == active_ver.parent_version_id))
                    if anc_ver:
                        anc_plan_row = await db.scalar(select(EditingPlan).where(EditingPlan.id == anc_ver.plan_id))
                        if anc_plan_row:
                            ancestor_plan_obj = EditingPlanSchema.model_validate(anc_plan_row.plan_json)

        cmd_agent = CommandUnderstandingAgent()
        intent = await cmd_agent.parse(
            instruction=instruction_text,
            has_existing_plan=prior_plan_obj is not None and payload.get("force_fresh") is not True,
            explicit_platform=payload.get("target_platform") or project.target_platform,
            explicit_aspect_ratio=payload.get("aspect_ratio") or project.aspect_ratio,
        )

        if intent.use_cloud_track or (intent.music_action == "add" and not intent.track_name
                and not intent.fresh_instrumental and not any(m["media_type"] == "audio" for m in media_dicts)):
            from av_backend.services.cloud_music import find_track
            latest = await find_track(db, user_id)
            if latest:
                media_dicts.append({"id": latest.id, "media_type": "cloud_music", "analysis_json": {}})

        # Load Brand Kit, Reference Style & User Preferences
        brand_dict: dict[str, Any] | None = None
        bp_id = payload.get("brand_profile_id") or project.brand_profile_id
        if bp_id:
            bp = await db.scalar(select(BrandProfile).where(BrandProfile.id == bp_id, BrandProfile.user_id == user_id))
            if bp:
                brand_dict = {
                    "name": bp.name,
                    "tagline": bp.tagline,
                    "primary_color": bp.primary_color,
                    "secondary_color": bp.secondary_color,
                    "accent_color": bp.accent_color,
                    "font_family": bp.font_family,
                    "visual_style": bp.visual_style,
                    "logo_storage_key": bp.logo_storage_key,
                    "caption_style_json": bp.caption_style_json,
                    "music_preferences_json": bp.music_preferences_json,
                    "watermark_enabled": bp.watermark_enabled,
                    "watermark_position": bp.watermark_position,
                    "watermark_opacity": bp.watermark_opacity,
                }

        ref_dict: dict[str, Any] | None = None
        ref_id = payload.get("reference_style_id") or project.reference_style_id
        if ref_id:
            rp = await db.scalar(select(ReferenceStyleProfile).where(ReferenceStyleProfile.id == ref_id, ReferenceStyleProfile.user_id == user_id))
            if rp:
                ref_dict = rp.style_profile_json

        learned_prefs = await get_active_user_preferences(db, user_id)

        # 3. Creative Direction & Editing Plan Generation
        await _update_job(db, job, "creating_plan", 38.0, "Designing autonomous editing plan")
        direction = direct_creative_plan(
            intent=intent,
            media_analyses=[m["analysis_json"] for m in media_dicts],
            brand_profile=brand_dict,
            reference_style=ref_dict,
            learned_prefs=learned_prefs,
        )
        plan, change_summary = build_editing_plan(
            project_id=project.id,
            intent=intent,
            direction=direction,
            media_items=media_dicts,
            brand_profile=brand_dict,
            prior_plan=prior_plan_obj,
            ancestor_plan=ancestor_plan_obj,
        )

        ok, val_errors, plan = validate_editing_plan(plan, owned_durations)
        plan_row = EditingPlan(
            project_id=project.id,
            user_id=user_id,
            schema_version=plan.schema_version,
            instruction_text=instruction_text,
            parsed_intent_json=intent.to_dict(),
            plan_json=plan.model_dump(),
            validation_status="valid" if ok else "invalid",
            validation_errors_json=val_errors,
        )
        db.add(plan_row)
        await db.flush()
        for step_idx, op in enumerate(plan.operations):
            db.add(
                EditingOperation(
                    plan_id=plan_row.id,
                    step_index=step_idx,
                    operation_type=op.type,
                    source_media_id=getattr(op, "source_id", None),
                    parameters_json=op.model_dump(),
                    status="pending",
                )
            )
        await db.commit()
        if not ok:
            raise ValueError("Editing plan validation failed: " + "; ".join(val_errors))

        # 4. Generate required assets (authorized procedural BGM if requested without uploaded audio)
        await _update_job(db, job, "generating_assets", 46.0, "Preparing audio beds and graphics")
        music_file_path: Path | None = None
        for op in plan.operations:
            if isinstance(op, BackgroundMusicOperation):
                if op.source in {"uploaded_audio", "generated_music"}:
                    from av_backend.services.cloud_music import resolve_track
                    music_file_path = await resolve_track(db, user_id, storage, source_paths, op)
                else:
                    est_dur = plan.target_duration_seconds or sum(
                        (t.end_seconds - t.start_seconds) for t in plan.operations if t.type == "trim"
                    ) or 30.0
                    music_file_path = synthesize_authorized_bgm_wav(
                        work_dir / "authorized_bgm.wav",
                        mood=op.mood,
                        duration_seconds=max(10.0, est_dur + 2.0),
                    )
                break

        logo_file_path: Path | None = None
        if brand_dict and brand_dict.get("logo_storage_key"):
            cand_logo = storage.resolve_key(brand_dict["logo_storage_key"])
            if cand_logo.is_file():
                logo_file_path = cand_logo

        # If subtitles requested but ASR yielded no spoken lines, do NOT invent fake dialogue; keep note honest
        sub_ops = [op for op in plan.operations if isinstance(op, GenerateSubtitlesOperation)]
        sub_note = ""
        if sub_ops and not transcript_segments:
            sub_note = " Subtitles were requested, but no transcribable speech or ASR model was available."

        # 5. Execute Editing & Bounded QA Self-Correction Loop (max 3 attempts)
        version_id = new_uuid()
        output_rel_key, output_path = storage.make_output_path(user_id, "versions", version_id, f"render.{plan.export.format}")

        qa_result = None
        render_out = None
        current_plan = plan
        max_attempts = 3

        for attempt in range(1, max_attempts + 1):
            stage_label = "editing_video" if attempt == 1 else "self_correcting"
            await _update_job(
                db,
                job,
                stage_label,
                55.0 + (attempt - 1) * 10.0,
                f"Rendering edited video (pass {attempt}/{max_attempts})",
            )
            audio_filter = build_voice_audio_filter_chain(current_plan.voice_policy)
            attempt_work = work_dir / f"attempt_{attempt}"
            render_out = execute_editing_plan(
                plan=current_plan,
                source_paths=source_paths,
                work_dir=attempt_work,
                output_path=output_path,
                subtitle_segments=transcript_segments if sub_ops else None,
                music_file_path=music_file_path,
                logo_file_path=logo_file_path,
                audio_filter_chain=audio_filter,
                ffmpeg_bin=settings.ffmpeg_path,
                ffprobe_bin=settings.ffprobe_path,
            )

            await _update_job(db, job, "checking_quality", 86.0, "Running automated quality assurance checks")
            qa_result = inspect_rendered_video(
                output_path=output_path,
                plan=current_plan,
                ffmpeg_bin=settings.ffmpeg_path,
                ffprobe_bin=settings.ffprobe_path,
                expected_srt_path=render_out.srt_path,
            )
            if qa_result.passed:
                break

            if attempt < max_attempts:
                patched_plan, actions = apply_qa_self_correction(current_plan, qa_result)
                if not actions:
                    break
                current_plan = patched_plan
                change_summary += " Auto-corrected: " + "; ".join(actions)

        assert render_out is not None and qa_result is not None
        storage.sync_output_to_remote(output_rel_key)

        # Persist thumbnail & subtitles alongside version
        thumb_key: str | None = None
        try:
            thumb_rel, thumb_path = storage.make_output_path(user_id, "thumbnails", version_id, "preview.jpg")
            extract_thumbnail(output_path, thumb_path, at_seconds=min(0.5, render_out.duration_seconds * 0.25), ffmpeg_bin=settings.ffmpeg_path)
            storage.sync_output_to_remote(thumb_rel)
            thumb_key = thumb_rel
        except Exception as exc:
            logger.warning("Preview thumbnail skipped: %s", exc)

        srt_key: str | None = None
        vtt_key: str | None = None
        if render_out.srt_path and render_out.srt_path.is_file():
            srt_key, _, _ = storage.store_verified_file(render_out.srt_path, user_id, "subtitles", "subtitles.srt", version_id)
        if render_out.vtt_path and render_out.vtt_path.is_file():
            vtt_key, _, _ = storage.store_verified_file(render_out.vtt_path, user_id, "subtitles", "subtitles.vtt", version_id)

        max_ver_num = await db.scalar(
            select(func.coalesce(func.max(ProjectVersion.version_number), 0)).where(ProjectVersion.project_id == project.id)
        )
        ver_num = int(max_ver_num or 0) + 1
        out_sha = storage.compute_sha256(output_path)

        version = ProjectVersion(
            id=version_id,
            project_id=project.id,
            user_id=user_id,
            version_number=ver_num,
            plan_id=plan_row.id,
            output_storage_key=output_rel_key,
            output_mime_type=f"video/{current_plan.export.format}",
            output_size_bytes=output_path.stat().st_size,
            output_sha256=out_sha,
            duration_seconds=render_out.duration_seconds,
            width=render_out.width,
            height=render_out.height,
            fps=render_out.fps,
            has_audio=render_out.has_audio,
            original_voice_preserved=current_plan.voice_policy.preserve_original_voice and not current_plan.voice_policy.voice_modification_requested,
            qa_report_json={"passed": qa_result.passed, "issues": qa_result.issues, "metrics": qa_result.metrics},
            qa_passed=qa_result.passed,
            preview_thumbnail_key=thumb_key,
            subtitle_srt_key=srt_key,
            subtitle_vtt_key=vtt_key,
            parent_version_id=parent_version_id,
            change_summary=change_summary.strip(),
        )
        db.add(version)
        await db.flush()
        project.active_version_id = version.id
        project.status = "completed"

        assistant_msg = (
            f"Version {ver_num} is ready ({render_out.width}x{render_out.height}, "
            f"{render_out.duration_seconds:.1f}s). {change_summary}{sub_note}"
        )
        if not qa_result.passed:
            issue_txt = "; ".join(i["message"] for i in qa_result.issues)
            assistant_msg += f" QA warning: {issue_txt}"

        db.add(
            ProjectConversation(
                project_id=project.id,
                user_id=user_id,
                role="assistant",
                message_text=assistant_msg,
                input_mode="text",
                detected_language=intent.detected_language,
                plan_id=plan_row.id,
                version_id=version.id,
            )
        )

        job.result_json = {
            "version_id": version.id,
            "version_number": ver_num,
            "qa_passed": qa_result.passed,
            "duration_seconds": render_out.duration_seconds,
            "width": render_out.width,
            "height": render_out.height,
        }
        job.completed_at = datetime.now(timezone.utc)
        await _update_job(db, job, "completed", 100.0, "Completed final output", status="completed")
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
