"""
ERP Integration endpoints (`/api/v1/erp`).
"""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import (
    RequestContextMeta,
    get_request_meta,
    require_permissions,
)
from app.db.models.user import User
from app.db.session import get_db
from app.schemas.erp import (
    ERPIntegrationCreateRequest,
    ERPIntegrationResponse,
    ERPSyncLogResponse,
    ERPSyncStatusSummaryResponse,
)
from app.services.erp_service import ERPService

router = APIRouter(prefix="/erp", tags=["ERP Integration"])


@router.post(
    "/integrations",
    response_model=ERPIntegrationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Configure an ERP integration profile for the organization",
)
async def create_erp_integration(
    payload: ERPIntegrationCreateRequest,
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("erp:configure")),
    db: Session = Depends(get_db),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> ERPIntegrationResponse:
    return ERPService(db).create_integration(
        current_user, payload, meta=meta, organization_id=organization_id
    )


@router.get(
    "/integrations",
    response_model=list[ERPIntegrationResponse],
    status_code=status.HTTP_200_OK,
    summary="List configured ERP integrations for the organization",
)
async def list_erp_integrations(
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("erp:export")),
    db: Session = Depends(get_db),
) -> list[ERPIntegrationResponse]:
    return ERPService(db).list_integrations(
        current_user, organization_id=organization_id
    )


@router.post(
    "/export/{invoice_id}",
    response_model=ERPSyncLogResponse,
    status_code=status.HTTP_200_OK,
    summary="Export an approved invoice to the configured ERP adapter",
)
async def export_invoice_to_erp(
    invoice_id: int,
    integration_id: int | None = Query(default=None, ge=1),
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("erp:export")),
    db: Session = Depends(get_db),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> ERPSyncLogResponse:
    return ERPService(db).export_invoice(
        current_user,
        invoice_id,
        meta=meta,
        integration_id=integration_id,
        organization_id=organization_id,
    )


@router.post(
    "/retry/{sync_log_id}",
    response_model=ERPSyncLogResponse,
    status_code=status.HTTP_200_OK,
    summary="Retry a failed ERP export attempt",
)
async def retry_erp_sync(
    sync_log_id: int,
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("erp:export")),
    db: Session = Depends(get_db),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> ERPSyncLogResponse:
    return ERPService(db).retry_sync(
        current_user, sync_log_id, meta=meta, organization_id=organization_id
    )


@router.get(
    "/sync-status/{invoice_id}",
    response_model=ERPSyncStatusSummaryResponse,
    status_code=status.HTTP_200_OK,
    summary="Get ERP synchronization status and attempt history for an invoice",
)
async def get_erp_sync_status(
    invoice_id: int,
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("erp:export")),
    db: Session = Depends(get_db),
) -> ERPSyncStatusSummaryResponse:
    return ERPService(db).get_sync_status(
        current_user, invoice_id, organization_id=organization_id
    )
