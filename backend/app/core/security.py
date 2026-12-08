"""
Security utilities: password hashing (Argon2), JWT access/refresh tokens,
and cryptographically secure reset token helpers.

Why this file exists:
- Keeping all cryptography in one well-tested module avoids subtle mistakes like
  comparing raw passwords, accepting refresh tokens on protected endpoints, or
  storing plain reset tokens in the database.
"""

import hashlib
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from jwt import InvalidTokenError

from app.core.config import Settings
from app.core.exceptions import UnauthorizedException

# Argon2id is the modern OWASP-recommended password hashing algorithm.
_password_hasher = PasswordHasher()


def ensure_utc(dt: datetime) -> datetime:
    """
    Normalize a datetime to timezone-aware UTC.

    SQLite strips `tzinfo` when reading `DateTime(timezone=True)` columns back,
    whereas PostgreSQL preserves it. Normalizing here prevents `TypeError` on comparison.
    """
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def hash_password(plain_password: str) -> str:
    """Hash a user password using Argon2id with an automatic per-password salt."""
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Safely verify a plain-text password against a stored Argon2 hash."""
    if not plain_password or not password_hash:
        return False
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_password_rehash(password_hash: str) -> bool:
    """Check if an older Argon2 hash should be upgraded on the user's next login."""
    try:
        return _password_hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


def validate_password_strength(password: str) -> list[str]:
    """
    Validate minimum password complexity rules.

    Returns a list of human-readable error strings (empty list means strong enough).
    """
    errors: list[str] = []
    if len(password) < 8:
        errors.append("Password must be at least 8 characters long.")
    if len(password) > 128:
        errors.append("Password must not exceed 128 characters.")
    if not re.search(r"[A-Z]", password):
        errors.append("Password must include at least one uppercase letter.")
    if not re.search(r"[a-z]", password):
        errors.append("Password must include at least one lowercase letter.")
    if not re.search(r"\d", password):
        errors.append("Password must include at least one number.")
    return errors


def hash_token(raw_token: str) -> str:
    """Create a deterministic SHA-256 hex digest for storing opaque tokens safely."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_password_reset_token() -> tuple[str, str]:
    """
    Generate a high-entropy URL-safe reset token and its SHA-256 hash.

    Returns:
        `(raw_token, token_hash)` — only `token_hash` is persisted to the database.
    """
    raw_token = secrets.token_urlsafe(32)
    return raw_token, hash_token(raw_token)


def create_access_token(
    *,
    user_id: int,
    role_name: str,
    organization_id: int | None,
    settings: Settings,
) -> tuple[str, int]:
    """
    Create a short-lived signed JWT access token.

    Returns:
        `(encoded_jwt, expires_in_seconds)`
    """
    now = datetime.now(timezone.utc)
    expires_delta = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    expires_at = now + expires_delta

    payload: dict[str, Any] = {
        "sub": str(user_id),
        "type": "access",
        "role": role_name,
        "org_id": organization_id,
        "jti": str(uuid.uuid4()),
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    encoded = jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    return encoded, int(expires_delta.total_seconds())


def create_refresh_token(*, user_id: int, settings: Settings) -> tuple[str, str]:
    """
    Create a long-lived signed JWT refresh token with a unique `jti`.

    Returns:
        `(encoded_jwt, jti)` so callers can store `hash_token(jti)` for revocation.
    """
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    jti = str(uuid.uuid4())

    payload: dict[str, Any] = {
        "sub": str(user_id),
        "type": "refresh",
        "jti": jti,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    encoded = jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    return encoded, jti


def decode_jwt_token(
    token: str,
    *,
    settings: Settings,
    expected_type: Literal["access", "refresh"],
) -> dict[str, Any]:
    """
    Verify JWT signature, expiration, and token type (`access` vs `refresh`).

    Raises `UnauthorizedException` with a safe generic message on any failure.
    """
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
            options={"require": ["sub", "type", "exp", "jti"]},
        )
    except InvalidTokenError as exc:
        raise UnauthorizedException("Invalid or expired authentication token.") from exc

    if payload.get("type") != expected_type:
        raise UnauthorizedException("Invalid authentication token type.")

    return payload
