"""
All 8 Specialized InvoMind Agents (Phases 8 & 9).

Each agent inherits from `BaseAgent`, accepts a typed Pydantic input, returns a
typed Pydantic output, supports local Ollama LLMs where appropriate with automatic
rule-based fallbacks, and NEVER independently approves or alters financial ledger records.
"""

from collections import Counter
from decimal import Decimal
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.base import BaseAgent
from app.agents.llm_client import LLMUnavailableError, OllamaClient
from app.agents.schemas import (
    AnomalyAgentInput,
    AnomalyAgentOutput,
    AnomalyFlagSchema,
    ApprovalAgentInput,
    ApprovalAgentOutput,
    ClassificationInput,
    ClassificationOutput,
    DuplicateAgentInput,
    DuplicateAgentOutput,
    ERPAgentInput,
    ERPAgentOutput,
    ExtractionAgentInput,
    ExtractionAgentOutput,
    ReportingAgentInput,
    ReportingAgentOutput,
    ValidationAgentInput,
    ValidationAgentOutput,
)
from app.api.dependencies import RequestContextMeta
from app.core.config import Settings
from app.db.models.analysis import ValidationResult
from app.db.models.invoice import Invoice
from app.db.models.rbac import Role
from app.db.models.user import User
from app.processors.invoice_parser import parse_invoice_text
from app.schemas.extraction import ExtractedInvoicePayload
from app.services.anomaly_service import AnomalyDetectionService
from app.services.duplicate_service import DuplicateDetectionService
from app.services.validation_service import InvoiceValidationService

_SYSTEM_META = RequestContextMeta(
    ip_address="127.0.0.1",
    user_agent="InvoMind-AgentPipeline",
    request_id=None,
)


class ClassificationAgent(BaseAgent[ClassificationInput, ClassificationOutput]):
    """Agent 1: Classifies invoice type, document format, expense category, and vendor."""

    agent_name = "InvoiceClassificationAgent"

    def run_primary(self, agent_input: ClassificationInput) -> tuple[ClassificationOutput, str]:
        client = OllamaClient(self.settings)
        if not client.is_available():
            raise LLMUnavailableError("Local Ollama server is not running.")

        prompt = (
            "Classify this invoice text and return JSON with keys: "
            "invoice_type (tax_invoice|proforma_invoice|credit_note|utility_bill|general_invoice), "
            "expense_category (cloud_infrastructure|software_saas|hardware_it|professional_services|office_logistics|general_expense), "
            "confidence (float 0-1).\n\n"
            f"Text:\n{agent_input.raw_text[:2500]}"
        )
        data = client.generate_json(prompt, system_prompt="You are an invoice classifier.")
        output = ClassificationOutput(
            invoice_type=str(data.get("invoice_type", "tax_invoice")),
            document_format=agent_input.document_type,
            expense_category=str(data.get("expense_category", "general_expense")),
            identified_vendor_name=agent_input.vendor_name,
            identified_vendor_gstin=agent_input.vendor_gstin,
            confidence=float(data.get("confidence", 0.85)),
        )
        return output, f"ollama:{client.model}"

    def run_fallback(self, agent_input: ClassificationInput) -> tuple[ClassificationOutput, str]:
        lower = agent_input.raw_text.lower()
        if "credit note" in lower:
            inv_type = "credit_note"
        elif "proforma" in lower:
            inv_type = "proforma_invoice"
        elif any(k in lower for k in ("electricity", "internet", "broadband", "utility")):
            inv_type = "utility_bill"
        elif "tax invoice" in lower or "gstin" in lower:
            inv_type = "tax_invoice"
        else:
            inv_type = "general_invoice"

        if any(k in lower for k in ("kubernetes", "cloud", "aws", "azure", "hosting", "server")):
            category = "cloud_infrastructure"
        elif any(k in lower for k in ("subscription", "saas", "license", "software")):
            category = "software_saas"
        elif any(k in lower for k in ("laptop", "hardware", "monitor", "printer", "router")):
            category = "hardware_it"
        elif any(k in lower for k in ("consulting", "audit", "legal", "advisory", "training")):
            category = "professional_services"
        elif any(k in lower for k in ("courier", "freight", "shipping", "logistics", "stationery")):
            category = "office_logistics"
        else:
            category = "general_expense"

        return (
            ClassificationOutput(
                invoice_type=inv_type,
                document_format=agent_input.document_type,
                expense_category=category,
                identified_vendor_name=agent_input.vendor_name,
                identified_vendor_gstin=agent_input.vendor_gstin,
                confidence=0.88 if agent_input.raw_text.strip() else 0.30,
            ),
            "rule_based_fallback",
        )


