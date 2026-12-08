"""
Fraud & Anomaly Detection Engine (Phase 9).

Evaluates statistical amount spikes, vendor metadata anomalies, tax inconsistencies,
date/weekend patterns, and potential invoice splitting.
IMPORTANT (Section 8): Never automatically accuses a vendor of fraud — assigns
objective risk scores and neutral verification flags for human review.
"""

from decimal import Decimal
import math

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import RequestContextMeta
from app.core.exceptions import BadRequestException, NotFoundException
from app.db.models.analysis import AnomalyResult, DuplicateRecord, ValidationResult
from app.db.models.invoice import ExtractedInvoiceData, Invoice
from app.db.models.user import User
from app.repositories.audit_repository import AuditLogRepository
from app.repositories.invoice_repository import InvoiceRepository
from app.agents.schemas import AnomalyFlagSchema, AnomalyResultResponse


class AnomalyDetectionService:
    """Computes explainable invoice anomaly risk scores and persists `AnomalyResult`."""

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
            "Super Admin must specify `organization_id` for anomaly detection."
        )

    @staticmethod
    def _serialize(record: AnomalyResult) -> AnomalyResultResponse:
        return AnomalyResultResponse(
            id=record.id,
            invoice_id=record.invoice_id,
            risk_score=record.risk_score,
            risk_level=record.risk_level,  # type: ignore[arg-type]
            requires_manual_review=record.requires_manual_review,
            flags=[AnomalyFlagSchema(**f) for f in (record.flags or [])],
            explanation=record.explanation,
            created_at=record.created_at,
        )

    def evaluate_invoice_raw(
        self, invoice: Invoice, org_id: int
    ) -> tuple[float, str, bool, list[dict[str, str]], str]:
        """Compute risk score, level, manual review flag, flags list, and neutral explanation."""
        flags: list[dict[str, str]] = []
        risk_points = 0.0

        def add_flag(code: str, severity: str, weight: float, description: str) -> None:
            nonlocal risk_points
            flags.append({"code": code, "severity": severity, "description": description})
            risk_points += weight

        latest_ext = self.db.scalar(
            select(ExtractedInvoiceData)
            .where(
                ExtractedInvoiceData.invoice_id == invoice.id,
                ExtractedInvoiceData.organization_id == org_id,
            )
            .order_by(ExtractedInvoiceData.id.desc())
        )
        latest_val = self.db.scalar(
            select(ValidationResult)
            .where(
                ValidationResult.invoice_id == invoice.id,
                ValidationResult.organization_id == org_id,
            )
            .order_by(ValidationResult.id.desc())
        )
        latest_dup = self.db.scalar(
            select(DuplicateRecord)
            .where(
                DuplicateRecord.invoice_id == invoice.id,
                DuplicateRecord.organization_id == org_id,
            )
            .order_by(DuplicateRecord.id.desc())
        )

        # 1. Statistical amount outlier check against vendor's historical invoices
        if invoice.vendor_id is not None and invoice.total_amount > 0:
            hist_amounts = [
                float(amt)
                for amt in self.db.scalars(
                    select(Invoice.total_amount).where(
                        Invoice.organization_id == org_id,
                        Invoice.vendor_id == invoice.vendor_id,
                        Invoice.id != invoice.id,
                        Invoice.total_amount > 0,
                    )
                ).all()
            ]
            if len(hist_amounts) >= 3:
                mean = sum(hist_amounts) / len(hist_amounts)
                variance = sum((x - mean) ** 2 for x in hist_amounts) / len(hist_amounts)
                std_dev = math.sqrt(variance)
                cur_val = float(invoice.total_amount)
                if std_dev > 0 and (cur_val - mean) / std_dev >= 3.0:
                    add_flag(
                        "STATISTICAL_AMOUNT_OUTLIER",
                        "high",
                        0.30,
                        f"Invoice total ({cur_val:.2f}) is more than 3 standard deviations above vendor baseline ({mean:.2f}).",
                    )
                elif mean > 0 and cur_val > mean * 3.0:
                    add_flag(
                        "AMOUNT_MULTIPLIER_SPIKE",
                        "medium",
                        0.22,
                        f"Invoice total ({cur_val:.2f}) exceeds 3x the vendor's average ({mean:.2f}).",
                    )

        # 2. Suspicious round-number high-value invoice (e.g., exact 50,000.00 / 100,000.00)
        if invoice.total_amount >= Decimal("25000.00") and invoice.total_amount % Decimal("1000.00") == 0:
            add_flag(
                "ROUND_HIGH_VALUE_AMOUNT",
                "low",
                0.10,
                f"High-value invoice total ({invoice.total_amount}) is an exact round thousand amount; verify itemized breakdown.",
            )

        # 3. Unverified vendor submitting high-value invoice without GSTIN or PO
        vendor_gstin = (
            (latest_ext.vendor_gstin if latest_ext else None)
            or (invoice.vendor.gstin if invoice.vendor else None)
        )
        if invoice.total_amount >= Decimal("50000.00") and not vendor_gstin:
            add_flag(
                "HIGH_VALUE_MISSING_GSTIN",
                "medium",
                0.20,
                "High-value invoice does not contain a valid vendor GSTIN.",
            )
        if invoice.vendor is not None and not invoice.vendor.is_verified and invoice.total_amount >= Decimal("50000.00"):
            add_flag(
                "UNVERIFIED_VENDOR_HIGH_VALUE",
                "medium",
                0.15,
                f"Vendor '{invoice.vendor.name}' is not yet verified for high-value billing.",
            )

        # 4. Inconsistent tax or validation errors
        if latest_val is not None and latest_val.validation_status == "failed":
            tax_or_math_errors = [
                e for e in (latest_val.errors or [])
                if e.get("code") in {"TAX_SUM_MISMATCH", "TOTAL_MISMATCH", "MIXED_INTRA_INTER_GST", "VENDOR_GSTIN_MISMATCH"}
            ]
            if tax_or_math_errors:
                add_flag(
                    "TAX_OR_TOTAL_INCONSISTENCY",
                    "high",
                    0.25,
                    "Tax or arithmetic calculations do not reconcile across extracted fields.",
                )

        # 5. Potential duplicate submission risk
        if latest_dup is not None and latest_dup.status != "no_duplicate":
            weight = 0.35 if latest_dup.status == "confirmed_duplicate" else 0.20
            sev = "high" if latest_dup.status == "confirmed_duplicate" else "medium"
            add_flag(
                "DUPLICATE_SUBMISSION_RISK",
                sev,
                weight,
                f"Duplicate detection status '{latest_dup.status}' against Invoice #{latest_dup.matched_invoice_id}.",
            )

        # 6. Unusual weekend invoice date pattern
        if invoice.invoice_date is not None and invoice.invoice_date.weekday() >= 5:
            add_flag(
                "WEEKEND_INVOICE_DATE",
                "low",
                0.08,
                f"Invoice date ({invoice.invoice_date.isoformat()}) falls on a weekend.",
            )

        # 7. Potential invoice splitting: multiple invoices from same vendor within 2 days
        if invoice.vendor_id is not None and invoice.invoice_date is not None:
            same_window_count = len(
                list(
                    self.db.scalars(
                        select(Invoice.id).where(
                            Invoice.organization_id == org_id,
                            Invoice.vendor_id == invoice.vendor_id,
                            Invoice.id != invoice.id,
                            Invoice.invoice_date == invoice.invoice_date,
                        )
                    ).all()
                )
            )
            if same_window_count >= 2:
                add_flag(
                    "SAME_DAY_MULTIPLE_INVOICES",
                    "medium",
                    0.18,
                    f"Vendor submitted {same_window_count + 1} invoices dated {invoice.invoice_date.isoformat()}; check for potential split billing.",
                )

        risk_score = round(min(1.0, risk_points), 3)
        if risk_score >= 0.75:
            risk_level = "critical"
        elif risk_score >= 0.50:
            risk_level = "high"
        elif risk_score >= 0.25:
            risk_level = "medium"
        else:
            risk_level = "low"

        requires_manual_review = risk_score >= 0.40 or any(
            f["severity"] == "high" for f in flags
        )

        if not flags:
            explanation = (
                "No statistical or structural anomalies detected; invoice matches normal vendor patterns."
            )
        else:
            explanation = (
                f"Assigned {risk_level} review risk ({risk_score:.2f}) based on {len(flags)} observable "
                "indicator(s). Flagged for manual verification rather than automated accusation."
            )

        return risk_score, risk_level, requires_manual_review, flags, explanation

    def detect_anomalies(
        self,
        current_user: User,
        invoice_id: int,
        *,
        meta: RequestContextMeta,
        organization_id: int | None = None,
    ) -> AnomalyResultResponse:
        org_id = self._require_org_id(current_user, organization_id)
        invoice = self.invoices.get_by_id_for_org(invoice_id, org_id, include_children=True)
        if invoice is None:
            raise NotFoundException(f"Invoice {invoice_id} was not found.")

        risk_score, risk_level, requires_review, flags, explanation = self.evaluate_invoice_raw(
            invoice, org_id
        )

        record = AnomalyResult(
            organization_id=org_id,
            invoice_id=invoice.id,
            risk_score=risk_score,
            risk_level=risk_level,
            requires_manual_review=requires_review,
            flags=flags,
            explanation=explanation,
        )
        self.db.add(record)
        if requires_review:
            invoice.requires_manual_review = True
        invoice.current_stage = "anomaly_detection"

        self.audit.log_event(
            action="invoice.anomaly_checked",
            resource_type="invoice",
            resource_id=invoice.id,
            organization_id=org_id,
            user_id=current_user.id,
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
            request_id=meta.request_id,
            details={
                "risk_score": risk_score,
                "risk_level": risk_level,
                "flag_count": len(flags),
                "requires_manual_review": requires_review,
            },
        )
        self.db.commit()
        self.db.refresh(record)
        return self._serialize(record)

    def get_latest_anomaly(
        self,
        current_user: User,
        invoice_id: int,
        *,
        organization_id: int | None = None,
    ) -> AnomalyResultResponse:
        org_id = self._require_org_id(current_user, organization_id)
        invoice = self.invoices.get_by_id_for_org(invoice_id, org_id, include_children=False)
        if invoice is None:
            raise NotFoundException(f"Invoice {invoice_id} was not found.")

        latest = self.db.scalar(
            select(AnomalyResult)
            .where(
                AnomalyResult.invoice_id == invoice_id,
                AnomalyResult.organization_id == org_id,
            )
            .order_by(AnomalyResult.id.desc())
        )
        if latest is None:
            raise NotFoundException(
                f"No anomaly assessment found for invoice {invoice_id}. Run anomaly detection first."
            )
        return self._serialize(latest)
