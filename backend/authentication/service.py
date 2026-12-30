"""Authentication business logic and FastAPI security dependencies."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from av_backend.authentication.passwords import hash_password, verify_password
from av_backend.authentication.tokens import (
    create_access_token,
    decode_access_token,
    generate_opaque_token,
    hash_opaque_token,
)
from av_backend.config import get_settings
from av_backend.database.models import AuditEvent, User, UserSession
from av_backend.database.session import get_db
from av_backend.security.signing import verify_media_signature

bearer_scheme = HTTPBearer(auto_error=False)


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


async def record_audit(
    db: AsyncSession,
    event_type: str,
    resource_type: str,
    user_id: str | None = None,
    resource_id: str | None = None,
    ip_address: str | None = None,
    details: dict | None = None,
) -> None:
    db.add(
        AuditEvent(
            user_id=user_id,
            event_type=event_type,
            resource_type=resource_type,
            resource_id=resource_id,
            ip_address=ip_address,
            details_json=details or {},
        )
    )


async def register_user(
    db: AsyncSession,
    email: str,
    password: str,
    display_name: str,
    preferred_language: str = "auto",
    ip_address: str | None = None,
) -> tuple[User, str | None]:
    normalized_email = email.strip().lower()
    existing = await db.scalar(select(User).where(User.email == normalized_email))
    if existing and existing.is_active and existing.deleted_at is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    settings = get_settings()
    verification_token = generate_opaque_token()
    user = User(
        email=normalized_email,
        password_hash=hash_password(password),
        display_name=display_name.strip(),
        preferred_language=preferred_language,
        is_verified=not settings.av_require_email_verification,
        verification_token_hash=hash_opaque_token(verification_token),
        verification_expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
        storage_quota_bytes=settings.av_user_quota_mb * 1024 * 1024,
    )
    db.add(user)
    await db.flush()
    await record_audit(
        db,
        event_type="auth.register",
        resource_type="user",
        user_id=user.id,
        resource_id=user.id,
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(user)
    exposed_token = verification_token if settings.av_dev_expose_verification_tokens else None
    return user, exposed_token


async def verify_email_token(db: AsyncSession, token: str) -> User:
    token_hash = hash_opaque_token(token)
    user = await db.scalar(select(User).where(User.verification_token_hash == token_hash))
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid verification token.")
    exp = _ensure_utc(user.verification_expires_at)
    if exp and exp < datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Verification token expired.")
    user.is_verified = True
    user.verification_token_hash = None
    user.verification_expires_at = None
    await record_audit(db, "auth.verify_email", "user", user_id=user.id, resource_id=user.id)
    await db.commit()
    await db.refresh(user)
    return user


async def authenticate_and_create_session(
    db: AsyncSession,
    email: str,
    password: str,
    device_name: str | None = None,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> tuple[User, str, str, int]:
    normalized_email = email.strip().lower()
    user = await db.scalar(select(User).where(User.email == normalized_email))
    if not user or not user.is_active or user.deleted_at is not None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")
    if not verify_password(password, user.password_hash):
        await record_audit(db, "auth.login_failed", "user", user_id=user.id, ip_address=ip_address)
        await db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")

    settings = get_settings()
    if settings.av_require_email_verification and not user.is_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Email verification is required before signing in.",
        )

    refresh_token = generate_opaque_token()
    session = UserSession(
        user_id=user.id,
        refresh_token_hash=hash_opaque_token(refresh_token),
        device_name=device_name,
        user_agent=(user_agent or "")[:250],
        ip_address=ip_address,
        expires_at=datetime.now(timezone.utc) + timedelta(days=settings.av_refresh_token_expire_days),
    )
    db.add(session)
    await db.flush()
    access_token, expires_in = create_access_token(user.id, session.id)
    await record_audit(db, "auth.login", "session", user_id=user.id, resource_id=session.id, ip_address=ip_address)
    await db.commit()
    return user, access_token, refresh_token, expires_in


async def rotate_refresh_session(
    db: AsyncSession,
    refresh_token: str,
    ip_address: str | None = None,
) -> tuple[User, str, str, int]:
    token_hash = hash_opaque_token(refresh_token)
    session = await db.scalar(select(UserSession).where(UserSession.refresh_token_hash == token_hash))
    if not session or session.revoked_at is not None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or revoked refresh token.")
    exp = _ensure_utc(session.expires_at)
    if exp is None or exp < datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token expired.")

    user = await db.scalar(select(User).where(User.id == session.user_id))
    if not user or not user.is_active or user.deleted_at is not None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account inactive.")

    settings = get_settings()
    new_refresh = generate_opaque_token()
    session.refresh_token_hash = hash_opaque_token(new_refresh)
    session.expires_at = datetime.now(timezone.utc) + timedelta(days=settings.av_refresh_token_expire_days)
    access_token, expires_in = create_access_token(user.id, session.id)
    await record_audit(db, "auth.refresh", "session", user_id=user.id, resource_id=session.id, ip_address=ip_address)
    await db.commit()
    return user, access_token, new_refresh, expires_in


async def revoke_session(db: AsyncSession, user: User, session_id: str | None = None, refresh_token: str | None = None) -> None:
    now = datetime.now(timezone.utc)
    if refresh_token:
        token_hash = hash_opaque_token(refresh_token)
        session = await db.scalar(
            select(UserSession).where(UserSession.refresh_token_hash == token_hash, UserSession.user_id == user.id)
        )
        if session:
            session.revoked_at = now
    elif session_id:
        session = await db.scalar(
            select(UserSession).where(UserSession.id == session_id, UserSession.user_id == user.id)
        )
        if session:
            session.revoked_at = now
    await record_audit(db, "auth.logout", "session", user_id=user.id, resource_id=session_id)
    await db.commit()


async def revoke_all_sessions(db: AsyncSession, user: User) -> int:
    now = datetime.now(timezone.utc)
    sessions = (
        await db.scalars(select(UserSession).where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None)))
    ).all()
    for s in sessions:
        s.revoked_at = now
    await record_audit(db, "auth.logout_all", "session", user_id=user.id, details={"revoked_count": len(sessions)})
    await db.commit()
    return len(sessions)


async def change_user_password(db: AsyncSession, user: User, current_password: str, new_password: str, keep_session_id: str | None = None) -> None:
    if not verify_password(current_password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Current password is incorrect.")
    user.password_hash = hash_password(new_password)
    now = datetime.now(timezone.utc)
    sessions = (
        await db.scalars(select(UserSession).where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None)))
    ).all()
    for s in sessions:
        if keep_session_id and s.id == keep_session_id:
            continue
        s.revoked_at = now
    await record_audit(db, "auth.password_changed", "user", user_id=user.id, resource_id=user.id)
    await db.commit()


async def request_password_reset(db: AsyncSession, email: str) -> str | None:
    normalized_email = email.strip().lower()
    user = await db.scalar(select(User).where(User.email == normalized_email, User.is_active.is_(True)))
    if not user:
        return None
    token = generate_opaque_token()
    user.reset_token_hash = hash_opaque_token(token)
    user.reset_expires_at = datetime.now(timezone.utc) + timedelta(hours=2)
    await record_audit(db, "auth.password_reset_request", "user", user_id=user.id, resource_id=user.id)
    await db.commit()
    settings = get_settings()
    return token if settings.av_dev_expose_verification_tokens else None


async def confirm_password_reset(db: AsyncSession, token: str, new_password: str) -> None:
    token_hash = hash_opaque_token(token)
    user = await db.scalar(select(User).where(User.reset_token_hash == token_hash))
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid password reset token.")
    exp = _ensure_utc(user.reset_expires_at)
    if exp and exp < datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Password reset token expired.")
    user.password_hash = hash_password(new_password)
    user.reset_token_hash = None
    user.reset_expires_at = None
    # Revoke all active sessions on password reset
    sessions = (await db.scalars(select(UserSession).where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None)))).all()
    now = datetime.now(timezone.utc)
    for s in sessions:
        s.revoked_at = now
    await record_audit(db, "auth.password_reset_confirm", "user", user_id=user.id, resource_id=user.id)
    await db.commit()


async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    if not isinstance(credentials, HTTPAuthorizationCredentials) or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")
    try:
        payload = decode_access_token(credentials.credentials)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc

    user_id = payload["sub"]
    session_id = payload.get("sid")
    user = await db.scalar(select(User).where(User.id == user_id))
    if not user or not user.is_active or user.deleted_at is not None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User account unavailable.")

    if session_id:
        session = await db.scalar(select(UserSession).where(UserSession.id == session_id, UserSession.user_id == user.id))
        if not session or session.revoked_at is not None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session has been revoked.")

    request.state.session_id = session_id
    return user


async def resolve_media_user_id(
    resource_id: str,
    request: Request,
    uid: str | None,
    exp: int | None,
    sig: str | None,
    credentials: HTTPAuthorizationCredentials | None,
    db: AsyncSession,
) -> str:
    """Authenticate either via valid expiring HMAC signature or Bearer JWT."""
    if uid and exp and sig:
        if not verify_media_signature(resource_id, uid, exp, sig):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Signed media URL invalid or expired.")
        return uid
    user = await get_current_user(request=request, credentials=credentials, db=db)
    return user.id
