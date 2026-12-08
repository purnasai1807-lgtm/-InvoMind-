"""
Pydantic schemas for Approval Workflow and Notification Modules (Phase 10).
"""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ApprovalDecisionRequest(BaseModel):
    """Comment/reason submitted when approving, rejecting, or requesting corrections."""

    comment: str = Field(..., min_length=2, max_length=1000)


class ApprovalAssignRequest(BaseModel):
    """Assign an invoice approval task to a specific active reviewer in the same org."""

    reviewer_user_id: int = Field(..., ge=1)
    priority: Literal["low", "normal", "high", "urgent"] | None = None
    comment: str | None = Field(default=None, max_length=500)


class ApprovalHistoryItemResponse(BaseModel):
    """Single immutable audit entry on an approval workflow."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    workflow_id: int
    invoice_id: int
    actor_user_id: int | None = None
    action: str
    previous_status: str | None = None
    new_status: str
    comment: str | None = None
    created_at: datetime


class ApprovalWorkflowResponse(BaseModel):
    """Detailed approval workflow state for an invoice."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    invoice_id: int
    organization_id: int
    assigned_reviewer_id: int | None = None
    status: str
    required_role: str | None = None
    priority: str
    auto_routed_reason: str | None = None
    due_at: datetime | None = None
    decided_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    history_entries: list[ApprovalHistoryItemResponse] = Field(default_factory=list)


class PendingApprovalItem(BaseModel):
    """Summary item shown in the pending approvals queue."""

    workflow_id: int
    invoice_id: int
    invoice_number: str | None = None
    total_amount: Decimal
    currency: str
    invoice_status: str
    workflow_status: str
    priority: str
    assigned_reviewer_id: int | None = None
    required_role: str | None = None
    auto_routed_reason: str | None = None
    created_at: datetime


class PaginatedPendingApprovalsResponse(BaseModel):
    items: list[PendingApprovalItem]
    total: int
    page: int
    page_size: int


class NotificationResponse(BaseModel):
    """User notification item."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    invoice_id: int | None = None
    notification_type: str
    title: str
    message: str
    channel: str
    is_read: bool
    read_at: datetime | None = None
    created_at: datetime


class PaginatedNotificationsResponse(BaseModel):
    items: list[NotificationResponse]
    total: int
    unread_count: int
