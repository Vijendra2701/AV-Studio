"""Resumable chunked & direct media upload, probing, signed streaming, and deletion routes."""

from __future__ import annotations

import shutil
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from av_backend.api.deps import check_general_rate_limit, stream_file_with_range
from av_backend.authentication.service import bearer_scheme, get_current_user, resolve_media_user_id
from av_backend.config import get_settings
from av_backend.database.models import Project, SourceMedia, UploadSession, User, new_uuid
from av_backend.database.session import get_db
from av_backend.schemas.api_models import InitUploadRequest, SourceMediaResponse, UploadSessionResponse
from av_backend.security.signing import build_signed_media_url
from av_backend.security.validation import sanitize_filename, validate_uploaded_media_file
from av_backend.services.storage_service import StorageService
from av_video.analysis.inspector import extract_thumbnail, probe_media

router = APIRouter(prefix="/api/v1/media", tags=["Media"])


def _to_media_response(m: SourceMedia, base_url: str) -> SourceMediaResponse:
    signed = build_signed_media_url(base_url, f"/api/v1/media/stream/{m.id}", m.id, m.user_id)
    thumb = build_signed_media_url(base_url, f"/api/v1/media/thumbnail/{m.id}", m.id, m.user_id) if m.thumbnail_storage_key else None
    return SourceMediaResponse(
        id=m.id,
        project_id=m.project_id,
        media_type=m.media_type,
        original_filename=m.original_filename,
        mime_type=m.mime_type,
        file_size_bytes=m.file_size_bytes,
        sha256_checksum=m.sha256_checksum,
        duration_seconds=m.duration_seconds,
        width=m.width,
        height=m.height,
        fps=m.fps,
        has_audio=m.has_audio,
        analysis_status=m.analysis_status,
        analysis_summary={k: v for k, v in (m.analysis_json or {}).items() if k != "scenes"},
        signed_url=signed,
        thumbnail_url=thumb,
        created_at=m.created_at,
    )


async def _ingest_verified_file(
    db: AsyncSession,
    user: User,
    project_id: str | None,
    media_type: str,
    original_filename: str,
    temp_path: Path,
) -> SourceMedia:
    settings = get_settings()
    storage = StorageService()
    max_bytes = settings.av_max_upload_mb * 1024 * 1024

    try:
        detected_mime, size_bytes = validate_uploaded_media_file(temp_path, media_type, max_bytes)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if user.storage_used_bytes + size_bytes > user.storage_quota_bytes:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="User storage quota exceeded.")

    if project_id:
        proj = await db.scalar(select(Project).where(Project.id == project_id, Project.user_id == user.id))
        if not proj:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target project not found.")

    media_id = new_uuid()
    rel_key, sha256, stored_bytes = storage.store_verified_file(
        source_path=temp_path,
        user_id=user.id,
        category="sources",
        filename=original_filename,
        asset_id=media_id,
    )
    stored_path = storage.resolve_key(rel_key)

    # Probe metadata using FFprobe
    duration = None
    width = None
    height = None
    fps = None
    has_audio = False
    sample_rate = None
    channels = None
    codec_name = None
    raw_fmt = {}
    thumb_key = None

    try:
        probe = probe_media(stored_path, ffprobe_bin=settings.ffprobe_path)
        duration = probe.duration_seconds
        width = probe.width
        height = probe.height
        fps = probe.fps
        has_audio = probe.has_audio
        sample_rate = probe.sample_rate
        channels = probe.channels
        codec_name = probe.video_codec or probe.audio_codec
        raw_fmt = probe.raw_format
        if media_type in {"video", "reference_video", "image"}:
            t_rel, t_path = storage.make_output_path(user.id, "thumbnails", media_id, "source.jpg")
            extract_thumbnail(stored_path, t_path, at_seconds=min(0.5, (duration or 1.0) * 0.25), ffmpeg_bin=settings.ffmpeg_path)
            thumb_key = t_rel
    except Exception:
        # Image/audio fallback or partial probe
        if media_type == "image":
            from PIL import Image

            with Image.open(stored_path) as im:
                width, height = im.size

    media = SourceMedia(
        id=media_id,
        user_id=user.id,
        project_id=project_id,
        media_type=media_type,
        original_filename=sanitize_filename(original_filename),
        mime_type=detected_mime,
        file_size_bytes=stored_bytes,
        sha256_checksum=sha256,
        storage_key=rel_key,
        thumbnail_storage_key=thumb_key,
        duration_seconds=duration,
        width=width,
        height=height,
        fps=fps,
        has_audio=has_audio,
        sample_rate=sample_rate,
        channels=channels,
        codec_name=codec_name,
        metadata_json=raw_fmt,
        is_immutable=True,
    )
    db.add(media)
    user.storage_used_bytes += stored_bytes
    await db.commit()
    await db.refresh(media)
    return media


