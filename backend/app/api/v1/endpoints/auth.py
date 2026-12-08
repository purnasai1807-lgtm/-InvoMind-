"""
Authentication endpoints: register, login, refresh, logout, password change & reset.
"""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.dependencies import (
    RequestContextMeta,
    get_current_user,
    get_request_meta,
)
from app.core.config import Settings, get_settings
from app.db.models.user import User
from app.db.session import get_db
from app.schemas.auth import (
    AuthResponse,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    MessageResponse,
    RefreshTokenRequest,
    RegisterRequest,
    ResetPasswordRequest,
    TokenPair,
)
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post(
    "/register",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new organization and its Organization Admin user",
)
async def register(
    payload: RegisterRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> AuthResponse:
    return AuthService(db, settings).register(payload, meta=meta)


@router.post(
    "/login",
    response_model=AuthResponse,
    status_code=status.HTTP_200_OK,
    summary="Authenticate user and issue JWT access & refresh tokens",
)
async def login(
    payload: LoginRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> AuthResponse:
    return AuthService(db, settings).login(payload, meta=meta)


@router.post(
    "/refresh",
    response_model=TokenPair,
    status_code=status.HTTP_200_OK,
    summary="Rotate refresh token and issue a fresh token pair",
)
async def refresh_token(
    payload: RefreshTokenRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> TokenPair:
    return AuthService(db, settings).refresh_tokens(payload.refresh_token, meta=meta)


@router.post(
    "/logout",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Log out current user by revoking active refresh token",
)
async def logout(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> MessageResponse:
    AuthService(db, settings).logout(current_user, meta=meta)
    return MessageResponse(message="Logged out successfully.")


@router.post(
    "/change-password",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Change password for the currently authenticated user",
)
async def change_password(
    payload: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> MessageResponse:
    AuthService(db, settings).change_password(current_user, payload, meta=meta)
    return MessageResponse(
        message="Password updated successfully. Please log in again with your new password."
    )


@router.post(
    "/forgot-password",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Initiate forgot-password reset workflow",
    description="Generates a hashed single-use reset token when the account exists. Never exposes whether an email is registered or returns the token in HTTP responses.",
)
async def forgot_password(
    payload: ForgotPasswordRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> MessageResponse:
    AuthService(db, settings).request_password_reset(payload.email, meta=meta)
    detail_msg = (
        "Reset instructions have been dispatched via configured SMTP."
        if settings.smtp_configured
        else "Reset token recorded; configure SMTP_* environment variables to send outbound emails."
    )
    return MessageResponse(
        message="If an active account matches that email, password reset instructions have been processed.",
        detail=detail_msg,
    )


@router.post(
    "/reset-password",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Complete password reset using a valid reset token",
)
async def reset_password(
    payload: ResetPasswordRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> MessageResponse:
    AuthService(db, settings).reset_password(payload, meta=meta)
    return MessageResponse(message="Password has been reset successfully.")
