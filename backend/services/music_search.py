"""Mood & genre-aware internet music discovery + honest unavailable song handling (Section 6)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from av_audio.music.procedural_bgm import synthesize_authorized_bgm_wav
from av_backend.providers.base_provider import BaseMediaProvider
from av_backend.services.asset_manager import (
    get_locked_project_asset,
    lock_project_asset,
    register_internal_substitution_asset,
)
from av_backend.services.media_discovery import discover_and_acquire_media
from av_backend.services.storage_service import StorageService

logger = logging.getLogger(__name__)


class SpecificSongUnavailableError(ValueError):
    """Raised honestly when a requested specific/copyrighted/non-existent song cannot be verified."""

    def __init__(self, song_query: str, suggested_mood: str, detail: str) -> None:
        self.song_query = song_query
        self.suggested_mood = suggested_mood
        super().__init__(detail)


MOOD_SEARCH_QUERIES: dict[str, str] = {
    "romantic": "romantic piano acoustic instrumental cc0",
    "emotional": "emotional piano strings instrumental",
    "sad": "sad melancholy piano instrumental",
    "happy": "happy upbeat acoustic ukulele",
    "motivational": "motivational inspiring uplifting instrumental",
    "cinematic": "cinematic orchestral score instrumental",
    "comedy": "comedy playful pizzicato quirky",
    "suspense": "suspense tension dark ambient",
    "horror": "dark eerie horror ambience",
    "wedding": "wedding romantic strings piano",
    "travel": "travel chill acoustic indie",
    "luxury": "lounge luxury jazz ambient",
    "corporate": "corporate upbeat clean ambient",
    "devotional": "peaceful flute sitar meditation",
    "peaceful": "peaceful calm ambient nature piano",
    "meditation": "meditation calm drone flute",
    "gaming": "electronic synthwave energetic beat",
    "action": "action drums intense orchestral",
    "festival": "festive celebration upbeat percussion",
    "documentary": "documentary minimal ambient piano",
    "vlog": "lofi chill hiphop beat instrumental",
    "relaxing": "relaxing chill acoustic guitar piano",
    "ambient": "ambient atmospheric pad instrumental",
    "energetic": "energetic upbeat electronic beat",
}


@dataclass
class SelectedMusicTrack:
    file_path: Path
    source_kind: str  # internet_verified | internal_procedural_cc0 | locked_project_cache
    external_asset_id: str | None
    licence_record_id: str | None
    title: str
    creator: str
    licence_type: str
    substituted: bool
    note: str


async def find_or_acquire_music(
    db: AsyncSession,
    storage: StorageService,
    *,
    user_id: str,
    project_id: str,
    work_dir: Path,
    mood: str = "cinematic",
    search_query: str | None = None,
    specific_song_name: str | None = None,
    duration_seconds: float = 30.0,
    strict_cc0_only: bool = True,
    allow_internet: bool = True,
    reuse_locked_first: bool = True,
    providers: Sequence[BaseMediaProvider] | None = None,
    resolve_dns: bool = True,
) -> SelectedMusicTrack:
    """
    Resolve verified public-domain/CC0 music from internet providers, reuse project-locked track,
    reject unavailable specific commercial/non-existent songs honestly, or substitute original DSP audio
    ONLY for general mood requests when external search yields nothing.
    """
    if reuse_locked_first and not specific_song_name and not search_query:
        locked = await get_locked_project_asset(db, storage, user_id=user_id, project_id=project_id, role="bgm")
        if locked:
            asset, path, lic = locked
            return SelectedMusicTrack(
                file_path=path,
                source_kind="locked_project_cache",
                external_asset_id=asset.id,
                licence_record_id=lic.id if lic else None,
                title=asset.title,
                creator=(asset.metadata_json or {}).get("creator", "Verified Contributor"),
                licence_type=lic.licence_type if lic else "cc0",
                substituted=False,
                note="Reused locked soundtrack associated with this project.",
            )

    query_text = (specific_song_name or search_query or MOOD_SEARCH_QUERIES.get(mood, f"{mood} instrumental music")).strip()

    rejected_notes: list[str] = []
    if allow_internet:
        discovered, rejected_notes = await discover_and_acquire_media(
            db,
            storage,
            user_id=user_id,
            project_id=project_id,
            query=query_text,
            category="music",
            strict_cc0_only=strict_cc0_only,
            target_duration_seconds=duration_seconds,
            providers=providers,
            resolve_dns=resolve_dns,
        )
        if discovered:
            # For a specific requested track title, confirm actual lexical overlap so unrelated songs aren't disguised!
            if specific_song_name:
                spec_tokens = {w for w in specific_song_name.lower().split() if len(w) > 2}
                title_low = discovered.asset.title.lower()
                if spec_tokens and not any(tok in title_low for tok in spec_tokens):
                    discovered = None

            if discovered:
                await lock_project_asset(
                    db,
                    user_id=user_id,
                    project_id=project_id,
                    external_asset_id=discovered.asset.id,
                    licence_record_id=discovered.licence_record.id,
                    role="bgm",
                )
                return SelectedMusicTrack(
                    file_path=discovered.file_path,
                    source_kind="internet_verified",
                    external_asset_id=discovered.asset.id,
                    licence_record_id=discovered.licence_record.id,
                    title=discovered.asset.title,
                    creator=discovered.licence_record.creator,
                    licence_type=discovered.licence_record.licence_type,
                    substituted=False,
                    note=f"Downloaded verified {discovered.licence_record.licence_type.upper()} music from {discovered.asset.provider_name}.",
                )

    if specific_song_name:
        raise SpecificSongUnavailableError(
            specific_song_name,
            mood,
            (
                f"The requested specific track '{specific_song_name}' was not found with verified CC0 or "
                f"Public Domain rights (may be copyrighted commercial music or unavailable). "
                f"You can ask for an original {mood} instrumental instead, or upload your own licensed audio file."
            ),
        )

    # Mood-based procedural substitution when no verified internet music provider returned a usable asset
    synth_path = synthesize_authorized_bgm_wav(
        work_dir / f"procedural_{mood}.wav",
        mood=mood if mood in {"cinematic", "corporate", "ambient", "emotional", "energetic", "relaxing"} else "cinematic",
        duration_seconds=max(8.0, duration_seconds + 2.0),
    )
    sub_note = (
        f"No verified external {mood} track was available"
        + (f" ({rejected_notes[0]})" if rejected_notes else "")
        + "; substituted original procedural CC0 instrumental."
    )
    asset, stored_path, lic = await register_internal_substitution_asset(
        db,
        storage,
        user_id=user_id,
        project_id=project_id,
        role="bgm",
        title=f"AV Studio {mood.title()} Instrumental (CC0 Procedural)",
        media_type="music",
        file_path=synth_path,
        mime_type="audio/wav",
        note=sub_note,
    )
    return SelectedMusicTrack(
        file_path=stored_path,
        source_kind="internal_procedural_cc0",
        external_asset_id=asset.id,
        licence_record_id=lic.id,
        title=asset.title,
        creator=lic.creator,
        licence_type="internal_procedural_cc0",
        substituted=True,
        note=sub_note,
    )
