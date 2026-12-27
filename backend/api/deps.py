"""Shared API dependencies (rate limiting, streaming with Range header support)."""

from __future__ import annotations

from pathlib import Path
from typing import AsyncIterator

from fastapi import HTTPException, Request, Response, status
from fastapi.responses import StreamingResponse

from av_backend.config import get_settings
from av_backend.security.rate_limit import SlidingWindowRateLimiter, client_rate_key

_general_limiter: SlidingWindowRateLimiter | None = None
_auth_limiter: SlidingWindowRateLimiter | None = None


def check_general_rate_limit(request: Request) -> None:
    global _general_limiter
    if _general_limiter is None:
        _general_limiter = SlidingWindowRateLimiter(get_settings().av_rate_limit_per_minute, 60)
    _general_limiter.check(client_rate_key(request, "api"))


def check_auth_rate_limit(request: Request) -> None:
    global _auth_limiter
    if _auth_limiter is None:
        _auth_limiter = SlidingWindowRateLimiter(get_settings().av_auth_rate_limit_per_minute, 60)
    _auth_limiter.check(client_rate_key(request, "auth"))


def stream_file_with_range(request: Request, file_path: Path, media_type: str, filename: str | None = None) -> Response:
    """Serve media/export file cleanly with HTTP 206 Range seeking support and zero full-file RAM buffering."""
    if not file_path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media file not found.")

    file_size = file_path.stat().st_size
    range_header = request.headers.get("range")
    headers = {"Accept-Ranges": "bytes"}
    if filename:
        headers["Content-Disposition"] = f'inline; filename="{filename}"'

    start = 0
    end = file_size - 1
    status_code = 200

    if range_header and range_header.startswith("bytes="):
        parts = range_header.replace("bytes=", "").split("-", 1)
        try:
            start = int(parts[0]) if parts[0] else 0
            end = int(parts[1]) if parts[1] else file_size - 1
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_416_REQUESTED_RANGE_NOT_SATISFIABLE) from exc
        if start >= file_size or end >= file_size or start > end:
            raise HTTPException(status_code=status.HTTP_416_REQUESTED_RANGE_NOT_SATISFIABLE)
        status_code = 206
        headers["Content-Range"] = f"bytes {start}-{end}/{file_size}"

    content_len = end - start + 1
    headers["Content-Length"] = str(content_len)

    async def _iterfile() -> AsyncIterator[bytes]:
        chunk_size = 256 * 1024
        with file_path.open("rb") as fh:
            fh.seek(start)
            remaining = content_len
            while remaining > 0:
                data = fh.read(min(chunk_size, remaining))
                if not data:
                    break
                remaining -= len(data)
                yield data

    return StreamingResponse(_iterfile(), status_code=status_code, media_type=media_type, headers=headers)
