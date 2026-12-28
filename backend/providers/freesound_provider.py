"""Freesound API v2 provider adapter restricted strictly to Creative Commons 0 (CC0) audio."""

from __future__ import annotations

import logging
from typing import Any

import httpx

from av_backend.config import get_settings
from av_backend.providers.base_provider import BaseMediaProvider, CandidateAsset
from av_backend.security.url_validator import validate_external_media_url

logger = logging.getLogger(__name__)

FREESOUND_SEARCH = "https://freesound.org/apiv2/search/text/"


class FreesoundProvider(BaseMediaProvider):
    name = "freesound_cc0"

    def supports(self, category: str) -> bool:
        return category in {"music", "sfx"}

    async def search(
        self,
        query: str,
        category: str,
        *,
        strict_cc0: bool = True,
        limit: int = 8,
    ) -> list[CandidateAsset]:
        if not self.supports(category):
            return []
        settings = get_settings()
        api_key = settings.av_freesound_api_key.strip()
        if not api_key:
            return []

        validate_external_media_url(FREESOUND_SEARCH, require_api_host=True, resolve_dns=False)
        params: dict[str, Any] = {
            "query": query,
            "filter": 'license:"Creative Commons 0"',
            "fields": "id,name,username,license,url,previews,duration,tags",
            "page_size": max(1, min(limit, 15)),
            "token": api_key,
        }

        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.get(FREESOUND_SEARCH, params=params)
            if resp.status_code in {401, 403, 429}:
                logger.warning("Freesound returned status %s.", resp.status_code)
                return []
            resp.raise_for_status()
            payload = resp.json()

        candidates: list[CandidateAsset] = []
        for item in payload.get("results", []):
            previews = item.get("previews") or {}
            dl_url = str(previews.get("preview-hq-mp3") or previews.get("preview-hq-ogg") or "").strip()
            if not dl_url:
                continue
            try:
                validate_external_media_url(dl_url, resolve_dns=False)
            except ValueError:
                continue

            lic_url = str(item.get("license") or "").strip()
            if "zero/1.0" not in lic_url.lower():
                continue

            candidates.append(
                CandidateAsset(
                    provider_name="freesound_cc0",
                    external_id=str(item.get("id")),
                    title=str(item.get("name") or query),
                    media_type=category,
                    creator=str(item.get("username") or "Freesound CC0 Author"),
                    source_url=str(item.get("url") or dl_url),
                    download_url=dl_url,
                    mime_type="audio/mpeg" if dl_url.endswith(".mp3") else "audio/ogg",
                    licence_name="CC0 1.0",
                    licence_url=lic_url,
                    duration_seconds=item.get("duration"),
                    tags=list(item.get("tags") or []),
                ).sanitize_fields()
            )
        return candidates
