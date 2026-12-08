"""
Duplicate Invoice Detection Service (Phase 7).

Checks within the same organization:
1. Exact SHA-256 file hash match (`invoice_documents.file_sha256`).
2. Exact vendor + normalized invoice number match.
3. Amount, invoice date, and string-similarity scoring across historical invoices.

Returns transparent status:
- no_duplicate
- possible_duplicate
- confirmed_duplicate
- manual_investigation
"""

from difflib import SequenceMatcher
from decimal import Decimal
import re

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.dependencies import RequestContextMeta
from app.core.exceptions import BadRequestException, NotFoundException
from app.db.models.analysis import DuplicateRecord
from app.db.models.invoice import Invoice, InvoiceDocument
from app.db.models.user import User
from app.repositories.audit_repository import AuditLogRepository
from app.repositories.invoice_repository import InvoiceRepository
from app.schemas.duplicate import DuplicateCheckResponse, DuplicateResolveRequest

_STATUS_LABELS: dict[str, str] = {
    "no_duplicate": "No duplicate detected.",
    "possible_duplicate": "Possible duplicate.",
    "confirmed_duplicate": "Confirmed duplicate.",
    "manual_investigation": "Requires manual investigation.",
}


def _normalize_inv_num(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"[^a-z0-9]", "", value.lower())


