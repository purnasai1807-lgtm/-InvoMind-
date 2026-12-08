"""
Background Processing & Job Status endpoints (Phase 12).
"""

from fastapi import APIRouter, BackgroundTasks, Body, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.api.dependencies import (
    RequestContextMeta,
    get_request_meta,
    require_permissions,
)
from app.core.config import Settings, get_settings
from app.db.models.user import User
from app.db.session import SessionLocal, get_db
from app.services.task_service import (
    BackgroundTaskService,
    BulkEnqueueResponse,
    EnqueueJobResponse,
    JobStatusResponse,
)

router = APIRouter(tags=["Background Jobs"])


@router.post(
    "/invoices/{invoice_id}/enqueue",
    response_model=EnqueueJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Queue an invoice for asynchronous background processing",
)
async def enqueue_invoice_processing(
    invoice_id: int,
    request: Request,
    background_tasks: BackgroundTasks,
    force: bool = Query(default=False),
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("invoices:process")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> EnqueueJobResponse:
    session_factory = getattr(request.app.state, "db_session_factory", SessionLocal)
    return BackgroundTaskService(db, settings, session_factory).enqueue_invoice_processing(
        current_user,
        invoice_id,
        background_tasks=background_tasks,
        meta=meta,
        force=force,
        organization_id=organization_id,
    )


@router.post(
    "/invoices/bulk-enqueue",
    response_model=BulkEnqueueResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Queue multiple invoices for background processing",
)
async def bulk_enqueue_invoices(
    request: Request,
    background_tasks: BackgroundTasks,
    invoice_ids: list[int] = Body(..., embed=True),
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("invoices:process")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> BulkEnqueueResponse:
    session_factory = getattr(request.app.state, "db_session_factory", SessionLocal)
    svc = BackgroundTaskService(db, settings, session_factory)
    jobs = [
        svc.enqueue_invoice_processing(
            current_user,
            inv_id,
            background_tasks=background_tasks,
            meta=meta,
            organization_id=organization_id,
        )
        for inv_id in invoice_ids
    ]
    return BulkEnqueueResponse(
        total_requested=len(invoice_ids),
        queued_count=len(jobs),
        jobs=jobs,
    )


@router.get(
    "/jobs/{task_id}",
    response_model=JobStatusResponse,
    status_code=status.HTTP_200_OK,
    summary="Check status and output of a background processing job",
)
async def get_background_job_status(
    task_id: str,
    request: Request,
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("invoices:read")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> JobStatusResponse:
    session_factory = getattr(request.app.state, "db_session_factory", SessionLocal)
    return BackgroundTaskService(db, settings, session_factory).get_job_status(
        current_user, task_id, organization_id=organization_id
    )
