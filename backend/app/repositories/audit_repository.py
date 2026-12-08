"""
Repository for recording security and compliance audit trail events.
"""

from typing import Any

from sqlalchemy.orm import Session

from app.db.models.system import AuditLog


class AuditLogRepository:
    """Writes immutable audit records for authentication, user, and org actions."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def log_event(
        self,
        *,
        action: str,
        resource_type: str,
        resource_id: str | int | None = None,
        organization_id: int | None = None,
        user_id: int | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
        request_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> AuditLog:
        """Stage a new `AuditLog` entry inside the current database transaction."""
        entry = AuditLog(
            organization_id=organization_id,
            user_id=user_id,
            action=action,
            resource_type=resource_type,
            resource_id=str(resource_id) if resource_id is not None else None,
            ip_address=ip_address,
            user_agent=user_agent[:255] if user_agent else None,
            request_id=request_id,
            details=details,
        )
        self.db.add(entry)
        return entry
