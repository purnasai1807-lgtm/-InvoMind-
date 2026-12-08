"""
Pydantic schemas for Analytics, Audit Logs, and Admin Management Modules (Phase 13).
"""

from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class AnalyticsOverviewResponse(BaseModel):
    """High-level organization financial & invoice pipeline KPIs."""

    organization_id: int
    total_invoices: int
    total_amount: Decimal
    approved_amount: Decimal
    status_breakdown: dict[str, int]
    pending_review_count: int
    approved_count: int
    rejected_count: int
    erp_synced_count: int
    duplicate_flagged_count: int
    high_risk_anomaly_count: int
    average_extraction_confidence: float | None = None


class VendorSpendSummary(BaseModel):
    vendor_id: int | None
    vendor_name: str
    invoice_count: int
    total_spend: Decimal


class InvoiceBreakdownResponse(BaseModel):
    """Detailed invoice distribution across vendors, sources, and currencies."""

    organization_id: int
    by_source_channel: dict[str, int]
    by_currency: dict[str, int]
    top_vendors: list[VendorSpendSummary]
    daily_upload_counts: dict[str, int]


class ValidationCodeCount(BaseModel):
    code: str
    count: int


class AgentTimingSummary(BaseModel):
    agent_name: str
    runs: int
    fallback_runs: int
    avg_duration_ms: float | None = None


class ProcessingPerformanceResponse(BaseModel):
    """Processing efficiency, validation error breakdown, turnaround times, and monitoring alerts."""

    organization_id: int
    total_validation_runs: int
    validation_passed_count: int
    validation_warning_count: int
    validation_failed_count: int
    top_validation_errors: list[ValidationCodeCount]
    top_missing_fields: list[ValidationCodeCount] = Field(default_factory=list)
    agent_performance: list[AgentTimingSummary]
    erp_sync_succeeded: int
    erp_sync_failed: int
    avg_seconds_to_processed: float | None = None
    avg_seconds_to_approved: float | None = None
    avg_seconds_to_erp_sync: float | None = None
    exception_breakdown: dict[str, int] = Field(default_factory=dict)
    bottlenecks: list[str] = Field(default_factory=list)


class AuditLogResponse(BaseModel):
    """Audit log entry returned by `/api/v1/audit-logs`."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    organization_id: int | None = None
    user_id: int | None = None
    action: str
    resource_type: str
    resource_id: str | None = None
    ip_address: str | None = None
    request_id: str | None = None
    details: dict[str, Any] | None = None
    created_at: datetime


class PaginatedAuditLogsResponse(BaseModel):
    items: list[AuditLogResponse]
    total: int
    page: int
    page_size: int


class AdminRoleSummary(BaseModel):
    id: int
    name: str
    display_name: str
    description: str | None = None
    permissions: list[str]


class AdminPlatformOverviewResponse(BaseModel):
    """Cross-organization summary restricted strictly to Super Admin."""

    total_organizations: int
    active_organizations: int
    total_users: int
    active_users: int
    total_invoices: int
    total_erp_synced_invoices: int
