"""
Approval Workflow & Notification Service (Phase 10).

Implements:
- Pending approvals queue (paginated & filterable)
- Approve invoice (strictly blocks invoices with failed critical validation or confirmed duplicates)
- Reject invoice & Request corrections
- Assign reviewers (enforcing active reviewer within the same organization)
- Immutable approval history & in-app notifications
"""

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, selectinload

from app.api.dependencies import RequestContextMeta
from app.core.exceptions import BadRequestException, NotFoundException
from app.db.base import utc_now
from app.db.models.analysis import DuplicateRecord, ValidationResult
from app.db.models.invoice import Invoice
from app.db.models.system import Notification
from app.db.models.user import User
from app.db.models.workflow import ApprovalHistory, ApprovalWorkflow
from app.repositories.audit_repository import AuditLogRepository
from app.repositories.invoice_repository import InvoiceRepository
from app.repositories.user_repository import UserRepository
from app.schemas.approval import (
    ApprovalAssignRequest,
    ApprovalDecisionRequest,
    ApprovalHistoryItemResponse,
    ApprovalWorkflowResponse,
    NotificationResponse,
    PaginatedNotificationsResponse,
    PaginatedPendingApprovalsResponse,
    PendingApprovalItem,
)


class ApprovalService:
    """Manages invoice approval workflows, reviewer assignments, and notifications."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.invoices = InvoiceRepository(db)
        self.users = UserRepository(db)
        self.audit = AuditLogRepository(db)

    @staticmethod
    def _require_org_id(current_user: User, explicit_org_id: int | None = None) -> int:
        if current_user.organization_id is not None:
            return current_user.organization_id
        if explicit_org_id is not None:
            return explicit_org_id
        raise BadRequestException(
            "Super Admin must specify `organization_id` for approval operations."
        )

    def _get_or_create_workflow(
        self, invoice: Invoice, org_id: int, actor_id: int
    ) -> ApprovalWorkflow:
        workflow = self.db.scalar(
            select(ApprovalWorkflow)
            .options(selectinload(ApprovalWorkflow.history_entries))
            .where(
                ApprovalWorkflow.invoice_id == invoice.id,
                ApprovalWorkflow.organization_id == org_id,
            )
        )
        if workflow is None:
            workflow = ApprovalWorkflow(
                organization_id=org_id,
                invoice_id=invoice.id,
                status="pending",
                required_role="invoice_reviewer",
                priority="normal",
                auto_routed_reason="Created on manual approval action.",
            )
            self.db.add(workflow)
            self.db.flush()
            self.db.add(
                ApprovalHistory(
                    organization_id=org_id,
                    workflow_id=workflow.id,
                    invoice_id=invoice.id,
                    actor_user_id=actor_id,
                    action="workflow_initialized",
                    previous_status=None,
                    new_status="pending",
                    comment="Approval workflow initialized.",
                )
            )
            self.db.flush()
        return workflow

    def _notify_uploader(
        self,
        *,
        org_id: int,
        invoice: Invoice,
        notification_type: str,
        title: str,
        message: str,
    ) -> None:
        if invoice.uploaded_by_user_id is None:
            return
        self.db.add(
            Notification(
                organization_id=org_id,
                user_id=invoice.uploaded_by_user_id,
                invoice_id=invoice.id,
                notification_type=notification_type,
                title=title,
                message=message,
            )
        )

    def list_pending_approvals(
        self,
        current_user: User,
        *,
        page: int,
        page_size: int,
        priority: str | None = None,
        assigned_to_me: bool = False,
        organization_id: int | None = None,
    ) -> PaginatedPendingApprovalsResponse:
        org_id = self._require_org_id(current_user, organization_id)

        filters = [
            ApprovalWorkflow.organization_id == org_id,
            ApprovalWorkflow.status.in_(("pending", "in_review", "corrections_requested")),
        ]
        if priority:
            filters.append(ApprovalWorkflow.priority == priority.strip().lower())
        if assigned_to_me:
            filters.append(ApprovalWorkflow.assigned_reviewer_id == current_user.id)

        total = (
            self.db.scalar(
                select(func.count(ApprovalWorkflow.id)).where(*filters)
            )
            or 0
        )

        rows = self.db.execute(
            select(ApprovalWorkflow, Invoice)
            .join(Invoice, ApprovalWorkflow.invoice_id == Invoice.id)
            .where(*filters)
            .order_by(ApprovalWorkflow.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()

        items = [
            PendingApprovalItem(
                workflow_id=wf.id,
                invoice_id=inv.id,
                invoice_number=inv.invoice_number,
                total_amount=inv.total_amount,
                currency=inv.currency,
                invoice_status=inv.status,
                workflow_status=wf.status,
                priority=wf.priority,
                assigned_reviewer_id=wf.assigned_reviewer_id,
                required_role=wf.required_role,
                auto_routed_reason=wf.auto_routed_reason,
                created_at=wf.created_at,
            )
            for wf, inv in rows
        ]
        return PaginatedPendingApprovalsResponse(
            items=items, total=int(total), page=page, page_size=page_size
        )

    def approve_invoice(
        self,
        current_user: User,
        invoice_id: int,
        payload: ApprovalDecisionRequest,
        *,
        meta: RequestContextMeta,
        organization_id: int | None = None,
    ) -> ApprovalWorkflowResponse:
        org_id = self._require_org_id(current_user, organization_id)
        invoice = self.invoices.get_by_id_for_org(invoice_id, org_id, include_children=False)
        if invoice is None:
            raise NotFoundException(f"Invoice {invoice_id} was not found.")

        if invoice.status in ("approved", "erp_synced"):
            raise BadRequestException(f"Invoice {invoice_id} is already approved.")
        if invoice.status == "rejected":
            raise BadRequestException(
                "Rejected invoices cannot be approved directly; upload or request corrections first."
            )

        # Guard: Never approve invoices that failed critical validation or are confirmed duplicates
        latest_val = self.db.scalar(
            select(ValidationResult)
            .where(
                ValidationResult.invoice_id == invoice_id,
                ValidationResult.organization_id == org_id,
            )
            .order_by(ValidationResult.id.desc())
        )
        if latest_val is not None and latest_val.validation_status == "failed":
            raise BadRequestException(
                "Cannot approve an invoice with critical validation failures. Resolve validation errors first."
            )

        latest_dup = self.db.scalar(
            select(DuplicateRecord)
            .where(
                DuplicateRecord.invoice_id == invoice_id,
                DuplicateRecord.organization_id == org_id,
            )
            .order_by(DuplicateRecord.id.desc())
        )
        if latest_dup is not None and latest_dup.status == "confirmed_duplicate":
            raise BadRequestException(
                "Cannot approve a confirmed duplicate invoice."
            )

        workflow = self._get_or_create_workflow(invoice, org_id, current_user.id)
        prev_status = workflow.status
        now = utc_now()

        workflow.status = "approved"
        workflow.decided_at = now
        if workflow.assigned_reviewer_id is None:
            workflow.assigned_reviewer_id = current_user.id

        invoice.status = "approved"
        invoice.current_stage = "approved"
        invoice.requires_manual_review = False
        invoice.approved_at = now

        self.db.add(
            ApprovalHistory(
                organization_id=org_id,
                workflow_id=workflow.id,
                invoice_id=invoice.id,
                actor_user_id=current_user.id,
                action="approved",
                previous_status=prev_status,
                new_status="approved",
                comment=payload.comment.strip(),
            )
        )
        self._notify_uploader(
            org_id=org_id,
            invoice=invoice,
            notification_type="invoice_approved",
            title=f"Invoice #{invoice.id} approved",
            message=f"Approved by {current_user.full_name}: {payload.comment.strip()}",
        )
        self.audit.log_event(
            action="invoice.approved",
            resource_type="invoice",
            resource_id=invoice.id,
            organization_id=org_id,
            user_id=current_user.id,
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
            request_id=meta.request_id,
            details={"comment": payload.comment.strip()},
        )
        self.db.commit()
        return self.get_workflow_with_history(current_user, invoice_id, organization_id=org_id)

    def reject_invoice(
        self,
        current_user: User,
        invoice_id: int,
        payload: ApprovalDecisionRequest,
        *,
        meta: RequestContextMeta,
        organization_id: int | None = None,
    ) -> ApprovalWorkflowResponse:
        org_id = self._require_org_id(current_user, organization_id)
        invoice = self.invoices.get_by_id_for_org(invoice_id, org_id, include_children=False)
        if invoice is None:
            raise NotFoundException(f"Invoice {invoice_id} was not found.")
        if invoice.status == "erp_synced":
            raise BadRequestException("Cannot reject an invoice already synced to ERP.")

        workflow = self._get_or_create_workflow(invoice, org_id, current_user.id)
        prev_status = workflow.status
        now = utc_now()

        workflow.status = "rejected"
        workflow.decided_at = now
        invoice.status = "rejected"
        invoice.current_stage = "rejected"
        invoice.requires_manual_review = False

        self.db.add(
            ApprovalHistory(
                organization_id=org_id,
                workflow_id=workflow.id,
                invoice_id=invoice.id,
                actor_user_id=current_user.id,
                action="rejected",
                previous_status=prev_status,
                new_status="rejected",
                comment=payload.comment.strip(),
            )
        )
        self._notify_uploader(
            org_id=org_id,
            invoice=invoice,
            notification_type="invoice_rejected",
            title=f"Invoice #{invoice.id} rejected",
            message=f"Rejected by {current_user.full_name}: {payload.comment.strip()}",
        )
        self.audit.log_event(
            action="invoice.rejected",
            resource_type="invoice",
            resource_id=invoice.id,
            organization_id=org_id,
            user_id=current_user.id,
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
            request_id=meta.request_id,
            details={"reason": payload.comment.strip()},
        )
        self.db.commit()
        return self.get_workflow_with_history(current_user, invoice_id, organization_id=org_id)

    def request_corrections(
        self,
        current_user: User,
        invoice_id: int,
        payload: ApprovalDecisionRequest,
        *,
        meta: RequestContextMeta,
        organization_id: int | None = None,
    ) -> ApprovalWorkflowResponse:
        org_id = self._require_org_id(current_user, organization_id)
        invoice = self.invoices.get_by_id_for_org(invoice_id, org_id, include_children=False)
        if invoice is None:
            raise NotFoundException(f"Invoice {invoice_id} was not found.")
        if invoice.status in ("approved", "erp_synced"):
            raise BadRequestException(
                f"Cannot request corrections for an invoice in '{invoice.status}' status."
            )

        workflow = self._get_or_create_workflow(invoice, org_id, current_user.id)
        prev_status = workflow.status

        workflow.status = "corrections_requested"
        invoice.status = "changes_requested"
        invoice.current_stage = "corrections_requested"
        invoice.requires_manual_review = True

        self.db.add(
            ApprovalHistory(
                organization_id=org_id,
                workflow_id=workflow.id,
                invoice_id=invoice.id,
                actor_user_id=current_user.id,
                action="corrections_requested",
                previous_status=prev_status,
                new_status="corrections_requested",
                comment=payload.comment.strip(),
            )
        )
        self._notify_uploader(
            org_id=org_id,
            invoice=invoice,
            notification_type="corrections_requested",
            title=f"Corrections requested for Invoice #{invoice.id}",
            message=payload.comment.strip(),
        )
        self.audit.log_event(
            action="invoice.corrections_requested",
            resource_type="invoice",
            resource_id=invoice.id,
            organization_id=org_id,
            user_id=current_user.id,
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
            request_id=meta.request_id,
        )
        self.db.commit()
        return self.get_workflow_with_history(current_user, invoice_id, organization_id=org_id)

    def assign_reviewer(
        self,
        current_user: User,
        invoice_id: int,
        payload: ApprovalAssignRequest,
        *,
        meta: RequestContextMeta,
        organization_id: int | None = None,
    ) -> ApprovalWorkflowResponse:
        org_id = self._require_org_id(current_user, organization_id)
        invoice = self.invoices.get_by_id_for_org(invoice_id, org_id, include_children=False)
        if invoice is None:
            raise NotFoundException(f"Invoice {invoice_id} was not found.")

        reviewer = self.users.get_by_id_for_org(payload.reviewer_user_id, org_id)
        if reviewer is None or not reviewer.is_active:
            raise NotFoundException(
                f"Active reviewer user {payload.reviewer_user_id} was not found in this organization."
            )

        workflow = self._get_or_create_workflow(invoice, org_id, current_user.id)
        prev_status = workflow.status
        workflow.assigned_reviewer_id = reviewer.id
        if payload.priority:
            workflow.priority = payload.priority
        if workflow.status == "pending":
            workflow.status = "in_review"

        self.db.add(
            ApprovalHistory(
                organization_id=org_id,
                workflow_id=workflow.id,
                invoice_id=invoice.id,
                actor_user_id=current_user.id,
                action="assigned",
                previous_status=prev_status,
                new_status=workflow.status,
                comment=payload.comment or f"Assigned to {reviewer.full_name}.",
            )
        )
        self.db.add(
            Notification(
                organization_id=org_id,
                user_id=reviewer.id,
                invoice_id=invoice.id,
                notification_type="approval_assigned",
                title=f"Invoice #{invoice.id} assigned to you",
                message=payload.comment or "Please review and process this invoice.",
            )
        )
        self.audit.log_event(
            action="invoice.reviewer_assigned",
            resource_type="invoice",
            resource_id=invoice.id,
            organization_id=org_id,
            user_id=current_user.id,
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
            request_id=meta.request_id,
            details={"reviewer_user_id": reviewer.id},
        )
        self.db.commit()
        return self.get_workflow_with_history(current_user, invoice_id, organization_id=org_id)

    def get_workflow_with_history(
        self,
        current_user: User,
        invoice_id: int,
        *,
        organization_id: int | None = None,
    ) -> ApprovalWorkflowResponse:
        org_id = self._require_org_id(current_user, organization_id)
        workflow = self.db.scalar(
            select(ApprovalWorkflow)
            .where(
                ApprovalWorkflow.invoice_id == invoice_id,
                ApprovalWorkflow.organization_id == org_id,
            )
            .execution_options(populate_existing=True)
        )
        if workflow is None:
            raise NotFoundException(f"No approval workflow found for invoice {invoice_id}.")

        sorted_history = list(
            self.db.scalars(
                select(ApprovalHistory)
                .where(
                    ApprovalHistory.workflow_id == workflow.id,
                    ApprovalHistory.organization_id == org_id,
                )
                .order_by(ApprovalHistory.id.asc())
            ).all()
        )
        return ApprovalWorkflowResponse(
            id=workflow.id,
            invoice_id=workflow.invoice_id,
            organization_id=workflow.organization_id,
            assigned_reviewer_id=workflow.assigned_reviewer_id,
            status=workflow.status,
            required_role=workflow.required_role,
            priority=workflow.priority,
            auto_routed_reason=workflow.auto_routed_reason,
            due_at=workflow.due_at,
            decided_at=workflow.decided_at,
            created_at=workflow.created_at,
            updated_at=workflow.updated_at,
            history_entries=[
                ApprovalHistoryItemResponse.model_validate(h) for h in sorted_history
            ],
        )


class NotificationService:
    """Reads and marks user-scoped notifications within an organization."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def list_my_notifications(
        self, current_user: User, *, unread_only: bool = False, limit: int = 50
    ) -> PaginatedNotificationsResponse:
        if current_user.organization_id is None:
            return PaginatedNotificationsResponse(items=[], total=0, unread_count=0)

        filters = [
            Notification.organization_id == current_user.organization_id,
            Notification.user_id == current_user.id,
        ]
        unread_count = (
            self.db.scalar(
                select(func.count(Notification.id)).where(
                    *filters, Notification.is_read.is_(False)
                )
            )
            or 0
        )
        if unread_only:
            filters.append(Notification.is_read.is_(False))

        total = self.db.scalar(select(func.count(Notification.id)).where(*filters)) or 0
        items = list(
            self.db.scalars(
                select(Notification)
                .where(*filters)
                .order_by(Notification.id.desc())
                .limit(limit)
            ).all()
        )
        return PaginatedNotificationsResponse(
            items=[NotificationResponse.model_validate(n) for n in items],
            total=int(total),
            unread_count=int(unread_count),
        )

    def mark_as_read(self, current_user: User, notification_id: int) -> NotificationResponse:
        notif = self.db.scalar(
            select(Notification).where(
                Notification.id == notification_id,
                Notification.user_id == current_user.id,
                Notification.organization_id == current_user.organization_id,
            )
        )
        if notif is None:
            raise NotFoundException(f"Notification {notification_id} was not found.")
        if not notif.is_read:
            notif.is_read = True
            notif.read_at = utc_now()
            self.db.commit()
            self.db.refresh(notif)
        return NotificationResponse.model_validate(notif)

    def mark_all_as_read(self, current_user: User) -> int:
        if current_user.organization_id is None:
            return 0
        now = utc_now()
        result = self.db.execute(
            update(Notification)
            .where(
                Notification.user_id == current_user.id,
                Notification.organization_id == current_user.organization_id,
                Notification.is_read.is_(False),
            )
            .values(is_read=True, read_at=now)
        )
        self.db.commit()
        return int(result.rowcount or 0)
