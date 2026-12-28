"""Secure, resumable, SSRF-checked internet media downloader with retry & signature validation."""

from __future__ import annotations

import asyncio
import hashlib
import logging
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from av_backend.config import get_settings
from av_backend.database.models import ExternalMediaAsset, new_uuid
from av_backend.providers.base_provider import CandidateAsset
from av_backend.security.download_validator import (
    validate_downloaded_file_signature,
    validate_response_headers,
)
from av_backend.security.media_validator import verify_downloaded_media_integrity
from av_backend.security.url_validator import validate_external_media_url
from av_backend.security.validation import sanitize_filename
from av_backend.services.media_cache import find_cached_asset, find_cached_by_sha256
from av_backend.services.storage_service import StorageService

logger = logging.getLogger(__name__)
USER_AGENT = "AVStudio/1.0.4 (https://github.com/Vijendra2701/AV-Studio)"

MIME_EXT_MAP = {
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/ogg": ".ogg",
    "application/ogg": ".ogg",
    "audio/flac": ".flac",
    "audio/aac": ".aac",
    "audio/mp4": ".m4a",
    "video/mp4": ".mp4",
    "video/webm": ".webm",
    "video/ogg": ".ogv",
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
}


def _expected_kind(media_type: str) -> str:
    if media_type in {"music", "sfx", "voice"}:
        return "audio"
    if media_type in {"video", "broll"}:
        return "video"
    return "image"


def _infer_filename(cand: CandidateAsset, content_type: str | None) -> str:
    url_path = Path(urlparse(cand.download_url).path).name
    safe = sanitize_filename(url_path or cand.title)
    if "." not in safe:
        ext = MIME_EXT_MAP.get((content_type or "").split(";")[0].strip().lower(), ".bin")
        safe = f"{safe}{ext}"
    return safe


async def _follow_safe_get_stream(
    client: httpx.AsyncClient,
    url: str,
    *,
    headers: dict[str, str],
    max_hops: int = 4,
    resolve_dns: bool = True,
):
    current = url
    for _ in range(max_hops):
        validate_external_media_url(current, resolve_dns=resolve_dns)
        req = client.build_request("GET", current, headers=headers)
        resp = await client.send(req, stream=True)
        if resp.status_code in {301, 302, 303, 307, 308}:
            loc = resp.headers.get("location")
            await resp.aclose()
            if not loc:
                raise ValueError("Redirect missing Location header.")
            current = urljoin(current, loc)
            continue
        return resp
    raise ValueError("Too many HTTP redirects while downloading external asset.")


