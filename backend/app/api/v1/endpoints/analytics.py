"""
Analytics API endpoints (`/api/v1/analytics`).
"""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import require_permissions
from app.db.models.user import User
from app.db.session import get_db
from app.schemas.analytics import (
    AnalyticsOverviewResponse,
    InvoiceBreakdownResponse,
    ProcessingPerformanceResponse,
)
from app.services.analytics_service import AnalyticsService

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.get(
    "/overview",
    response_model=AnalyticsOverviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Get real-time invoice and financial KPI overview",
)
async def get_analytics_overview(
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("analytics:read")),
    db: Session = Depends(get_db),
) -> AnalyticsOverviewResponse:
    return AnalyticsService(db).get_overview(
        current_user, organization_id=organization_id
    )


@router.get(
    "/invoices",
    response_model=InvoiceBreakdownResponse,
    status_code=status.HTTP_200_OK,
    summary="Get vendor spend, source channel, currency, and daily invoice breakdowns",
)
async def get_invoice_analytics(
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("analytics:read")),
    db: Session = Depends(get_db),
) -> InvoiceBreakdownResponse:
    return AnalyticsService(db).get_invoice_breakdown(
        current_user, organization_id=organization_id
    )


@router.get(
    "/processing-performance",
    response_model=ProcessingPerformanceResponse,
    status_code=status.HTTP_200_OK,
    summary="Get agent timings, fallback usage, validation errors, and ERP sync stats",
)
async def get_processing_performance(
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("analytics:read")),
    db: Session = Depends(get_db),
) -> ProcessingPerformanceResponse:
    return AnalyticsService(db).get_processing_performance(
        current_user, organization_id=organization_id
    )
