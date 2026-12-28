"""Internet Search Engine service coordinating multi-provider queries & rate limits."""

from __future__ import annotations

import asyncio
import logging
from typing import Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from av_backend.config import get_settings
from av_backend.database.models import InternetSearchRequest
from av_backend.providers.archive_provider import ArchiveProvider
from av_backend.providers.base_provider import BaseMediaProvider, CandidateAsset
from av_backend.providers.freesound_provider import FreesoundProvider
from av_backend.providers.openverse_provider import OpenverseProvider
from av_backend.providers.pexels_provider import PexelsProvider
from av_backend.providers.pixabay_provider import PixabayProvider
from av_backend.providers.public_domain_provider import PublicDomainProvider
from av_backend.providers.wikimedia_provider import WikimediaProvider
from av_backend.security.rate_limit import SlidingWindowRateLimiter
from av_backend.services.media_license import LicenceVerificationResult, verify_candidate_licence

logger = logging.getLogger(__name__)

_search_limiter: SlidingWindowRateLimiter | None = None


def default_providers() -> list[BaseMediaProvider]:
    return [
        OpenverseProvider(),
        WikimediaProvider(),
        ArchiveProvider(),
        FreesoundProvider(),
        PublicDomainProvider(),
        PexelsProvider(),
        PixabayProvider(),
    ]


async def search_internet_media(
    db: AsyncSession,
    *,
    user_id: str,
    project_id: str | None,
    query: str,
    category: str,
    strict_cc0_only: bool = True,
    limit_per_provider: int = 6,
    providers: Sequence[BaseMediaProvider] | None = None,
) -> tuple[list[tuple[CandidateAsset, LicenceVerificationResult]], list[str]]:
    """
    Search approved internet providers safely, reject unverified licences immediately,
    and log structured search audit records.
    Returns (approved_pairs, rejection_reasons).
    """
    settings = get_settings()
    global _search_limiter
    if _search_limiter is None or _search_limiter.max_requests != settings.av_search_rate_limit_per_minute:
        _search_limiter = SlidingWindowRateLimiter(max_requests=settings.av_search_rate_limit_per_minute, window_seconds=60)
    _search_limiter.check(f"search:{user_id}")

    clean_query = " ".join((query or "").split())[:240]
    active_providers = [p for p in (providers or default_providers()) if p.supports(category)]
    queried_names = [p.name for p in active_providers]

    tasks = [
        p.search(clean_query, category, strict_cc0=strict_cc0_only, limit=limit_per_provider)
        for p in active_providers
    ]
    raw_outcomes = await asyncio.gather(*tasks, return_exceptions=True)

    approved: list[tuple[CandidateAsset, LicenceVerificationResult]] = []
    rejection_reasons: list[str] = []
    seen_keys: set[tuple[str, str]] = set()
    errors: list[str] = []

    for prov, outcome in zip(active_providers, raw_outcomes):
        if isinstance(outcome, Exception):
            logger.warning("Provider '%s' search error: %s", prov.name, outcome)
            errors.append(f"{prov.name}: {outcome}")
            continue
        for cand in outcome:
            key = (cand.provider_name, cand.external_id)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            ver = verify_candidate_licence(cand, strict_cc0_only=strict_cc0_only)
            if ver.approved:
                approved.append((cand, ver))
            else:
                rejection_reasons.append(f"{cand.title}: {ver.reason}")

    req_log = InternetSearchRequest(
        user_id=user_id,
        project_id=project_id,
        query_text=clean_query,
        media_category=category,
        providers_queried_json=queried_names,
        strict_cc0_only=strict_cc0_only,
        status="completed" if approved or not errors else "degraded",
        results_count=len(approved),
        error_message="; ".join(errors)[:500] if errors else None,
    )
    db.add(req_log)
    await db.flush()
    return approved, rejection_reasons
