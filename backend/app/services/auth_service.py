"""
Authentication service: registration, login, token rotation, logout,
password change, and forgot/reset password workflows.
"""

import re
import secrets
from datetime import timedelta

from sqlalchemy.orm import Session

from app.api.dependencies import RequestContextMeta
from app.core.config import Settings
from app.core.exceptions import (
    BadRequestException,
    ConflictException,
    ForbiddenException,
    UnauthorizedException,
)
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_jwt_token,
    ensure_utc,
    generate_password_reset_token,
    hash_password,
    hash_token,
    needs_password_rehash,
    validate_password_strength,
    verify_password,
)
from app.db.base import utc_now
from app.db.models.organization import Organization
from app.db.models.user import User
from app.db.seed import seed_roles_and_permissions
from app.integrations.email_sender import SMTPEmailSender
from app.repositories.audit_repository import AuditLogRepository
from app.repositories.organization_repository import OrganizationRepository
from app.repositories.user_repository import UserRepository
from app.schemas.auth import (
    AuthResponse,
    ChangePasswordRequest,
    LoginRequest,
    RegisterRequest,
    ResetPasswordRequest,
    TokenPair,
)
from app.schemas.organization import OrganizationSummary
from app.schemas.user import UserResponse


def serialize_user(user: User) -> UserResponse:
    """Convert a SQLAlchemy `User` ORM object into a safe `UserResponse` schema."""
    org_summary = (
        OrganizationSummary.model_validate(user.organization)
        if user.organization is not None
        else None
    )
    return UserResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role_name=user.role.name,
        role_display_name=user.role.display_name,
        permissions=sorted(perm.code for perm in user.role.permissions),
        organization_id=user.organization_id,
        organization=org_summary,
        is_active=user.is_active,
        is_verified=user.is_verified,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
        updated_at=user.updated_at,
    )


