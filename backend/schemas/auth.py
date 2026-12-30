"""Authentication request and response schemas."""

from __future__ import annotations

from datetime import datetime
from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(min_length=2, max_length=120)
    preferred_language: str = Field(default="auto", max_length=16)


class RegisterResponse(BaseModel):
    user_id: str
    email: EmailStr
    display_name: str
    is_verified: bool
    verification_token_dev_only: str | None = None
    message: str


class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=10, max_length=256)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)
    device_name: str | None = Field(default=None, max_length=120)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=10, max_length=256)


class LogoutRequest(BaseModel):
    refresh_token: str | None = Field(default=None, max_length=256)


class PasswordResetRequest(BaseModel):
    email: EmailStr


class PasswordResetConfirmRequest(BaseModel):
    token: str = Field(min_length=10, max_length=256)
    new_password: str = Field(min_length=8, max_length=128)


class UpdateProfileRequest(BaseModel):
    display_name: str = Field(min_length=2, max_length=120)
    preferred_language: str = Field(default="auto", max_length=16)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class DeletePersonalDataRequest(BaseModel):
    dry_run: bool = False


class DeleteAccountRequest(BaseModel):
    password: str = Field(default="", max_length=128)
    dry_run: bool = False


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in_seconds: int
    user_id: str
    email: EmailStr
    display_name: str
    is_verified: bool


class UserProfileResponse(BaseModel):
    user_id: str
    email: EmailStr
    display_name: str
    preferred_language: str
    is_verified: bool
    storage_quota_bytes: int
    storage_used_bytes: int
    created_at: datetime
