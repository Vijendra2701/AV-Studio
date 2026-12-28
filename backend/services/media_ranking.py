"""Candidate asset relevance, licence quality, and technical fit ranker."""

from __future__ import annotations

import re

from av_backend.providers.base_provider import CandidateAsset
from av_backend.services.media_license import LicenceVerificationResult


def _token_set(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", (text or "").lower()))


def score_candidate(
    candidate: CandidateAsset,
    verification: LicenceVerificationResult,
    query: str,
    *,
    target_duration_seconds: float | None = None,
) -> float:
    score = 0.0

    # 1. Licence strength: CC0 > PDM > others
    if verification.canonical_licence == "cc0":
        score += 40.0
    elif verification.canonical_licence == "pdm":
        score += 32.0
    else:
        score += 15.0

    # 2. Query term overlap against title & tags
    q_tokens = _token_set(query)
    hay_tokens = _token_set(f"{candidate.title} {' '.join(candidate.tags)}")
    if q_tokens:
        overlap = len(q_tokens & hay_tokens) / len(q_tokens)
        score += overlap * 45.0

    # 3. Duration appropriateness
    if candidate.duration_seconds and candidate.duration_seconds > 0:
        if candidate.media_type == "music":
            if candidate.duration_seconds >= 10.0:
                score += 12.0
            if target_duration_seconds and candidate.duration_seconds >= target_duration_seconds * 0.6:
                score += 8.0
            if candidate.duration_seconds > 240.0:
                score -= 6.0
        elif candidate.media_type == "sfx":
            if 0.3 <= candidate.duration_seconds <= 12.0:
                score += 15.0

    # 4. Resolution quality for visuals (avoid tiny thumbnails)
    if candidate.media_type in {"image", "video"} and candidate.width and candidate.height:
        min_dim = min(candidate.width, candidate.height)
        if min_dim >= 720:
            score += 14.0
        elif min_dim >= 360:
            score += 8.0
        else:
            score -= 10.0

    # 5. Direct MP3/WAV/PNG/JPG/MP4 container bonus (faster CPU decoding)
    dl_low = candidate.download_url.lower()
    if dl_low.endswith((".mp3", ".wav", ".mp4", ".png", ".jpg", ".jpeg")):
        score += 5.0

    return round(score, 3)


def rank_verified_candidates(
    verified_pairs: list[tuple[CandidateAsset, LicenceVerificationResult]],
    query: str,
    *,
    target_duration_seconds: float | None = None,
) -> list[tuple[CandidateAsset, LicenceVerificationResult, float]]:
    scored = [
        (cand, ver, score_candidate(cand, ver, query, target_duration_seconds=target_duration_seconds))
        for cand, ver in verified_pairs
        if ver.approved
    ]
    scored.sort(key=lambda item: item[2], reverse=True)
    return scored