class DataExtractionAgent(BaseAgent[ExtractionAgentInput, ExtractionAgentOutput]):
    """Agent 2: Structures raw invoice text into JSON and identifies missing fields."""

    agent_name = "DataExtractionAgent"

    def run_primary(self, agent_input: ExtractionAgentInput) -> tuple[ExtractionAgentOutput, str]:
        client = OllamaClient(self.settings)
        if not client.is_available():
            raise LLMUnavailableError("Local Ollama server is not running.")

        prompt = (
            "Extract invoice fields into JSON matching keys: invoice_number, invoice_date (YYYY-MM-DD), "
            "due_date (YYYY-MM-DD), vendor_name, vendor_gstin, buyer_name, buyer_gstin, "
            "purchase_order_number, currency, subtotal_amount, cgst_amount, sgst_amount, igst_amount, "
            "total_tax_amount, total_amount, payment_terms.\n\n"
            f"Invoice text:\n{agent_input.raw_text[:3500]}"
        )
        raw_json = client.generate_json(prompt)
        validated = ExtractedInvoicePayload.model_validate(raw_json)
        missing = [
            key for key in ("invoice_number", "invoice_date", "vendor_name", "total_amount")
            if getattr(validated, key) is None
        ]
        return (
            ExtractionAgentOutput(
                structured_payload=json.loads(validated.model_dump_json()),
                missing_fields=missing,
                confidence_score=0.90 if not missing else 0.65,
            ),
            f"ollama:{client.model}",
        )

    def run_fallback(self, agent_input: ExtractionAgentInput) -> tuple[ExtractionAgentOutput, str]:
        parsed = parse_invoice_text(
            agent_input.raw_text, base_source_confidence=agent_input.base_confidence
        )
        return (
            ExtractionAgentOutput(
                structured_payload=json.loads(parsed.payload.model_dump_json()),
                missing_fields=parsed.missing_fields,
                confidence_score=parsed.overall_confidence,
            ),
            "rule_based_fallback",
        )


class ValidationAgent(BaseAgent[ValidationAgentInput, ValidationAgentOutput]):
    """Agent 3: Executes deterministic validation checks via InvoiceValidationService."""

    agent_name = "ValidationAgent"

    def __init__(self, db: Session, settings: Settings, *, actor_user: User) -> None:
        super().__init__(db, settings)
        self.actor_user = actor_user

    def run_primary(self, agent_input: ValidationAgentInput) -> tuple[ValidationAgentOutput, str]:
        result = InvoiceValidationService(self.db).validate_invoice(
            self.actor_user,
            agent_input.invoice_id,
            meta=_SYSTEM_META,
            organization_id=agent_input.organization_id,
        )
        return (
            ValidationAgentOutput(
                validation_status=result.validation_status,
                errors=[e.model_dump() for e in result.errors],
                warnings=[w.model_dump() for w in result.warnings],
                confidence_score=result.confidence_score,
                requires_manual_review=result.requires_manual_review,
            ),
            "deterministic_validation_engine",
        )


