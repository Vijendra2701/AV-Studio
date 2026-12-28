"""Copyright & Licence Verification Agent (Strict Public Domain / CC0 Gatekeeper)."""

from __future__ import annotations

from av_backend.providers.base_provider import CandidateAsset
from av_backend.services.media_license import LicenceVerificationResult, verify_candidate_licence


class CopyrightVerificationAgent:
    """Enforces strict public-domain/CC0 verification and blocks unclear or copyrighted sources."""

    def verify(self, candidate: CandidateAsset, *, strict_cc0_only: bool = True) -> LicenceVerificationResult:
        return verify_candidate_licence(candidate, strict_cc0_only=strict_cc0_only)
