"""
Vendor Management API endpoints (`/api/v1/vendors`).
"""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import (
    RequestContextMeta,
    get_request_meta,
    require_permissions,
)
from app.db.models.user import User
from app.db.session import get_db
from app.schemas.vendor import (
    PaginatedVendorsResponse,
    VendorCreateRequest,
    VendorResponse,
    VendorUpdateRequest,
)
from app.services.vendor_service import VendorService

router = APIRouter(prefix="/vendors", tags=["Vendors"])


@router.get(
    "",
    response_model=PaginatedVendorsResponse,
    status_code=status.HTTP_200_OK,
    summary="List organization vendors with search and verification filters",
)
async def list_vendors(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    is_verified: bool | None = Query(default=None),
    risk_tier: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=100),
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("invoices:read")),
    db: Session = Depends(get_db),
) -> PaginatedVendorsResponse:
    return VendorService(db).list_vendors(
        current_user,
        page=page,
        page_size=page_size,
        is_verified=is_verified,
        risk_tier=risk_tier,
        search=search,
        organization_id=organization_id,
    )


@router.post(
    "",
    response_model=VendorResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new vendor master record",
)
async def create_vendor(
    payload: VendorCreateRequest,
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("invoices:process")),
    db: Session = Depends(get_db),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> VendorResponse:
    return VendorService(db).create_vendor(
        current_user, payload, meta=meta, organization_id=organization_id
    )


@router.get(
    "/{vendor_id}",
    response_model=VendorResponse,
    status_code=status.HTTP_200_OK,
    summary="Get a vendor by ID",
)
async def get_vendor(
    vendor_id: int,
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("invoices:read")),
    db: Session = Depends(get_db),
) -> VendorResponse:
    return VendorService(db).get_vendor(
        current_user, vendor_id, organization_id=organization_id
    )


@router.patch(
    "/{vendor_id}",
    response_model=VendorResponse,
    status_code=status.HTTP_200_OK,
    summary="Update vendor details, GSTIN, ERP vendor code, or risk tier",
)
async def update_vendor(
    vendor_id: int,
    payload: VendorUpdateRequest,
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("invoices:process")),
    db: Session = Depends(get_db),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> VendorResponse:
    return VendorService(db).update_vendor(
        current_user, vendor_id, payload, meta=meta, organization_id=organization_id
    )


@router.post(
    "/{vendor_id}/verify",
    response_model=VendorResponse,
    status_code=status.HTTP_200_OK,
    summary="Mark a vendor as verified (Finance Manager / Reviewer / Org Admin)",
)
async def verify_vendor(
    vendor_id: int,
    verified: bool = Query(default=True),
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("approvals:decide")),
    db: Session = Depends(get_db),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> VendorResponse:
    return VendorService(db).verify_vendor(
        current_user,
        vendor_id,
        verified=verified,
        meta=meta,
        organization_id=organization_id,
    )