class DuplicateDetectionAgent(BaseAgent[DuplicateAgentInput, DuplicateAgentOutput]):
    """Agent 4: Runs SHA-256 hash and metadata similarity duplicate detection."""

    agent_name = "DuplicateDetectionAgent"

    def __init__(self, db: Session, settings: Settings, *, actor_user: User) -> None:
        super().__init__(db, settings)
        self.actor_user = actor_user

    def run_primary(self, agent_input: DuplicateAgentInput) -> tuple[DuplicateAgentOutput, str]:
        result = DuplicateDetectionService(self.db).check_duplicate(
            self.actor_user,
            agent_input.invoice_id,
            meta=_SYSTEM_META,
            organization_id=agent_input.organization_id,
        )
        return (
            DuplicateAgentOutput(
                status=result.status,
                matched_invoice_id=result.matched_invoice_id,
                duplicate_probability=result.duplicate_probability,
                hash_matched=result.hash_matched,
                match_reasons=result.match_reasons,
            ),
            "deterministic_duplicate_engine",
        )


class FraudAnomalyAgent(BaseAgent[AnomalyAgentInput, AnomalyAgentOutput]):
    """Agent 5: Assesses financial & structural anomalies without auto-accusing vendors."""

    agent_name = "FraudAndAnomalyAgent"

    def __init__(self, db: Session, settings: Settings, *, actor_user: User) -> None:
        super().__init__(db, settings)
        self.actor_user = actor_user

    def run_primary(self, agent_input: AnomalyAgentInput) -> tuple[AnomalyAgentOutput, str]:
        res = AnomalyDetectionService(self.db).detect_anomalies(
            self.actor_user,
            agent_input.invoice_id,
            meta=_SYSTEM_META,
            organization_id=agent_input.organization_id,
        )
        return (
            AnomalyAgentOutput(
                risk_score=res.risk_score,
                risk_level=res.risk_level,
                requires_manual_review=res.requires_manual_review,
                flags=[AnomalyFlagSchema(**f.model_dump()) for f in res.flags],
                explanation=res.explanation or "",
            ),
            "deterministic_anomaly_scorer",
        )


class ApprovalAgent(BaseAgent[ApprovalAgentInput, ApprovalAgentOutput]):
    """
    Agent 6: Computes approval routing and reviewer assignment.
    Never automatically approves invoices that fail validation, show duplicates,
    carry high anomaly risk, or have low OCR confidence.
    """

    agent_name = "ApprovalRoutingAgent"

    def _find_reviewer(self, organization_id: int, preferred_roles: tuple[str, ...]) -> int | None:
        for role_name in preferred_roles:
            reviewer = self.db.scalar(
                select(User)
                .join(User.role)
                .where(
                    User.organization_id == organization_id,
                    User.is_active.is_(True),
                    Role.name == role_name,
                )
                .order_by(User.id.asc())
            )
            if reviewer is not None:
                return reviewer.id
        return None

    def run_primary(self, agent_input: ApprovalAgentInput) -> tuple[ApprovalAgentOutput, str]:
        reasons: list[str] = []
        high_risk = agent_input.anomaly_risk_score >= 0.40
        has_dup = agent_input.duplicate_status != "no_duplicate"
        val_failed = agent_input.validation_status == "failed"
        low_conf = agent_input.confidence_score < 0.75
        high_value = agent_input.total_amount >= Decimal("50000.00")

        if val_failed:
            reasons.append("Critical validation failed")
        if has_dup:
            reasons.append(f"Duplicate status '{agent_input.duplicate_status}'")
        if high_risk:
            reasons.append(f"Elevated anomaly score ({agent_input.anomaly_risk_score:.2f})")
        if low_conf:
            reasons.append(f"Low extraction confidence ({agent_input.confidence_score:.2f})")
        if high_value:
            reasons.append(f"High invoice value ({agent_input.total_amount})")

        if has_dup or high_risk or high_value:
            recommended_action = "finance_manager_review"
            required_role = "finance_manager"
            priority = "urgent" if (has_dup or agent_input.anomaly_risk_score >= 0.75) else "high"
            reviewer_id = self._find_reviewer(
                agent_input.organization_id,
                ("finance_manager", "organization_admin"),
            )
        elif val_failed or low_conf:
            recommended_action = "manual_review"
            required_role = "invoice_reviewer"
            priority = "high" if val_failed else "normal"
            reviewer_id = self._find_reviewer(
                agent_input.organization_id,
                ("invoice_reviewer", "accountant", "finance_manager", "organization_admin"),
            )
        else:
            recommended_action = "ready_for_standard_approval"
            required_role = "invoice_reviewer"
            priority = "normal"
            reviewer_id = self._find_reviewer(
                agent_input.organization_id,
                ("invoice_reviewer", "finance_manager", "organization_admin"),
            )

        reason_text = (
            "; ".join(reasons)
            if reasons
            else "All validation, duplicate, and risk checks passed; routed for authorized approval."
        )
        return (
            ApprovalAgentOutput(
                recommended_action=recommended_action,  # type: ignore[arg-type]
                required_role=required_role,
                priority=priority,  # type: ignore[arg-type]
                assigned_reviewer_id=reviewer_id,
                routing_reason=reason_text,
                # Strictly prohibit blind auto-approval on risky/failed/low-confidence invoices
                auto_approval_permitted=False,
            ),
            "rule_based_approval_router",
        )


