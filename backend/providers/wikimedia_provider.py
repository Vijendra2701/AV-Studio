"""Wikimedia Commons Action API provider adapter (Public Domain & CC0 files)."""

from __future__ import annotations

import logging
import re
from typing import Any

import httpx

from av_backend.providers.base_provider import BaseMediaProvider, CandidateAsset
from av_backend.security.url_validator import validate_external_media_url

logger = logging.getLogger(__name__)

WIKIMEDIA_API = "https://commons.wikimedia.org/w/api.php"
USER_AGENT = "AVStudio/1.0.4 (https://github.com/Vijendra2701/AV-Studio)"
HTML_TAG_RE = re.compile(r"<[^>]+>")


def _strip_html(raw: str) -> str:
    return HTML_TAG_RE.sub("", raw or "").strip()


class WikimediaProvider(BaseMediaProvider):
    name = "wikimedia_commons"

    def supports(self, category: str) -> bool:
        return category in {"music", "sfx", "image", "video", "broll", "meme"}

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

        validate_external_media_url(WIKIMEDIA_API, require_api_host=True, resolve_dns=False)
        filetype_hint = {
            "music": "filetype:audio",
            "sfx": "filetype:audio",
            "image": "filetype:bitmap",
            "meme": "filetype:bitmap",
            "video": "filetype:video",
            "broll": "filetype:video",
        }.get(category, "")

        search_str = f"{query} {filetype_hint}".strip()
        params: dict[str, Any] = {
            "action": "query",
            "format": "json",
            "generator": "search",
            "gsrnamespace": "6",
            "gsrsearch": search_str,
            "gsrlimit": max(1, min(limit, 15)),
            "prop": "imageinfo",
            "iiprop": "url|mime|size|extmetadata|mediatype",
            "iiextmetadatafilter": "LicenseShortName|LicenseUrl|UsageTerms|Artist|Credit",
        }

        async with httpx.AsyncClient(timeout=12.0, headers={"User-Agent": USER_AGENT}) as client:
            resp = await client.get(WIKIMEDIA_API, params=params)
            if resp.status_code == 429:
                return []
            resp.raise_for_status()
            payload = resp.json()

        pages = (payload.get("query") or {}).get("pages") or {}
        candidates: list[CandidateAsset] = []
        for page_id, page in pages.items():
            infos = page.get("imageinfo") or []
            if not infos:
                continue
            info = infos[0]
            dl_url = str(info.get("url") or "").strip()
            src_url = str(info.get("descriptionurl") or dl_url).strip()
            mime = str(info.get("mime") or "").lower()
            size = int(info.get("size") or 0)
            if not dl_url or size > 35 * 1024 * 1024:
                continue
            try:
                validate_external_media_url(dl_url, resolve_dns=False)
            except ValueError:
                continue

            extmeta = info.get("extmetadata") or {}
            lic_short = _strip_html((extmeta.get("LicenseShortName") or {}).get("value", ""))
            lic_url = _strip_html((extmeta.get("LicenseUrl") or {}).get("value", ""))
            artist = _strip_html((extmeta.get("Artist") or {}).get("value", "")) or "Wikimedia Commons Contributor"
            title = str(page.get("title") or "").removeprefix("File:").strip() or query

            media_kind = "image"
            if mime.startswith("audio/") or mime == "application/ogg":
                media_kind = category if category in {"music", "sfx"} else "sfx"
            elif mime.startswith("video/"):
                media_kind = "video"

            candidates.append(
                CandidateAsset(
                    provider_name="wikimedia_commons",
                    external_id=str(page_id),
                    title=title,
                    media_type=media_kind,
                    creator=artist,
                    source_url=src_url,
                    download_url=dl_url,
                    mime_type=mime or None,
                    licence_name=lic_short,
                    licence_url=lic_url,
                    duration_seconds=info.get("duration"),
                    width=info.get("width"),
                    height=info.get("height"),
                    raw_metadata={"usage_terms": _strip_html((extmeta.get("UsageTerms") or {}).get("value", ""))},
                ).sanitize_fields()
            )
        return candidates
