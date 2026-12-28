"""High-level Internet Media Discovery coordinator: search -> verify -> rank -> download -> record licence."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from av_backend.database.models import ExternalMediaAsset, MediaLicenceRecord
from av_backend.providers.base_provider import BaseMediaProvider
from av_backend.services.internet_search import search_internet_media
from av_backend.services.media_downloader import download_and_verify_candidate
from av_backend.services.media_license import create_licence_record
from av_backend.services.media_ranking import rank_verified_candidates
from av_backend.services.storage_service import StorageService

logger = logging.getLogger(__name__)


@dataclass
class DiscoveredMediaResult:
    asset: ExternalMediaAsset
    file_path: Path
    licence_record: MediaLicenceRecord
    relevance_score: float
    rejected_notes: list[str]


async def discover_and_acquire_media(
    db: AsyncSession,
    storage: StorageService,
    *,
    user_id: str,
    project_id: str | None,
    query: str,
    category: str,
    strict_cc0_only: bool = True,
    target_duration_seconds: float | None = None,
    providers: Sequence[BaseMediaProvider] | None = None,
    resolve_dns: bool = True,
) -> tuple[DiscoveredMediaResult | None, list[str]]:
    """
    Execute complete autonomous media acquisition flow.
    Returns (DiscoveredMediaResult_or_None, rejection_notes).
    Never picks an unverified asset even if nothing matches.
    """
    approved_pairs, rejection_notes = await search_internet_media(
        db,
        user_id=user_id,
        project_id=project_id,
        query=query,
        category=category,
        strict_cc0_only=strict_cc0_only,
        providers=providers,
    )
    if not approved_pairs:
        return None, rejection_notes

    ranked = rank_verified_candidates(
        approved_pairs,
        query,
        target_duration_seconds=target_duration_seconds,
    )

    for cand, ver, score in ranked[:4]:
        try:
            asset_row, local_path = await download_and_verify_candidate(
                db,
                storage,
                cand,
                user_id=user_id,
                resolve_dns=resolve_dns,
            )
            lic_rec = await create_licence_record(
                db,
                user_id=user_id,
                project_id=project_id,
                external_asset_id=asset_row.id,
                asset_name=asset_row.title,
                creator=cand.creator,
                original_url=cand.source_url,
                download_source=cand.provider_name,
                verification=ver,
                file_checksum=asset_row.sha256_checksum,
            )
            return (
                DiscoveredMediaResult(
                    asset=asset_row,
                    file_path=local_path,
                    licence_record=lic_rec,
                    relevance_score=score,
                    rejected_notes=rejection_notes,
                ),
                rejection_notes,
            )
        except Exception as exc:
            logger.warning("Candidate '%s' (%s) download/verify skipped: %s", cand.title, cand.provider_name, exc)
            rejection_notes.append(f"{cand.title}: download validation failed ({exc})")
            continue

    return None, rejection_notes
