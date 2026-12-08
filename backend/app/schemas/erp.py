"""
Pydantic schemas for ERP Integration Module (Phase 11).
"""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ERPIntegrationCreateRequest(BaseModel):
    """Register an ERP connection configuration for an organization."""

    name: str = Field(..., min_length=2, max_length=100)
    adapter_type: Literal["mock_erp", "generic_webhook"] = "mock_erp"
    base_url: str | None = Field(default=None, max_length=255)
    auth_type: Literal["none", "api_key", "bearer_token", "basic"] = "api_key"
    api_key_env_var: str | None = Field(
        default=None,
        max_length=100,
        description="Name of environment variable holding the ERP secret (never store raw secret in DB config if avoidable).",
    )
    extra_config: dict[str, Any] = Field(default_factory=dict)


class ERPIntegrationResponse(BaseModel):
    """Safe view of an ERP configuration (secrets masked)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    organization_id: int
    name: str
    adapter_type: str
    base_url: str | None = None
    auth_type: str
    is_active: bool
    last_tested_at: datetime | None = None
    created_at: datetime


class ERPSyncLogResponse(BaseModel):
    """Audit record of an ERP export attempt."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    invoice_id: int
    integration_id: int | None = None
    sync_status: str
    external_reference_id: str | None = None
    mapped_payload: dict[str, Any] | None = None
    response_payload: dict[str, Any] | None = None
    error_message: str | None = None
    retry_count: int
    synced_at: datetime | None = None
    created_at: datetime


class ERPSyncStatusSummaryResponse(BaseModel):
    """Current ERP export status and full attempt history for an invoice."""

    invoice_id: int
    invoice_status: str
    latest_sync: ERPSyncLogResponse | None = None
    attempts: list[ERPSyncLogResponse] = Field(default_factory=list)
