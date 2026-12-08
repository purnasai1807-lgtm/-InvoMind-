"""
Invoice Extraction Service (Phase 5):
Orchestrates file lookup -> PDF/OCR extraction -> structured JSON parsing ->
database persistence (`extracted_invoice_data`, `invoices`, `invoice_items`, `vendors`).
"""

from decimal import Decimal
import json

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.dependencies import RequestContextMeta
from app.core.config import Settings
from app.core.exceptions import BadRequestException, NotFoundException
from app.db.base import utc_now
from app.db.models.analysis import AnomalyResult, DuplicateRecord, ValidationResult
from app.db.models.invoice import ExtractedInvoiceData, Invoice, InvoiceItem
from app.db.models.user import User
from app.db.models.vendor import Vendor
from app.processors.invoice_parser import ParsedInvoiceResult, parse_invoice_text
from app.processors.ocr_processor import DocumentTextExtractor
from app.repositories.audit_repository import AuditLogRepository
from app.repositories.invoice_repository import InvoiceRepository
from app.schemas.extraction import ExtractionResponse, ProcessingStatusResponse
from app.services.storage_service import LocalFileStorageBackend, StorageBackend


class InvoiceExtractionService:
    """Runs Phase 5 document text/OCR extraction and persists structured invoice data."""

    def __init__(
        self,
        db: Session,
        settings: Settings,
        *,
        storage: StorageBackend | None = None,
        extractor: DocumentTextExtractor | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.storage = storage or LocalFileStorageBackend(settings.upload_path)
        self.extractor = extractor or DocumentTextExtractor(
            tesseract_cmd=settings.TESSERACT_CMD
        )
        self.invoices = InvoiceRepository(db)
        self.audit = AuditLogRepository(db)

    @staticmethod
    def _require_org_id(current_user: User, explicit_org_id: int | None = None) -> int:
        if current_user.organization_id is not None:
            return current_user.organization_id
        if explicit_org_id is not None:
            return explicit_org_id
        raise BadRequestException(
            "Super Admin must specify `organization_id` for invoice extraction."
        )

    @staticmethod
    def _serialize_extraction(record: ExtractedInvoiceData) -> ExtractionResponse:
        preview = (record.raw_text or "")[:1000] if record.raw_text else None
        return ExtractionResponse(
            id=record.id,
            invoice_id=record.invoice_id,
            document_id=record.document_id,
            extraction_method=record.extraction_method,
            confidence_score=record.confidence_score,
            field_confidences=record.field_confidences,
            missing_fields=record.missing_fields or [],
            structured_payload=record.structured_payload,
            vendor_name=record.vendor_name,
            vendor_address=record.vendor_address,
            vendor_gstin=record.vendor_gstin,
            buyer_name=record.buyer_name,
            buyer_address=record.buyer_address,
            buyer_gstin=record.buyer_gstin,
            raw_text_preview=preview,
            created_at=record.created_at,
        )

    def extract_invoice(
        self,
        current_user: User,
        invoice_id: int,
        *,
        meta: RequestContextMeta,
        organization_id: int | None = None,
    ) -> ExtractionResponse:
        """Run OCR/text extraction on the invoice's latest uploaded document."""
        org_id = self._require_org_id(current_user, organization_id)
        invoice = self.invoices.get_by_id_for_org(invoice_id, org_id, include_children=True)
        if invoice is None:
            raise NotFoundException(f"Invoice {invoice_id} was not found.")
        if not invoice.documents:
            raise BadRequestException("Invoice has no uploaded document to extract.")

        document = invoice.documents[-1]
        file_path = self.storage.resolve_path(document.storage_path)
        if not file_path.exists():
            raise NotFoundException("Stored invoice file is missing from disk.")

        invoice.status = "ocr_processing"
        invoice.current_stage = "ocr_extraction"
        self.db.flush()

        doc_output = self.extractor.extract_from_file(file_path, document.file_extension)
        document.document_type = doc_output.document_type
        document.page_count = doc_output.page_count

        parsed: ParsedInvoiceResult = parse_invoice_text(
            doc_output.raw_text,
            base_source_confidence=doc_output.source_confidence,
        )
        payload = parsed.payload

        # Store JSON-safe serialized payload (converting dates & Decimals to strings)
        json_payload = json.loads(payload.model_dump_json())

        extracted_record = ExtractedInvoiceData(
            organization_id=org_id,
            invoice_id=invoice.id,
            document_id=document.id,
            extraction_method=doc_output.extraction_method,
            raw_text=doc_output.raw_text,
            structured_payload=json_payload,
            field_confidences=parsed.field_confidences,
            missing_fields=parsed.missing_fields,
            confidence_score=parsed.overall_confidence,
            vendor_name=payload.vendor_name,
            vendor_address=payload.vendor_address,
            vendor_gstin=payload.vendor_gstin,
            buyer_name=payload.buyer_name,
            buyer_address=payload.buyer_address,
            buyer_gstin=payload.buyer_gstin,
        )
        self.db.add(extracted_record)

        # Link or create vendor record if extracted
        if payload.vendor_name or payload.vendor_gstin:
            vendor = self.invoices.find_vendor_by_name_or_gstin(
                org_id, vendor_name=payload.vendor_name, gstin=payload.vendor_gstin
            )
            if vendor is None and payload.vendor_name:
                vendor = Vendor(
                    organization_id=org_id,
                    name=payload.vendor_name,
                    normalized_name=" ".join(payload.vendor_name.lower().split()),
                    gstin=payload.vendor_gstin,
                    address=payload.vendor_address,
                )
                self.db.add(vendor)
                self.db.flush()
            if vendor is not None:
                invoice.vendor_id = vendor.id

        # Populate header fields when extracted (do not wipe user-supplied values with None)
        if payload.invoice_number:
            invoice.invoice_number = payload.invoice_number
        if payload.purchase_order_number:
            invoice.purchase_order_number = payload.purchase_order_number
        if payload.invoice_date:
            invoice.invoice_date = payload.invoice_date
        if payload.due_date:
            invoice.due_date = payload.due_date
        invoice.currency = payload.currency or invoice.currency
        if payload.subtotal_amount is not None:
            invoice.subtotal_amount = payload.subtotal_amount
        invoice.cgst_amount = payload.cgst_amount
        invoice.sgst_amount = payload.sgst_amount
        invoice.igst_amount = payload.igst_amount
        if payload.total_tax_amount is not None:
            invoice.total_tax_amount = payload.total_tax_amount
        if payload.total_amount is not None:
            invoice.total_amount = payload.total_amount
        if payload.payment_terms:
            invoice.payment_terms = payload.payment_terms

        # Replace line items cleanly with newly extracted line items
        if payload.items:
            self.db.execute(
                delete(InvoiceItem).where(
                    InvoiceItem.invoice_id == invoice.id,
                    InvoiceItem.organization_id == org_id,
                )
            )
            for item in payload.items:
                self.db.add(
                    InvoiceItem(
                        organization_id=org_id,
                        invoice_id=invoice.id,
                        line_number=item.line_number,
                        description=item.description,
                        hsn_sac_code=item.hsn_sac_code,
                        quantity=item.quantity,
                        unit_price=item.unit_price,
                        tax_percentage=item.tax_percentage,
                        cgst_amount=item.cgst_amount,
                        sgst_amount=item.sgst_amount,
                        igst_amount=item.igst_amount,
                        line_total=item.line_total,
                    )
                )

        invoice.overall_confidence = parsed.overall_confidence
        invoice.requires_manual_review = parsed.overall_confidence < 0.75
        invoice.processing_error = doc_output.diagnostic_note
        invoice.processed_at = utc_now()
        invoice.status = "extracted" if parsed.overall_confidence > 0 else "failed"
        invoice.current_stage = "extraction"

        self.audit.log_event(
            action="invoice.extracted",
            resource_type="invoice",
            resource_id=invoice.id,
            organization_id=org_id,
            user_id=current_user.id,
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
            request_id=meta.request_id,
            details={
                "extraction_method": doc_output.extraction_method,
                "confidence_score": parsed.overall_confidence,
                "missing_fields": parsed.missing_fields,
            },
        )
        self.db.commit()
        self.db.refresh(extracted_record)
        return self._serialize_extraction(extracted_record)

    def get_latest_extraction(
        self,
        current_user: User,
        invoice_id: int,
        *,
        organization_id: int | None = None,
    ) -> ExtractionResponse:
        org_id = self._require_org_id(current_user, organization_id)
        invoice = self.invoices.get_by_id_for_org(invoice_id, org_id, include_children=False)
        if invoice is None:
            raise NotFoundException(f"Invoice {invoice_id} was not found.")

        latest = self.db.scalar(
            select(ExtractedInvoiceData)
            .where(
                ExtractedInvoiceData.invoice_id == invoice_id,
                ExtractedInvoiceData.organization_id == org_id,
            )
            .order_by(ExtractedInvoiceData.id.desc())
        )
        if latest is None:
            raise NotFoundException(
                f"No extracted data found for invoice {invoice_id}. Run processing first."
            )
        return self._serialize_extraction(latest)

    def get_processing_status(
        self,
        current_user: User,
        invoice_id: int,
        *,
        organization_id: int | None = None,
    ) -> ProcessingStatusResponse:
        org_id = self._require_org_id(current_user, organization_id)
        invoice = self.invoices.get_by_id_for_org(invoice_id, org_id, include_children=False)
        if invoice is None:
            raise NotFoundException(f"Invoice {invoice_id} was not found.")

        has_ext = (
            self.db.scalar(
                select(ExtractedInvoiceData.id).where(
                    ExtractedInvoiceData.invoice_id == invoice_id,
                    ExtractedInvoiceData.organization_id == org_id,
                )
            )
            is not None
        )
        has_val = (
            self.db.scalar(
                select(ValidationResult.id).where(
                    ValidationResult.invoice_id == invoice_id,
                    ValidationResult.organization_id == org_id,
                )
            )
            is not None
        )
        has_dup = (
            self.db.scalar(
                select(DuplicateRecord.id).where(
                    DuplicateRecord.invoice_id == invoice_id,
                    DuplicateRecord.organization_id == org_id,
                )
            )
            is not None
        )
        has_anom = (
            self.db.scalar(
                select(AnomalyResult.id).where(
                    AnomalyResult.invoice_id == invoice_id,
                    AnomalyResult.organization_id == org_id,
                )
            )
            is not None
        )

        return ProcessingStatusResponse(
            invoice_id=invoice.id,
            status=invoice.status,
            current_stage=invoice.current_stage,
            overall_confidence=invoice.overall_confidence,
            requires_manual_review=invoice.requires_manual_review,
            processing_error=invoice.processing_error,
            processed_at=invoice.processed_at,
            extraction_available=has_ext,
            validation_available=has_val,
            duplicate_check_available=has_dup,
            anomaly_check_available=has_anom,
        )