def slugify_org_name(name: str) -> str:
    """Create a clean lowercase URL slug from an organization name."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    return slug[:100] or f"org-{secrets.token_hex(3)}"


class AuthService:
    """Coordinates authentication workflows and security audit logging."""

    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.users = UserRepository(db)
        self.orgs = OrganizationRepository(db)
        self.audit = AuditLogRepository(db)

    def _issue_token_pair(self, user: User) -> TokenPair:
        access_token, expires_in = create_access_token(
            user_id=user.id,
            role_name=user.role.name,
            organization_id=user.organization_id,
            settings=self.settings,
        )
        refresh_token, refresh_jti = create_refresh_token(
            user_id=user.id,
            settings=self.settings,
        )
        # Store only the SHA-256 digest of the refresh JTI so DB dumps cannot forge/replay tokens.
        user.refresh_token_jti = hash_token(refresh_jti)
        return TokenPair(
            access_token=access_token,
            refresh_token=refresh_token,
            token_type="bearer",
            expires_in=expires_in,
        )

    def register(
        self, payload: RegisterRequest, *, meta: RequestContextMeta
    ) -> AuthResponse:
        """
        Register a new organization and its initial Organization Admin user.

        Security note:
        Public registration NEVER allows choosing arbitrary `role_name` or joining
        an existing organization without an admin creating the user.
        """
        if self.users.get_role_by_name("organization_admin") is None:
            seed_roles_and_permissions(self.db)

        normalized_email = payload.email.strip().lower()
        if self.users.get_by_email(normalized_email) is not None:
            raise ConflictException("An account with this email address already exists.")

        pw_errors = validate_password_strength(payload.password)
        if pw_errors:
            raise BadRequestException(
                "Password does not meet complexity requirements.",
                details={"requirements": pw_errors},
            )

        if payload.organization_slug:
            org_slug = payload.organization_slug.strip().lower()
            if self.orgs.get_by_slug(org_slug) is not None:
                raise ConflictException("This organization slug is already taken.")
        else:
            base_slug = slugify_org_name(payload.organization_name)
            org_slug = base_slug
            if self.orgs.get_by_slug(org_slug) is not None:
                org_slug = f"{base_slug}-{secrets.token_hex(2)}"

        org_admin_role = self.users.get_role_by_name("organization_admin")
        assert org_admin_role is not None

        org = Organization(
            name=payload.organization_name.strip(),
            slug=org_slug,
            gstin=payload.organization_gstin.strip().upper()
            if payload.organization_gstin
            else None,
            email=normalized_email,
            is_active=True,
        )
        self.orgs.create(org)

        user = User(
            organization_id=org.id,
            role_id=org_admin_role.id,
            email=normalized_email,
            full_name=payload.full_name.strip(),
            password_hash=hash_password(payload.password),
            is_active=True,
            is_verified=False,
            last_login_at=utc_now(),
        )
        self.users.create(user)

        # Reload with full role + permissions + org context before issuing tokens
        loaded_user = self.users.get_by_id(user.id)
        assert loaded_user is not None

        tokens = self._issue_token_pair(loaded_user)
        self.audit.log_event(
            action="auth.registered",
            resource_type="user",
            resource_id=loaded_user.id,
            organization_id=org.id,
            user_id=loaded_user.id,
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
            request_id=meta.request_id,
            details={"role": loaded_user.role.name, "organization_slug": org.slug},
        )
        self.db.commit()
        self.db.refresh(loaded_user)

        return AuthResponse(user=serialize_user(loaded_user), tokens=tokens)

    def login(self, payload: LoginRequest, *, meta: RequestContextMeta) -> AuthResponse:
        """Authenticate an active user with email and password."""
        normalized_email = payload.email.strip().lower()
        user = self.users.get_by_email(normalized_email)

        if user is None or not verify_password(payload.password, user.password_hash):
            self.audit.log_event(
                action="auth.login_failed",
                resource_type="user",
                resource_id=user.id if user else None,
                organization_id=user.organization_id if user else None,
                user_id=user.id if user else None,
                ip_address=meta.ip_address,
                user_agent=meta.user_agent,
                request_id=meta.request_id,
                details={"reason": "invalid_credentials"},
            )
            self.db.commit()
            raise UnauthorizedException("Invalid email or password.")

        if not user.is_active:
            raise ForbiddenException("Your user account has been deactivated.")
        if user.organization_id is not None and (
            user.organization is None or not user.organization.is_active
        ):
            raise ForbiddenException("Your organization account is currently inactive.")

        if needs_password_rehash(user.password_hash):
            user.password_hash = hash_password(payload.password)

        user.last_login_at = utc_now()
        tokens = self._issue_token_pair(user)

        self.audit.log_event(
            action="auth.login",
            resource_type="user",
            resource_id=user.id,
            organization_id=user.organization_id,
            user_id=user.id,
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
            request_id=meta.request_id,
        )
        self.db.commit()
        self.db.refresh(user)

        return AuthResponse(user=serialize_user(user), tokens=tokens)

    def refresh_tokens(
        self, refresh_token: str, *, meta: RequestContextMeta
    ) -> TokenPair:
        """Validate and rotate a refresh token, rejecting revoked or replayed tokens."""
        payload = decode_jwt_token(
            refresh_token,
            settings=self.settings,
            expected_type="refresh",
        )
        try:
            user_id = int(payload["sub"])
            token_jti = str(payload["jti"])
        except (KeyError, TypeError, ValueError) as exc:
            raise UnauthorizedException("Malformed refresh token.") from exc

        user = self.users.get_by_id(user_id)
        if user is None or not user.is_active:
            raise UnauthorizedException("User account is unavailable or inactive.")
        if user.organization_id is not None and (
            user.organization is None or not user.organization.is_active
        ):
            raise ForbiddenException("Organization account is currently inactive.")

        if not user.refresh_token_jti or user.refresh_token_jti != hash_token(token_jti):
            raise UnauthorizedException("Refresh token has been revoked or already used.")

        tokens = self._issue_token_pair(user)
        self.audit.log_event(
            action="auth.token_refreshed",
            resource_type="user",
            resource_id=user.id,
            organization_id=user.organization_id,
            user_id=user.id,
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
            request_id=meta.request_id,
        )
        self.db.commit()
        return tokens

    def logout(self, current_user: User, *, meta: RequestContextMeta) -> None:
        """Revoke the user's active refresh token JTI."""
        current_user.refresh_token_jti = None
        self.audit.log_event(
            action="auth.logout",
            resource_type="user",
            resource_id=current_user.id,
            organization_id=current_user.organization_id,
            user_id=current_user.id,
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
            request_id=meta.request_id,
        )
        self.db.commit()

    def change_password(
        self,
        current_user: User,
        payload: ChangePasswordRequest,
        *,
        meta: RequestContextMeta,
    ) -> None:
        """Verify the current password, update to a strong new hash, and revoke active sessions."""
        if not verify_password(payload.current_password, current_user.password_hash):
            raise UnauthorizedException("Current password is incorrect.")

        if payload.current_password == payload.new_password:
            raise BadRequestException("New password must be different from your current password.")

        pw_errors = validate_password_strength(payload.new_password)
        if pw_errors:
            raise BadRequestException(
                "New password does not meet complexity requirements.",
                details={"requirements": pw_errors},
            )

        current_user.password_hash = hash_password(payload.new_password)
        current_user.refresh_token_jti = None
        self.audit.log_event(
            action="auth.password_changed",
            resource_type="user",
            resource_id=current_user.id,
            organization_id=current_user.organization_id,
            user_id=current_user.id,
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
            request_id=meta.request_id,
        )
        self.db.commit()

    def request_password_reset(
        self,
        email: str,
        *,
        meta: RequestContextMeta,
    ) -> str | None:
        """
        Generate and store a hashed password reset token if the active user exists.

        Security note:
        - Callers/API endpoints MUST NOT return the raw reset token in HTTP responses
          and MUST return the same generic message whether or not the email exists.
        - Returns the raw token internally ONLY so a future email delivery adapter
          (or automated unit tests) can dispatch it out-of-band.
        """
        user = self.users.get_by_email(email)
        if user is None or not user.is_active:
            return None

        raw_token, token_hash = generate_password_reset_token()
        user.password_reset_token_hash = token_hash
        user.password_reset_expires_at = utc_now() + timedelta(
            minutes=self.settings.PASSWORD_RESET_TOKEN_EXPIRE_MINUTES
        )
        self.audit.log_event(
            action="auth.password_reset_requested",
            resource_type="user",
            resource_id=user.id,
            organization_id=user.organization_id,
            user_id=user.id,
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
            request_id=meta.request_id,
        )
        self.db.commit()
        SMTPEmailSender(self.settings).send_email(
            to_email=user.email,
            subject="InvoMind Password Reset Request",
            body=(
                "Use the following single-use reset token to reset your password:\n\n"
                f"{raw_token}\n\n"
                f"This token expires in {self.settings.PASSWORD_RESET_TOKEN_EXPIRE_MINUTES} minutes."
            ),
        )
        return raw_token

    def reset_password(
        self,
        payload: ResetPasswordRequest,
        *,
        meta: RequestContextMeta,
    ) -> None:
        """Validate a single-use reset token, set the new password, and revoke sessions."""
        token_hash = hash_token(payload.token)
        user = self.users.get_by_reset_token_hash(token_hash)

        if (
            user is None
            or not user.is_active
            or user.password_reset_expires_at is None
            or ensure_utc(user.password_reset_expires_at) <= utc_now()
        ):
            raise BadRequestException("Invalid or expired password reset token.")

        pw_errors = validate_password_strength(payload.new_password)
        if pw_errors:
            raise BadRequestException(
                "New password does not meet complexity requirements.",
                details={"requirements": pw_errors},
            )

        user.password_hash = hash_password(payload.new_password)
        user.password_reset_token_hash = None
        user.password_reset_expires_at = None
        user.refresh_token_jti = None

        self.audit.log_event(
            action="auth.password_reset_completed",
            resource_type="user",
            resource_id=user.id,
            organization_id=user.organization_id,
            user_id=user.id,
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
            request_id=meta.request_id,
        )
        self.db.commit()
