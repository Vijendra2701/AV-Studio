"""Modular worker facade for verified external media downloading."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from av_backend.providers.base_provider import CandidateAsset
from av_backend.services.media_downloader import download_and_verify_candidate
from av_backend.services.storage_service import StorageService


async def execute_download_task(
    db: AsyncSession,
    storage: StorageService,
    candidate: CandidateAsset,
    *,
    user_id: str,
):
    return await download_and_verify_candidate(db, storage, candidate, user_id=user_id)