@router.post("/upload/init", response_model=UploadSessionResponse)
async def init_chunked_upload(
    payload: InitUploadRequest,
    _: None = Depends(check_general_rate_limit),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UploadSessionResponse:
    settings = get_settings()
    if payload.total_size_bytes > settings.av_max_upload_mb * 1024 * 1024:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="File exceeds max upload limit.")
    if user.storage_used_bytes + payload.total_size_bytes > user.storage_quota_bytes:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="Storage quota exceeded.")

    storage = StorageService()
    upload_id = new_uuid()
    temp_path = storage.create_temp_upload_path(user.id, upload_id, payload.filename)
    session = UploadSession(
        id=upload_id,
        user_id=user.id,
        project_id=payload.project_id,
        media_type=payload.media_type,
        filename=sanitize_filename(payload.filename),
        mime_type=payload.mime_type,
        total_size_bytes=payload.total_size_bytes,
        chunk_size_bytes=payload.chunk_size_bytes,
        expected_sha256=payload.expected_sha256,
        temp_path=str(temp_path),
    )
    db.add(session)
    await db.commit()
    return UploadSessionResponse(
        upload_id=session.id,
        status=session.status,
        received_bytes=0,
        total_size_bytes=session.total_size_bytes,
        received_chunks=[],
    )


