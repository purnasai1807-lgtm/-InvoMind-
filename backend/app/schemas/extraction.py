"""
Pydantic schemas for OCR Processing & Structured Invoice Extraction (Phase 5).
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ExtractedLineItemSchema(BaseModel):
    """Structured line item extracted from an invoice document."""

    line_number: int = 1
    description: str
    hsn_sac_code: str | None = None
    quantity: Decimal = Decimal("1.000")
    unit_price: Decimal = Decimal("0.00")
    tax_percentage: Decimal = Decimal("0.00")
    cgst_amount: Decimal = Decimal("0.00")
    sgst_amount: Decimal = Decimal("0.00")
    igst_amount: Decimal = Decimal("0.00")
    line_total: Decimal = Decimal("0.00")


class ExtractedInvoicePayload(BaseModel):
    """Complete structured invoice representation required by Section 5."""

    invoice_number: str | None = None
    invoice_date: date | None = None
    due_date: date | None = None
    vendor_name: str | None = None
    vendor_address: str | None = None
    vendor_gstin: str | None = None
    buyer_name: str | None = None
    buyer_address: str | None = None
    buyer_gstin: str | None = None
    purchase_order_number: str | None = None
    currency: str = "INR"
    items: list[ExtractedLineItemSchema] = Field(default_factory=list)
    subtotal_amount: Decimal | None = None
    cgst_amount: Decimal = Decimal("0.00")
    sgst_amount: Decimal = Decimal("0.00")
    igst_amount: Decimal = Decimal("0.00")
    total_tax_amount: Decimal | None = None
    total_amount: Decimal | None = None
    payment_terms: str | None = None


class ExtractionResponse(BaseModel):
    """API response returned by `/invoices/{id}/process` and `/invoices/{id}/extraction`."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    invoice_id: int
    document_id: int | None = None
    extraction_method: str
    confidence_score: float
    field_confidences: dict[str, float] | None = None
    missing_fields: list[str] = Field(default_factory=list)
    structured_payload: dict[str, Any]
    vendor_name: str | None = None
    vendor_address: str | None = None
    vendor_gstin: str | None = None
    buyer_name: str | None = None
    buyer_address: str | None = None
    buyer_gstin: str | None = None
    raw_text_preview: str | None = None
    created_at: datetime


class ProcessingStatusResponse(BaseModel):
    """Current invoice processing stage and diagnostic summary."""

    invoice_id: int
    status: str
    current_stage: str
    overall_confidence: float | None = None
    requires_manual_review: bool
    processing_error: str | None = None
    processed_at: datetime | None = None
    extraction_available: bool
    validation_available: bool
    duplicate_check_available: bool
    anomaly_check_available: bool
