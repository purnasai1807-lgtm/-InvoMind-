"""
Pydantic schemas for Organization Management endpoints.
"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class OrganizationSummary(BaseModel):
    """Compact organization reference embedded inside user responses."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str
    is_active: bool


class OrganizationResponse(BaseModel):
    """Full organization response schema."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str
    gstin: str | None = None
    email: str | None = None
    phone: str | None = None
    address: str | None = None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class OrganizationCreateRequest(BaseModel):
    """Request payload for creating a new organization (Super Admin)."""

    name: str = Field(..., min_length=2, max_length=200)
    slug: str | None = Field(default=None, min_length=2, max_length=120, pattern=r"^[a-z0-9-]+$")
    gstin: str | None = Field(default=None, max_length=20)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=40)
    address: str | None = Field(default=None, max_length=500)


class OrganizationUpdateRequest(BaseModel):
    """Request payload for updating an organization."""

    name: str | None = Field(default=None, min_length=2, max_length=200)
    gstin: str | None = Field(default=None, max_length=20)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=40)
    address: str | None = Field(default=None, max_length=500)
    is_active: bool | None = None


class PaginatedOrganizationsResponse(BaseModel):
    """Paginated list of organizations."""

    items: list[OrganizationResponse]
    total: int
    page: int
    page_size: int