@router.get("/upload/{upload_id}", response_model=UploadSessionResponse)
async def get_upload_status(
    upload_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UploadSessionResponse:
    session = await db.scalar(select(UploadSession).where(UploadSession.id == upload_id, UploadSession.user_id == user.id))
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Upload session not found.")
    return UploadSessionResponse(
        upload_id=session.id,
        status=session.status,
        received_bytes=session.received_bytes,
        total_size_bytes=session.total_size_bytes,
        received_chunks=list(session.received_chunks_json or []),
    )


@router.put("/upload/{upload_id}/chunk", response_model=UploadSessionResponse)
async def upload_chunk(
    upload_id: str,
    chunk_index: int = Query(ge=0),
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UploadSessionResponse:
    session = await db.scalar(select(UploadSession).where(UploadSession.id == upload_id, UploadSession.user_id == user.id))
    if not session or session.status != "active":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Active upload session not found.")

    temp_path = Path(session.temp_path)
    temp_path.parent.mkdir(parents=True, exist_ok=True)
    data = await file.read()
    offset = chunk_index * session.chunk_size_bytes
    mode = "r+b" if temp_path.exists() else "wb"
    with temp_path.open(mode) as fh:
        fh.seek(offset)
        fh.write(data)

    chunks = set(session.received_chunks_json or [])
    if chunk_index not in chunks:
        chunks.add(chunk_index)
        session.received_bytes += len(data)
    session.received_chunks_json = sorted(chunks)
    await db.commit()
    return UploadSessionResponse(
        upload_id=session.id,
        status=session.status,
        received_bytes=session.received_bytes,
        total_size_bytes=session.total_size_bytes,
        received_chunks=session.received_chunks_json,
    )


@router.post("/upload/{upload_id}/complete", response_model=SourceMediaResponse)
async def complete_chunked_upload(
    upload_id: str,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SourceMediaResponse:
    session = await db.scalar(select(UploadSession).where(UploadSession.id == upload_id, UploadSession.user_id == user.id))
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Upload session not found.")

    temp_path = Path(session.temp_path)
    if not temp_path.is_file():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded temporary data missing.")

    storage = StorageService()
    if session.expected_sha256:
        actual = storage.compute_sha256(temp_path)
        if actual.lower() != session.expected_sha256.lower():
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Checksum mismatch after chunk assembly.")

    try:
        media = await _ingest_verified_file(
            db=db,
            user=user,
            project_id=session.project_id,
            media_type=session.media_type,
            original_filename=session.filename,
            temp_path=temp_path,
        )
        session.status = "completed"
        await db.commit()
    finally:
        shutil.rmtree(temp_path.parent, ignore_errors=True)

    return _to_media_response(media, str(request.base_url))


@router.post("/upload/direct", response_model=SourceMediaResponse, status_code=status.HTTP_201_CREATED)
async def direct_upload(
    request: Request,
    media_type: str = Form(...),
    project_id: str | None = Form(default=None),
    file: UploadFile = File(...),
    _: None = Depends(check_general_rate_limit),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SourceMediaResponse:
    storage = StorageService()
    temp_id = new_uuid()
    filename = sanitize_filename(file.filename or "upload.bin")
    temp_path = storage.create_temp_upload_path(user.id, temp_id, filename)
    try:
        with temp_path.open("wb") as out:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
        media = await _ingest_verified_file(
            db=db,
            user=user,
            project_id=project_id,
            media_type=media_type,
            original_filename=filename,
            temp_path=temp_path,
        )
    finally:
        shutil.rmtree(temp_path.parent, ignore_errors=True)

    return _to_media_response(media, str(request.base_url))


@router.get("/project/{project_id}", response_model=list[SourceMediaResponse])
async def list_project_media(
    project_id: str,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[SourceMediaResponse]:
    rows = (
        await db.scalars(
            select(SourceMedia).where(SourceMedia.project_id == project_id, SourceMedia.user_id == user.id)
        )
    ).all()
    base = str(request.base_url)
    return [_to_media_response(m, base) for m in rows]


@router.get("/stream/{media_id}")
async def stream_source_media(
    media_id: str,
    request: Request,
    uid: str | None = Query(default=None),
    exp: int | None = Query(default=None),
    sig: str | None = Query(default=None),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
):
    """Stream source media using either Bearer auth OR valid expiring HMAC signed query params."""
    user_id = await resolve_media_user_id(media_id, request, uid, exp, sig, credentials, db)

    media = await db.scalar(select(SourceMedia).where(SourceMedia.id == media_id, SourceMedia.user_id == user_id))
    if not media:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media not found.")

    path = StorageService().resolve_key(media.storage_key)
    return stream_file_with_range(request, path, media.mime_type, media.original_filename)


@router.get("/thumbnail/{media_id}")
async def get_media_thumbnail(
    media_id: str,
    request: Request,
    uid: str | None = Query(default=None),
    exp: int | None = Query(default=None),
    sig: str | None = Query(default=None),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
):
    user_id = await resolve_media_user_id(media_id, request, uid, exp, sig, credentials, db)

    media = await db.scalar(select(SourceMedia).where(SourceMedia.id == media_id, SourceMedia.user_id == user_id))
    if not media or not media.thumbnail_storage_key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Thumbnail not found.")
    path = StorageService().resolve_key(media.thumbnail_storage_key)
    return stream_file_with_range(request, path, "image/jpeg")


@router.delete("/{media_id}")
async def delete_source_media(
    media_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    media = await db.scalar(select(SourceMedia).where(SourceMedia.id == media_id, SourceMedia.user_id == user.id))
    if not media:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media not found.")
    storage = StorageService()
    storage.delete_key(media.storage_key)
    storage.delete_key(media.thumbnail_storage_key)
    storage.delete_key(media.proxy_storage_key)
    user.storage_used_bytes = max(0, user.storage_used_bytes - media.file_size_bytes)
    await db.delete(media)
    await db.commit()
    return {"deleted": True}
