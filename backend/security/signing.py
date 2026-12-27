"""HMAC-SHA256 expiring signed media URLs and token helpers."""

from __future__ import annotations

import hashlib
import hmac
import time
from urllib.parse import urlencode

from av_backend.config import get_settings


def sign_media_access(resource_id: str, user_id: str, expires_in_seconds: int = 900) -> tuple[int, str]:
    """Generate expiration timestamp and HMAC signature for scoped media streaming."""
    settings = get_settings()
    exp = int(time.time()) + expires_in_seconds
    payload = f"{resource_id}:{user_id}:{exp}".encode("utf-8")
    sig = hmac.new(settings.av_media_signing_secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    return exp, sig


def verify_media_signature(resource_id: str, user_id: str, exp: int, sig: str) -> bool:
    """Verify expiring HMAC signature in constant time."""
    if exp < int(time.time()):
        return False
    settings = get_settings()
    payload = f"{resource_id}:{user_id}:{exp}".encode("utf-8")
    expected = hmac.new(settings.av_media_signing_secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, sig)


def build_signed_media_url(base_url: str, path: str, resource_id: str, user_id: str, expires_in_seconds: int = 900) -> str:
    """Build complete expiring signed URL."""
    exp, sig = sign_media_access(resource_id, user_id, expires_in_seconds)
    qs = urlencode({"uid": user_id, "exp": exp, "sig": sig})
    return f"{base_url.rstrip('/')}{path}?{qs}"
