"""
ERP Integration & Synchronization Service (Phase 11).

Connects approved invoices to configured ERP adapters (`MockERPAdapter` or
external webhook/ERP adapters), handles retry attempts, records `ERPSyncLog`,
and blocks unapproved invoices from being exported.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import RequestContextMeta
from app.core.exceptions import BadRequestException, ConflictException, NotFoundException
from app.db.base import utc_now
from app.db.models.erp import ERPIntegration, ERPSyncLog
from app.db.models.user import User
from app.integrations.erp_adapter import BaseERPAdapter, build_erp_adapter
from app.repositories.audit_repository import AuditLogRepository
from app.repositories.invoice_repository import InvoiceRepository
from app.schemas.erp import (
    ERPIntegrationCreateRequest,
    ERPIntegrationResponse,
    ERPSyncLogResponse,
    ERPSyncStatusSummaryResponse,
)


class ERPService:
    """Manages ERP configurations, payload mapping, invoice export, and sync retries."""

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
            "Super Admin must specify `organization_id` for ERP operations."
        )

    def create_integration(
        self,
        current_user: User,
        payload: ERPIntegrationCreateRequest,
        *,
        meta: RequestContextMeta,
        organization_id: int | None = None,
    ) -> ERPIntegrationResponse:
        org_id = self._require_org_id(current_user, organization_id)
        config_json = dict(payload.extra_config)
        if payload.api_key_env_var:
            # Store the ENV VAR NAME only, never raw secrets in DB JSON!
            config_json["api_key_env_var"] = payload.api_key_env_var

        cfg = ERPIntegration(
            organization_id=org_id,
            name=payload.name.strip(),
            adapter_type=payload.adapter_type,
            base_url=payload.base_url.strip() if payload.base_url else None,
            auth_type=payload.auth_type,
            config_json=config_json,
            is_active=True,
        )
        self.db.add(cfg)
        self.db.flush()

        self.audit.log_event(
            action="erp.integration_created",
            resource_type="erp_integration",
            resource_id=cfg.id,
            organization_id=org_id,
            user_id=current_user.id,
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
            request_id=meta.request_id,
            details={"adapter_type": cfg.adapter_type},
        )
        self.db.commit()
        self.db.refresh(cfg)
        return ERPIntegrationResponse.model_validate(cfg)

    def list_integrations(
        self, current_user: User, *, organization_id: int | None = None
    ) -> list[ERPIntegrationResponse]:
        org_id = self._require_org_id(current_user, organization_id)
        rows = list(
            self.db.scalars(
                select(ERPIntegration)
                .where(ERPIntegration.organization_id == org_id)
                .order_by(ERPIntegration.id.desc())
            ).all()
        )
        return [ERPIntegrationResponse.model_validate(r) for r in rows]

    def _resolve_integration(
        self, org_id: int, integration_id: int | None = None
    ) -> ERPIntegration:
        if integration_id is not None:
            cfg = self.db.scalar(
                select(ERPIntegration).where(
                    ERPIntegration.id == integration_id,
                    ERPIntegration.organization_id == org_id,
                    ERPIntegration.is_active.is_(True),
                )
            )
            if cfg is None:
                raise NotFoundException(f"Active ERP integration {integration_id} not found.")
            return cfg

        cfg = self.db.scalar(
            select(ERPIntegration)
            .where(
                ERPIntegration.organization_id == org_id,
                ERPIntegration.is_active.is_(True),
            )
            .order_by(ERPIntegration.id.asc())
        )
        if cfg is None:
            # Provision a clean default Mock ERP integration for testing/development
            cfg = ERPIntegration(
                organization_id=org_id,
                name="Default Mock ERP",
                adapter_type="mock_erp",
                auth_type="none",
                config_json={},
                is_active=True,
            )
            self.db.add(cfg)
            self.db.flush()
        return cfg

    def export_invoice(
        self,
        current_user: User,
        invoice_id: int,
        *,
        meta: RequestContextMeta,
        integration_id: int | None = None,
        organization_id: int | None = None,
        adapter_override: BaseERPAdapter | None = None,
        max_retries: int = 2,
    ) -> ERPSyncLogResponse:
        org_id = self._require_org_id(current_user, organization_id)
        invoice = self.invoices.get_by_id_for_org(invoice_id, org_id, include_children=True)
        if invoice is None:
            raise NotFoundException(f"Invoice {invoice_id} was not found.")

        if invoice.status == "erp_synced":
            raise ConflictException(f"Invoice {invoice_id} is already synchronized to ERP.")
        if invoice.status != "approved":
            raise BadRequestException(
                f"Invoice {invoice_id} is in '{invoice.status}' status. Only approved invoices can be exported to ERP."
            )

        cfg = self._resolve_integration(org_id, integration_id)
        adapter = adapter_override or build_erp_adapter(
            cfg.adapter_type, base_url=cfg.base_url, config=cfg.config_json
        )
        mapped_payload = adapter.map_invoice(invoice, invoice.vendor)

        attempts = 0
        result = None
        for attempt in range(max_retries + 1):
            attempts = attempt
            result = adapter.export_invoice(mapped_payload)
            if result.success:
                break

        assert result is not None
        now = utc_now()
        sync_log = ERPSyncLog(
            organization_id=org_id,
            invoice_id=invoice.id,
            integration_id=cfg.id,
            sync_status="synced" if result.success else "failed",
            external_reference_id=result.external_reference_id,
            mapped_payload=mapped_payload,
            response_payload=result.response_payload,
            error_message=result.error_message,
            retry_count=attempts,
            synced_at=now if result.success else None,
        )
        self.db.add(sync_log)

        if result.success:
            invoice.status = "erp_synced"
            invoice.current_stage = "erp_synced"
            cfg.last_tested_at = now

        self.audit.log_event(
            action="erp.export_succeeded" if result.success else "erp.export_failed",
            resource_type="invoice",
            resource_id=invoice.id,
            organization_id=org_id,
            user_id=current_user.id,
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
            request_id=meta.request_id,
            details={
                "integration_id": cfg.id,
                "adapter_type": cfg.adapter_type,
                "external_reference_id": result.external_reference_id,
                "retry_count": attempts,
            },
        )
        self.db.commit()
        self.db.refresh(sync_log)
        return ERPSyncLogResponse.model_validate(sync_log)

    def retry_sync(
        self,
        current_user: User,
        sync_log_id: int,
        *,
        meta: RequestContextMeta,
        organization_id: int | None = None,
        adapter_override: BaseERPAdapter | None = None,
    ) -> ERPSyncLogResponse:
        org_id = self._require_org_id(current_user, organization_id)
        prior_log = self.db.scalar(
            select(ERPSyncLog).where(
                ERPSyncLog.id == sync_log_id,
                ERPSyncLog.organization_id == org_id,
            )
        )
        if prior_log is None:
            raise NotFoundException(f"ERP sync log {sync_log_id} was not found.")
        if prior_log.sync_status == "synced":
            raise BadRequestException("This ERP sync attempt has already succeeded.")

        return self.export_invoice(
            current_user,
            prior_log.invoice_id,
            meta=meta,
            integration_id=prior_log.integration_id,
            organization_id=org_id,
            adapter_override=adapter_override,
        )

    def get_sync_status(
        self,
        current_user: User,
        invoice_id: int,
        *,
        organization_id: int | None = None,
    ) -> ERPSyncStatusSummaryResponse:
        org_id = self._require_org_id(current_user, organization_id)
        invoice = self.invoices.get_by_id_for_org(invoice_id, org_id, include_children=False)
        if invoice is None:
            raise NotFoundException(f"Invoice {invoice_id} was not found.")

        attempts = list(
            self.db.scalars(
                select(ERPSyncLog)
                .where(
                    ERPSyncLog.invoice_id == invoice_id,
                    ERPSyncLog.organization_id == org_id,
                )
                .order_by(ERPSyncLog.id.desc())
            ).all()
        )
        serialized = [ERPSyncLogResponse.model_validate(a) for a in attempts]
        return ERPSyncStatusSummaryResponse(
            invoice_id=invoice.id,
            invoice_status=invoice.status,
            latest_sync=serialized[0] if serialized else None,
            attempts=serialized,
        )
