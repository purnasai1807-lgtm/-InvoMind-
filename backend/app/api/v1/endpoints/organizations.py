"""
Organization Management endpoints.
"""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import (
    RequestContextMeta,
    get_current_user,
    get_request_meta,
    require_roles,
)
from app.db.models.user import User
from app.db.session import get_db
from app.schemas.organization import (
    OrganizationCreateRequest,
    OrganizationResponse,
    OrganizationUpdateRequest,
    PaginatedOrganizationsResponse,
)
from app.services.organization_service import OrganizationService

router = APIRouter(prefix="/organizations", tags=["Organizations"])


@router.get(
    "/me",
    response_model=OrganizationResponse,
    status_code=status.HTTP_200_OK,
    summary="Get the authenticated user's own organization",
)
async def get_my_organization(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrganizationResponse:
    return OrganizationService(db).get_my_organization(current_user)


@router.get(
    "",
    response_model=PaginatedOrganizationsResponse,
    status_code=status.HTTP_200_OK,
    summary="List all organizations (Super Admin only)",
)
async def list_organizations(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    is_active: bool | None = Query(default=None),
    search: str | None = Query(default=None, max_length=100),
    current_user: User = Depends(require_roles("super_admin")),
    db: Session = Depends(get_db),
) -> PaginatedOrganizationsResponse:
    return OrganizationService(db).list_organizations(
        current_user,
        page=page,
        page_size=page_size,
        is_active=is_active,
        search=search,
    )


@router.post(
    "",
    response_model=OrganizationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new organization (Super Admin only)",
)
async def create_organization(
    payload: OrganizationCreateRequest,
    current_user: User = Depends(require_roles("super_admin")),
    db: Session = Depends(get_db),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> OrganizationResponse:
    return OrganizationService(db).create_organization(current_user, payload, meta=meta)


@router.patch(
    "/{organization_id}",
    response_model=OrganizationResponse,
    status_code=status.HTTP_200_OK,
    summary="Update organization profile (Org Admin for own org, or Super Admin)",
)
async def update_organization(
    organization_id: int,
    payload: OrganizationUpdateRequest,
    current_user: User = Depends(require_roles("super_admin", "organization_admin")),
    db: Session = Depends(get_db),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> OrganizationResponse:
    return OrganizationService(db).update_organization(
        current_user, organization_id, payload, meta=meta
    )
