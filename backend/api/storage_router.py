"""User-scoped Storage Management routes with live breakdown, dry-run previews, and safe category cleanup."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from av_backend.authentication.service import get_current_user
from av_backend.database.models import User
from av_backend.database.session import get_db
from av_backend.schemas.api_models import StorageCleanRequest
from av_backend.services.storage_accounting import clean_storage_category, summarize_user_storage
from av_backend.services.storage_service import StorageService

router = APIRouter(prefix="/api/v1/storage", tags=["Storage Management"])


@router.get("/summary")
async def get_storage_summary(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await summarize_user_storage(db, StorageService(), user, sync_user_column=True)


@router.post("/clean")
async def clean_storage(
    payload: StorageCleanRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await clean_storage_category(
            db,
            StorageService(),
            user,
            payload.category,
            dry_run=payload.dry_run,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
