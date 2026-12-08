"""
Invoice Upload, Listing, Retrieval, History, Email Intake, and Deletion endpoints.
"""

from datetime import date

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.agents.schemas import (
    AgentExecutionResponse,
    AnomalyResultResponse,
    PipelineRunResponse,
)
from app.api.dependencies import (
    RequestContextMeta,
    get_request_meta,
    require_permissions,
)
from app.core.config import Settings, get_settings
from app.db.models.user import User
from app.db.session import get_db
from app.schemas.auth import MessageResponse
from app.schemas.duplicate import DuplicateCheckResponse, DuplicateResolveRequest
from app.schemas.extraction import ExtractionResponse, ProcessingStatusResponse
from app.schemas.invoice import (
    BulkUploadResponse,
    EmailSyncResponse,
    InvoiceDetailResponse,
    InvoiceUpdateRequest,
    InvoiceUploadResponse,
    PaginatedInvoicesResponse,
    PaginatedUploadHistoryResponse,
)
from app.schemas.validation import ValidationResponse
from app.services.anomaly_service import AnomalyDetectionService
from app.services.duplicate_service import DuplicateDetectionService
from app.services.extraction_service import InvoiceExtractionService
from app.services.invoice_upload_service import InvoiceUploadService
from app.services.validation_service import InvoiceValidationService
from app.workflows.invoice_pipeline import InvoiceAgentPipeline

router = APIRouter(prefix="/invoices", tags=["Invoices"])


