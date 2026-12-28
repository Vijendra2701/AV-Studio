"""Media Licence & Copyright Verification Service (Section 4)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from av_backend.database.models import MediaLicenceRecord
from av_backend.providers.base_provider import CandidateAsset

REJECTED_KEYWORDS = (
    "non-commercial",
    "noncommercial",
    "by-nc",
    "nc-nd",
    "nc-sa",
    "by-nd",
    "no derivatives",
    "noderivs",
    "all rights reserved",
    "copyrighted",
    "restricted",
    "editorial use only",
    "drm",
    "paid license",
    "subscription required",
    "unknown",
    "unspecified",
)

STREAMING_DOMAINS = (
    "youtube.com",
    "youtu.be",
    "spotify.com",
    "instagram.com",
    "netflix.com",
    "tiktok.com",
    "soundcloud.com",
)


@dataclass
class LicenceVerificationResult:
    approved: bool
    canonical_licence: str  # cc0 | pdm | public_domain | pexels | pixabay | internal_procedural_cc0 | rejected
    licence_url: str
    verification_status: str  # verified | rejected | substituted
    reason: str
    usage_permissions: dict[str, Any] = field(default_factory=dict)


def verify_candidate_licence(
    candidate: CandidateAsset,
    *,
    strict_cc0_only: bool = True,
) -> LicenceVerificationResult:
    """
    Strictly verify usage rights before downloading or integrating any external asset.
    - Default strict mode accepts ONLY verified CC0 or Public Domain (PDM / PD-US / PD-old / PD-self).
    - External music tracks ALWAYS require verified CC0/Public Domain status covering composition & recording.
    - Unclear, missing, NC, ND, or copyrighted commercial assets are rejected automatically.
    """
    src_low = (candidate.source_url or "").lower()
    dl_low = (candidate.download_url or "").lower()
    if any(dom in src_low or dom in dl_low for dom in STREAMING_DOMAINS):
        return LicenceVerificationResult(
            approved=False,
            canonical_licence="rejected",
            licence_url="",
            verification_status="rejected",
            reason="Blocked unauthorized third-party streaming source.",
        )

    raw_name = (candidate.licence_name or "").strip().lower()
    raw_url = (candidate.licence_url or "").strip().lower()
    combined = f"{raw_name} {raw_url}".strip()

    if not combined:
        return LicenceVerificationResult(
            approved=False,
            canonical_licence="rejected",
            licence_url=candidate.licence_url or "",
            verification_status="rejected",
            reason="Missing or unclear licence metadata.",
        )

    for bad in REJECTED_KEYWORDS:
        if bad in combined:
            return LicenceVerificationResult(
                approved=False,
                canonical_licence="rejected",
                licence_url=candidate.licence_url or "",
                verification_status="rejected",
                reason=f"Rejected restricted/non-commercial/unclear licence marker ('{bad}').",
            )

    # Strict CC0
    if (
        "publicdomain/zero" in combined
        or raw_name in {"cc0", "cc0 1.0", "cc0-1.0", "creative commons 0", "cc-zero"}
        or raw_name.startswith("cc0 ")
    ):
        return LicenceVerificationResult(
            approved=True,
            canonical_licence="cc0",
            licence_url=candidate.licence_url or "https://creativecommons.org/publicdomain/zero/1.0/",
            verification_status="verified",
            reason="Verified Creative Commons Zero (CC0 1.0) public domain dedication.",
            usage_permissions={
                "commercial_use": True,
                "modification_allowed": True,
                "attribution_required": False,
                "composition_cleared": True,
                "recording_cleared": True,
            },
        )

    # Public Domain Mark / Verified Wikimedia PD tags
    pd_tokens = (
        "publicdomain/mark",
        "pdm",
        "public domain",
        "pd-us",
        "pd-old",
        "pd-self",
        "pd-author",
        "pd-ineligible",
        "pd-nasa",
        "no known copyright restrictions",
    )
    if any(tok in combined for tok in pd_tokens) and "by-nc" not in combined and "by-nd" not in combined:
        return LicenceVerificationResult(
            approved=True,
            canonical_licence="pdm",
            licence_url=candidate.licence_url or "https://creativecommons.org/publicdomain/mark/1.0/",
            verification_status="verified",
            reason="Verified Public Domain work free of known copyright restrictions.",
            usage_permissions={
                "commercial_use": True,
                "modification_allowed": True,
                "attribution_required": False,
                "composition_cleared": True,
                "recording_cleared": True,
            },
        )

    # External music ALWAYS requires CC0/Public Domain (both composition & recording)
    if candidate.media_type == "music":
        return LicenceVerificationResult(
            approved=False,
            canonical_licence="rejected",
            licence_url=candidate.licence_url or "",
            verification_status="rejected",
            reason=f"External music requires verified CC0 or Public Domain rights; '{candidate.licence_name}' rejected.",
        )

    if strict_cc0_only:
        return LicenceVerificationResult(
            approved=False,
            canonical_licence="rejected",
            licence_url=candidate.licence_url or "",
            verification_status="rejected",
            reason=f"Strict CC0/Public Domain mode rejected '{candidate.licence_name}'.",
        )

    # Optional non-strict visual stock permissions (never allowed for music or unclear sites)
    if candidate.provider_name == "pexels" and "pexels" in combined:
        return LicenceVerificationResult(
            approved=True,
            canonical_licence="pexels",
            licence_url="https://www.pexels.com/license/",
            verification_status="verified",
            reason="Pexels License verified for non-standalone visual integration.",
            usage_permissions={
                "commercial_use": True,
                "modification_allowed": True,
                "attribution_required": True,
                "composition_cleared": False,
                "recording_cleared": True,
            },
        )

    if candidate.provider_name == "pixabay" and "pixabay" in combined:
        return LicenceVerificationResult(
            approved=True,
            canonical_licence="pixabay",
            licence_url="https://pixabay.com/service/license-summary/",
            verification_status="verified",
            reason="Pixabay Content License verified for project visual integration.",
            usage_permissions={
                "commercial_use": True,
                "modification_allowed": True,
                "attribution_required": False,
                "composition_cleared": False,
                "recording_cleared": True,
            },
        )

    return LicenceVerificationResult(
        approved=False,
        canonical_licence="rejected",
        licence_url=candidate.licence_url or "",
        verification_status="rejected",
        reason=f"Unverified or attribution-incompatible licence '{candidate.licence_name}'.",
    )


async def create_licence_record(
    db: AsyncSession,
    *,
    user_id: str,
    project_id: str | None,
    external_asset_id: str | None,
    asset_name: str,
    creator: str,
    original_url: str,
    download_source: str,
    verification: LicenceVerificationResult,
    file_checksum: str | None,
    notes: str = "",
) -> MediaLicenceRecord:
    rec = MediaLicenceRecord(
        external_asset_id=external_asset_id,
        user_id=user_id,
        project_id=project_id,
        asset_name=asset_name[:320],
        creator=creator[:240],
        original_url=original_url[:1024],
        download_source=download_source[:120],
        licence_url=verification.licence_url[:1024],
        licence_type=verification.canonical_licence[:64],
        verification_status=verification.verification_status,
        verification_date=datetime.now(timezone.utc),
        file_checksum=file_checksum,
        usage_permissions_json=verification.usage_permissions,
        notes=notes or verification.reason,
    )
    db.add(rec)
    await db.flush()
    return rec
