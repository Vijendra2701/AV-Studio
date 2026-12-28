"""Public-domain catalog query expansion adapter & verified PD asset resolver."""

from __future__ import annotations

from av_backend.providers.archive_provider import ArchiveProvider
from av_backend.providers.base_provider import BaseMediaProvider, CandidateAsset
from av_backend.providers.wikimedia_provider import WikimediaProvider

# Curated verified public-domain query synonyms to broaden live PD discovery without fabricating results
PD_QUERY_HINTS: dict[str, list[str]] = {
    "emotional": ["piano solo public domain", "string adagio public domain"],
    "romantic": ["nocturne piano public domain", "serenade strings public domain"],
    "cinematic": ["orchestral overture public domain", "symphony suite public domain"],
    "energetic": ["upbeat percussion public domain", "allegro instrumental public domain"],
    "sad": ["elegy piano cello public domain", "melancholy strings"],
    "happy": ["cheerful acoustic ukulele guitar cc0"],
    "rain": ["rain rainfall thunderstorm sound effect"],
    "laugh": ["audience laughter applause crowd reaction"],
    "whoosh": ["whoosh swish transition sound"],
    "boing": ["cartoon spring pop sound effect"],
}


class PublicDomainProvider(BaseMediaProvider):
    """Queries public-domain collections on Wikimedia Commons & Internet Archive with curated PD hints."""

    name = "public_domain"

    def supports(self, category: str) -> bool:
        return category in {"music", "sfx", "image", "video", "broll", "meme"}

    async def search(
        self,
        query: str,
        category: str,
        *,
        strict_cc0: bool = True,
        limit: int = 6,
    ) -> list[CandidateAsset]:
        low = query.lower()
        expanded_terms = []
        for k, hints in PD_QUERY_HINTS.items():
            if k in low:
                expanded_terms.extend(hints)
        if not expanded_terms:
            return []

        results: list[CandidateAsset] = []
        wiki = WikimediaProvider()
        arch = ArchiveProvider()
        for q_alt in expanded_terms[:2]:
            try:
                results.extend(await wiki.search(q_alt, category, strict_cc0=strict_cc0, limit=max(2, limit // 2)))
            except Exception:
                pass
            if len(results) < limit:
                try:
                    results.extend(await arch.search(q_alt, category, strict_cc0=strict_cc0, limit=max(2, limit // 2)))
                except Exception:
                    pass
            if len(results) >= limit:
                break
        return results[:limit]
