"""
Pydantic schemas for Duplicate Invoice Detection (Phase 7).
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class DuplicateCheckResponse(BaseModel):
    """Structured duplicate detection result."""

    model_config = ConfigDict(from_attributes=True)

    id: int | None = None
    invoice_id: int
    matched_invoice_id: int | None = None
    status: Literal[
        "no_duplicate",
        "possible_duplicate",
        "confirmed_duplicate",
        "manual_investigation",
    ]
    summary_label: str
    duplicate_probability: float
    hash_matched: bool
    match_reasons: list[str] = Field(default_factory=list)
    resolved_by_user_id: int | None = None
    resolution_notes: str | None = None
    created_at: datetime | None = None


class DuplicateResolveRequest(BaseModel):
    """Authorized reviewer resolution for flagged duplicate records."""

    resolution: Literal["not_duplicate", "confirmed_duplicate"]
    resolution_notes: str = Field(..., min_length=3, max_length=1000)
