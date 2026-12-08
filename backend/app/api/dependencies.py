"""
FastAPI dependencies for authentication, RBAC permissions, and request metadata.

Why this file exists:
- FastAPI's `Depends(...)` lets endpoints declaratively require a logged-in user,
  specific roles (`super_admin`, `finance_manager`), or granular permissions
  (`users:manage`, `invoices:approve`) without duplicating security checks in every route.
"""

from dataclasses import dataclass
from typing import Callable

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.exceptions import ForbiddenException, UnauthorizedException
from app.core.security import decode_jwt_token
from app.db.models.user import User
from app.db.session import get_db
from app.repositories.user_repository import UserRepository

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class RequestContextMeta:
    """Safe client metadata recorded in audit logs."""

    ip_address: str | None
    user_agent: str | None
    request_id: str | None


def get_request_meta(request: Request) -> RequestContextMeta:
    """Extract client IP, User-Agent, and correlation ID for audit trails."""
    client_host = request.client.host if request.client else None
    user_agent = request.headers.get("User-Agent")
    request_id = getattr(request.state, "request_id", None)
    return RequestContextMeta(
        ip_address=client_host,
        user_agent=user_agent,
        request_id=request_id,
    )


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> User:
    """
    Validate the Bearer JWT access token and load the active user from the database.

    Also enforces that:
    - The user account is active (`is_active == True`).
    - If the user belongs to an organization, that organization is also active.
    """
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthorizedException("Missing Bearer authentication token.")

    payload = decode_jwt_token(
        credentials.credentials,
        settings=settings,
        expected_type="access",
    )

    try:
        user_id = int(payload["sub"])
    except (KeyError, TypeError, ValueError) as exc:
        raise UnauthorizedException("Malformed authentication token subject.") from exc

    user = UserRepository(db).get_by_id(user_id)
    if user is None:
        raise UnauthorizedException("User account no longer exists.")
    if not user.is_active:
        raise ForbiddenException("Your user account has been deactivated.")
    if user.organization_id is not None and (
        user.organization is None or not user.organization.is_active
    ):
        raise ForbiddenException("Your organization account is currently inactive.")

    return user


def require_roles(*allowed_roles: str) -> Callable[[User], User]:
    """Dependency factory requiring the authenticated user to hold one of `allowed_roles`."""
    normalized_allowed = {role.strip().lower() for role in allowed_roles}

    def _dependency(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role.name.lower() not in normalized_allowed:
            raise ForbiddenException(
                "You do not have the required role to perform this action."
            )
        return current_user

    return _dependency


def require_permissions(*required_perms: str) -> Callable[[User], User]:
    """Dependency factory requiring ALL specified permission codes on the user's role."""
    required_set = set(required_perms)

    def _dependency(current_user: User = Depends(get_current_user)) -> User:
        user_perms = {perm.code for perm in current_user.role.permissions}
        if not required_set.issubset(user_perms):
            raise ForbiddenException(
                "You lack the required permission to perform this action."
            )
        return current_user

    return _dependency
