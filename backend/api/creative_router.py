"""Brand Kits, Voice Profiles, AI Memory/Preferences, Reference Styles, AI Media Gen, and Voice Transcription."""

from __future__ import annotations

import shutil
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from av_ai.agents.memory_agent import reset_user_preferences
from av_ai.providers.media_gen_provider import (
    generate_image_asset,
    generate_music_asset,
    generate_video_asset,
    generate_voice_asset,
)
from av_audio.analysis.audio_analyzer import transcribe_audio_if_available
from av_backend.api.deps import check_general_rate_limit, stream_file_with_range
from av_backend.authentication.service import bearer_scheme, get_current_user, resolve_media_user_id
from av_backend.config import get_settings
from av_backend.database.models import (
    AIGeneratedAsset,
    BrandProfile,
    Feedback,
    ProcessingJob,
    ReferenceStyleProfile,
    SourceMedia,
    User,
    UserPreference,
    VoiceProfile,
    new_uuid,
)
from av_backend.database.session import get_db
from av_backend.schemas.api_models import (
    AIGeneratedAssetResponse,
    BrandProfileRequest,
    BrandProfileResponse,
    GenerateAssetRequest,
    PreferenceUpdateRequest,
    ProcessingJobResponse,
    VoiceProfileCreateRequest,
    VoiceProfileResponse,
)
from av_backend.security.signing import build_signed_media_url, verify_media_signature
from av_backend.security.validation import sanitize_filename, validate_uploaded_media_file
from av_backend.services.storage_service import StorageService
from av_backend.workers.job_runner import job_coordinator

router = APIRouter(prefix="/api/v1", tags=["Creative & Personalization"])


