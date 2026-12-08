"""
Persistent Background Task Dispatch & Status Tracking Service.

Uses the `background_jobs` database table so task statuses survive server
restarts, multi-worker deployments, and separate Celery worker containers.
"""

from typing import Any
import uuid

from fastapi import BackgroundTasks
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import RequestContextMeta
from app.core.config import Settings
from app.core.exceptions import BadRequestException, NotFoundException
from app.db.base import utc_now
from app.db.models.invoice import Invoice
from app.db.models.system import BackgroundJob
from app.db.models.user import User
from app.repositories.audit_repository import AuditLogRepository
from app.repositories.invoice_repository import InvoiceRepository
from app.workers.celery_app import celery_app, check_redis_health
from app.workflows.invoice_pipeline import InvoiceAgentPipeline


class EnqueueJobResponse(BaseModel):
    task_id: str
    invoice_id: int
    status: str
    backend_mode: str
    idempotent_reuse: bool = False


class BulkEnqueueResponse(BaseModel):
    total_requested: int
    queued_count: int
    jobs: list[EnqueueJobResponse] = Field(default_factory=list)


class JobStatusResponse(BaseModel):
    task_id: str
    invoice_id: int | None = None
    task_name: str
    backend_mode: str
    status: str
    result: dict[str, Any] | None = None
    error: str | None = None


def _execute_local_pipeline_task(
    *,
    task_id: str,
    invoice_id: int,
    organization_id: int,
    actor_user_id: int,
    session_factory: Any,
    settings: Settings,
) -> None:
    """Runs inside FastAPI BackgroundTasks when Redis/Celery worker isn't active."""
    meta = RequestContextMeta(
        ip_address="background_task",
        user_agent="FastAPI-BackgroundTasks",
        request_id=task_id,
    )

    with session_factory() as db:
        from app.repositories.user_repository import UserRepository

        job = db.scalar(select(BackgroundJob).where(BackgroundJob.task_id == task_id))
        if job:
            job.status = "running"
            job.started_at = utc_now()
            db.commit()

        actor = UserRepository(db).get_by_id(actor_user_id)
        if actor is None:
            if job:
                job.status = "failed"
                job.error_message = "Actor user no longer exists."
                job.completed_at = utc_now()
                db.commit()
            return

        try:
            res = InvoiceAgentPipeline(db, settings).run(
                actor,
                invoice_id,
                meta=meta,
                organization_id=organization_id,
            )
            if job:
                job.status = "completed"
                job.result_payload = {
                    "invoice_id": invoice_id,
                    "final_invoice_status": res.final_invoice_status,
                    "requires_manual_review": res.requires_manual_review,
                }
                job.completed_at = utc_now()
                db.commit()
        except Exception as exc:
            inv = db.get(Invoice, invoice_id)
            if inv:
                inv.status = "failed"
                inv.processing_error = f"Background processing error: {type(exc).__name__}"
            if job:
                job.status = "failed"
                job.error_message = f"{type(exc).__name__}: {exc}"
                job.completed_at = utc_now()
            db.commit()


