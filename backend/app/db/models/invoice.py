"""
Core invoice models:
- `invoices`: Financial header & processing lifecycle state
- `invoice_items`: Individual line items on an invoice
- `invoice_documents`: Uploaded PDF/image files & SHA-256 hashes
- `extracted_invoice_data`: Raw OCR text, structured JSON & confidence scores

Why these four tables are separated:
- One invoice may have multiple line items, multiple uploaded/re-uploaded document
  versions, and multiple extraction attempts (e.g., OCR vs LLM fallback) without
  overwriting financial records.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.db.models.analysis import (
        AgentExecution,
        AnomalyResult,
        DuplicateRecord,
        ValidationResult,
    )
    from app.db.models.erp import ERPSyncLog
    from app.db.models.organization import Organization
    from app.db.models.user import User
    from app.db.models.vendor import Vendor
    from app.db.models.workflow import ApprovalWorkflow


class Invoice(Base, TimestampMixin):
    """Primary invoice record scoped strictly to an organization."""

    __tablename__ = "invoices"
    __table_args__ = (
        Index("ix_invoices_org_status", "organization_id", "status"),
        Index("ix_invoices_org_number", "organization_id", "invoice_number"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    vendor_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("vendors.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    uploaded_by_user_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # Core extracted/verified invoice header fields
    invoice_number: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    purchase_order_number: Mapped[str | None] = mapped_column(
        String(100), nullable=True, index=True
    )
    invoice_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    currency: Mapped[str] = mapped_column(String(10), default="INR", nullable=False)

    # Financial amounts use Numeric (Decimal in Python), never floating point!
    subtotal_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("0.00"), nullable=False
    )
    cgst_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("0.00"), nullable=False
    )
    sgst_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("0.00"), nullable=False
    )
    igst_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("0.00"), nullable=False
    )
    total_tax_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("0.00"), nullable=False
    )
    total_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("0.00"), nullable=False
    )
    payment_terms: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Intake & Processing Lifecycle
    source_channel: Mapped[str] = mapped_column(
        String(32), default="manual_upload", nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(40), default="uploaded", nullable=False, index=True
    )
    current_stage: Mapped[str] = mapped_column(String(40), default="upload", nullable=False)
    overall_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    requires_manual_review: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    processing_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    organization: Mapped["Organization"] = relationship(
        "Organization", back_populates="invoices"
    )
    vendor: Mapped["Vendor | None"] = relationship("Vendor", back_populates="invoices")
    uploaded_by: Mapped["User | None"] = relationship(
        "User", foreign_keys=[uploaded_by_user_id]
    )
    items: Mapped[list["InvoiceItem"]] = relationship(
        "InvoiceItem", back_populates="invoice", cascade="all, delete-orphan"
    )
    documents: Mapped[list["InvoiceDocument"]] = relationship(
        "InvoiceDocument", back_populates="invoice", cascade="all, delete-orphan"
    )
    extracted_data_records: Mapped[list["ExtractedInvoiceData"]] = relationship(
        "ExtractedInvoiceData", back_populates="invoice", cascade="all, delete-orphan"
    )
    validation_results: Mapped[list["ValidationResult"]] = relationship(
        "ValidationResult", back_populates="invoice", cascade="all, delete-orphan"
    )
    duplicate_records: Mapped[list["DuplicateRecord"]] = relationship(
        "DuplicateRecord",
        foreign_keys="DuplicateRecord.invoice_id",
        back_populates="invoice",
        cascade="all, delete-orphan",
    )
    anomaly_results: Mapped[list["AnomalyResult"]] = relationship(
        "AnomalyResult", back_populates="invoice", cascade="all, delete-orphan"
    )
    agent_executions: Mapped[list["AgentExecution"]] = relationship(
        "AgentExecution", back_populates="invoice", cascade="all, delete-orphan"
    )
    approval_workflow: Mapped["ApprovalWorkflow | None"] = relationship(
        "ApprovalWorkflow",
        back_populates="invoice",
        uselist=False,
        cascade="all, delete-orphan",
    )
    erp_sync_logs: Mapped[list["ERPSyncLog"]] = relationship(
        "ERPSyncLog", back_populates="invoice", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Invoice id={self.id} number={self.invoice_number!r} status={self.status!r}>"


class InvoiceItem(Base, TimestampMixin):
    """Individual line item belonging to an invoice."""

    __tablename__ = "invoice_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    invoice_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("invoices.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    line_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    hsn_sac_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    quantity: Mapped[Decimal] = mapped_column(
        Numeric(12, 3), default=Decimal("1.000"), nullable=False
    )
    unit_price: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("0.00"), nullable=False
    )
    tax_percentage: Mapped[Decimal] = mapped_column(
        Numeric(5, 2), default=Decimal("0.00"), nullable=False
    )
    cgst_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("0.00"), nullable=False
    )
    sgst_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("0.00"), nullable=False
    )
    igst_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("0.00"), nullable=False
    )
    line_total: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), default=Decimal("0.00"), nullable=False
    )

    # Relationships
    invoice: Mapped["Invoice"] = relationship("Invoice", back_populates="items")

    def __repr__(self) -> str:
        return f"<InvoiceItem id={self.id} invoice_id={self.invoice_id} line={self.line_number}>"


class InvoiceDocument(Base, TimestampMixin):
    """Stores metadata and SHA-256 hash of each uploaded invoice file."""

    __tablename__ = "invoice_documents"
    __table_args__ = (
        Index("ix_invoice_documents_org_sha256", "organization_id", "file_sha256"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    invoice_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("invoices.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    uploaded_by_user_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(512), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    file_extension: Mapped[str] = mapped_column(String(16), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    file_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    document_type: Mapped[str] = mapped_column(String(32), default="unknown", nullable=False)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    upload_status: Mapped[str] = mapped_column(String(32), default="stored", nullable=False)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Optional email intake metadata (Phase 4)
    email_message_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    email_sender: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Relationships
    invoice: Mapped["Invoice"] = relationship("Invoice", back_populates="documents")

    def __repr__(self) -> str:
        return f"<InvoiceDocument id={self.id} filename={self.original_filename!r}>"


class ExtractedInvoiceData(Base, TimestampMixin):
    """Stores raw text, structured JSON output, and confidence metrics from OCR/AI extraction."""

    __tablename__ = "extracted_invoice_data"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    invoice_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("invoices.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    document_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("invoice_documents.id", ondelete="SET NULL"),
        nullable=True,
    )
    extraction_method: Mapped[str] = mapped_column(String(40), nullable=False)
    raw_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    structured_payload: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict, nullable=False
    )
    field_confidences: Mapped[dict[str, float] | None] = mapped_column(JSON, nullable=True)
    missing_fields: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    confidence_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    # Party snapshots captured from the document
    vendor_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    vendor_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    vendor_gstin: Mapped[str | None] = mapped_column(String(20), nullable=True)
    buyer_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    buyer_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    buyer_gstin: Mapped[str | None] = mapped_column(String(20), nullable=True)

    # Relationships
    invoice: Mapped["Invoice"] = relationship(
        "Invoice", back_populates="extracted_data_records"
    )

    def __repr__(self) -> str:
        return (
            f"<ExtractedInvoiceData id={self.id} invoice_id={self.invoice_id} "
            f"method={self.extraction_method!r} confidence={self.confidence_score:.2f}>"
        )
