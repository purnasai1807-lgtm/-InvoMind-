"""
User Management endpoints with RBAC permission checks and organization isolation.
"""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import (
    RequestContextMeta,
    get_current_user,
    get_request_meta,
    require_permissions,
)
from app.db.models.user import User
from app.db.session import get_db
from app.schemas.user import (
    PaginatedUsersResponse,
    UserCreateRequest,
    UserProfileUpdateRequest,
    UserResponse,
    UserUpdateRequest,
)
from app.services.auth_service import serialize_user
from app.services.user_service import UserService

router = APIRouter(prefix="/users", tags=["Users"])


@router.get(
    "/me",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
    summary="Get the currently authenticated user's profile and permissions",
)
async def get_my_profile(current_user: User = Depends(get_current_user)) -> UserResponse:
    return serialize_user(current_user)


@router.patch(
    "/me",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
    summary="Update current user's display name",
)
async def update_my_profile(
    payload: UserProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> UserResponse:
    return UserService(db).update_own_profile(current_user, payload, meta=meta)


@router.get(
    "",
    response_model=PaginatedUsersResponse,
    status_code=status.HTTP_200_OK,
    summary="List users within the organization (or across orgs for Super Admin)",
)
async def list_users(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    organization_id: int | None = Query(default=None, ge=1),
    is_active: bool | None = Query(default=None),
    role_name: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=100),
    current_user: User = Depends(require_permissions("users:read")),
    db: Session = Depends(get_db),
) -> PaginatedUsersResponse:
    return UserService(db).list_users(
        current_user,
        page=page,
        page_size=page_size,
        organization_id=organization_id,
        is_active=is_active,
        role_name=role_name,
        search=search,
    )


@router.post(
    "",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new user inside the organization",
)
async def create_user(
    payload: UserCreateRequest,
    current_user: User = Depends(require_permissions("users:manage")),
    db: Session = Depends(get_db),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> UserResponse:
    return UserService(db).create_user(current_user, payload, meta=meta)


@router.get(
    "/{user_id}",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
    summary="Fetch a specific user by ID (organization-scoped)",
)
async def get_user_by_id(
    user_id: int,
    current_user: User = Depends(require_permissions("users:read")),
    db: Session = Depends(get_db),
) -> UserResponse:
    return UserService(db).get_user(current_user, user_id)


@router.patch(
    "/{user_id}",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
    summary="Update a user's name, role, or activation state",
)
async def update_user(
    user_id: int,
    payload: UserUpdateRequest,
    current_user: User = Depends(require_permissions("users:manage")),
    db: Session = Depends(get_db),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> UserResponse:
    return UserService(db).update_user(current_user, user_id, payload, meta=meta)


@router.post(
    "/{user_id}/activate",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
    summary="Activate a deactivated user account",
)
async def activate_user(
    user_id: int,
    current_user: User = Depends(require_permissions("users:manage")),
    db: Session = Depends(get_db),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> UserResponse:
    return UserService(db).update_user(
        current_user, user_id, UserUpdateRequest(is_active=True), meta=meta
    )


@router.post(
    "/{user_id}/deactivate",
    response_model=UserResponse,
    status_code=status.HTTP_200_OK,
    summary="Deactivate a user account and revoke active refresh tokens",
)
async def deactivate_user(
    user_id: int,
    current_user: User = Depends(require_permissions("users:manage")),
    db: Session = Depends(get_db),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> UserResponse:
    return UserService(db).update_user(
        current_user, user_id, UserUpdateRequest(is_active=False), meta=meta
    )
