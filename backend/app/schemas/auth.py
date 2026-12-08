"""
Pydantic schemas for Authentication endpoints (register, login, refresh, password reset).
"""

from typing import Literal

from pydantic import BaseModel, EmailStr, Field

from app.schemas.user import UserResponse


class RegisterRequest(BaseModel):
    """Self-registration payload: creates an organization and its Organization Admin user."""

    email: EmailStr
    full_name: str = Field(..., min_length=2, max_length=150)
    password: str = Field(..., min_length=8, max_length=128)
    organization_name: str = Field(..., min_length=2, max_length=200)
    organization_slug: str | None = Field(
        default=None, min_length=2, max_length=120, pattern=r"^[a-z0-9-]+$"
    )
    organization_gstin: str | None = Field(default=None, max_length=20)


class LoginRequest(BaseModel):
    """Email and password login credentials."""

    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)


class TokenPair(BaseModel):
    """JWT access and refresh token pair."""

    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = Field(..., description="Access token lifetime in seconds.")


class AuthResponse(BaseModel):
    """Returned upon successful registration or login."""

    user: UserResponse
    tokens: TokenPair


class RefreshTokenRequest(BaseModel):
    """Payload to exchange a valid refresh token for a fresh token pair."""

    refresh_token: str = Field(..., min_length=10)


class ChangePasswordRequest(BaseModel):
    """Authenticated user password change request."""

    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=8, max_length=128)


class ForgotPasswordRequest(BaseModel):
    """Initiates a password reset workflow without revealing if the email exists."""

    email: EmailStr


class ResetPasswordRequest(BaseModel):
    """Completes a password reset using the single-use reset token."""

    token: str = Field(..., min_length=16)
    new_password: str = Field(..., min_length=8, max_length=128)


class MessageResponse(BaseModel):
    """Simple confirmation message response."""

    message: str
    detail: str | None = None
