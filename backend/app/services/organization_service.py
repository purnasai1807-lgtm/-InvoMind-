"""
Organization Management service.
"""

from sqlalchemy.orm import Session

from app.api.dependencies import RequestContextMeta
from app.core.exceptions import (
    BadRequestException,
    ConflictException,
    ForbiddenException,
    NotFoundException,
)
from app.db.models.organization import Organization
from app.db.models.user import User
from app.repositories.audit_repository import AuditLogRepository
from app.repositories.organization_repository import OrganizationRepository
from app.schemas.organization import (
    OrganizationCreateRequest,
    OrganizationResponse,
    OrganizationUpdateRequest,
    PaginatedOrganizationsResponse,
)
from app.services.auth_service import slugify_org_name


class OrganizationService:
    """Manages multi-tenant organizations and tenant-level updates."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.orgs = OrganizationRepository(db)
        self.audit = AuditLogRepository(db)

    @staticmethod
    def _is_super_admin(user: User) -> bool:
        return user.role.name == "super_admin"

    def get_my_organization(self, current_user: User) -> OrganizationResponse:
        if current_user.organization_id is None:
            raise BadRequestException(
                "Platform Super Admin accounts are not tied to a single organization."
            )
        org = self.orgs.get_by_id(current_user.organization_id)
        if org is None:
            raise NotFoundException("Organization not found.")
        return OrganizationResponse.model_validate(org)

    def list_organizations(
        self,
        current_user: User,
        *,
        page: int,
        page_size: int,
        is_active: bool | None = None,
        search: str | None = None,
    ) -> PaginatedOrganizationsResponse:
        if not self._is_super_admin(current_user):
            raise ForbiddenException("Only Super Admin can list all organizations.")

        offset = (page - 1) * page_size
        items, total = self.orgs.list_paginated(
            offset=offset, limit=page_size, is_active=is_active, search=search
        )
        return PaginatedOrganizationsResponse(
            items=[OrganizationResponse.model_validate(org) for org in items],
            total=total,
            page=page,
            page_size=page_size,
        )

    def create_organization(
        self,
        current_user: User,
        payload: OrganizationCreateRequest,
        *,
        meta: RequestContextMeta,
    ) -> OrganizationResponse:
        if not self._is_super_admin(current_user):
            raise ForbiddenException("Only Super Admin can create organizations directly.")

        slug = (
            payload.slug.strip().lower()
            if payload.slug
            else slugify_org_name(payload.name)
        )
        if self.orgs.get_by_slug(slug) is not None:
            raise ConflictException(f"Organization slug '{slug}' is already in use.")

        org = Organization(
            name=payload.name.strip(),
            slug=slug,
            gstin=payload.gstin.strip().upper() if payload.gstin else None,
            email=payload.email.strip().lower() if payload.email else None,
            phone=payload.phone.strip() if payload.phone else None,
            address=payload.address.strip() if payload.address else None,
            is_active=True,
        )
        self.orgs.create(org)
        self.audit.log_event(
            action="organization.created",
            resource_type="organization",
            resource_id=org.id,
            organization_id=org.id,
            user_id=current_user.id,
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
            request_id=meta.request_id,
        )
        self.db.commit()
        self.db.refresh(org)
        return OrganizationResponse.model_validate(org)

    def update_organization(
        self,
        current_user: User,
        organization_id: int,
        payload: OrganizationUpdateRequest,
        *,
        meta: RequestContextMeta,
    ) -> OrganizationResponse:
        is_super = self._is_super_admin(current_user)
        if not is_super:
            if (
                current_user.role.name != "organization_admin"
                or current_user.organization_id != organization_id
            ):
                raise ForbiddenException("You are not authorized to modify this organization.")
            if payload.is_active is not None:
                raise ForbiddenException(
                    "Only a Super Admin can activate or deactivate an organization."
                )

        org = self.orgs.get_by_id(organization_id)
        if org is None:
            raise NotFoundException(f"Organization {organization_id} was not found.")

        if payload.name is not None:
            org.name = payload.name.strip()
        if payload.gstin is not None:
            org.gstin = payload.gstin.strip().upper()
        if payload.email is not None:
            org.email = payload.email.strip().lower()
        if payload.phone is not None:
            org.phone = payload.phone.strip()
        if payload.address is not None:
            org.address = payload.address.strip()
        if payload.is_active is not None:
            org.is_active = payload.is_active

        self.audit.log_event(
            action="organization.updated",
            resource_type="organization",
            resource_id=org.id,
            organization_id=org.id,
            user_id=current_user.id,
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
            request_id=meta.request_id,
        )
        self.db.commit()
        self.db.refresh(org)
        return OrganizationResponse.model_validate(org)
