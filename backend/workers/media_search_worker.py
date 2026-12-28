"""Modular worker facade for background media search jobs."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from av_backend.services.internet_search import search_internet_media


async def execute_media_search_task(
    db: AsyncSession,
    *,
    user_id: str,
    project_id: str | None,
    query: str,
    category: str,
    strict_cc0_only: bool = True,
):
    return await search_internet_media(
        db,
        user_id=user_id,
        project_id=project_id,
        query=query,
        category=category,
        strict_cc0_only=strict_cc0_only,
    )
