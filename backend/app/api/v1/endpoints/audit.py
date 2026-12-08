"""
Audit Logs API endpoint (`/api/v1/audit-logs`).
"""

from datetime import date

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import require_permissions
from app.db.models.user import User
from app.db.session import get_db
from app.schemas.analytics import PaginatedAuditLogsResponse
from app.services.analytics_service import AnalyticsService

router = APIRouter(prefix="/audit-logs", tags=["Audit Logs"])


@router.get(
    "",
    response_model=PaginatedAuditLogsResponse,
    status_code=status.HTTP_200_OK,
    summary="Query organization-isolated security and workflow audit logs",
)
async def list_audit_logs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    organization_id: int | None = Query(default=None, ge=1),
    action: str | None = Query(default=None),
    resource_type: str | None = Query(default=None),
    user_id: int | None = Query(default=None, ge=1),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    current_user: User = Depends(require_permissions("audit:read")),
    db: Session = Depends(get_db),
) -> PaginatedAuditLogsResponse:
    return AnalyticsService(db).list_audit_logs(
        current_user,
        page=page,
        page_size=page_size,
        organization_id=organization_id,
        action=action,
        resource_type=resource_type,
        user_id=user_id,
        date_from=date_from,
        date_to=date_to,
    )
