"""Optional Pixabay API adapter (gated on AV_PIXABAY_API_KEY, visual stock & 24h search cache)."""

from __future__ import annotations

import time
from typing import Any

import httpx

from av_backend.config import get_settings
from av_backend.providers.base_provider import BaseMediaProvider, CandidateAsset
from av_backend.security.url_validator import validate_external_media_url

_CACHE: dict[tuple[str, str], tuple[float, list[CandidateAsset]]] = {}
_CACHE_TTL_SECONDS = 24 * 3600  # Pixabay API guideline requires >=24h caching of search responses


class PixabayProvider(BaseMediaProvider):
    name = "pixabay"

    def supports(self, category: str) -> bool:
        return category in {"image", "video", "broll"}

    async def search(
        self,
        query: str,
        category: str,
        *,
        strict_cc0: bool = True,
        limit: int = 6,
    ) -> list[CandidateAsset]:
        if strict_cc0 or not self.supports(category):
            return []
        api_key = get_settings().av_pixabay_api_key.strip()
        if not api_key:
            return []

        key = (query.lower().strip(), category)
        now = time.time()
        cached = _CACHE.get(key)
        if cached and now - cached[0] < _CACHE_TTL_SECONDS:
            return cached[1][:limit]

        is_vid = category in {"video", "broll"}
        endpoint = "https://pixabay.com/api/videos/" if is_vid else "https://pixabay.com/api/"
        validate_external_media_url(endpoint, require_api_host=True, resolve_dns=False)

        params: dict[str, Any] = {"key": api_key, "q": query, "per_page": min(limit, 10), "safesearch": "true"}
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.get(endpoint, params=params)
            if resp.status_code in {401, 403, 429}:
                return []
            resp.raise_for_status()
            hits = resp.json().get("hits", [])

        out: list[CandidateAsset] = []
        for item in hits:
            if is_vid:
                vids = item.get("videos") or {}
                med = vids.get("medium") or vids.get("small") or {}
                dl_url = str(med.get("url") or "")
                w, h = med.get("width"), med.get("height")
                dur = item.get("duration")
                mime = "video/mp4"
                mtype = "video"
            else:
                dl_url = str(item.get("largeImageURL") or item.get("webformatURL") or "")
                w, h = item.get("imageWidth"), item.get("imageHeight")
                dur = None
                mime = "image/jpeg"
                mtype = "image"

            if not dl_url:
                continue
            try:
                validate_external_media_url(dl_url, resolve_dns=False)
            except ValueError:
                continue

            out.append(
                CandidateAsset(
                    provider_name="pixabay",
                    external_id=str(item.get("id")),
                    title=str(item.get("tags") or query),
                    media_type=mtype,
                    creator=str(item.get("user") or "Pixabay Contributor"),
                    source_url=str(item.get("pageURL") or "https://pixabay.com/service/license-summary/"),
                    download_url=dl_url,
                    mime_type=mime,
                    licence_name="Pixabay Content License",
                    licence_url="https://pixabay.com/service/license-summary/",
                    duration_seconds=dur,
                    width=w,
                    height=h,
                ).sanitize_fields()
            )
        _CACHE[key] = (now, out)
        return out[:limit]
