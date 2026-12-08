"""
Admin Management endpoints (`/api/v1/admin`).
"""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, require_roles
from app.db.models.user import User
from app.db.session import get_db
from app.schemas.analytics import (
    AdminPlatformOverviewResponse,
    AdminRoleSummary,
)
from app.services.analytics_service import AnalyticsService

router = APIRouter(prefix="/admin", tags=["Admin Management"])


@router.get(
    "/overview",
    response_model=AdminPlatformOverviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Platform-wide metrics across all organizations (Super Admin only)",
)
async def get_platform_overview(
    _current_user: User = Depends(require_roles("super_admin")),
    db: Session = Depends(get_db),
) -> AdminPlatformOverviewResponse:
    return AnalyticsService(db).get_admin_platform_overview()


@router.get(
    "/roles",
    response_model=list[AdminRoleSummary],
    status_code=status.HTTP_200_OK,
    summary="List system RBAC roles and their mapped permission codes",
)
async def list_rbac_roles(
    _current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AdminRoleSummary]:
    return AnalyticsService(db).list_roles()
