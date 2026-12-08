"""
Approval Workflow endpoints (`/api/v1/approvals`).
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
from app.schemas.approval import (
    ApprovalAssignRequest,
    ApprovalDecisionRequest,
    ApprovalWorkflowResponse,
    PaginatedPendingApprovalsResponse,
)
from app.services.approval_service import ApprovalService

router = APIRouter(prefix="/approvals", tags=["Approvals"])


@router.get(
    "/pending",
    response_model=PaginatedPendingApprovalsResponse,
    status_code=status.HTTP_200_OK,
    summary="List pending invoice approvals for the organization",
)
async def list_pending_approvals(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    priority: str | None = Query(default=None),
    assigned_to_me: bool = Query(default=False),
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("approvals:review")),
    db: Session = Depends(get_db),
) -> PaginatedPendingApprovalsResponse:
    return ApprovalService(db).list_pending_approvals(
        current_user,
        page=page,
        page_size=page_size,
        priority=priority,
        assigned_to_me=assigned_to_me,
        organization_id=organization_id,
    )


@router.post(
    "/{invoice_id}/approve",
    response_model=ApprovalWorkflowResponse,
    status_code=status.HTTP_200_OK,
    summary="Approve an invoice (blocked if critical validation failed or confirmed duplicate)",
)
async def approve_invoice(
    invoice_id: int,
    payload: ApprovalDecisionRequest,
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("approvals:decide")),
    db: Session = Depends(get_db),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> ApprovalWorkflowResponse:
    return ApprovalService(db).approve_invoice(
        current_user, invoice_id, payload, meta=meta, organization_id=organization_id
    )


@router.post(
    "/{invoice_id}/reject",
    response_model=ApprovalWorkflowResponse,
    status_code=status.HTTP_200_OK,
    summary="Reject an invoice with a mandatory reason",
)
async def reject_invoice(
    invoice_id: int,
    payload: ApprovalDecisionRequest,
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("approvals:decide")),
    db: Session = Depends(get_db),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> ApprovalWorkflowResponse:
    return ApprovalService(db).reject_invoice(
        current_user, invoice_id, payload, meta=meta, organization_id=organization_id
    )


@router.post(
    "/{invoice_id}/request-corrections",
    response_model=ApprovalWorkflowResponse,
    status_code=status.HTTP_200_OK,
    summary="Send an invoice back for corrections",
)
async def request_invoice_corrections(
    invoice_id: int,
    payload: ApprovalDecisionRequest,
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("approvals:review")),
    db: Session = Depends(get_db),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> ApprovalWorkflowResponse:
    return ApprovalService(db).request_corrections(
        current_user, invoice_id, payload, meta=meta, organization_id=organization_id
    )


@router.post(
    "/{invoice_id}/assign",
    response_model=ApprovalWorkflowResponse,
    status_code=status.HTTP_200_OK,
    summary="Assign an invoice to an authorized reviewer in the same organization",
)
async def assign_invoice_reviewer(
    invoice_id: int,
    payload: ApprovalAssignRequest,
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("approvals:review")),
    db: Session = Depends(get_db),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> ApprovalWorkflowResponse:
    return ApprovalService(db).assign_reviewer(
        current_user, invoice_id, payload, meta=meta, organization_id=organization_id
    )


@router.get(
    "/{invoice_id}/history",
    response_model=ApprovalWorkflowResponse,
    status_code=status.HTTP_200_OK,
    summary="Get full approval workflow state and history for an invoice",
)
async def get_approval_history(
    invoice_id: int,
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("invoices:read")),
    db: Session = Depends(get_db),
) -> ApprovalWorkflowResponse:
    return ApprovalService(db).get_workflow_with_history(
        current_user, invoice_id, organization_id=organization_id
    )
