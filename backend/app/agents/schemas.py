"""
Structured Input & Output schemas for all 8 InvoMind AI Agents + Phase 9 Anomaly API.

Agents communicate strictly through typed Pydantic schemas so every handoff
is inspectable, auditable, and easy for students to understand.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


# --- Agent 1: Classification ---
class ClassificationInput(BaseModel):
    invoice_id: int
    document_type: str
    raw_text: str
    vendor_name: str | None = None
    vendor_gstin: str | None = None


class ClassificationOutput(BaseModel):
    invoice_type: str  # tax_invoice, proforma_invoice, credit_note, utility_bill, general_invoice
    document_format: str
    expense_category: str
    identified_vendor_name: str | None = None
    identified_vendor_gstin: str | None = None
    confidence: float


# --- Agent 2: Data Extraction ---
class ExtractionAgentInput(BaseModel):
    invoice_id: int
    raw_text: str
    base_confidence: float = 0.90


class ExtractionAgentOutput(BaseModel):
    structured_payload: dict[str, Any]
    missing_fields: list[str]
    confidence_score: float


# --- Agent 3: Validation ---
class ValidationAgentInput(BaseModel):
    invoice_id: int
    organization_id: int


class ValidationAgentOutput(BaseModel):
    validation_status: Literal["passed", "passed_with_warnings", "failed"]
    errors: list[dict[str, str]]
    warnings: list[dict[str, str]]
    confidence_score: float
    requires_manual_review: bool


# --- Agent 4: Duplicate Detection ---
class DuplicateAgentInput(BaseModel):
    invoice_id: int
    organization_id: int


class DuplicateAgentOutput(BaseModel):
    status: str
    matched_invoice_id: int | None = None
    duplicate_probability: float
    hash_matched: bool
    match_reasons: list[str]


# --- Agent 5: Fraud & Anomaly Detection (Phase 9) ---
class AnomalyFlagSchema(BaseModel):
    code: str
    severity: Literal["low", "medium", "high"]
    description: str


class AnomalyAgentInput(BaseModel):
    invoice_id: int
    organization_id: int


class AnomalyAgentOutput(BaseModel):
    risk_score: float = Field(..., ge=0.0, le=1.0)
    risk_level: Literal["low", "medium", "high", "critical"]
    requires_manual_review: bool
    flags: list[AnomalyFlagSchema] = Field(default_factory=list)
    explanation: str


class AnomalyResultResponse(BaseModel):
    """API response schema for Phase 9 anomaly detection endpoints."""

    model_config = ConfigDict(from_attributes=True)

    id: int | None = None
    invoice_id: int
    risk_score: float
    risk_level: Literal["low", "medium", "high", "critical"]
    requires_manual_review: bool
    flags: list[AnomalyFlagSchema] = Field(default_factory=list)
    explanation: str | None = None
    created_at: datetime | None = None


# --- Agent 6: Approval Routing ---
class ApprovalAgentInput(BaseModel):
    invoice_id: int
    organization_id: int
    total_amount: Decimal
    validation_status: str
    duplicate_status: str
    anomaly_risk_score: float
    confidence_score: float


class ApprovalAgentOutput(BaseModel):
    recommended_action: Literal["manual_review", "finance_manager_review", "ready_for_standard_approval"]
    required_role: str
    priority: Literal["low", "normal", "high", "urgent"]
    assigned_reviewer_id: int | None = None
    routing_reason: str
    auto_approval_permitted: bool = False


# --- Agent 7: ERP Integration ---
class ERPAgentInput(BaseModel):
    invoice_id: int
    organization_id: int
    invoice_status: str


class ERPAgentOutput(BaseModel):
    eligible_for_export: bool
    sync_status: str
    external_reference_id: str | None = None
    message: str


# --- Agent 8: Reporting ---
class ReportingAgentInput(BaseModel):
    organization_id: int


class ReportingAgentOutput(BaseModel):
    total_invoices: int
    pending_review_count: int
    approved_count: int
    failed_validation_count: int
    top_validation_failures: list[dict[str, Any]]
    summary: str


# --- Execution Trace & Pipeline Responses ---
class AgentExecutionResponse(BaseModel):
    """API view of a single recorded agent execution."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    invoice_id: int | None = None
    agent_name: str
    execution_status: str
    model_used: str | None = None
    used_fallback: bool
    attempt_count: int
    duration_ms: float | None = None
    error_message: str | None = None
    output_payload: dict[str, Any] | None = None
    created_at: datetime


class PipelineRunResponse(BaseModel):
    """Summary returned when the full LangGraph multi-agent workflow executes."""

    invoice_id: int
    final_invoice_status: str
    requires_manual_review: bool
    classification: ClassificationOutput
    validation: ValidationAgentOutput
    duplicate: DuplicateAgentOutput
    anomaly: AnomalyAgentOutput
    approval_routing: ApprovalAgentOutput
    agent_executions: list[AgentExecutionResponse]
