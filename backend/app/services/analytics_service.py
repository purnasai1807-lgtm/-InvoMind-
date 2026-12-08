"""
Analytics, Audit Log Querying, and Platform Admin Services (Phase 13).
All metrics are aggregated directly from real SQL database records.
"""

from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import BadRequestException, ForbiddenException
from app.db.models.analysis import (
    AgentExecution,
    AnomalyResult,
    DuplicateRecord,
    ValidationResult,
)
from app.db.models.erp import ERPSyncLog
from app.db.models.invoice import ExtractedInvoiceData, Invoice
from app.db.models.organization import Organization
from app.db.models.rbac import Role
from app.db.models.system import AuditLog
from app.db.models.user import User
from app.schemas.analytics import (
    AdminPlatformOverviewResponse,
    AdminRoleSummary,
    AgentTimingSummary,
    AnalyticsOverviewResponse,
    AuditLogResponse,
    InvoiceBreakdownResponse,
    PaginatedAuditLogsResponse,
    ProcessingPerformanceResponse,
    ValidationCodeCount,
    VendorSpendSummary,
)


class AnalyticsService:
    """Computes real-time analytics and queries audit logs with strict tenant isolation."""

    def __init__(self, db: Session) -> None:
        self.db = db

    @staticmethod
    def _require_org_id(current_user: User, explicit_org_id: int | None = None) -> int:
        if current_user.organization_id is not None:
            if explicit_org_id is not None and explicit_org_id != current_user.organization_id:
                raise ForbiddenException("Cannot query analytics for another organization.")
            return current_user.organization_id
        if explicit_org_id is not None:
            return explicit_org_id
        raise BadRequestException("Super Admin must specify `organization_id` for org analytics.")

    def get_overview(
        self, current_user: User, *, organization_id: int | None = None
    ) -> AnalyticsOverviewResponse:
        org_id = self._require_org_id(current_user, organization_id)
        invoices = list(
            self.db.scalars(select(Invoice).where(Invoice.organization_id == org_id)).all()
        )

        status_counts: Counter[str] = Counter(inv.status for inv in invoices)
        total_amount = sum((inv.total_amount for inv in invoices), Decimal("0.00"))
        approved_amount = sum(
            (inv.total_amount for inv in invoices if inv.status in ("approved", "erp_synced")),
            Decimal("0.00"),
        )
        conf_values = [
            inv.overall_confidence for inv in invoices if inv.overall_confidence is not None
        ]
        avg_conf = round(sum(conf_values) / len(conf_values), 3) if conf_values else None

        dup_count = (
            self.db.scalar(
                select(func.count(func.distinct(DuplicateRecord.invoice_id))).where(
                    DuplicateRecord.organization_id == org_id,
                    DuplicateRecord.status != "no_duplicate",
                )
            )
            or 0
        )
        high_risk_count = (
            self.db.scalar(
                select(func.count(func.distinct(AnomalyResult.invoice_id))).where(
                    AnomalyResult.organization_id == org_id,
                    AnomalyResult.risk_level.in_(("high", "critical")),
                )
            )
            or 0
        )

        return AnalyticsOverviewResponse(
            organization_id=org_id,
            total_invoices=len(invoices),
            total_amount=total_amount,
            approved_amount=approved_amount,
            status_breakdown=dict(status_counts),
            pending_review_count=sum(
                1 for inv in invoices if inv.status in ("pending_review", "validation_failed", "duplicate_flagged", "changes_requested")
            ),
            approved_count=status_counts.get("approved", 0),
            rejected_count=status_counts.get("rejected", 0),
            erp_synced_count=status_counts.get("erp_synced", 0),
            duplicate_flagged_count=int(dup_count),
            high_risk_anomaly_count=int(high_risk_count),
            average_extraction_confidence=avg_conf,
        )

    def get_invoice_breakdown(
        self, current_user: User, *, organization_id: int | None = None
    ) -> InvoiceBreakdownResponse:
        org_id = self._require_org_id(current_user, organization_id)
        invoices = list(
            self.db.scalars(
                select(Invoice)
                .options(selectinload(Invoice.vendor))
                .where(Invoice.organization_id == org_id)
            ).all()
        )

        by_source = dict(Counter(inv.source_channel for inv in invoices))
        by_currency = dict(Counter(inv.currency for inv in invoices))

        daily_counts: Counter[str] = Counter()
        vendor_totals: dict[tuple[int | None, str], list[Decimal]] = defaultdict(list)

        for inv in invoices:
            daily_counts[inv.created_at.date().isoformat()] += 1
            v_key = (
                inv.vendor_id,
                inv.vendor.name if inv.vendor else "Unassigned Vendor",
            )
            vendor_totals[v_key].append(inv.total_amount)

        top_vendors = [
            VendorSpendSummary(
                vendor_id=vid,
                vendor_name=vname,
                invoice_count=len(amounts),
                total_spend=sum(amounts, Decimal("0.00")),
            )
            for (vid, vname), amounts in vendor_totals.items()
        ]
        top_vendors.sort(key=lambda x: x.total_spend, reverse=True)

        return InvoiceBreakdownResponse(
            organization_id=org_id,
            by_source_channel=by_source,
            by_currency=by_currency,
            top_vendors=top_vendors[:10],
            daily_upload_counts=dict(sorted(daily_counts.items())),
        )

    def get_processing_performance(
        self, current_user: User, *, organization_id: int | None = None
    ) -> ProcessingPerformanceResponse:
        org_id = self._require_org_id(current_user, organization_id)

        validations = list(
            self.db.scalars(
                select(ValidationResult).where(ValidationResult.organization_id == org_id)
            ).all()
        )
        passed = sum(1 for v in validations if v.validation_status == "passed")
        warned = sum(1 for v in validations if v.validation_status == "passed_with_warnings")
        failed = sum(1 for v in validations if v.validation_status == "failed")

        err_counter: Counter[str] = Counter()
        for val in validations:
            for err in (val.errors or []):
                code = err.get("code")
                if code:
                    err_counter[str(code)] += 1

        top_errors = [
            ValidationCodeCount(code=code, count=count)
            for code, count in err_counter.most_common(10)
        ]

        execs = list(
            self.db.scalars(
                select(AgentExecution).where(AgentExecution.organization_id == org_id)
            ).all()
        )
        by_agent: dict[str, list[AgentExecution]] = defaultdict(list)
        for ex in execs:
            by_agent[ex.agent_name].append(ex)

        agent_perf: list[AgentTimingSummary] = []
        for name, runs in sorted(by_agent.items()):
            durations = [r.duration_ms for r in runs if r.duration_ms is not None]
            agent_perf.append(
                AgentTimingSummary(
                    agent_name=name,
                    runs=len(runs),
                    fallback_runs=sum(1 for r in runs if r.used_fallback),
                    avg_duration_ms=(
                        round(sum(durations) / len(durations), 2) if durations else None
                    ),
                )
            )

        erp_logs = list(
            self.db.scalars(
                select(ERPSyncLog).where(ERPSyncLog.organization_id == org_id)
            ).all()
        )
        erp_ok = sum(1 for s in erp_logs if s.sync_status == "synced")
        erp_fail = sum(1 for s in erp_logs if s.sync_status == "failed")

        # Turnaround & exception monitoring metrics computed strictly from real SQL rows
        def _seconds_between(start: datetime | None, end: datetime | None) -> float | None:
            if start is None or end is None:
                return None
            s = start.replace(tzinfo=None)
            e = end.replace(tzinfo=None)
            delta = (e - s).total_seconds()
            return max(0.0, delta)

        org_invoices = list(
            self.db.scalars(select(Invoice).where(Invoice.organization_id == org_id)).all()
        )
        proc_durations: list[float] = []
        app_durations: list[float] = []
        for inv in org_invoices:
            if (d := _seconds_between(inv.created_at, inv.processed_at)) is not None:
                proc_durations.append(d)
            if (d := _seconds_between(inv.created_at, inv.approved_at)) is not None:
                app_durations.append(d)

        inv_by_id = {inv.id: inv for inv in org_invoices}
        sync_durations: list[float] = []
        for log in erp_logs:
            if log.sync_status == "synced" and log.synced_at is not None:
                inv = inv_by_id.get(log.invoice_id)
                anchor = inv.approved_at if (inv and inv.approved_at) else (inv.created_at if inv else None)
                if (d := _seconds_between(anchor, log.synced_at)) is not None:
                    sync_durations.append(d)

        extractions = list(
            self.db.scalars(
                select(ExtractedInvoiceData).where(ExtractedInvoiceData.organization_id == org_id)
            ).all()
        )
        missing_counter: Counter[str] = Counter()
        for ext in extractions:
            for field in (ext.missing_fields or []):
                missing_counter[str(field)] += 1
        top_missing = [
            ValidationCodeCount(code=code, count=count)
            for code, count in missing_counter.most_common(10)
        ]

        exception_counts = {
            "validation_failed": sum(1 for i in org_invoices if i.status == "validation_failed"),
            "duplicate_flagged": sum(1 for i in org_invoices if i.status == "duplicate_flagged"),
            "changes_requested": sum(1 for i in org_invoices if i.status == "changes_requested"),
            "pending_review": sum(1 for i in org_invoices if i.status == "pending_review"),
            "low_confidence": sum(
                1
                for i in org_invoices
                if i.overall_confidence is not None and i.overall_confidence < 0.75
            ),
        }

        bottlenecks: list[str] = []
        if exception_counts["validation_failed"] > 0:
            bottlenecks.append(
                f"{exception_counts['validation_failed']} invoice(s) blocked on critical validation failures in Action Center."
            )
        if exception_counts["duplicate_flagged"] > 0:
            bottlenecks.append(
                f"{exception_counts['duplicate_flagged']} invoice(s) awaiting duplicate resolution."
            )
        if exception_counts["pending_review"] > 0:
            bottlenecks.append(
                f"{exception_counts['pending_review']} invoice(s) pending reviewer/approver decision."
            )
        if top_errors:
            bottlenecks.append(
                f"Top recurring validation rule failure: {top_errors[0].code} ({top_errors[0].count} occurrences)."
            )
        if erp_fail > 0:
            bottlenecks.append(
                f"{erp_fail} ERP export failure(s) recorded — review ERP sync logs and retry."
            )

        return ProcessingPerformanceResponse(
            organization_id=org_id,
            total_validation_runs=len(validations),
            validation_passed_count=passed,
            validation_warning_count=warned,
            validation_failed_count=failed,
            top_validation_errors=top_errors,
            top_missing_fields=top_missing,
            agent_performance=agent_perf,
            erp_sync_succeeded=erp_ok,
            erp_sync_failed=erp_fail,
            avg_seconds_to_processed=(
                round(sum(proc_durations) / len(proc_durations), 2) if proc_durations else None
            ),
            avg_seconds_to_approved=(
                round(sum(app_durations) / len(app_durations), 2) if app_durations else None
            ),
            avg_seconds_to_erp_sync=(
                round(sum(sync_durations) / len(sync_durations), 2) if sync_durations else None
            ),
            exception_breakdown=exception_counts,
            bottlenecks=bottlenecks,
        )

    def list_audit_logs(
        self,
        current_user: User,
        *,
        page: int,
        page_size: int,
        organization_id: int | None = None,
        action: str | None = None,
        resource_type: str | None = None,
        user_id: int | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> PaginatedAuditLogsResponse:
        if current_user.role.name != "super_admin":
            if organization_id is not None and organization_id != current_user.organization_id:
                raise ForbiddenException("Cannot access audit logs of another organization.")
            target_org_id: int | None = current_user.organization_id
        else:
            target_org_id = organization_id

        filters = []
        if target_org_id is not None:
            filters.append(AuditLog.organization_id == target_org_id)
        if action:
            filters.append(AuditLog.action == action.strip())
        if resource_type:
            filters.append(AuditLog.resource_type == resource_type.strip())
        if user_id is not None:
            filters.append(AuditLog.user_id == user_id)
        if date_from is not None:
            filters.append(func.date(AuditLog.created_at) >= date_from.isoformat())
        if date_to is not None:
            filters.append(func.date(AuditLog.created_at) <= date_to.isoformat())

        count_stmt = select(func.count(AuditLog.id))
        stmt = select(AuditLog)
        if filters:
            count_stmt = count_stmt.where(*filters)
            stmt = stmt.where(*filters)

        total = self.db.scalar(count_stmt) or 0
        rows = list(
            self.db.scalars(
                stmt.order_by(AuditLog.id.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).all()
        )
        return PaginatedAuditLogsResponse(
            items=[AuditLogResponse.model_validate(r) for r in rows],
            total=int(total),
            page=page,
            page_size=page_size,
        )

    def get_admin_platform_overview(self) -> AdminPlatformOverviewResponse:
        total_orgs = self.db.scalar(select(func.count(Organization.id))) or 0
        active_orgs = (
            self.db.scalar(
                select(func.count(Organization.id)).where(Organization.is_active.is_(True))
            )
            or 0
        )
        total_users = self.db.scalar(select(func.count(User.id))) or 0
        active_users = (
            self.db.scalar(select(func.count(User.id)).where(User.is_active.is_(True)))
            or 0
        )
        total_invoices = self.db.scalar(select(func.count(Invoice.id))) or 0
        synced_invoices = (
            self.db.scalar(
                select(func.count(Invoice.id)).where(Invoice.status == "erp_synced")
            )
            or 0
        )
        return AdminPlatformOverviewResponse(
            total_organizations=int(total_orgs),
            active_organizations=int(active_orgs),
            total_users=int(total_users),
            active_users=int(active_users),
            total_invoices=int(total_invoices),
            total_erp_synced_invoices=int(synced_invoices),
        )

    def list_roles(self) -> list[AdminRoleSummary]:
        roles = list(
            self.db.scalars(
                select(Role).options(selectinload(Role.permissions)).order_by(Role.id.asc())
            ).all()
        )
        return [
            AdminRoleSummary(
                id=role.id,
                name=role.name,
                display_name=role.display_name,
                description=role.description,
                permissions=sorted(p.code for p in role.permissions),
            )
            for role in roles
        ]
