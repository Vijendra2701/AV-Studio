"""JWT access tokens, rotating refresh tokens, and verification/reset token helpers."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from jwt import InvalidTokenError

from av_backend.config import get_settings


def hash_opaque_token(token: str) -> str:
    """Hash opaque refresh/verification/reset tokens using SHA-256 before DB persistence."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_opaque_token() -> str:
    return secrets.token_urlsafe(48)


def create_access_token(user_id: str, session_id: str) -> tuple[str, int]:
    """Create short-lived signed JWT access token."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expires_delta = timedelta(minutes=settings.av_access_token_expire_minutes)
    exp = now + expires_delta
    payload = {
        "sub": user_id,
        "sid": session_id,
        "jti": str(uuid.uuid4()),
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    token = jwt.encode(payload, settings.av_jwt_secret_key, algorithm="HS256")
    return token, int(expires_delta.total_seconds())


def decode_access_token(token: str) -> dict:
    """Decode and validate JWT access token."""
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.av_jwt_secret_key, algorithms=["HS256"])
    except InvalidTokenError as exc:
        raise ValueError("Invalid or expired access token.") from exc
    if payload.get("type") != "access" or not payload.get("sub"):
        raise ValueError("Invalid token claims.")
    return payload
