"""Base provider contract and shared candidate dataclass for autonomous media search."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from av_backend.security.validation import sanitize_untrusted_text


class ProviderUnavailableError(RuntimeError):
    """Raised when an external provider is temporarily unreachable or quota-exhausted."""


@dataclass
class CandidateAsset:
    provider_name: str
    external_id: str
    title: str
    media_type: str  # music | sfx | image | video | meme | voice
    creator: str
    source_url: str
    download_url: str
    mime_type: str | None
    licence_name: str
    licence_url: str
    duration_seconds: float | None = None
    width: int | None = None
    height: int | None = None
    tags: list[str] = field(default_factory=list)
    raw_metadata: dict[str, Any] = field(default_factory=dict)

    def sanitize_fields(self) -> "CandidateAsset":
        self.title = sanitize_untrusted_text(self.title, 280) or "Untitled Asset"
        self.creator = sanitize_untrusted_text(self.creator, 200) or "Unknown / Public Domain"
        self.licence_name = sanitize_untrusted_text(self.licence_name, 120)
        self.tags = [sanitize_untrusted_text(str(t), 48) for t in self.tags[:12] if str(t).strip()]
        return self


class BaseMediaProvider(ABC):
    name: str = "base"

    @abstractmethod
    def supports(self, category: str) -> bool:
        """Return True if this provider supports searching category (music/sfx/image/video/meme)."""

    @abstractmethod
    async def search(
        self,
        query: str,
        category: str,
        *,
        strict_cc0: bool = True,
        limit: int = 8,
    ) -> list[CandidateAsset]:
        """Search provider API via HTTPS and return sanitized candidate results."""