class BackgroundTaskService:
    """Coordinates idempotent DB-persisted background job queueing and status tracking."""

    def __init__(
        self, db: Session, settings: Settings, session_factory: Any
    ) -> None:
        self.db = db
        self.settings = settings
        self.session_factory = session_factory
        self.invoices = InvoiceRepository(db)
        self.audit = AuditLogRepository(db)

    @staticmethod
    def _require_org_id(current_user: User, explicit_org_id: int | None = None) -> int:
        if current_user.organization_id is not None:
            return current_user.organization_id
        if explicit_org_id is not None:
            return explicit_org_id
        raise BadRequestException("Super Admin must specify `organization_id`.")

    def enqueue_invoice_processing(
        self,
        current_user: User,
        invoice_id: int,
        *,
        background_tasks: BackgroundTasks,
        meta: RequestContextMeta,
        force: bool = False,
        organization_id: int | None = None,
    ) -> EnqueueJobResponse:
        org_id = self._require_org_id(current_user, organization_id)
        invoice = self.invoices.get_by_id_for_org(invoice_id, org_id, include_children=False)
        if invoice is None:
            raise NotFoundException(f"Invoice {invoice_id} was not found.")

        # Idempotency check against persisted BackgroundJob records
        if not force and invoice.status in ("queued", "ocr_processing"):
            existing = self.db.scalar(
                select(BackgroundJob)
                .where(
                    BackgroundJob.invoice_id == invoice_id,
                    BackgroundJob.organization_id == org_id,
                    BackgroundJob.status.in_(("queued", "running")),
                )
                .order_by(BackgroundJob.id.desc())
            )
            if existing is not None:
                return EnqueueJobResponse(
                    task_id=existing.task_id,
                    invoice_id=invoice_id,
                    status=existing.status,
                    backend_mode=existing.backend_mode,
                    idempotent_reuse=True,
                )

        if invoice.status in ("approved", "erp_synced") and not force:
            raise BadRequestException(
                f"Invoice {invoice_id} is already '{invoice.status}' and does not need reprocessing."
            )

        invoice.status = "queued"
        invoice.current_stage = "queued"

        redis_status, _ = check_redis_health(self.settings)
        use_celery_broker = (
            redis_status == "ok" and not self.settings.CELERY_TASK_ALWAYS_EAGER
        )

        if use_celery_broker:
            from app.workers.tasks import process_invoice_task

            async_res = process_invoice_task.delay(
                invoice_id=invoice_id,
                organization_id=org_id,
                actor_user_id=current_user.id,
            )
            task_id = str(async_res.id)
            backend_mode = "celery_redis"
        else:
            task_id = str(uuid.uuid4())
            backend_mode = "fastapi_background"
            background_tasks.add_task(
                _execute_local_pipeline_task,
                task_id=task_id,
                invoice_id=invoice_id,
                organization_id=org_id,
                actor_user_id=current_user.id,
                session_factory=self.session_factory,
                settings=self.settings,
            )

        job_row = BackgroundJob(
            task_id=task_id,
            organization_id=org_id,
            invoice_id=invoice_id,
            triggered_by_user_id=current_user.id,
            task_name="invmind.process_invoice",
            backend_mode=backend_mode,
            status="queued",
        )
        self.db.add(job_row)

        self.audit.log_event(
            action="invoice.enqueued",
            resource_type="invoice",
            resource_id=invoice_id,
            organization_id=org_id,
            user_id=current_user.id,
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
            request_id=meta.request_id,
            details={"task_id": task_id, "backend_mode": backend_mode},
        )
        self.db.commit()

        return EnqueueJobResponse(
            task_id=task_id,
            invoice_id=invoice_id,
            status="queued",
            backend_mode=backend_mode,
        )

    def get_job_status(
        self,
        current_user: User,
        task_id: str,
        *,
        organization_id: int | None = None,
    ) -> JobStatusResponse:
        org_id = self._require_org_id(current_user, organization_id)
        job_row = self.db.scalar(
            select(BackgroundJob).where(
                BackgroundJob.task_id == task_id,
                BackgroundJob.organization_id == org_id,
            )
        )
        if job_row is None:
            raise NotFoundException(f"Background job '{task_id}' was not found.")

        # If dispatched to Celery and not yet marked terminal in DB, inspect Celery backend
        if job_row.backend_mode == "celery_redis" and job_row.status in ("queued", "running"):
            async_res = celery_app.AsyncResult(task_id)
            state_map = {
                "PENDING": "queued",
                "RECEIVED": "queued",
                "STARTED": "running",
                "RETRY": "retrying",
                "SUCCESS": "completed",
                "FAILURE": "failed",
            }
            mapped_status = state_map.get(async_res.state, async_res.state.lower())
            result_val = (
                async_res.result if isinstance(async_res.result, dict) else job_row.result_payload
            )
            err_val = str(async_res.result) if async_res.failed() else job_row.error_message
            return JobStatusResponse(
                task_id=task_id,
                invoice_id=job_row.invoice_id,
                task_name=job_row.task_name,
                backend_mode=job_row.backend_mode,
                status=mapped_status,
                result=result_val,
                error=err_val,
            )

        return JobStatusResponse(
            task_id=job_row.task_id,
            invoice_id=job_row.invoice_id,
            task_name=job_row.task_name,
            backend_mode=job_row.backend_mode,
            status=job_row.status,
            result=job_row.result_payload,
            error=job_row.error_message,
        )