class DuplicateDetectionService:
    """Detects exact and near-duplicate invoices inside an organization."""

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
            "Super Admin must specify `organization_id` for duplicate detection."
        )

    @staticmethod
    def _serialize(record: DuplicateRecord) -> DuplicateCheckResponse:
        return DuplicateCheckResponse(
            id=record.id,
            invoice_id=record.invoice_id,
            matched_invoice_id=record.matched_invoice_id,
            status=record.status,  # type: ignore[arg-type]
            summary_label=_STATUS_LABELS.get(record.status, record.status),
            duplicate_probability=record.duplicate_probability,
            hash_matched=record.hash_matched,
            match_reasons=record.match_reasons or [],
            resolved_by_user_id=record.resolved_by_user_id,
            resolution_notes=record.resolution_notes,
            created_at=record.created_at,
        )

    def check_duplicate(
        self,
        current_user: User,
        invoice_id: int,
        *,
        meta: RequestContextMeta,
        organization_id: int | None = None,
    ) -> DuplicateCheckResponse:
        org_id = self._require_org_id(current_user, organization_id)
        invoice = self.invoices.get_by_id_for_org(invoice_id, org_id, include_children=True)
        if invoice is None:
            raise NotFoundException(f"Invoice {invoice_id} was not found.")

        best_match_id: int | None = None
        best_prob: float = 0.0
        best_reasons: list[str] = []
        hash_matched = False

        # 1. SHA-256 file hash comparison against other documents in the same org
        current_hashes = [doc.file_sha256 for doc in invoice.documents if doc.file_sha256]
        if current_hashes:
            matching_doc = self.db.scalar(
                select(InvoiceDocument)
                .where(
                    InvoiceDocument.organization_id == org_id,
                    InvoiceDocument.invoice_id != invoice.id,
                    InvoiceDocument.file_sha256.in_(current_hashes),
                )
                .order_by(InvoiceDocument.id.asc())
            )
            if matching_doc is not None:
                hash_matched = True
                best_match_id = matching_doc.invoice_id
                best_prob = 1.0
                best_reasons.append(
                    f"Exact SHA-256 file hash match with Invoice #{matching_doc.invoice_id}"
                )

        # 2. Metadata & similarity comparison against other invoices in the same org
        if not hash_matched:
            candidates = list(
                self.db.scalars(
                    select(Invoice)
                    .options(selectinload(Invoice.vendor))
                    .where(
                        Invoice.organization_id == org_id,
                        Invoice.id != invoice.id,
                    )
                    .order_by(Invoice.id.desc())
                    .limit(500)
                ).all()
            )
            cur_num = _normalize_inv_num(invoice.invoice_number)
            cur_vendor_name = (
                invoice.vendor.normalized_name if invoice.vendor else ""
            )

            for cand in candidates:
                score = 0.0
                reasons: list[str] = []
                cand_num = _normalize_inv_num(cand.invoice_number)

                # Invoice number similarity
                if cur_num and cand_num:
                    if cur_num == cand_num:
                        score += 0.45
                        reasons.append("Exact invoice number match")
                    else:
                        num_sim = SequenceMatcher(None, cur_num, cand_num).ratio()
                        if num_sim >= 0.85:
                            score += 0.30 * num_sim
                            reasons.append(
                                f"Similar invoice number ({num_sim:.0%} match)"
                            )

                # Vendor match
                same_vendor = False
                if invoice.vendor_id and cand.vendor_id == invoice.vendor_id:
                    same_vendor = True
                    score += 0.25
                    reasons.append("Same vendor record")
                elif cur_vendor_name and cand.vendor:
                    v_sim = SequenceMatcher(
                        None, cur_vendor_name, cand.vendor.normalized_name
                    ).ratio()
                    if v_sim >= 0.85:
                        same_vendor = True
                        score += 0.20
                        reasons.append(f"Similar vendor name ({v_sim:.0%})")

                # Amount comparison
                if invoice.total_amount > 0 and cand.total_amount > 0:
                    diff = abs(invoice.total_amount - cand.total_amount)
                    if diff <= Decimal("0.01"):
                        score += 0.20
                        reasons.append(f"Exact amount match ({invoice.total_amount})")
                    elif diff / max(invoice.total_amount, cand.total_amount) <= Decimal("0.02"):
                        score += 0.10
                        reasons.append("Near-identical amount (within 2%)")

                # Date closeness
                if invoice.invoice_date and cand.invoice_date:
                    days_apart = abs((invoice.invoice_date - cand.invoice_date).days)
                    if days_apart == 0:
                        score += 0.10
                        reasons.append("Same invoice date")
                    elif days_apart <= 7:
                        score += 0.05
                        reasons.append(f"Dates within {days_apart} day(s)")

                # Only consider meaningful matches
                if score > best_prob and (reasons and (same_vendor or cur_num == cand_num)):
                    best_prob = min(0.99, round(score, 3))
                    best_match_id = cand.id
                    best_reasons = reasons

        if hash_matched or best_prob >= 0.85:
            status_val = "confirmed_duplicate"
        elif best_prob >= 0.60:
            status_val = "possible_duplicate"
        elif best_prob >= 0.45:
            status_val = "manual_investigation"
        else:
            status_val = "no_duplicate"
            best_match_id = None
            best_reasons = []

        record = DuplicateRecord(
            organization_id=org_id,
            invoice_id=invoice.id,
            matched_invoice_id=best_match_id,
            status=status_val,
            duplicate_probability=round(best_prob, 3),
            match_reasons=best_reasons,
            hash_matched=hash_matched,
        )
        self.db.add(record)

        if status_val != "no_duplicate":
            invoice.status = "duplicate_flagged"
            invoice.requires_manual_review = True
        invoice.current_stage = "duplicate_check"

        self.audit.log_event(
            action="invoice.duplicate_checked",
            resource_type="invoice",
            resource_id=invoice.id,
            organization_id=org_id,
            user_id=current_user.id,
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
            request_id=meta.request_id,
            details={
                "status": status_val,
                "matched_invoice_id": best_match_id,
                "duplicate_probability": round(best_prob, 3),
                "hash_matched": hash_matched,
            },
        )
        self.db.commit()
        self.db.refresh(record)
        return self._serialize(record)

    def list_duplicate_records(
        self,
        current_user: User,
        invoice_id: int,
        *,
        organization_id: int | None = None,
    ) -> list[DuplicateCheckResponse]:
        org_id = self._require_org_id(current_user, organization_id)
        if self.invoices.get_by_id_for_org(invoice_id, org_id, include_children=False) is None:
            raise NotFoundException(f"Invoice {invoice_id} was not found.")
        rows = list(
            self.db.scalars(
                select(DuplicateRecord)
                .where(
                    DuplicateRecord.invoice_id == invoice_id,
                    DuplicateRecord.organization_id == org_id,
                )
                .order_by(DuplicateRecord.id.desc())
            ).all()
        )
        return [self._serialize(r) for r in rows]

    def resolve_duplicate(
        self,
        current_user: User,
        invoice_id: int,
        payload: DuplicateResolveRequest,
        *,
        meta: RequestContextMeta,
        organization_id: int | None = None,
    ) -> DuplicateCheckResponse:
        org_id = self._require_org_id(current_user, organization_id)
        invoice = self.invoices.get_by_id_for_org(invoice_id, org_id, include_children=False)
        if invoice is None:
            raise NotFoundException(f"Invoice {invoice_id} was not found.")

        latest = self.db.scalar(
            select(DuplicateRecord)
            .where(
                DuplicateRecord.invoice_id == invoice_id,
                DuplicateRecord.organization_id == org_id,
            )
            .order_by(DuplicateRecord.id.desc())
        )
        if latest is None:
            raise NotFoundException(f"No duplicate check record found for invoice {invoice_id}.")

        latest.resolved_by_user_id = current_user.id
        latest.resolution_notes = payload.resolution_notes.strip()

        if payload.resolution == "not_duplicate":
            latest.status = "no_duplicate"
            if invoice.status == "duplicate_flagged":
                invoice.status = "pending_review"
        else:
            latest.status = "confirmed_duplicate"
            invoice.status = "duplicate_flagged"

        self.audit.log_event(
            action="invoice.duplicate_resolved",
            resource_type="invoice",
            resource_id=invoice.id,
            organization_id=org_id,
            user_id=current_user.id,
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
            request_id=meta.request_id,
            details={
                "resolution": payload.resolution,
                "notes": latest.resolution_notes,
            },
        )
        self.db.commit()
        self.db.refresh(latest)
        return self._serialize(latest)