@router.post(
    "/upload",
    response_model=InvoiceUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a single invoice file (PDF, JPG, JPEG, PNG, TIFF)",
)
async def upload_invoice(
    file: UploadFile = File(...),
    invoice_number: str | None = Form(default=None),
    purchase_order_number: str | None = Form(default=None),
    vendor_name: str | None = Form(default=None),
    organization_id: int | None = Form(default=None),
    current_user: User = Depends(require_permissions("invoices:upload")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> InvoiceUploadResponse:
    return await InvoiceUploadService(db, settings).upload_single(
        current_user,
        file,
        meta=meta,
        organization_id=organization_id,
        invoice_number=invoice_number,
        purchase_order_number=purchase_order_number,
        vendor_name=vendor_name,
    )


@router.post(
    "/bulk-upload",
    response_model=BulkUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload multiple invoice files in a single batch",
)
async def bulk_upload_invoices(
    files: list[UploadFile] = File(...),
    organization_id: int | None = Form(default=None),
    current_user: User = Depends(require_permissions("invoices:upload")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> BulkUploadResponse:
    return await InvoiceUploadService(db, settings).upload_bulk(
        current_user,
        files,
        meta=meta,
        organization_id=organization_id,
    )


@router.post(
    "/intake/email-sync",
    response_model=EmailSyncResponse,
    status_code=status.HTTP_200_OK,
    summary="Trigger email-based invoice intake using configured IMAP credentials",
)
async def sync_email_invoices(
    limit: int = Query(default=25, ge=1, le=100),
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("invoices:upload")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> EmailSyncResponse:
    return InvoiceUploadService(db, settings).ingest_from_email(
        current_user,
        meta=meta,
        organization_id=organization_id,
        limit=limit,
    )


@router.get(
    "/uploads/history",
    response_model=PaginatedUploadHistoryResponse,
    status_code=status.HTTP_200_OK,
    summary="List upload history including failed upload tracking",
)
async def get_upload_history(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    include_failed: bool = Query(default=True),
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("invoices:read")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> PaginatedUploadHistoryResponse:
    return InvoiceUploadService(db, settings).list_upload_history(
        current_user,
        page=page,
        page_size=page_size,
        organization_id=organization_id,
        include_failed=include_failed,
    )


@router.get(
    "",
    response_model=PaginatedInvoicesResponse,
    status_code=status.HTTP_200_OK,
    summary="List invoices with pagination, filtering, and sorting",
)
async def list_invoices(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    organization_id: int | None = Query(default=None, ge=1),
    status_filter: str | None = Query(default=None, alias="status"),
    source_channel: str | None = Query(default=None),
    vendor_id: int | None = Query(default=None, ge=1),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    search: str | None = Query(default=None, max_length=100),
    sort_by: str = Query(default="created_at"),
    sort_order: str = Query(default="desc"),
    current_user: User = Depends(require_permissions("invoices:read")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> PaginatedInvoicesResponse:
    return InvoiceUploadService(db, settings).list_invoices(
        current_user,
        page=page,
        page_size=page_size,
        organization_id=organization_id,
        status=status_filter,
        source_channel=source_channel,
        vendor_id=vendor_id,
        date_from=date_from,
        date_to=date_to,
        search=search,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.get(
    "/{invoice_id}",
    response_model=InvoiceDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve full metadata and attached documents for an invoice",
)
async def get_invoice_detail(
    invoice_id: int,
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("invoices:read")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> InvoiceDetailResponse:
    return InvoiceUploadService(db, settings).get_invoice_detail(
        current_user, invoice_id, organization_id=organization_id
    )


@router.patch(
    "/{invoice_id}",
    response_model=InvoiceDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Manually correct extracted invoice fields or line items before re-validation",
)
async def update_invoice_fields(
    invoice_id: int,
    payload: InvoiceUpdateRequest,
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("invoices:process")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> InvoiceDetailResponse:
    return InvoiceUploadService(db, settings).update_invoice_fields(
        current_user, invoice_id, payload, meta=meta, organization_id=organization_id
    )


@router.get(
    "/{invoice_id}/documents/{document_id}/download",
    status_code=status.HTTP_200_OK,
    summary="Download a stored invoice document (organization-isolated)",
)
async def download_invoice_document(
    invoice_id: int,
    document_id: int,
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("invoices:read")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> FileResponse:
    file_path, doc = InvoiceUploadService(db, settings).resolve_document_download(
        current_user, invoice_id, document_id, organization_id=organization_id
    )
    return FileResponse(
        path=file_path,
        media_type=doc.mime_type,
        filename=doc.original_filename,
    )


@router.delete(
    "/{invoice_id}",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Delete an unapproved invoice and its stored document files",
)
async def delete_invoice(
    invoice_id: int,
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("invoices:delete")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> MessageResponse:
    InvoiceUploadService(db, settings).delete_invoice(
        current_user, invoice_id, meta=meta, organization_id=organization_id
    )
    return MessageResponse(message=f"Invoice {invoice_id} deleted successfully.")


@router.post(
    "/{invoice_id}/process",
    response_model=ExtractionResponse,
    status_code=status.HTTP_200_OK,
    summary="Run OCR and structured data extraction on an uploaded invoice",
)
async def process_invoice_extraction(
    invoice_id: int,
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("invoices:process")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> ExtractionResponse:
    return InvoiceExtractionService(db, settings).extract_invoice(
        current_user, invoice_id, meta=meta, organization_id=organization_id
    )


@router.get(
    "/{invoice_id}/status",
    response_model=ProcessingStatusResponse,
    status_code=status.HTTP_200_OK,
    summary="Get current processing stage and pipeline completion flags",
)
async def get_invoice_processing_status(
    invoice_id: int,
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("invoices:read")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ProcessingStatusResponse:
    return InvoiceExtractionService(db, settings).get_processing_status(
        current_user, invoice_id, organization_id=organization_id
    )


@router.get(
    "/{invoice_id}/extraction",
    response_model=ExtractionResponse,
    status_code=status.HTTP_200_OK,
    summary="Get latest structured extraction output for an invoice",
)
async def get_invoice_extraction(
    invoice_id: int,
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("invoices:read")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ExtractionResponse:
    return InvoiceExtractionService(db, settings).get_latest_extraction(
        current_user, invoice_id, organization_id=organization_id
    )


@router.post(
    "/{invoice_id}/validate",
    response_model=ValidationResponse,
    status_code=status.HTTP_200_OK,
    summary="Run financial, GSTIN, date, PO, and calculation validation checks",
)
async def validate_invoice(
    invoice_id: int,
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("invoices:process")),
    db: Session = Depends(get_db),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> ValidationResponse:
    return InvoiceValidationService(db).validate_invoice(
        current_user, invoice_id, meta=meta, organization_id=organization_id
    )


@router.get(
    "/{invoice_id}/validation",
    response_model=ValidationResponse,
    status_code=status.HTTP_200_OK,
    summary="Get latest validation result for an invoice",
)
async def get_invoice_validation(
    invoice_id: int,
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("invoices:read")),
    db: Session = Depends(get_db),
) -> ValidationResponse:
    return InvoiceValidationService(db).get_latest_validation(
        current_user, invoice_id, organization_id=organization_id
    )


@router.post(
    "/{invoice_id}/check-duplicate",
    response_model=DuplicateCheckResponse,
    status_code=status.HTTP_200_OK,
    summary="Check invoice against SHA-256 hashes and existing organization invoices",
)
async def check_invoice_duplicate(
    invoice_id: int,
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("invoices:process")),
    db: Session = Depends(get_db),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> DuplicateCheckResponse:
    return DuplicateDetectionService(db).check_duplicate(
        current_user, invoice_id, meta=meta, organization_id=organization_id
    )


@router.get(
    "/{invoice_id}/duplicates",
    response_model=list[DuplicateCheckResponse],
    status_code=status.HTTP_200_OK,
    summary="List duplicate check history for an invoice",
)
async def list_invoice_duplicates(
    invoice_id: int,
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("invoices:read")),
    db: Session = Depends(get_db),
) -> list[DuplicateCheckResponse]:
    return DuplicateDetectionService(db).list_duplicate_records(
        current_user, invoice_id, organization_id=organization_id
    )


@router.post(
    "/{invoice_id}/duplicate/resolve",
    response_model=DuplicateCheckResponse,
    status_code=status.HTTP_200_OK,
    summary="Resolve a flagged duplicate (confirm duplicate or mark false positive)",
)
async def resolve_invoice_duplicate(
    invoice_id: int,
    payload: DuplicateResolveRequest,
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("approvals:decide")),
    db: Session = Depends(get_db),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> DuplicateCheckResponse:
    return DuplicateDetectionService(db).resolve_duplicate(
        current_user, invoice_id, payload, meta=meta, organization_id=organization_id
    )


@router.post(
    "/{invoice_id}/detect-anomalies",
    response_model=AnomalyResultResponse,
    status_code=status.HTTP_200_OK,
    summary="Evaluate financial & structural anomaly risk score for an invoice",
)
async def detect_invoice_anomalies(
    invoice_id: int,
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("invoices:process")),
    db: Session = Depends(get_db),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> AnomalyResultResponse:
    return AnomalyDetectionService(db).detect_anomalies(
        current_user, invoice_id, meta=meta, organization_id=organization_id
    )


@router.get(
    "/{invoice_id}/anomalies",
    response_model=AnomalyResultResponse,
    status_code=status.HTTP_200_OK,
    summary="Get latest anomaly risk assessment for an invoice",
)
async def get_invoice_anomalies(
    invoice_id: int,
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("invoices:read")),
    db: Session = Depends(get_db),
) -> AnomalyResultResponse:
    return AnomalyDetectionService(db).get_latest_anomaly(
        current_user, invoice_id, organization_id=organization_id
    )


@router.post(
    "/{invoice_id}/run-pipeline",
    response_model=PipelineRunResponse,
    status_code=status.HTTP_200_OK,
    summary="Execute the full LangGraph multi-agent pipeline on an invoice",
)
async def run_invoice_agent_pipeline(
    invoice_id: int,
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("invoices:process")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    meta: RequestContextMeta = Depends(get_request_meta),
) -> PipelineRunResponse:
    return InvoiceAgentPipeline(db, settings).run(
        current_user, invoice_id, meta=meta, organization_id=organization_id
    )


@router.get(
    "/{invoice_id}/agents",
    response_model=list[AgentExecutionResponse],
    status_code=status.HTTP_200_OK,
    summary="List recorded agent executions for an invoice",
)
async def list_invoice_agent_executions(
    invoice_id: int,
    organization_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(require_permissions("invoices:read")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> list[AgentExecutionResponse]:
    return InvoiceAgentPipeline(db, settings).list_agent_executions(
        current_user, invoice_id, organization_id=organization_id
    )
