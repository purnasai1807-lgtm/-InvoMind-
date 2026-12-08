"""
Pydantic schemas for User Management endpoints.
Notice: sensitive fields (`password_hash`, `refresh_token_jti`, reset hashes)
are NEVER included in any response schema.
"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.schemas.organization import OrganizationSummary


class UserResponse(BaseModel):
    """Safe user profile and RBAC view returned by API endpoints."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    email: EmailStr
    full_name: str
    role_name: str
    role_display_name: str
    permissions: list[str]
    organization_id: int | None
    organization: OrganizationSummary | None = None
    is_active: bool
    is_verified: bool
    last_login_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class UserCreateRequest(BaseModel):
    """Payload used by an Organization Admin or Super Admin to create a user."""

    email: EmailStr
    full_name: str = Field(..., min_length=2, max_length=150)
    password: str = Field(..., min_length=8, max_length=128)
    role_name: str = Field(default="employee", min_length=2, max_length=64)
    organization_id: int | None = Field(
        default=None,
        description="Optional for Super Admin when targeting a specific org; ignored/checked for Org Admin.",
    )


class UserUpdateRequest(BaseModel):
    """Payload for updating a user's profile, role, or activation state."""

    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    role_name: str | None = Field(default=None, min_length=2, max_length=64)
    is_active: bool | None = None


class UserProfileUpdateRequest(BaseModel):
    """Payload for an authenticated user updating their own basic profile."""

    full_name: str = Field(..., min_length=2, max_length=150)


class PaginatedUsersResponse(BaseModel):
    """Paginated list of users."""

    items: list[UserResponse]
    total: int
    page: int
    page_size: int