class ERPIntegrationAgent(BaseAgent[ERPAgentInput, ERPAgentOutput]):
    """Agent 7: Verifies ERP export eligibility (only approved invoices may sync)."""

    agent_name = "ERPIntegrationAgent"

    def run_primary(self, agent_input: ERPAgentInput) -> tuple[ERPAgentOutput, str]:
        if agent_input.invoice_status != "approved":
            return (
                ERPAgentOutput(
                    eligible_for_export=False,
                    sync_status="blocked_unapproved",
                    message=(
                        f"Invoice #{agent_input.invoice_id} is in '{agent_input.invoice_status}' status; "
                        "authorized human approval is required before ERP export."
                    ),
                ),
                "erp_policy_guard",
            )
        return (
            ERPAgentOutput(
                eligible_for_export=True,
                sync_status="ready_for_export",
                message="Invoice is approved and eligible for ERP adapter export.",
            ),
            "erp_policy_guard",
        )


class ReportingAgent(BaseAgent[ReportingAgentInput, ReportingAgentOutput]):
    """Agent 8: Computes real organization-level invoice and failure statistics from PostgreSQL/SQLite."""

    agent_name = "ReportingAgent"

    def run_primary(self, agent_input: ReportingAgentInput) -> tuple[ReportingAgentOutput, str]:
        org_id = agent_input.organization_id
        invoices = list(
            self.db.scalars(
                select(Invoice).where(Invoice.organization_id == org_id)
            ).all()
        )
        total = len(invoices)
        pending_review = sum(
            1 for inv in invoices if inv.status in ("pending_review", "duplicate_flagged", "validation_failed")
        )
        approved = sum(1 for inv in invoices if inv.status in ("approved", "erp_synced"))

        validations = list(
            self.db.scalars(
                select(ValidationResult).where(ValidationResult.organization_id == org_id)
            ).all()
        )
        failed_val = sum(1 for v in validations if v.validation_status == "failed")
        failure_counter: Counter[str] = Counter()
        for val in validations:
            for err in (val.errors or []):
                code = err.get("code")
                if code:
                    failure_counter[str(code)] += 1

        top_failures = [
            {"code": code, "count": count}
            for code, count in failure_counter.most_common(5)
        ]

        summary = (
            f"Organization has {total} invoice(s): {approved} approved/synced, "
            f"{pending_review} requiring review, and {failed_val} failed validation run(s)."
        )
        return (
            ReportingAgentOutput(
                total_invoices=total,
                pending_review_count=pending_review,
                approved_count=approved,
                failed_validation_count=failed_val,
                top_validation_failures=top_failures,
                summary=summary,
            ),
            "sql_analytics_aggregator",
        )
