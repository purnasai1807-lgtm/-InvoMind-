"""
Pydantic schemas for Invoice Validation Engine (Phase 6).
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ValidationIssue(BaseModel):
    """Structured validation error or warning explaining what failed and why."""

    code: str
    field: str
    message: str


class ValidationResponse(BaseModel):
    """Structured validation result matching Section 7 specification."""

    model_config = ConfigDict(from_attributes=True)

    id: int | None = None
    invoice_id: int
    validation_status: Literal["passed", "passed_with_warnings", "failed"]
    errors: list[ValidationIssue] = Field(default_factory=list)
    warnings: list[ValidationIssue] = Field(default_factory=list)
    checks_executed: list[str] = Field(default_factory=list)
    confidence_score: float
    requires_manual_review: bool
    created_at: datetime | None = None
