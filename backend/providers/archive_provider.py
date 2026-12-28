"""Internet Archive Advanced Search + Metadata API provider adapter (CC0 & Public Domain)."""

from __future__ import annotations

import logging
from typing import Any

import httpx

from av_backend.providers.base_provider import BaseMediaProvider, CandidateAsset
from av_backend.security.url_validator import validate_external_media_url

logger = logging.getLogger(__name__)

ARCHIVE_SEARCH = "https://archive.org/advancedsearch.php"
ARCHIVE_META = "https://archive.org/metadata"
USER_AGENT = "AVStudio/1.0.4 (https://github.com/Vijendra2701/AV-Studio)"

ALLOWED_EXT_BY_KIND = {
    "music": (".mp3", ".ogg", ".wav", ".flac", ".m4a"),
    "sfx": (".mp3", ".ogg", ".wav", ".flac"),
    "video": (".mp4", ".webm", ".ogv"),
    "broll": (".mp4", ".webm", ".ogv"),
    "image": (".jpg", ".jpeg", ".png", ".webp"),
    "meme": (".jpg", ".jpeg", ".png", ".webp", ".gif"),
}


class ArchiveProvider(BaseMediaProvider):
    name = "internet_archive"

    def supports(self, category: str) -> bool:
        return category in ALLOWED_EXT_BY_KIND

    async def search(
        self,
        query: str,
        category: str,
        *,
        strict_cc0: bool = True,
        limit: int = 6,
    ) -> list[CandidateAsset]:
        if not self.supports(category):
            return []

        validate_external_media_url(ARCHIVE_SEARCH, require_api_host=True, resolve_dns=False)
        mediatype = {
            "music": "audio",
            "sfx": "audio",
            "video": "movies",
            "broll": "movies",
            "image": "image",
            "meme": "image",
        }[category]

        clean_q = " ".join(query.replace('"', "").split())
        if not clean_q:
            return []
        solr_q = (
            f'({clean_q}) AND mediatype:{mediatype} '
            'AND (licenseurl:*publicdomain* OR licenseurl:*zero/1.0*)'
        )
        params: dict[str, Any] = {
            "q": solr_q,
            "fl[]": ["identifier", "title", "creator", "licenseurl", "mediatype", "subject"],
            "rows": max(1, min(limit, 8)),
            "page": 1,
            "output": "json",
        }

        async with httpx.AsyncClient(timeout=12.0, headers={"User-Agent": USER_AGENT}) as client:
            resp = await client.get(ARCHIVE_SEARCH, params=params)
            if resp.status_code == 429:
                return []
            resp.raise_for_status()
            docs = ((resp.json().get("response") or {}).get("docs") or [])[:5]

            candidates: list[CandidateAsset] = []
            preferred_exts = ALLOWED_EXT_BY_KIND[category]
            for doc in docs:
                ident = str(doc.get("identifier") or "").strip()
                if not ident:
                    continue
                lic_url = str(doc.get("licenseurl") or "").strip()
                if isinstance(doc.get("licenseurl"), list) and doc["licenseurl"]:
                    lic_url = str(doc["licenseurl"][0])
                try:
                    meta_resp = await client.get(f"{ARCHIVE_META}/{ident}")
                    if meta_resp.status_code != 200:
                        continue
                    meta_json = meta_resp.json()
                except Exception:
                    continue

                files = meta_json.get("files") or []
                picked_file = None
                for ext in preferred_exts:
                    for f in files:
                        fname = str(f.get("name") or "")
                        size_raw = f.get("size")
                        try:
                            fsize = int(size_raw) if size_raw else 0
                        except ValueError:
                            fsize = 0
                        if fname.lower().endswith(ext) and 1000 < fsize <= 35 * 1024 * 1024:
                            picked_file = f
                            break
                    if picked_file:
                        break
                if not picked_file:
                    continue

                fname = str(picked_file["name"]).lstrip("/")
                dl_url = f"https://archive.org/download/{ident}/{fname}"
                src_url = f"https://archive.org/details/{ident}"
                try:
                    validate_external_media_url(dl_url, resolve_dns=False)
                except ValueError:
                    continue

                creator = doc.get("creator") or "Internet Archive Contributor"
                if isinstance(creator, list):
                    creator = creator[0] if creator else "Internet Archive Contributor"

                dur = None
                if picked_file.get("length"):
                    try:
                        dur = float(picked_file["length"])
                    except ValueError:
                        dur = None

                lic_name = "CC0 1.0" if "zero/1.0" in lic_url.lower() else ("Public Domain" if "publicdomain" in lic_url.lower() else "")
                candidates.append(
                    CandidateAsset(
                        provider_name="internet_archive",
                        external_id=f"{ident}/{fname}",
                        title=str(doc.get("title") or ident),
                        media_type="video" if category in {"video", "broll"} else ("image" if category in {"image", "meme"} else category),
                        creator=str(creator),
                        source_url=src_url,
                        download_url=dl_url,
                        mime_type=None,
                        licence_name=lic_name,
                        licence_url=lic_url,
                        duration_seconds=dur,
                    ).sanitize_fields()
                )
        return candidates
