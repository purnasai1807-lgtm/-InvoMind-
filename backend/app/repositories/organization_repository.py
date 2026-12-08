"""
Repository for Organization CRUD and paginated queries.
"""

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.db.models.organization import Organization


class OrganizationRepository:
    """Encapsulates all SQLAlchemy queries for the `organizations` table."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, organization_id: int) -> Organization | None:
        return self.db.scalar(
            select(Organization).where(Organization.id == organization_id)
        )

    def get_by_slug(self, slug: str) -> Organization | None:
        return self.db.scalar(
            select(Organization).where(Organization.slug == slug.strip().lower())
        )

    def list_paginated(
        self,
        *,
        offset: int = 0,
        limit: int = 20,
        is_active: bool | None = None,
        search: str | None = None,
    ) -> tuple[list[Organization], int]:
        """Return `(items, total_count)` with optional status and search filtering."""
        stmt = select(Organization)
        count_stmt = select(func.count(Organization.id))

        filters = []
        if is_active is not None:
            filters.append(Organization.is_active == is_active)
        if search and search.strip():
            term = f"%{search.strip()}%"
            filters.append(
                or_(
                    Organization.name.ilike(term),
                    Organization.slug.ilike(term),
                    Organization.gstin.ilike(term),
                )
            )

        if filters:
            stmt = stmt.where(*filters)
            count_stmt = count_stmt.where(*filters)

        total = self.db.scalar(count_stmt) or 0
        items = list(
            self.db.scalars(
                stmt.order_by(Organization.id.desc()).offset(offset).limit(limit)
            ).all()
        )
        return items, int(total)

    def create(self, org: Organization) -> Organization:
        self.db.add(org)
        self.db.flush()
        return org
