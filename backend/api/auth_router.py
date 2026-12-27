"""Authentication & user account lifecycle routes."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from av_backend.api.deps import check_auth_rate_limit
from av_backend.authentication.service import (
    authenticate_and_create_session,
    confirm_password_reset,
    get_current_user,
    record_audit,
    register_user,
    request_password_reset,
    revoke_session,
    rotate_refresh_session,
    verify_email_token,
)
from av_backend.database.models import User
from av_backend.database.session import get_db
from av_backend.schemas.auth import (
    LoginRequest,
    LogoutRequest,
    PasswordResetConfirmRequest,
    PasswordResetRequest,
    RefreshRequest,
    RegisterRequest,
    RegisterResponse,
    TokenResponse,
    UserProfileResponse,
    VerifyEmailRequest,
)
from av_backend.services.storage_service import StorageService

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])


@router.post("/register", response_model=RegisterResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    request: Request,
    _: None = Depends(check_auth_rate_limit),
    db: AsyncSession = Depends(get_db),
) -> RegisterResponse:
    ip = request.client.host if request.client else None
    user, dev_token = await register_user(
        db=db,
        email=payload.email,
        password=payload.password,
        display_name=payload.display_name,
        preferred_language=payload.preferred_language,
        ip_address=ip,
    )
    return RegisterResponse(
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        is_verified=user.is_verified,
        verification_token_dev_only=dev_token,
        message="Account created." if user.is_verified else "Account created. Please verify your email.",
    )


@router.post("/verify-email")
async def verify_email(
    payload: VerifyEmailRequest,
    _: None = Depends(check_auth_rate_limit),
    db: AsyncSession = Depends(get_db),
) -> dict:
    user = await verify_email_token(db, payload.token)
    return {"verified": True, "user_id": user.id}


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    _: None = Depends(check_auth_rate_limit),
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    ip = request.client.host if request.client else None
    ua = request.headers.get("user-agent")
    user, access_token, refresh_token, expires_in = await authenticate_and_create_session(
        db=db,
        email=payload.email,
        password=payload.password,
        device_name=payload.device_name,
        user_agent=ua,
        ip_address=ip,
    )
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in_seconds=expires_in,
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        is_verified=user.is_verified,
    )


@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    payload: RefreshRequest,
    request: Request,
    _: None = Depends(check_auth_rate_limit),
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    ip = request.client.host if request.client else None
    user, access_token, new_refresh, expires_in = await rotate_refresh_session(db, payload.refresh_token, ip_address=ip)
    return TokenResponse(
        access_token=access_token,
        refresh_token=new_refresh,
        expires_in_seconds=expires_in,
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        is_verified=user.is_verified,
    )


@router.post("/logout")
async def logout(
    payload: LogoutRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await revoke_session(db, user, session_id=getattr(request.state, "session_id", None), refresh_token=payload.refresh_token)
    return {"logged_out": True}


@router.post("/password-reset/request")
async def password_reset_request(
    payload: PasswordResetRequest,
    _: None = Depends(check_auth_rate_limit),
    db: AsyncSession = Depends(get_db),
) -> dict:
    dev_token = await request_password_reset(db, payload.email)
    return {
        "accepted": True,
        "reset_token_dev_only": dev_token,
        "message": "If an account exists, password reset instructions have been issued.",
    }


@router.post("/password-reset/confirm")
async def password_reset_confirm(
    payload: PasswordResetConfirmRequest,
    _: None = Depends(check_auth_rate_limit),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await confirm_password_reset(db, payload.token, payload.new_password)
    return {"password_updated": True}


@router.get("/me", response_model=UserProfileResponse)
async def get_me(user: User = Depends(get_current_user)) -> UserProfileResponse:
    return UserProfileResponse(
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        preferred_language=user.preferred_language,
        is_verified=user.is_verified,
        storage_quota_bytes=user.storage_quota_bytes,
        storage_used_bytes=user.storage_used_bytes,
        created_at=user.created_at,
    )


@router.delete("/account")
async def delete_account(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    storage = StorageService()
    storage.delete_user_tree(user.id)
    user.is_active = False
    user.deleted_at = datetime.now(timezone.utc)
    await record_audit(db, "auth.account_deleted", "user", user_id=user.id, resource_id=user.id)
    await db.delete(user)
    await db.commit()
    return {"deleted": True}
