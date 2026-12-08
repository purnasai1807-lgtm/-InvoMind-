"""
Invoice Validation Engine (Phase 6).

Executes deterministic financial, tax, date, GSTIN, PO, vendor, and amount checks
against real extracted/stored invoice data. Never returns hardcoded pass/fail results.
"""

from datetime import date, timedelta
from decimal import Decimal
from difflib import SequenceMatcher
import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import RequestContextMeta
from app.core.exceptions import BadRequestException, NotFoundException
from app.db.models.analysis import DuplicateRecord, ValidationResult
from app.db.models.invoice import ExtractedInvoiceData, Invoice
from app.db.models.user import User
from app.repositories.audit_repository import AuditLogRepository
from app.repositories.invoice_repository import InvoiceRepository
from app.schemas.validation import ValidationIssue, ValidationResponse

_GSTIN_RE = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
_VALID_GST_STATES = {f"{i:02d}" for i in range(1, 39)} | {"97", "99"}


def _is_valid_gstin(gstin: str) -> bool:
    code = gstin.strip().upper()
    if not _GSTIN_RE.match(code):
        return False
    return code[:2] in _VALID_GST_STATES


class InvoiceValidationService:
    """Runs comprehensive validation rules on an invoice and persists `ValidationResult`."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.invoices = InvoiceRepository(db)
        self.audit = AuditLogRepository(db)

    @staticmethod
    def _require_org_id(current_user: User, explicit_org_id: int | None = None) -> int:
        if current_user.organization_id is not None:
            return current_user.organization_id
        if explicit_org_id is not None:
            return explicit_org_id
        raise BadRequestException(
            "Super Admin must specify `organization_id` for invoice validation."
        )

    @staticmethod
    def _serialize(record: ValidationResult) -> ValidationResponse:
        return ValidationResponse(
            id=record.id,
            invoice_id=record.invoice_id,
            validation_status=record.validation_status,  # type: ignore[arg-type]
            errors=[ValidationIssue(**e) for e in (record.errors or [])],
            warnings=[ValidationIssue(**w) for w in (record.warnings or [])],
            checks_executed=record.checks_executed or [],
            confidence_score=record.confidence_score,
            requires_manual_review=record.requires_manual_review,
            created_at=record.created_at,
        )

    def validate_invoice(
        self,
        current_user: User,
        invoice_id: int,
        *,
        meta: RequestContextMeta,
        organization_id: int | None = None,
    ) -> ValidationResponse:
        org_id = self._require_org_id(current_user, organization_id)
        invoice = self.invoices.get_by_id_for_org(invoice_id, org_id, include_children=True)
        if invoice is None:
            raise NotFoundException(f"Invoice {invoice_id} was not found.")

        latest_ext = self.db.scalar(
            select(ExtractedInvoiceData)
            .where(
                ExtractedInvoiceData.invoice_id == invoice_id,
                ExtractedInvoiceData.organization_id == org_id,
            )
            .order_by(ExtractedInvoiceData.id.desc())
        )
        latest_dup = self.db.scalar(
            select(DuplicateRecord)
            .where(
                DuplicateRecord.invoice_id == invoice_id,
                DuplicateRecord.organization_id == org_id,
            )
            .order_by(DuplicateRecord.id.desc())
        )

        errors: list[dict[str, str]] = []
        warnings: list[dict[str, str]] = []
        checks_executed: list[str] = []

        def add_error(code: str, field: str, message: str) -> None:
            errors.append({"code": code, "field": field, "message": message})

        def add_warning(code: str, field: str, message: str) -> None:
            warnings.append({"code": code, "field": field, "message": message})

        # 1. Missing required fields
        checks_executed.append("required_fields")
        if not invoice.invoice_number:
            add_error("MISSING_INVOICE_NUMBER", "invoice_number", "Invoice number is missing.")
        if invoice.invoice_date is None:
            add_error("MISSING_INVOICE_DATE", "invoice_date", "Invoice date is missing.")
        if invoice.vendor_id is None and not (latest_ext and latest_ext.vendor_name):
            add_error("MISSING_VENDOR", "vendor_name", "Vendor identity is missing.")
        if invoice.total_amount is None or invoice.total_amount == Decimal("0.00"):
            add_error(
                "MISSING_TOTAL_AMOUNT",
                "total_amount",
                "Final invoice amount is missing or zero.",
            )
        if invoice.due_date is None:
            add_warning("MISSING_DUE_DATE", "due_date", "Due date is not specified.")
        if not invoice.purchase_order_number:
            add_warning(
                "MISSING_PO_NUMBER",
                "purchase_order_number",
                "Purchase order number is not specified.",
            )

        # 2. Date validation
        checks_executed.append("date_rules")
        today = date.today()
        if invoice.invoice_date is not None:
            if invoice.invoice_date > today + timedelta(days=7):
                add_error(
                    "FUTURE_INVOICE_DATE",
                    "invoice_date",
                    f"Invoice date {invoice.invoice_date.isoformat()} is too far in the future.",
                )
            elif invoice.invoice_date > today + timedelta(days=1):
                add_warning(
                    "SLIGHTLY_FUTURE_DATE",
                    "invoice_date",
                    f"Invoice date {invoice.invoice_date.isoformat()} is ahead of today's date.",
                )
        if invoice.invoice_date is not None and invoice.due_date is not None:
            if invoice.due_date < invoice.invoice_date:
                add_error(
                    "INVALID_DUE_DATE",
                    "due_date",
                    "Due date cannot be earlier than the invoice date.",
                )

        # 3. Negative quantities / prices / totals
        checks_executed.append("negative_values")
        if invoice.subtotal_amount < Decimal("0.00"):
            add_error("NEGATIVE_SUBTOTAL", "subtotal_amount", "Subtotal cannot be negative.")
        if invoice.total_tax_amount < Decimal("0.00"):
            add_error("NEGATIVE_TAX", "total_tax_amount", "Tax amount cannot be negative.")
        if invoice.total_amount < Decimal("0.00"):
            add_error("NEGATIVE_TOTAL", "total_amount", "Total amount cannot be negative.")

        for item in invoice.items:
            if item.quantity <= Decimal("0.000"):
                add_error(
                    "INVALID_ITEM_QUANTITY",
                    f"items[{item.line_number}].quantity",
                    f"Line {item.line_number} has non-positive quantity ({item.quantity}).",
                )
            if item.unit_price < Decimal("0.00"):
                add_error(
                    "NEGATIVE_UNIT_PRICE",
                    f"items[{item.line_number}].unit_price",
                    f"Line {item.line_number} has negative unit price ({item.unit_price}).",
                )

        # 4. GSTIN validation
        checks_executed.append("gstin_format")
        vendor_gstin = (
            (latest_ext.vendor_gstin if latest_ext and latest_ext.vendor_gstin else None)
            or (invoice.vendor.gstin if invoice.vendor else None)
        )
        buyer_gstin = latest_ext.buyer_gstin if latest_ext else None
        if vendor_gstin and not _is_valid_gstin(vendor_gstin):
            add_error(
                "INVALID_VENDOR_GSTIN",
                "vendor_gstin",
                f"Vendor GSTIN '{vendor_gstin}' does not match valid 15-character GSTIN format.",
            )
        if buyer_gstin and not _is_valid_gstin(buyer_gstin):
            add_error(
                "INVALID_BUYER_GSTIN",
                "buyer_gstin",
                f"Buyer GSTIN '{buyer_gstin}' does not match valid 15-character GSTIN format.",
            )
        if vendor_gstin and buyer_gstin and vendor_gstin.upper() == buyer_gstin.upper():
            add_error(
                "IDENTICAL_PARTY_GSTIN",
                "buyer_gstin",
                "Vendor GSTIN and Buyer GSTIN cannot be identical.",
            )

        # 5. Tax math & GST consistency
        checks_executed.append("tax_calculations")
        cgst = invoice.cgst_amount or Decimal("0.00")
        sgst = invoice.sgst_amount or Decimal("0.00")
        igst = invoice.igst_amount or Decimal("0.00")
        tax_sum = cgst + sgst + igst

        if (cgst > 0 or sgst > 0) and igst > 0:
            add_error(
                "MIXED_INTRA_INTER_GST",
                "igst_amount",
                "Invoice mixes intra-state CGST/SGST with inter-state IGST.",
            )
        if (cgst > 0 or sgst > 0) and abs(cgst - sgst) > Decimal("0.05"):
            add_warning(
                "UNEQUAL_CGST_SGST",
                "cgst_amount",
                f"CGST ({cgst}) and SGST ({sgst}) normally match in equal split.",
            )
        if tax_sum > 0 and invoice.total_tax_amount > 0:
            if abs(tax_sum - invoice.total_tax_amount) > Decimal("0.10"):
                add_error(
                    "TAX_SUM_MISMATCH",
                    "total_tax_amount",
                    f"CGST+SGST+IGST ({tax_sum}) does not match total_tax_amount ({invoice.total_tax_amount}).",
                )

        # 6. Subtotal + Tax == Total & Line-Item Sum checks
        checks_executed.append("invoice_totals")
        if invoice.subtotal_amount > 0 and invoice.total_amount > 0:
            expected_total = invoice.subtotal_amount + (invoice.total_tax_amount or Decimal("0.00"))
            if abs(expected_total - invoice.total_amount) > Decimal("0.50"):
                add_error(
                    "TOTAL_MISMATCH",
                    "total_amount",
                    f"Subtotal ({invoice.subtotal_amount}) + Total Tax ({invoice.total_tax_amount}) = {expected_total}, but total_amount is {invoice.total_amount}.",
                )

        if invoice.items:
            items_base_sum = sum(
                (item.quantity * item.unit_price for item in invoice.items),
                Decimal("0.00"),
            )
            items_total_sum = sum(
                (item.line_total for item in invoice.items),
                Decimal("0.00"),
            )
            if invoice.subtotal_amount > 0 and abs(items_base_sum - invoice.subtotal_amount) > Decimal("1.00"):
                add_warning(
                    "LINE_ITEM_SUBTOTAL_DIFF",
                    "items",
                    f"Sum of line item base amounts ({items_base_sum:.2f}) differs from subtotal ({invoice.subtotal_amount}).",
                )
            elif invoice.total_amount > 0 and items_total_sum > 0 and invoice.subtotal_amount == 0:
                if abs(items_total_sum - invoice.total_amount) > Decimal("1.00"):
                    add_error(
                        "LINE_ITEM_TOTAL_MISMATCH",
                        "items",
                        f"Sum of line totals ({items_total_sum:.2f}) differs from total_amount ({invoice.total_amount}).",
                    )

        # 7. Vendor consistency
        checks_executed.append("vendor_consistency")
        if invoice.vendor is not None and latest_ext is not None:
            if (
                invoice.vendor.gstin
                and latest_ext.vendor_gstin
                and invoice.vendor.gstin.upper() != latest_ext.vendor_gstin.upper()
            ):
                add_error(
                    "VENDOR_GSTIN_MISMATCH",
                    "vendor_gstin",
                    f"Extracted vendor GSTIN ({latest_ext.vendor_gstin}) mismatches registered vendor GSTIN ({invoice.vendor.gstin}).",
                )
            if latest_ext.vendor_name:
                ratio = SequenceMatcher(
                    None,
                    invoice.vendor.normalized_name,
                    latest_ext.vendor_name.strip().lower(),
                ).ratio()
                if ratio < 0.60:
                    add_warning(
                        "VENDOR_NAME_MISMATCH",
                        "vendor_name",
                        f"Extracted vendor name '{latest_ext.vendor_name}' differs from stored vendor '{invoice.vendor.name}'.",
                    )

        # 8. Purchase Order cross-check
        checks_executed.append("purchase_order_check")
        if invoice.purchase_order_number and invoice.vendor_id is not None:
            conflicting_po = self.db.scalar(
                select(Invoice).where(
                    Invoice.organization_id == org_id,
                    Invoice.purchase_order_number == invoice.purchase_order_number,
                    Invoice.id != invoice.id,
                    Invoice.vendor_id.is_not(None),
                    Invoice.vendor_id != invoice.vendor_id,
                )
            )
            if conflicting_po is not None:
                add_warning(
                    "PO_VENDOR_CONFLICT",
                    "purchase_order_number",
                    f"PO '{invoice.purchase_order_number}' is already linked to a different vendor (Invoice #{conflicting_po.id}).",
                )

        # 9. Unusual amount check (against historical vendor average in same org)
        checks_executed.append("unusual_amount")
        if invoice.total_amount > Decimal("1000000.00"):
            add_warning(
                "HIGH_VALUE_INVOICE",
                "total_amount",
                f"High-value invoice ({invoice.currency} {invoice.total_amount}) requires heightened review.",
            )
        if invoice.vendor_id is not None and invoice.total_amount > 0:
            hist_rows = list(
                self.db.scalars(
                    select(Invoice.total_amount).where(
                        Invoice.organization_id == org_id,
                        Invoice.vendor_id == invoice.vendor_id,
                        Invoice.id != invoice.id,
                        Invoice.total_amount > 0,
                    )
                ).all()
            )
            if len(hist_rows) >= 3:
                avg_amt = sum(hist_rows, Decimal("0.00")) / Decimal(len(hist_rows))
                if avg_amt > 0 and invoice.total_amount > avg_amt * Decimal("3"):
                    add_warning(
                        "UNUSUAL_AMOUNT_SPIKE",
                        "total_amount",
                        f"Invoice amount ({invoice.total_amount}) exceeds 3x vendor historical average ({avg_amt:.2f}).",
                    )

        # 10. Duplicate record cross-check
        checks_executed.append("duplicate_cross_check")
        if latest_dup is not None:
            if latest_dup.status == "confirmed_duplicate":
                add_error(
                    "CONFIRMED_DUPLICATE",
                    "duplicate_records",
                    f"Confirmed duplicate of Invoice #{latest_dup.matched_invoice_id}.",
                )
            elif latest_dup.status in ("possible_duplicate", "manual_investigation"):
                add_warning(
                    "POTENTIAL_DUPLICATE",
                    "duplicate_records",
                    f"Flagged as {latest_dup.status} against Invoice #{latest_dup.matched_invoice_id}.",
                )

        if errors:
            validation_status = "failed"
        elif warnings:
            validation_status = "passed_with_warnings"
        else:
            validation_status = "passed"

        confidence_score = (
            invoice.overall_confidence
            if invoice.overall_confidence is not None
            else (latest_ext.confidence_score if latest_ext else 0.75)
        )
        requires_manual_review = (
            validation_status == "failed"
            or confidence_score < 0.75
            or any(w["code"] in {"UNUSUAL_AMOUNT_SPIKE", "HIGH_VALUE_INVOICE", "POTENTIAL_DUPLICATE", "PO_VENDOR_CONFLICT"} for w in warnings)
        )

        record = ValidationResult(
            organization_id=org_id,
            invoice_id=invoice.id,
            validation_status=validation_status,
            errors=errors,
            warnings=warnings,
            checks_executed=checks_executed,
            confidence_score=round(confidence_score, 3),
            requires_manual_review=requires_manual_review,
        )
        self.db.add(record)

        invoice.status = "validation_failed" if validation_status == "failed" else "validated"
        invoice.current_stage = "validation"
        invoice.requires_manual_review = requires_manual_review

        self.audit.log_event(
            action="invoice.validated",
            resource_type="invoice",
            resource_id=invoice.id,
            organization_id=org_id,
            user_id=current_user.id,
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
            request_id=meta.request_id,
            details={
                "validation_status": validation_status,
                "error_count": len(errors),
                "warning_count": len(warnings),
                "requires_manual_review": requires_manual_review,
            },
        )
        self.db.commit()
        self.db.refresh(record)
        return self._serialize(record)

    def get_latest_validation(
        self,
        current_user: User,
        invoice_id: int,
        *,
        organization_id: int | None = None,
    ) -> ValidationResponse:
        org_id = self._require_org_id(current_user, organization_id)
        invoice = self.invoices.get_by_id_for_org(invoice_id, org_id, include_children=False)
        if invoice is None:
            raise NotFoundException(f"Invoice {invoice_id} was not found.")

        latest = self.db.scalar(
            select(ValidationResult)
            .where(
                ValidationResult.invoice_id == invoice_id,
                ValidationResult.organization_id == org_id,
            )
            .order_by(ValidationResult.id.desc())
        )
        if latest is None:
            raise NotFoundException(
                f"No validation result found for invoice {invoice_id}. Run validation first."
            )
        return self._serialize(latest)
