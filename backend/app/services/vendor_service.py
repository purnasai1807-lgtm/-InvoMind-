"""
Vendor Management Service (organization-isolated CRUD & verification).
"""

import re

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.dependencies import RequestContextMeta
from app.core.exceptions import BadRequestException, ConflictException, NotFoundException
from app.db.models.user import User
from app.db.models.vendor import Vendor
from app.repositories.audit_repository import AuditLogRepository
from app.schemas.vendor import (
    PaginatedVendorsResponse,
    VendorCreateRequest,
    VendorResponse,
    VendorUpdateRequest,
)

_GSTIN_RE = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")


class VendorService:
    """Manages organization-scoped vendor master records and verification status."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.audit = AuditLogRepository(db)

    @staticmethod
    def _require_org_id(current_user: User, explicit_org_id: int | None = None) -> int:
        if current_user.organization_id is not None:
            return current_user.organization_id
        if explicit_org_id is not None:
            return explicit_org_id
        raise BadRequestException("Super Admin must specify `organization_id`.")

    @staticmethod
    def _validate_optional_gstin(gstin: str | None) -> str | None:
        if not gstin:
            return None
        cleaned = gstin.strip().upper()
        if not _GSTIN_RE.match(cleaned):
            raise BadRequestException(f"Invalid GSTIN format '{cleaned}'.")
        return cleaned

    def list_vendors(
        self,
        current_user: User,
        *,
        page: int,
        page_size: int,
        is_verified: bool | None = None,
        risk_tier: str | None = None,
        search: str | None = None,
        organization_id: int | None = None,
    ) -> PaginatedVendorsResponse:
        org_id = self._require_org_id(current_user, organization_id)
        filters = [Vendor.organization_id == org_id]
        if is_verified is not None:
            filters.append(Vendor.is_verified == is_verified)
        if risk_tier:
            filters.append(Vendor.risk_tier == risk_tier.strip().lower())
        if search and search.strip():
            term = f"%{search.strip()}%"
            filters.append(
                or_(
                    Vendor.name.ilike(term),
                    Vendor.gstin.ilike(term),
                    Vendor.erp_vendor_code.ilike(term),
                )
            )

        total = self.db.scalar(select(func.count(Vendor.id)).where(*filters)) or 0
        items = list(
            self.db.scalars(
                select(Vendor)
                .where(*filters)
                .order_by(Vendor.name.asc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).all()
        )
        return PaginatedVendorsResponse(
            items=[VendorResponse.model_validate(v) for v in items],
            total=int(total),
            page=page,
            page_size=page_size,
        )

    def get_vendor(
        self, current_user: User, vendor_id: int, *, organization_id: int | None = None
    ) -> VendorResponse:
        org_id = self._require_org_id(current_user, organization_id)
        vendor = self.db.scalar(
            select(Vendor).where(Vendor.id == vendor_id, Vendor.organization_id == org_id)
        )
        if vendor is None:
            raise NotFoundException(f"Vendor {vendor_id} was not found.")
        return VendorResponse.model_validate(vendor)

    def create_vendor(
        self,
        current_user: User,
        payload: VendorCreateRequest,
        *,
        meta: RequestContextMeta,
        organization_id: int | None = None,
    ) -> VendorResponse:
        org_id = self._require_org_id(current_user, organization_id)
        cleaned_gstin = self._validate_optional_gstin(payload.gstin)

        if cleaned_gstin:
            dup = self.db.scalar(
                select(Vendor).where(
                    Vendor.organization_id == org_id,
                    Vendor.gstin == cleaned_gstin,
                )
            )
            if dup is not None:
                raise ConflictException(f"Vendor with GSTIN '{cleaned_gstin}' already exists.")

        name = payload.name.strip()
        vendor = Vendor(
            organization_id=org_id,
            name=name,
            normalized_name=" ".join(name.lower().split()),
            gstin=cleaned_gstin,
            pan=payload.pan.strip().upper() if payload.pan else None,
            email=payload.email.strip().lower() if payload.email else None,
            phone=payload.phone.strip() if payload.phone else None,
            address=payload.address.strip() if payload.address else None,
            erp_vendor_code=payload.erp_vendor_code.strip() if payload.erp_vendor_code else None,
            is_verified=False,
            risk_tier="low",
        )
        self.db.add(vendor)
        self.db.flush()

        self.audit.log_event(
            action="vendor.created",
            resource_type="vendor",
            resource_id=vendor.id,
            organization_id=org_id,
            user_id=current_user.id,
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
            request_id=meta.request_id,
        )
        self.db.commit()
        self.db.refresh(vendor)
        return VendorResponse.model_validate(vendor)

    def update_vendor(
        self,
        current_user: User,
        vendor_id: int,
        payload: VendorUpdateRequest,
        *,
        meta: RequestContextMeta,
        organization_id: int | None = None,
    ) -> VendorResponse:
        org_id = self._require_org_id(current_user, organization_id)
        vendor = self.db.scalar(
            select(Vendor).where(Vendor.id == vendor_id, Vendor.organization_id == org_id)
        )
        if vendor is None:
            raise NotFoundException(f"Vendor {vendor_id} was not found.")

        if payload.name is not None:
            vendor.name = payload.name.strip()
            vendor.normalized_name = " ".join(vendor.name.lower().split())
        if payload.gstin is not None:
            cleaned_gstin = self._validate_optional_gstin(payload.gstin)
            if cleaned_gstin and cleaned_gstin != vendor.gstin:
                dup = self.db.scalar(
                    select(Vendor).where(
                        Vendor.organization_id == org_id,
                        Vendor.gstin == cleaned_gstin,
                        Vendor.id != vendor.id,
                    )
                )
                if dup is not None:
                    raise ConflictException(
                        f"Another vendor with GSTIN '{cleaned_gstin}' already exists."
                    )
            vendor.gstin = cleaned_gstin
        if payload.pan is not None:
            vendor.pan = payload.pan.strip().upper()
        if payload.email is not None:
            vendor.email = payload.email.strip().lower()
        if payload.phone is not None:
            vendor.phone = payload.phone.strip()
        if payload.address is not None:
            vendor.address = payload.address.strip()
        if payload.erp_vendor_code is not None:
            vendor.erp_vendor_code = payload.erp_vendor_code.strip()
        if payload.risk_tier is not None:
            vendor.risk_tier = payload.risk_tier

        self.audit.log_event(
            action="vendor.updated",
            resource_type="vendor",
            resource_id=vendor.id,
            organization_id=org_id,
            user_id=current_user.id,
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
            request_id=meta.request_id,
        )
        self.db.commit()
        self.db.refresh(vendor)
        return VendorResponse.model_validate(vendor)

    def verify_vendor(
        self,
        current_user: User,
        vendor_id: int,
        *,
        verified: bool = True,
        meta: RequestContextMeta,
        organization_id: int | None = None,
    ) -> VendorResponse:
        org_id = self._require_org_id(current_user, organization_id)
        vendor = self.db.scalar(
            select(Vendor).where(Vendor.id == vendor_id, Vendor.organization_id == org_id)
        )
        if vendor is None:
            raise NotFoundException(f"Vendor {vendor_id} was not found.")

        vendor.is_verified = verified
        self.audit.log_event(
            action="vendor.verified" if verified else "vendor.unverified",
            resource_type="vendor",
            resource_id=vendor.id,
            organization_id=org_id,
            user_id=current_user.id,
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
            request_id=meta.request_id,
        )
        self.db.commit()
        self.db.refresh(vendor)
        return VendorResponse.model_validate(vendor)
