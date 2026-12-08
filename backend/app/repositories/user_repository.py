"""
Repository for User and RBAC role queries with eager relationship loading.
"""

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.db.models.rbac import Role
from app.db.models.user import User


class UserRepository:
    """Encapsulates all SQLAlchemy queries for `users` and `roles`."""

    def __init__(self, db: Session) -> None:
        self.db = db

    @staticmethod
    def _with_auth_context():
        """Eager-load role, role permissions, and organization to avoid N+1 queries."""
        return (
            selectinload(User.role).selectinload(Role.permissions),
            joinedload(User.organization),
        )

    def get_by_id(self, user_id: int) -> User | None:
        stmt = (
            select(User)
            .options(*self._with_auth_context())
            .where(User.id == user_id)
        )
        return self.db.scalar(stmt)

    def get_by_id_for_org(self, user_id: int, organization_id: int) -> User | None:
        stmt = (
            select(User)
            .options(*self._with_auth_context())
            .where(User.id == user_id, User.organization_id == organization_id)
        )
        return self.db.scalar(stmt)

    def get_by_email(self, email: str) -> User | None:
        normalized = email.strip().lower()
        stmt = (
            select(User)
            .options(*self._with_auth_context())
            .where(User.email == normalized)
        )
        return self.db.scalar(stmt)

    def get_by_reset_token_hash(self, token_hash: str) -> User | None:
        stmt = (
            select(User)
            .options(*self._with_auth_context())
            .where(User.password_reset_token_hash == token_hash)
        )
        return self.db.scalar(stmt)

    def get_role_by_name(self, role_name: str) -> Role | None:
        stmt = (
            select(Role)
            .options(selectinload(Role.permissions))
            .where(Role.name == role_name.strip().lower())
        )
        return self.db.scalar(stmt)

    def list_paginated(
        self,
        *,
        organization_id: int | None = None,
        offset: int = 0,
        limit: int = 20,
        is_active: bool | None = None,
        role_name: str | None = None,
        search: str | None = None,
    ) -> tuple[list[User], int]:
        """Return paginated users filtered by organization, role, status, and search query."""
        stmt = select(User).options(*self._with_auth_context())
        count_stmt = select(func.count(User.id))

        filters = []
        if organization_id is not None:
            filters.append(User.organization_id == organization_id)
        if is_active is not None:
            filters.append(User.is_active == is_active)
        if role_name and role_name.strip():
            stmt = stmt.join(User.role)
            count_stmt = count_stmt.join(User.role)
            filters.append(Role.name == role_name.strip().lower())
        if search and search.strip():
            term = f"%{search.strip()}%"
            filters.append(or_(User.email.ilike(term), User.full_name.ilike(term)))

        if filters:
            stmt = stmt.where(*filters)
            count_stmt = count_stmt.where(*filters)

        total = self.db.scalar(count_stmt) or 0
        items = list(
            self.db.scalars(
                stmt.order_by(User.id.desc()).offset(offset).limit(limit)
            ).all()
        )
        return items, int(total)

    def create(self, user: User) -> User:
        self.db.add(user)
        self.db.flush()
        return user
