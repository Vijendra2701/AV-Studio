"""Download content-type, executable header, size limit, and magic-byte validator (Section 16)."""

from __future__ import annotations

from pathlib import Path

from av_backend.security.validation import detect_magic_mime

ALLOWED_EXTERNAL_MIMES: frozenset[str] = frozenset(
    {
        "audio/mpeg",
        "audio/mp3",
        "audio/wav",
        "audio/x-wav",
        "audio/vnd.wave",
        "audio/ogg",
        "audio/vorbis",
        "audio/opus",
        "application/ogg",
        "audio/flac",
        "audio/x-flac",
        "audio/aac",
        "audio/mp4",
        "audio/webm",
        "video/mp4",
        "video/webm",
        "video/ogg",
        "video/quicktime",
        "video/x-matroska",
        "image/jpeg",
        "image/jpg",
        "image/png",
        "image/webp",
        "image/gif",
    }
)

DANGEROUS_MIME_FRAGMENTS: tuple[str, ...] = (
    "text/html",
    "application/javascript",
    "text/javascript",
    "application/x-msdownload",
    "application/x-executable",
    "application/x-sh",
    "image/svg+xml",
    "application/zip",
    "application/x-dosexec",
)

EXECUTABLE_SIGNATURES: tuple[bytes, ...] = (
    b"MZ",
    b"\x7fELF",
    b"#!",
    b"<?php",
    b"<!DOCTYPE",
    b"<!doctype",
    b"<html",
    b"<HTML",
    b"<svg",
    b"<script",
    b"PK\x03\x04",
)


def validate_response_headers(
    content_type: str | None,
    content_length: int | None,
    max_bytes: int,
) -> str:
    """Validate Content-Type and declared Content-Length before streaming bytes to disk."""
    raw_mime = (content_type or "application/octet-stream").split(";")[0].strip().lower()
    if any(frag in raw_mime for frag in DANGEROUS_MIME_FRAGMENTS):
        raise ValueError(f"Rejected unsafe Content-Type '{raw_mime}'.")

    if raw_mime != "application/octet-stream" and raw_mime not in ALLOWED_EXTERNAL_MIMES:
        if not raw_mime.startswith(("audio/", "video/", "image/")):
            raise ValueError(f"Unsupported external Content-Type '{raw_mime}'.")

    if content_length is not None and content_length > max_bytes:
        raise ValueError(f"Remote asset size ({content_length} bytes) exceeds limit ({max_bytes} bytes).")

    return raw_mime


def validate_downloaded_file_signature(
    file_path: Path,
    expected_kind: str,  # audio | video | image
    max_bytes: int,
) -> tuple[str, int]:
    """
    Inspect actual file bytes on disk to confirm non-executable valid media signature.
    """
    if not file_path.is_file():
        raise ValueError("Downloaded file missing on disk.")
    size = file_path.stat().st_size
    if size <= 16:
        raise ValueError("Downloaded file is empty or truncated.")
    if size > max_bytes:
        raise ValueError(f"Downloaded file ({size} bytes) exceeds max allowed size ({max_bytes} bytes).")

    with file_path.open("rb") as fh:
        header = fh.read(256)

    stripped = header.lstrip()
    for sig in EXECUTABLE_SIGNATURES:
        if header.startswith(sig) or stripped.startswith(sig):
            raise ValueError("Rejected executable/script/HTML payload masquerading as media.")

    ext = file_path.suffix.lower()
    mime = detect_magic_mime(header, ext)
    if mime == "audio/ogg" and ext in {".ogv", ".ogg"} and expected_kind == "video":
        mime = "video/ogg"
    if not mime:
        raise ValueError(f"Unrecognized media file signature for '{file_path.name}'.")

    if expected_kind == "audio":
        if mime == "video/mp4" and ext in {".m4a", ".mp4"}:
            mime = "audio/mp4"
        if mime == "video/webm" and ext in {".webm"}:
            mime = "audio/webm"
        if not (mime.startswith("audio/") or mime == "application/ogg"):
            raise ValueError(f"Signature mismatch: expected audio, got '{mime}'.")
    elif expected_kind == "image":
        if not mime.startswith("image/"):
            raise ValueError(f"Signature mismatch: expected image, got '{mime}'.")
    elif expected_kind == "video":
        if not mime.startswith("video/"):
            raise ValueError(f"Signature mismatch: expected video, got '{mime}'.")

    return mime, size