async def download_and_verify_candidate(
    db: AsyncSession,
    storage: StorageService,
    candidate: CandidateAsset,
    *,
    user_id: str,
    resolve_dns: bool = True,
    max_retries: int = 3,
    transport: httpx.AsyncBaseTransport | None = None,
) -> tuple[ExternalMediaAsset, Path]:
    """
    Download a licence-verified external asset securely with:
    - Per-user cache hit reuse
    - SSRF URL/DNS & redirect hop validation
    - Resumable HTTP Range transfer when interrupted mid-download
    - Exponential backoff retries
    - Magic-byte, executable block, FFprobe/Pillow integrity verification, and SHA-256 deduplication
    """
    cached = await find_cached_asset(
        db,
        storage,
        user_id=user_id,
        provider_name=candidate.provider_name,
        external_id=candidate.external_id,
    )
    if cached:
        return cached

    settings = get_settings()
    max_bytes = settings.av_max_external_download_mb * 1024 * 1024
    kind = _expected_kind(candidate.media_type)
    asset_id = new_uuid()

    tmp_dir = storage.root / "tmp_ext_downloads" / user_id
    tmp_dir.mkdir(parents=True, exist_ok=True)
    part_path = tmp_dir / f"{asset_id}_{_infer_filename(candidate, candidate.mime_type)}.part"

    last_err: Exception | None = None
    content_type: str | None = candidate.mime_type

    for attempt in range(max_retries):
        try:
            existing_bytes = part_path.stat().st_size if part_path.is_file() else 0
            req_headers = {"User-Agent": USER_AGENT}
            if existing_bytes > 0:
                req_headers["Range"] = f"bytes={existing_bytes}-"

            async with httpx.AsyncClient(
                timeout=httpx.Timeout(connect=12.0, read=25.0, write=15.0, pool=15.0),
                transport=transport,
            ) as client:
                resp = await _follow_safe_get_stream(
                    client,
                    candidate.download_url,
                    headers=req_headers,
                    resolve_dns=resolve_dns,
                )
                try:
                    if resp.status_code == 416 and existing_bytes > 0:
                        # Already complete on disk
                        break
                    if resp.status_code not in {200, 206}:
                        resp.raise_for_status()

                    content_type = resp.headers.get("content-type") or content_type
                    declared_len = resp.headers.get("content-length")
                    remaining_len = int(declared_len) if declared_len and declared_len.isdigit() else None
                    total_expected = (existing_bytes + remaining_len) if (remaining_len is not None and resp.status_code == 206) else remaining_len
                    validate_response_headers(content_type, total_expected, max_bytes)

                    mode = "ab" if (resp.status_code == 206 and existing_bytes > 0) else "wb"
                    written = existing_bytes if mode == "ab" else 0
                    with part_path.open(mode) as fh:
                        async for chunk in resp.aiter_bytes():
                            if not chunk:
                                continue
                            written += len(chunk)
                            if written > max_bytes:
                                raise ValueError("Download exceeded max external asset byte limit.")
                            fh.write(chunk)
                            fh.flush()
                finally:
                    await resp.aclose()
            last_err = None
            break
        except ValueError:
            part_path.unlink(missing_ok=True)
            raise
        except Exception as exc:
            last_err = exc
            logger.warning("Download attempt %d failed for %s: %s", attempt + 1, candidate.download_url, exc)
            if attempt < max_retries - 1:
                await asyncio.sleep(0.4 * (2**attempt))

    if last_err is not None:
        part_path.unlink(missing_ok=True)
        raise RuntimeError(f"Failed downloading '{candidate.title}' after {max_retries} attempts: {last_err}") from last_err

    # Rename .part to clean final extension for FFprobe / Pillow signature detection
    clean_name = _infer_filename(candidate, content_type)
    staged_path = part_path.with_name(f"{asset_id}_{clean_name}")
    part_path.replace(staged_path)

    try:
        detected_mime, size_bytes = validate_downloaded_file_signature(staged_path, kind, max_bytes)
        media_info = verify_downloaded_media_integrity(staged_path, kind, detected_mime)
        digest = hashlib.sha256(staged_path.read_bytes()).hexdigest()

        dedup = await find_cached_by_sha256(db, storage, user_id=user_id, sha256_checksum=digest)
        if dedup:
            staged_path.unlink(missing_ok=True)
            return dedup

        rel_key, sha256, stored_size = storage.store_verified_file(
            source_path=staged_path,
            user_id=user_id,
            category="external_cache",
            filename=clean_name,
            asset_id=asset_id,
        )
        final_path = storage.resolve_key(rel_key)
    finally:
        staged_path.unlink(missing_ok=True)

    asset_row = ExternalMediaAsset(
        id=asset_id,
        user_id=user_id,
        provider_name=candidate.provider_name,
        external_id=candidate.external_id,
        title=candidate.title,
        media_type=candidate.media_type,
        mime_type=media_info.mime_type,
        source_url=candidate.source_url[:1024],
        download_url=candidate.download_url[:1024],
        storage_key=rel_key,
        sha256_checksum=sha256,
        file_size_bytes=stored_size,
        duration_seconds=media_info.duration_seconds or candidate.duration_seconds,
        width=media_info.width or candidate.width,
        height=media_info.height or candidate.height,
        download_status="verified",
        retry_count=0,
        metadata_json={"creator": candidate.creator, "tags": candidate.tags, "licence_name": candidate.licence_name},
    )
    db.add(asset_row)
    await db.flush()
    return asset_row, final_path
