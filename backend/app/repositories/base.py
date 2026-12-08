"""
Base repository pattern for organization-scoped database access.

Why this file exists:
- Keeping SQL queries inside `repositories/` instead of inside API endpoints makes
  code easier to read, test, and reuse across HTTP handlers and Celery workers.
- `TenantRepository` enforces `organization_id` filtering on every lookup so one
  organization can NEVER accidentally read or delete another organization's data.
"""

from typing import Generic, TypeVar

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.base import Base

ModelT = TypeVar("ModelT", bound=Base)


class TenantRepository(Generic[ModelT]):
    """Generic CRUD repository enforcing organization-level data isolation."""

    def __init__(self, db: Session, model: type[ModelT]) -> None:
        self.db = db
        self.model = model

    def get_by_id_for_org(self, record_id: int, organization_id: int) -> ModelT | None:
        """Fetch a single record ONLY if it belongs to `organization_id`."""
        stmt = select(self.model).where(
            self.model.id == record_id,  # type: ignore[attr-defined]
            self.model.organization_id == organization_id,  # type: ignore[attr-defined]
        )
        return self.db.scalar(stmt)

    def list_for_org(
        self,
        organization_id: int,
        *,
        offset: int = 0,
        limit: int = 50,
    ) -> list[ModelT]:
        """List paginated records belonging strictly to `organization_id`."""
        stmt = (
            select(self.model)
            .where(self.model.organization_id == organization_id)  # type: ignore[attr-defined]
            .order_by(self.model.id.desc())  # type: ignore[attr-defined]
            .offset(offset)
            .limit(limit)
        )
        return list(self.db.scalars(stmt).all())