# ---------------- Brand Kits ----------------
@router.post("/brand-kits", response_model=BrandProfileResponse, status_code=status.HTTP_201_CREATED)
async def create_brand_kit(
    payload: BrandProfileRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> BrandProfileResponse:
    if payload.is_default:
        existing = (await db.scalars(select(BrandProfile).where(BrandProfile.user_id == user.id))).all()
        for row in existing:
            row.is_default = False

    bp = BrandProfile(user_id=user.id, **payload.model_dump())
    db.add(bp)
    await db.commit()
    await db.refresh(bp)
    return BrandProfileResponse(**payload.model_dump(), id=bp.id, logo_url=None, created_at=bp.created_at, updated_at=bp.updated_at)


@router.get("/brand-kits", response_model=list[BrandProfileResponse])
async def list_brand_kits(
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[BrandProfileResponse]:
    rows = (await db.scalars(select(BrandProfile).where(BrandProfile.user_id == user.id).order_by(BrandProfile.created_at.desc()))).all()
    base = str(request.base_url)
    return [
        BrandProfileResponse(
            id=b.id,
            name=b.name,
            tagline=b.tagline,
            website=b.website,
            contact_info=b.contact_info,
            primary_color=b.primary_color,
            secondary_color=b.secondary_color,
            accent_color=b.accent_color,
            font_family=b.font_family,
            visual_style=b.visual_style,
            watermark_enabled=b.watermark_enabled,
            watermark_position=b.watermark_position,
            watermark_opacity=b.watermark_opacity,
            is_default=b.is_default,
            logo_url=build_signed_media_url(base, f"/api/v1/brand-kits/{b.id}/logo", b.id, b.user_id) if b.logo_storage_key else None,
            created_at=b.created_at,
            updated_at=b.updated_at,
        )
        for b in rows
    ]


@router.post("/brand-kits/{brand_id}/logo")
async def upload_brand_logo(
    brand_id: str,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    bp = await db.scalar(select(BrandProfile).where(BrandProfile.id == brand_id, BrandProfile.user_id == user.id))
    if not bp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Brand profile not found.")
    storage = StorageService()
    temp_path = storage.create_temp_upload_path(user.id, new_uuid(), sanitize_filename(file.filename or "logo.png"))
    try:
        temp_path.write_bytes(await file.read())
        validate_uploaded_media_file(temp_path, "image", 20 * 1024 * 1024)
        rel_key, _, _ = storage.store_verified_file(temp_path, user.id, "brands", temp_path.name, bp.id)
        bp.logo_storage_key = rel_key
        await db.commit()
    finally:
        shutil.rmtree(temp_path.parent, ignore_errors=True)
    return {"uploaded": True, "brand_id": bp.id}


@router.get("/brand-kits/{brand_id}/logo")
async def get_brand_logo(
    brand_id: str,
    request: Request,
    uid: str | None = Query(default=None),
    exp: int | None = Query(default=None),
    sig: str | None = Query(default=None),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
):
    user_id = await resolve_media_user_id(brand_id, request, uid, exp, sig, credentials, db)
    bp = await db.scalar(select(BrandProfile).where(BrandProfile.id == brand_id, BrandProfile.user_id == user_id))
    if not bp or not bp.logo_storage_key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Logo not found.")
    return stream_file_with_range(request, StorageService().resolve_key(bp.logo_storage_key), "image/png")


@router.delete("/brand-kits/{brand_id}")
async def delete_brand_kit(
    brand_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    bp = await db.scalar(select(BrandProfile).where(BrandProfile.id == brand_id, BrandProfile.user_id == user.id))
    if not bp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Brand profile not found.")
    StorageService().delete_key(bp.logo_storage_key)
    await db.delete(bp)
    await db.commit()
    return {"deleted": True}


# ---------------- Voice Profiles (Authorized Cloning & Consistency) ----------------
@router.post("/voice-profiles", response_model=VoiceProfileResponse, status_code=status.HTTP_201_CREATED)
async def create_voice_profile(
    payload: VoiceProfileCreateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> VoiceProfileResponse:
    if not payload.consent_confirmed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit speaker consent confirmation is mandatory before creating a voice profile.",
        )
    vp = VoiceProfile(
        user_id=user.id,
        name=payload.name.strip(),
        language=payload.language,
        consent_confirmed=payload.consent_confirmed,
        consent_owner_name=payload.consent_owner_name.strip(),
        pitch_default_semitones=payload.pitch_default_semitones,
        speed_default=payload.speed_default,
    )
    db.add(vp)
    await db.commit()
    await db.refresh(vp)
    return VoiceProfileResponse(
        id=vp.id,
        name=vp.name,
        language=vp.language,
        provider_name=vp.provider_name,
        consent_confirmed=vp.consent_confirmed,
        consent_owner_name=vp.consent_owner_name,
        pitch_default_semitones=vp.pitch_default_semitones,
        speed_default=vp.speed_default,
        created_at=vp.created_at,
    )


@router.get("/voice-profiles", response_model=list[VoiceProfileResponse])
async def list_voice_profiles(
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[VoiceProfileResponse]:
    rows = (
        await db.scalars(
            select(VoiceProfile).where(VoiceProfile.user_id == user.id, VoiceProfile.is_deleted.is_(False))
        )
    ).all()
    base = str(request.base_url)
    return [
        VoiceProfileResponse(
            id=v.id,
            name=v.name,
            language=v.language,
            provider_name=v.provider_name,
            consent_confirmed=v.consent_confirmed,
            consent_owner_name=v.consent_owner_name,
            pitch_default_semitones=v.pitch_default_semitones,
            speed_default=v.speed_default,
            sample_url=build_signed_media_url(base, f"/api/v1/voice-profiles/{v.id}/sample", v.id, v.user_id) if v.sample_audio_key else None,
            created_at=v.created_at,
        )
        for v in rows
    ]


@router.post("/voice-profiles/{profile_id}/sample")
async def upload_voice_sample(
    profile_id: str,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    vp = await db.scalar(select(VoiceProfile).where(VoiceProfile.id == profile_id, VoiceProfile.user_id == user.id, VoiceProfile.is_deleted.is_(False)))
    if not vp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Voice profile not found.")
    storage = StorageService()
    temp_path = storage.create_temp_upload_path(user.id, new_uuid(), sanitize_filename(file.filename or "voice.wav"))
    try:
        temp_path.write_bytes(await file.read())
        validate_uploaded_media_file(temp_path, "audio", 50 * 1024 * 1024)
        rel_key, _, _ = storage.store_verified_file(temp_path, user.id, "voice_profiles", temp_path.name, vp.id)
        vp.sample_audio_key = rel_key
        vp.embedding_storage_key = rel_key
        await db.commit()
    finally:
        shutil.rmtree(temp_path.parent, ignore_errors=True)
    return {"uploaded": True, "profile_id": vp.id}


@router.get("/voice-profiles/{profile_id}/sample")
async def stream_voice_sample(
    profile_id: str,
    request: Request,
    uid: str | None = Query(default=None),
    exp: int | None = Query(default=None),
    sig: str | None = Query(default=None),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
):
    user_id = await resolve_media_user_id(profile_id, request, uid, exp, sig, credentials, db)
    vp = await db.scalar(select(VoiceProfile).where(VoiceProfile.id == profile_id, VoiceProfile.user_id == user_id, VoiceProfile.is_deleted.is_(False)))
    if not vp or not vp.sample_audio_key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Voice sample not found.")
    return stream_file_with_range(request, StorageService().resolve_key(vp.sample_audio_key), "audio/wav")


@router.delete("/voice-profiles/{profile_id}")
async def delete_voice_profile(
    profile_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    vp = await db.scalar(select(VoiceProfile).where(VoiceProfile.id == profile_id, VoiceProfile.user_id == user.id))
    if not vp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Voice profile not found.")
    storage = StorageService()
    storage.delete_key(vp.sample_audio_key)
    storage.delete_key(vp.embedding_storage_key)
    await db.delete(vp)
    await db.commit()
    return {"deleted": True}


# ---------------- AI Memory & Preferences ----------------
@router.get("/preferences")
async def list_preferences(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    rows = (await db.scalars(select(UserPreference).where(UserPreference.user_id == user.id))).all()
    return [
        {
            "id": p.id,
            "category": p.category,
            "key": p.key,
            "value": p.value_json.get("value") if isinstance(p.value_json, dict) else p.value_json,
            "source": p.source,
            "confidence": p.confidence,
            "is_enabled": p.is_enabled,
            "updated_at": p.updated_at,
        }
        for p in rows
    ]


@router.patch("/preferences/{pref_id}")
async def update_preference(
    pref_id: str,
    payload: PreferenceUpdateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    pref = await db.scalar(select(UserPreference).where(UserPreference.id == pref_id, UserPreference.user_id == user.id))
    if not pref:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Preference not found.")
    if payload.is_enabled is not None:
        pref.is_enabled = payload.is_enabled
    if payload.value_json is not None:
        pref.value_json = payload.value_json
        pref.source = "explicit"
    await db.commit()
    return {"updated": True}


@router.post("/preferences/reset")
async def reset_preferences(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await reset_user_preferences(db, user.id)
    await db.commit()
    return {"reset": True}


@router.post("/memory/clear")
async def clear_ai_memory(
    dry_run: bool = False,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Clear ALL learned AI preferences, reference editing style memory, and feedback signals."""
    pref_cnt = len((await db.scalars(select(UserPreference.id).where(UserPreference.user_id == user.id))).all())
    ref_cnt = len((await db.scalars(select(ReferenceStyleProfile.id).where(ReferenceStyleProfile.user_id == user.id))).all())
    fb_cnt = len((await db.scalars(select(Feedback.id).where(Feedback.user_id == user.id))).all())
    total_records = pref_cnt + ref_cnt + fb_cnt
    if dry_run:
        return {"dry_run": True, "cleared": False, "affected_records": total_records}
    await reset_user_preferences(db, user.id)
    await db.execute(delete(ReferenceStyleProfile).where(ReferenceStyleProfile.user_id == user.id))
    await db.execute(delete(Feedback).where(Feedback.user_id == user.id))
    await db.commit()
    return {"dry_run": False, "cleared": True, "affected_records": total_records}


# ---------------- Reference Video Style Analysis ----------------
@router.post("/references/analyze", response_model=ProcessingJobResponse, status_code=status.HTTP_202_ACCEPTED)
async def analyze_reference_video(
    media_id: str,
    name: str = "Custom Reference Style",
    project_id: str | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProcessingJobResponse:
    media = await db.scalar(select(SourceMedia).where(SourceMedia.id == media_id, SourceMedia.user_id == user.id))
    if not media:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reference video not found.")
    job = ProcessingJob(
        id=new_uuid(),
        user_id=user.id,
        project_id=project_id or media.project_id,
        job_type="analyze_reference",
        status="queued",
        current_stage="queued",
        progress_percent=5.0,
        stage_message="Queued for reference video style extraction",
        payload_json={"media_id": media.id, "name": name},
    )
    db.add(job)
    await db.commit()
    await db.refresh(job)
    await job_coordinator.enqueue(job.id)
    return ProcessingJobResponse(
        id=job.id,
        project_id=job.project_id,
        job_type=job.job_type,
        status=job.status,
        current_stage=job.current_stage,
        progress_percent=job.progress_percent,
        stage_message=job.stage_message,
        result_json=job.result_json,
        error_message=job.error_message,
        retry_count=job.retry_count,
        created_at=job.created_at,
        updated_at=job.updated_at,
        completed_at=job.completed_at,
    )


@router.get("/references")
async def list_reference_styles(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    rows = (
        await db.scalars(select(ReferenceStyleProfile).where(ReferenceStyleProfile.user_id == user.id).order_by(ReferenceStyleProfile.created_at.desc()))
    ).all()
    return [
        {"id": r.id, "name": r.name, "style_profile": r.style_profile_json, "created_at": r.created_at}
        for r in rows
    ]


# ---------------- AI Media Generation ----------------
@router.post("/generate", response_model=AIGeneratedAssetResponse)
async def generate_ai_asset(
    payload: GenerateAssetRequest,
    request: Request,
    _: None = Depends(check_general_rate_limit),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AIGeneratedAssetResponse:
    storage = StorageService()
    asset_id = new_uuid()
    temp_dir = storage.resolve_key(f"users/{user.id}/work/gen_{asset_id}")
    temp_dir.mkdir(parents=True, exist_ok=True)

    dims = {"9:16": (720, 1280), "16:9": (1280, 720), "1:1": (1024, 1024), "4:5": (896, 1120)}.get(payload.aspect_ratio, (1024, 1024))
    res = None
    try:
        if payload.asset_type == "image":
            res = await generate_image_asset(payload.prompt, temp_dir / "image.png", width=dims[0], height=dims[1], style=payload.style)
        elif payload.asset_type == "video":
            res = await generate_video_asset(payload.prompt, temp_dir / "video.mp4", duration_seconds=payload.duration_seconds or 5.0, width=dims[0], height=dims[1])
        elif payload.asset_type == "music":
            res = await generate_music_asset(payload.prompt, temp_dir / "music.wav", mood=payload.mood or "cinematic", duration_seconds=payload.duration_seconds or 20.0)
        else:
            emb_path = None
            if payload.voice_profile_id:
                vp = await db.scalar(select(VoiceProfile).where(VoiceProfile.id == payload.voice_profile_id, VoiceProfile.user_id == user.id, VoiceProfile.is_deleted.is_(False)))
                if not vp or not vp.consent_confirmed:
                    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Authorized voice profile with confirmed consent required.")
                if vp.embedding_storage_key:
                    emb_path = storage.resolve_key(vp.embedding_storage_key)
            res = await generate_voice_asset(payload.prompt, temp_dir / "voice.wav", language=payload.language, voice_profile_embedding_path=emb_path)

        rel_key = None
        size_bytes = 0
        if res.success and res.file_path and res.file_path.is_file():
            rel_key, _, size_bytes = storage.store_verified_file(
                res.file_path, user.id, "generated", res.file_path.name, asset_id
            )

        row = AIGeneratedAsset(
            id=asset_id,
            user_id=user.id,
            project_id=payload.project_id,
            asset_type=payload.asset_type,
            provider_name=res.provider_name,
            model_name=res.model_name,
            prompt_text=payload.prompt,
            parameters_json=payload.model_dump(),
            storage_key=rel_key,
            mime_type=res.mime_type,
            file_size_bytes=size_bytes,
            duration_seconds=res.duration_seconds,
            width=res.width,
            height=res.height,
            license_tag=res.license_tag,
            status="completed" if res.success else "unavailable",
            error_message=res.error_message,
        )
        db.add(row)
        await db.commit()
        await db.refresh(row)
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)

    base = str(request.base_url)
    return AIGeneratedAssetResponse(
        id=row.id,
        asset_type=row.asset_type,
        provider_name=row.provider_name,
        model_name=row.model_name,
        prompt_text=row.prompt_text,
        mime_type=row.mime_type,
        file_size_bytes=row.file_size_bytes,
        duration_seconds=row.duration_seconds,
        width=row.width,
        height=row.height,
        license_tag=row.license_tag,
        status=row.status,
        error_message=row.error_message,
        asset_url=build_signed_media_url(base, f"/api/v1/generate/assets/{row.id}/file", row.id, row.user_id) if row.storage_key else None,
        created_at=row.created_at,
    )


@router.get("/generate/assets", response_model=list[AIGeneratedAssetResponse])
async def list_generated_assets(
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[AIGeneratedAssetResponse]:
    rows = (
        await db.scalars(select(AIGeneratedAsset).where(AIGeneratedAsset.user_id == user.id).order_by(AIGeneratedAsset.created_at.desc()))
    ).all()
    base = str(request.base_url)
    return [
        AIGeneratedAssetResponse(
            id=r.id,
            asset_type=r.asset_type,
            provider_name=r.provider_name,
            model_name=r.model_name,
            prompt_text=r.prompt_text,
            mime_type=r.mime_type,
            file_size_bytes=r.file_size_bytes,
            duration_seconds=r.duration_seconds,
            width=r.width,
            height=r.height,
            license_tag=r.license_tag,
            status=r.status,
            error_message=r.error_message,
            asset_url=build_signed_media_url(base, f"/api/v1/generate/assets/{r.id}/file", r.id, r.user_id) if r.storage_key else None,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.get("/generate/assets/{asset_id}/file")
async def get_generated_asset_file(
    asset_id: str,
    request: Request,
    uid: str | None = Query(default=None),
    exp: int | None = Query(default=None),
    sig: str | None = Query(default=None),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
):
    user_id = await resolve_media_user_id(asset_id, request, uid, exp, sig, credentials, db)
    row = await db.scalar(select(AIGeneratedAsset).where(AIGeneratedAsset.id == asset_id, AIGeneratedAsset.user_id == user_id))
    if not row or not row.storage_key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Generated asset file not found.")
    return stream_file_with_range(request, StorageService().resolve_key(row.storage_key), row.mime_type or "application/octet-stream")


# ---------------- Voice Command Transcription ----------------
@router.post("/voice-commands/transcribe")
async def transcribe_voice_command(
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
) -> dict:
    settings = get_settings()
    storage = StorageService()
    temp_dir = storage.resolve_key(f"users/{user.id}/work/vc_{new_uuid()}")
    temp_dir.mkdir(parents=True, exist_ok=True)
    audio_path = temp_dir / sanitize_filename(file.filename or "command.wav")
    try:
        audio_path.write_bytes(await file.read())
        validate_uploaded_media_file(audio_path, "audio", 25 * 1024 * 1024)
        segs, lang, note = transcribe_audio_if_available(
            audio_path,
            work_dir=temp_dir,
            model_size=settings.av_asr_model,
            device=settings.av_asr_device,
            compute_type=settings.av_asr_compute_type,
            ffmpeg_bin=settings.ffmpeg_path,
        )
        if note and not segs:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=note)
        return {
            "transcript": " ".join(s.text for s in segs).strip(),
            "detected_language": lang,
            "segments": [{"start": s.start, "end": s.end, "text": s.text} for s in segs],
        }
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
