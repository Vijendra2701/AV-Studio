"""Optional Pexels API v1 stock visual provider adapter (gated on AV_PEXELS_API_KEY, visuals only)."""

from __future__ import annotations

import httpx

from av_backend.config import get_settings
from av_backend.providers.base_provider import BaseMediaProvider, CandidateAsset
from av_backend.security.url_validator import validate_external_media_url


class PexelsProvider(BaseMediaProvider):
    name = "pexels"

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
        # Pexels License is not CC0/Public Domain, so strict CC0 mode disables Pexels
        if strict_cc0 or not self.supports(category):
            return []
        api_key = get_settings().av_pexels_api_key.strip()
        if not api_key:
            return []

        is_vid = category in {"video", "broll"}
        endpoint = "https://api.pexels.com/videos/search" if is_vid else "https://api.pexels.com/v1/search"
        validate_external_media_url(endpoint, require_api_host=True, resolve_dns=False)

        async with httpx.AsyncClient(timeout=12.0, headers={"Authorization": api_key}) as client:
            resp = await client.get(endpoint, params={"query": query, "per_page": min(limit, 10)})
            if resp.status_code in {401, 403, 429}:
                return []
            resp.raise_for_status()
            data = resp.json()

        out: list[CandidateAsset] = []
        if is_vid:
            for item in data.get("videos", []):
                files = [f for f in item.get("video_files", []) if (f.get("width") or 0) <= 1920]
                if not files:
                    continue
                files.sort(key=lambda f: f.get("width") or 0, reverse=True)
                dl_url = str(files[0].get("link") or "")
                try:
                    validate_external_media_url(dl_url, resolve_dns=False)
                except ValueError:
                    continue
                out.append(
                    CandidateAsset(
                        provider_name="pexels",
                        external_id=str(item.get("id")),
                        title=f"{query} stock video",
                        media_type="video",
                        creator=str((item.get("user") or {}).get("name") or "Pexels Creator"),
                        source_url=str(item.get("url") or "https://www.pexels.com/license/"),
                        download_url=dl_url,
                        mime_type="video/mp4",
                        licence_name="Pexels License",
                        licence_url="https://www.pexels.com/license/",
                        duration_seconds=item.get("duration"),
                        width=files[0].get("width"),
                        height=files[0].get("height"),
                    ).sanitize_fields()
                )
        else:
            for item in data.get("photos", []):
                dl_url = str((item.get("src") or {}).get("large") or "")
                try:
                    validate_external_media_url(dl_url, resolve_dns=False)
                except ValueError:
                    continue
                out.append(
                    CandidateAsset(
                        provider_name="pexels",
                        external_id=str(item.get("id")),
                        title=str(item.get("alt") or query),
                        media_type="image",
                        creator=str(item.get("photographer") or "Pexels Creator"),
                        source_url=str(item.get("url") or "https://www.pexels.com/license/"),
                        download_url=dl_url,
                        mime_type="image/jpeg",
                        licence_name="Pexels License",
                        licence_url="https://www.pexels.com/license/",
                        width=item.get("width"),
                        height=item.get("height"),
                    ).sanitize_fields()
                )
        return out
