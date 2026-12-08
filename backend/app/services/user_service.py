"""
User Management service with strict organization isolation and RBAC protection.
"""

from sqlalchemy.orm import Session

from app.api.dependencies import RequestContextMeta
from app.core.exceptions import (
    BadRequestException,
    ConflictException,
    ForbiddenException,
    NotFoundException,
)
from app.core.security import hash_password, validate_password_strength
from app.db.models.user import User
from app.repositories.audit_repository import AuditLogRepository
from app.repositories.organization_repository import OrganizationRepository
from app.repositories.user_repository import UserRepository
from app.schemas.user import (
    PaginatedUsersResponse,
    UserCreateRequest,
    UserProfileUpdateRequest,
    UserResponse,
    UserUpdateRequest,
)
from app.services.auth_service import serialize_user


class UserService:
    """Manages user profiles, organization-scoped user administration, and status."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.users = UserRepository(db)
        self.orgs = OrganizationRepository(db)
        self.audit = AuditLogRepository(db)

    @staticmethod
    def _is_super_admin(user: User) -> bool:
        return user.role.name == "super_admin"

    def update_own_profile(
        self,
        current_user: User,
        payload: UserProfileUpdateRequest,
        *,
        meta: RequestContextMeta,
    ) -> UserResponse:
        """Allow any authenticated user to update their own display name."""
        current_user.full_name = payload.full_name.strip()
        self.audit.log_event(
            action="user.profile_updated",
            resource_type="user",
            resource_id=current_user.id,
            organization_id=current_user.organization_id,
            user_id=current_user.id,
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
            request_id=meta.request_id,
        )
        self.db.commit()
        self.db.refresh(current_user)
        return serialize_user(current_user)

    def list_users(
        self,
        current_user: User,
        *,
        page: int,
        page_size: int,
        organization_id: int | None = None,
        is_active: bool | None = None,
        role_name: str | None = None,
        search: str | None = None,
    ) -> PaginatedUsersResponse:
        """List users strictly within the caller's organization (unless Super Admin)."""
        if not self._is_super_admin(current_user):
            if (
                organization_id is not None
                and organization_id != current_user.organization_id
            ):
                raise ForbiddenException("Cannot access users from another organization.")
            target_org_id = current_user.organization_id
        else:
            target_org_id = organization_id

        offset = (page - 1) * page_size
        users, total = self.users.list_paginated(
            organization_id=target_org_id,
            offset=offset,
            limit=page_size,
            is_active=is_active,
            role_name=role_name,
            search=search,
        )
        return PaginatedUsersResponse(
            items=[serialize_user(u) for u in users],
            total=total,
            page=page,
            page_size=page_size,
        )

    def get_user(self, current_user: User, target_user_id: int) -> UserResponse:
        """Fetch a user by ID, enforcing organization-level isolation."""
        if self._is_super_admin(current_user):
            target = self.users.get_by_id(target_user_id)
        else:
            assert current_user.organization_id is not None
            target = self.users.get_by_id_for_org(
                target_user_id, current_user.organization_id
            )

        if target is None:
            raise NotFoundException(f"User {target_user_id} was not found.")
        return serialize_user(target)

    def create_user(
        self,
        current_user: User,
        payload: UserCreateRequest,
        *,
        meta: RequestContextMeta,
    ) -> UserResponse:
        """Create a new user within the caller's organization (or any org for Super Admin)."""
        is_super = self._is_super_admin(current_user)
        requested_role_name = payload.role_name.strip().lower()

        if requested_role_name == "super_admin" and not is_super:
            raise ForbiddenException("Only a Super Admin can assign the super_admin role.")

        role = self.users.get_role_by_name(requested_role_name)
        if role is None:
            raise BadRequestException(f"Unknown role '{payload.role_name}'.")

        if is_super:
            target_org_id = payload.organization_id
            if requested_role_name != "super_admin" and target_org_id is None:
                raise BadRequestException(
                    "Non-super-admin users must belong to an organization_id."
                )
        else:
            if (
                payload.organization_id is not None
                and payload.organization_id != current_user.organization_id
            ):
                raise ForbiddenException("Cannot create users inside another organization.")
            target_org_id = current_user.organization_id

        if target_org_id is not None and self.orgs.get_by_id(target_org_id) is None:
            raise NotFoundException(f"Organization {target_org_id} was not found.")

        normalized_email = payload.email.strip().lower()
        if self.users.get_by_email(normalized_email) is not None:
            raise ConflictException("A user with this email already exists.")

        pw_errors = validate_password_strength(payload.password)
        if pw_errors:
            raise BadRequestException(
                "Password does not meet complexity requirements.",
                details={"requirements": pw_errors},
            )

        user = User(
            organization_id=target_org_id,
            role_id=role.id,
            email=normalized_email,
            full_name=payload.full_name.strip(),
            password_hash=hash_password(payload.password),
            is_active=True,
            is_verified=False,
        )
        self.users.create(user)
        self.audit.log_event(
            action="user.created",
            resource_type="user",
            resource_id=user.id,
            organization_id=target_org_id,
            user_id=current_user.id,
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
            request_id=meta.request_id,
            details={"created_role": role.name},
        )
        self.db.commit()

        loaded = self.users.get_by_id(user.id)
        assert loaded is not None
        return serialize_user(loaded)

    def update_user(
        self,
        current_user: User,
        target_user_id: int,
        payload: UserUpdateRequest,
        *,
        meta: RequestContextMeta,
    ) -> UserResponse:
        """Update user name, role, or activation state with RBAC & tenant guards."""
        is_super = self._is_super_admin(current_user)
        if is_super:
            target = self.users.get_by_id(target_user_id)
        else:
            assert current_user.organization_id is not None
            target = self.users.get_by_id_for_org(
                target_user_id, current_user.organization_id
            )

        if target is None:
            raise NotFoundException(f"User {target_user_id} was not found.")

        if payload.full_name is not None:
            target.full_name = payload.full_name.strip()

        if payload.role_name is not None:
            new_role_name = payload.role_name.strip().lower()
            if new_role_name == "super_admin" and not is_super:
                raise ForbiddenException("Only a Super Admin can assign the super_admin role.")
            new_role = self.users.get_role_by_name(new_role_name)
            if new_role is None:
                raise BadRequestException(f"Unknown role '{payload.role_name}'.")
            target.role_id = new_role.id

        if payload.is_active is not None:
            if target.id == current_user.id and payload.is_active is False:
                raise BadRequestException("You cannot deactivate your own account.")
            target.is_active = payload.is_active
            if payload.is_active is False:
                # Immediately revoke refresh token so deactivated users cannot stay logged in.
                target.refresh_token_jti = None

        self.audit.log_event(
            action="user.updated",
            resource_type="user",
            resource_id=target.id,
            organization_id=target.organization_id,
            user_id=current_user.id,
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
            request_id=meta.request_id,
            details={
                "updated_fields": [
                    k for k, v in payload.model_dump().items() if v is not None
                ]
            },
        )
        self.db.commit()

        refreshed = self.users.get_by_id(target.id)
        assert refreshed is not None
        return serialize_user(refreshed)
