"""
Celery Background Tasks (Phase 12):
- `process_invoice_task`: runs the full extraction + agentic pipeline asynchronously with retries.
- `export_invoice_erp_task`: exports an approved invoice to ERP asynchronously with retries.
"""

from typing import Any

from sqlalchemy import select

from app.api.dependencies import RequestContextMeta
from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.base import utc_now
from app.db.models.invoice import Invoice
from app.db.models.system import BackgroundJob
from app.db.session import SessionLocal
from app.repositories.user_repository import UserRepository
from app.services.erp_service import ERPService
from app.workers.celery_app import celery_app
from app.workflows.invoice_pipeline import InvoiceAgentPipeline

logger = get_logger(__name__)


@celery_app.task(
    bind=True,
    name="invmind.process_invoice",
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_jitter=True,
    max_retries=3,
)
def process_invoice_task(
    self: Any,
    *,
    invoice_id: int,
    organization_id: int,
    actor_user_id: int,
) -> dict[str, Any]:
    """
    Background worker task executing the full invoice processing pipeline.
    Idempotently skips if the invoice was already approved/erp_synced.
    """
    settings = get_settings()
    task_id = getattr(self.request, "id", None)
    meta = RequestContextMeta(
        ip_address="worker",
        user_agent="CeleryWorker",
        request_id=task_id,
    )

    with SessionLocal() as db:
        job = (
            db.scalar(select(BackgroundJob).where(BackgroundJob.task_id == str(task_id)))
            if task_id
            else None
        )
        if job:
            job.status = "running"
            job.started_at = utc_now()
            db.commit()

        invoice = db.get(Invoice, invoice_id)
        if invoice is None or invoice.organization_id != organization_id:
            if job:
                job.status = "failed"
                job.error_message = "Invoice not found in organization."
                job.completed_at = utc_now()
                db.commit()
            return {"status": "skipped", "reason": "Invoice not found in organization"}
        if invoice.status in ("approved", "erp_synced"):
            if job:
                job.status = "completed"
                job.result_payload = {"status": "skipped_idempotent", "invoice_status": invoice.status}
                job.completed_at = utc_now()
                db.commit()
            return {
                "status": "skipped_idempotent",
                "invoice_id": invoice_id,
                "invoice_status": invoice.status,
            }

        actor = UserRepository(db).get_by_id(actor_user_id)
        if actor is None:
            if job:
                job.status = "failed"
                job.error_message = "Actor user not found."
                job.completed_at = utc_now()
                db.commit()
            return {"status": "failed", "reason": "Actor user not found"}

        try:
            result = InvoiceAgentPipeline(db, settings).run(
                actor,
                invoice_id,
                meta=meta,
                organization_id=organization_id,
            )
            payload = {
                "status": "completed",
                "invoice_id": invoice_id,
                "final_invoice_status": result.final_invoice_status,
                "requires_manual_review": result.requires_manual_review,
            }
            if job:
                job.status = "completed"
                job.result_payload = payload
                job.completed_at = utc_now()
                db.commit()
            return payload
        except Exception as exc:
            logger.exception("Celery task process_invoice failed for invoice %s", invoice_id)
            invoice.processing_error = f"Background worker error: {type(exc).__name__}"
            invoice.status = "failed"
            if job:
                job.status = "failed"
                job.error_message = f"{type(exc).__name__}: {exc}"
                job.completed_at = utc_now()
            db.commit()
            raise


@celery_app.task(
    bind=True,
    name="invmind.export_invoice_erp",
    autoretry_for=(Exception,),
    retry_backoff=True,
    max_retries=3,
)
def export_invoice_erp_task(
    self: Any,
    *,
    invoice_id: int,
    organization_id: int,
    actor_user_id: int,
    integration_id: int | None = None,
) -> dict[str, Any]:
    """Background worker task exporting an approved invoice to ERP."""
    meta = RequestContextMeta(
        ip_address="worker",
        user_agent="CeleryWorker",
        request_id=getattr(self.request, "id", None),
    )
    with SessionLocal() as db:
        actor = UserRepository(db).get_by_id(actor_user_id)
        if actor is None:
            return {"status": "failed", "reason": "Actor user not found"}
        sync_log = ERPService(db).export_invoice(
            actor,
            invoice_id,
            meta=meta,
            integration_id=integration_id,
            organization_id=organization_id,
        )
        return {
            "status": sync_log.sync_status,
            "sync_log_id": sync_log.id,
            "external_reference_id": sync_log.external_reference_id,
        }
