"""Openverse API v1 provider adapter (CC0 & Public Domain Mark audio and images, keyless free tier)."""

from __future__ import annotations

import logging
from typing import Any

import httpx

from av_backend.config import get_settings
from av_backend.providers.base_provider import BaseMediaProvider, CandidateAsset
from av_backend.security.url_validator import validate_external_media_url

logger = logging.getLogger(__name__)

OPENVERSE_BASE = "https://api.openverse.org/v1"
USER_AGENT = "AVStudio/1.0.4 (https://github.com/Vijendra2701/AV-Studio)"


class OpenverseProvider(BaseMediaProvider):
    name = "openverse"

    def supports(self, category: str) -> bool:
        return category in {"music", "sfx", "image", "meme"}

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

        endpoint = f"{OPENVERSE_BASE}/audio/" if category in {"music", "sfx"} else f"{OPENVERSE_BASE}/images/"
        validate_external_media_url(endpoint, require_api_host=True, resolve_dns=False)

        settings = get_settings()
        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        if settings.av_openverse_token:
            headers["Authorization"] = f"Bearer {settings.av_openverse_token}"

        params: dict[str, Any] = {
            "q": query,
            "page_size": max(1, min(limit, 20)),
            "license": "cc0,pdm" if strict_cc0 else "cc0,pdm,by,by-sa",
        }

        async with httpx.AsyncClient(timeout=12.0, headers=headers) as client:
            resp = await client.get(endpoint, params=params)
            if resp.status_code == 429:
                logger.warning("Openverse rate limit reached.")
                return []
            resp.raise_for_status()
            payload = resp.json()

        candidates: list[CandidateAsset] = []
        for item in payload.get("results", []):
            dl_url = str(item.get("url") or "").strip()
            src_url = str(item.get("foreign_landing_url") or dl_url).strip()
            if not dl_url:
                continue
            try:
                validate_external_media_url(dl_url, resolve_dns=False)
            except ValueError:
                continue

            lic_code = str(item.get("license") or "").strip().lower()
            lic_ver = str(item.get("license_version") or "").strip()
            lic_label = f"{lic_code} {lic_ver}".strip().upper() if lic_code else ""
            raw_dur = item.get("duration")
            dur_s = (float(raw_dur) / 1000.0) if isinstance(raw_dur, (int, float)) and raw_dur > 50 else (
                float(raw_dur) if isinstance(raw_dur, (int, float)) else None
            )
            tags = [t.get("name", "") if isinstance(t, dict) else str(t) for t in item.get("tags", [])]
            cand = CandidateAsset(
                provider_name="openverse",
                external_id=str(item.get("id") or dl_url),
                title=str(item.get("title") or query),
                media_type=category if category in {"music", "sfx"} else "image",
                creator=str(item.get("creator") or item.get("source") or "Openverse Contributor"),
                source_url=src_url,
                download_url=dl_url,
                mime_type=f"audio/{item.get('filetype')}" if item.get("filetype") and category in {"music", "sfx"} else None,
                licence_name=lic_label,
                licence_url=str(item.get("license_url") or ""),
                duration_seconds=dur_s,
                width=item.get("width"),
                height=item.get("height"),
                tags=tags,
                raw_metadata={"source": item.get("source"), "license": lic_code, "category": item.get("category")},
            ).sanitize_fields()
            candidates.append(cand)
        return candidates
