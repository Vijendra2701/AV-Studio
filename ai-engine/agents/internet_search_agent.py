"""Autonomous Internet Search Agent coordinating permitted media discovery."""

from __future__ import annotations

from pathlib import Path
from typing import Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from av_backend.providers.base_provider import BaseMediaProvider
from av_backend.services.music_search import SelectedMusicTrack, find_or_acquire_music
from av_backend.services.sound_search import SelectedSoundEffect, find_or_acquire_sound_effect
from av_backend.services.storage_service import StorageService
from av_backend.services.visual_search import SelectedVisualAsset, find_or_acquire_visual


class InternetSearchAgent:
    """Fetches licence-verified music, sound effects, and visual B-roll assets on demand."""

    async def acquire_music(
        self,
        db: AsyncSession,
        storage: StorageService,
        *,
        user_id: str,
        project_id: str,
        work_dir: Path,
        mood: str,
        search_query: str | None,
        specific_song_name: str | None,
        duration_seconds: float,
        strict_cc0_only: bool = True,
        allow_internet: bool = True,
        providers: Sequence[BaseMediaProvider] | None = None,
    ) -> SelectedMusicTrack:
        return await find_or_acquire_music(
            db,
            storage,
            user_id=user_id,
            project_id=project_id,
            work_dir=work_dir,
            mood=mood,
            search_query=search_query,
            specific_song_name=specific_song_name,
            duration_seconds=duration_seconds,
            strict_cc0_only=strict_cc0_only,
            allow_internet=allow_internet,
            providers=providers,
        )

    async def acquire_sound_effect(
        self,
        db: AsyncSession,
        storage: StorageService,
        *,
        user_id: str,
        project_id: str,
        work_dir: Path,
        query: str,
        duration_seconds: float,
        strict_cc0_only: bool = True,
        allow_internet: bool = True,
        providers: Sequence[BaseMediaProvider] | None = None,
    ) -> SelectedSoundEffect:
        return await find_or_acquire_sound_effect(
            db,
            storage,
            user_id=user_id,
            project_id=project_id,
            work_dir=work_dir,
            query=query,
            duration_seconds=duration_seconds,
            strict_cc0_only=strict_cc0_only,
            allow_internet=allow_internet,
            providers=providers,
        )

    async def acquire_visual(
        self,
        db: AsyncSession,
        storage: StorageService,
        *,
        user_id: str,
        project_id: str,
        work_dir: Path,
        keyword: str,
        prefer_video: bool = False,
        strict_cc0_only: bool = True,
        allow_internet: bool = True,
        providers: Sequence[BaseMediaProvider] | None = None,
    ) -> SelectedVisualAsset:
        return await find_or_acquire_visual(
            db,
            storage,
            user_id=user_id,
            project_id=project_id,
            work_dir=work_dir,
            keyword=keyword,
            prefer_video=prefer_video,
            strict_cc0_only=strict_cc0_only,
            allow_internet=allow_internet,
            providers=providers,
        )
