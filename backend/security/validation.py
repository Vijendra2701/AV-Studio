"""Input validation, path traversal prevention, magic-byte file inspection, and prompt-injection defense."""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Literal

SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
INJECTION_CONTROL_RE = re.compile(
    r"(?:<\s*/?\s*(?:system|assistant|developer|tool_call|instruction)[^>]*>|"
    r"\b(?:ignore\s+previous\s+instructions|override\s+system\s+policy|"
    r"execute\s+shell|run\s+command|rm\s+-rf|powershell|cmd\.exe)\b)",
    re.IGNORECASE,
)

MediaCategory = Literal["video", "image", "audio", "reference_video"]

ALLOWED_EXTENSIONS: dict[str, set[str]] = {
    "video": {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"},
    "reference_video": {".mp4", ".mov", ".mkv", ".webm", ".m4v"},
    "image": {".png", ".jpg", ".jpeg", ".webp"},
    "audio": {".mp3", ".wav", ".aac", ".m4a", ".ogg", ".flac"},
}


def sanitize_filename(filename: str) -> str:
    """Strip directory components and dangerous characters from uploaded filenames."""
    base = Path(filename).name.strip()
    if not base or base in {".", ".."}:
        return "media.bin"
    cleaned = SAFE_FILENAME_RE.sub("_", base)
    return cleaned[:180] or "media.bin"


def safe_join_under_root(root: Path, *parts: str) -> Path:
    """Resolve child path under root and abort on any traversal escape."""
    root_resolved = root.resolve()
    candidate = root_resolved.joinpath(*parts).resolve()
    if candidate != root_resolved and root_resolved not in candidate.parents:
        raise ValueError("Path traversal attempt blocked.")
    return candidate


def detect_magic_mime(header: bytes, extension: str) -> str | None:
    """Verify container/image/audio magic bytes against known safe media headers."""
    ext = extension.lower()
    if len(header) < 4:
        return None

    # Images
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if header.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if header.startswith(b"RIFF") and len(header) >= 12:
        if header[8:12] == b"WEBP":
            return "image/webp"
        if header[8:12] == b"WAVE":
            return "audio/wav"
        if header[8:12] == b"AVI ":
            return "video/x-msvideo"
    if header.startswith(b"GIF87a") or header.startswith(b"GIF89a"):
        return "image/gif"

    # ISO Base Media File Format (MP4, MOV, M4A, M4V)
    if len(header) >= 12 and header[4:8] == b"ftyp":
        brand = header[8:12]
        if brand in {b"qt  "} or ext == ".mov":
            return "video/quicktime"
        if ext in {".m4a"} or brand in {b"M4A "}:
            return "audio/mp4"
        return "video/mp4"

    # Matroska / WebM (EBML)
    if header.startswith(b"\x1a\x45\xdf\xa3"):
        if ext == ".webm":
            return "video/webm"
        return "video/x-matroska"

    # Audio formats
    if header.startswith(b"ID3") or (header[0] == 0xFF and (header[1] & 0xE0) == 0xE0):
        if ext == ".aac":
            return "audio/aac"
        return "audio/mpeg"
    if header.startswith(b"OggS"):
        return "audio/ogg"
    if header.startswith(b"fLaC"):
        return "audio/flac"

    return None


def validate_uploaded_media_file(file_path: Path, media_type: str, max_bytes: int) -> tuple[str, int]:
    """Validate file size, extension, and magic-byte header for uploaded media."""
    if media_type not in ALLOWED_EXTENSIONS:
        raise ValueError(f"Unsupported media_type '{media_type}'.")

    size = file_path.stat().st_size
    if size <= 0:
        raise ValueError("Uploaded file is empty.")
    if size > max_bytes:
        raise ValueError(f"File exceeds maximum allowed upload size ({max_bytes} bytes).")

    ext = file_path.suffix.lower()
    if ext not in ALLOWED_EXTENSIONS[media_type]:
        raise ValueError(f"Extension '{ext}' is not allowed for media_type '{media_type}'.")

    with file_path.open("rb") as fh:
        header = fh.read(64)

    detected_mime = detect_magic_mime(header, ext)
    if not detected_mime:
        raise ValueError("Invalid or unrecognized file signature; corrupted or unsafe upload rejected.")

    expected_prefix = "image/" if media_type == "image" else ("audio/" if media_type == "audio" else "video/")
    if media_type == "audio" and detected_mime == "video/mp4" and ext in {".m4a"}:
        detected_mime = "audio/mp4"
    if not detected_mime.startswith(expected_prefix):
        raise ValueError(
            f"File signature '{detected_mime}' does not match declared media_type '{media_type}'."
        )

    return detected_mime, size


def sanitize_untrusted_text(text: str, max_length: int = 2000) -> str:
    """
    Neutralize prompt-injection markers inside untrusted transcripts, filenames, or metadata
    before passing context into an AI planning prompt.
    """
    normalized = unicodedata.normalize("NFKC", text or "")
    stripped = "".join(ch for ch in normalized if ch == "\n" or ch == "\t" or ord(ch) >= 32)
    redacted = INJECTION_CONTROL_RE.sub("[filtered_untrusted_phrase]", stripped)
    return redacted[:max_length].strip()
