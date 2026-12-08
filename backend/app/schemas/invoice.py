"""
Pydantic schemas for Invoice Upload, Document Storage, History, and Email Intake (Phase 4+).
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class InvoiceDocumentResponse(BaseModel):
    """Metadata for an uploaded invoice file (storage_path kept internal/safe)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    invoice_id: int
    original_filename: str
    stored_filename: str
    mime_type: str
    file_extension: str
    file_size_bytes: int
    file_sha256: str
    document_type: str
    page_count: int | None = None
    upload_status: str
    failure_reason: str | None = None
    email_message_id: str | None = None
    email_sender: str | None = None
    created_at: datetime


class InvoiceItemResponse(BaseModel):
    """Line item belonging to an invoice."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    line_number: int
    description: str
    hsn_sac_code: str | None = None
    quantity: Decimal
    unit_price: Decimal
    tax_percentage: Decimal
    cgst_amount: Decimal
    sgst_amount: Decimal
    igst_amount: Decimal
    line_total: Decimal


class InvoiceListItem(BaseModel):
    """Compact invoice summary returned in paginated lists and upload responses."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    organization_id: int
    vendor_id: int | None = None
    invoice_number: str | None = None
    purchase_order_number: str | None = None
    invoice_date: date | None = None
    due_date: date | None = None
    currency: str
    subtotal_amount: Decimal
    total_tax_amount: Decimal
    total_amount: Decimal
    source_channel: str
    status: str
    current_stage: str
    overall_confidence: float | None = None
    requires_manual_review: bool
    created_at: datetime
    updated_at: datetime


class InvoiceDetailResponse(InvoiceListItem):
    """Detailed invoice view including documents, items, and processing error info."""

    uploaded_by_user_id: int | None = None
    cgst_amount: Decimal
    sgst_amount: Decimal
    igst_amount: Decimal
    payment_terms: str | None = None
    processing_error: str | None = None
    processed_at: datetime | None = None
    approved_at: datetime | None = None
    documents: list[InvoiceDocumentResponse] = Field(default_factory=list)
    items: list[InvoiceItemResponse] = Field(default_factory=list)


class InvoiceUploadResponse(BaseModel):
    """Returned when a single invoice file is uploaded."""

    invoice: InvoiceListItem
    document: InvoiceDocumentResponse
    message: str


class BulkUploadFailure(BaseModel):
    """Tracks a single file that failed validation during bulk upload."""

    filename: str
    error_code: str
    reason: str


class BulkUploadResponse(BaseModel):
    """Summary returned by bulk/multi-file invoice upload."""

    total_files: int
    uploaded_count: int
    failed_count: int
    uploaded: list[InvoiceUploadResponse]
    failed: list[BulkUploadFailure]


class PaginatedInvoicesResponse(BaseModel):
    """Paginated list of invoices."""

    items: list[InvoiceListItem]
    total: int
    page: int
    page_size: int


class UploadHistoryItem(BaseModel):
    """Unified upload history entry covering stored documents and failed upload attempts."""

    event_type: str  # "stored" or "failed"
    filename: str
    invoice_id: int | None = None
    document_id: int | None = None
    file_sha256: str | None = None
    file_size_bytes: int | None = None
    source_channel: str | None = None
    failure_reason: str | None = None
    uploaded_by_user_id: int | None = None
    timestamp: datetime


class PaginatedUploadHistoryResponse(BaseModel):
    """Paginated upload history including failed attempts."""

    items: list[UploadHistoryItem]
    total: int
    page: int
    page_size: int


class EmailSyncResponse(BaseModel):
    """Summary of an email-based invoice intake run."""

    messages_scanned: int
    invoices_ingested: int
    attachments_failed: int
    ingested_invoice_ids: list[int]
    failures: list[BulkUploadFailure]
    details: dict[str, Any] = Field(default_factory=dict)


class InvoiceLineItemInput(BaseModel):
    """Editable line item payload for manual invoice correction."""

    line_number: int = Field(default=1, ge=1)
    description: str = Field(..., min_length=1, max_length=1000)
    hsn_sac_code: str | None = Field(default=None, max_length=32)
    quantity: Decimal = Field(default=Decimal("1.000"))
    unit_price: Decimal = Field(default=Decimal("0.00"))
    tax_percentage: Decimal = Field(default=Decimal("0.00"))
    cgst_amount: Decimal = Field(default=Decimal("0.00"))
    sgst_amount: Decimal = Field(default=Decimal("0.00"))
    igst_amount: Decimal = Field(default=Decimal("0.00"))
    line_total: Decimal = Field(default=Decimal("0.00"))


class InvoiceUpdateRequest(BaseModel):
    """Manual correction payload when fixing OCR errors or rejected invoices."""

    invoice_number: str | None = Field(default=None, max_length=100)
    purchase_order_number: str | None = Field(default=None, max_length=100)
    invoice_date: date | None = None
    due_date: date | None = None
    currency: str | None = Field(default=None, min_length=3, max_length=10)
    vendor_id: int | None = Field(default=None, ge=1)
    subtotal_amount: Decimal | None = None
    cgst_amount: Decimal | None = None
    sgst_amount: Decimal | None = None
    igst_amount: Decimal | None = None
    total_tax_amount: Decimal | None = None
    total_amount: Decimal | None = None
    payment_terms: str | None = Field(default=None, max_length=500)
    items: list[InvoiceLineItemInput] | None = None
    correction_note: str | None = Field(
        default=None,
        max_length=1000,
        description="Reviewer audit note explaining why fields or line items were corrected.",
    )
