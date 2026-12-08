"""
Invoice Upload, Bulk Upload, History, Deletion, and Email Ingestion Services (Phase 4).
"""

from datetime import date
from pathlib import Path
from typing import Sequence

from fastapi import UploadFile
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.dependencies import RequestContextMeta
from app.core.config import Settings
from app.core.exceptions import AppException, BadRequestException, NotFoundException
from app.db.models.invoice import Invoice, InvoiceDocument, InvoiceItem
from app.db.models.system import AuditLog
from app.db.models.user import User
from app.db.models.vendor import Vendor
from app.integrations.email_intake import EmailIntakeProvider, IMAPEmailIntakeProvider
from app.repositories.audit_repository import AuditLogRepository
from app.repositories.invoice_repository import InvoiceRepository
from app.schemas.invoice import (
    BulkUploadFailure,
    BulkUploadResponse,
    EmailSyncResponse,
    InvoiceDetailResponse,
    InvoiceDocumentResponse,
    InvoiceListItem,
    InvoiceUpdateRequest,
    InvoiceUploadResponse,
    PaginatedInvoicesResponse,
    PaginatedUploadHistoryResponse,
    UploadHistoryItem,
)
from app.services.storage_service import LocalFileStorageBackend, StorageBackend
from app.utils.file_validation import validate_invoice_file_bytes


class InvoiceUploadService:
    """Handles manual uploads, bulk uploads, upload history, email intake, and deletion."""

    def __init__(
        self,
        db: Session,
        settings: Settings,
        *,
        storage: StorageBackend | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.storage = storage or LocalFileStorageBackend(settings.upload_path)
        self.invoices = InvoiceRepository(db)
        self.audit = AuditLogRepository(db)

    @staticmethod
    def _require_org_id(current_user: User, explicit_org_id: int | None = None) -> int:
        if current_user.organization_id is not None:
            return current_user.organization_id
        if explicit_org_id is not None:
            return explicit_org_id
        raise BadRequestException(
            "Super Admin must specify `organization_id` for organization-scoped invoice operations."
        )

    def _record_failed_upload(
        self,
        *,
        organization_id: int,
        user_id: int | None,
        filename: str,
        reason: str,
        source_channel: str,
        meta: RequestContextMeta,
    ) -> None:
        self.audit.log_event(
            action="invoice.upload_failed",
            resource_type="invoice_document",
            organization_id=organization_id,
            user_id=user_id,
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
            request_id=meta.request_id,
            details={
                "filename": filename[:255],
                "reason": reason,
                "source_channel": source_channel,
            },
        )
        self.db.commit()

    def _persist_validated_bytes(
        self,
        *,
        organization_id: int,
        user_id: int | None,
        filename: str | None,
        content: bytes,
        source_channel: str,
        meta: RequestContextMeta,
        invoice_number: str | None = None,
        purchase_order_number: str | None = None,
        vendor_name: str | None = None,
        email_message_id: str | None = None,
        email_sender: str | None = None,
    ) -> InvoiceUploadResponse:
        validated = validate_invoice_file_bytes(
            filename=filename,
            content=content,
            allowed_extensions=self.settings.allowed_extensions_set,
            max_size_bytes=self.settings.max_upload_size_bytes,
        )

        stored = self.storage.save_bytes(
            organization_id=organization_id,
            extension=validated.extension,
            content=content,
        )

        vendor_id: int | None = None
        if vendor_name and vendor_name.strip():
            cleaned_vendor = vendor_name.strip()
            vendor = self.invoices.find_vendor_by_name_or_gstin(
                organization_id, vendor_name=cleaned_vendor
            )
            if vendor is None:
                vendor = Vendor(
                    organization_id=organization_id,
                    name=cleaned_vendor,
                    normalized_name=" ".join(cleaned_vendor.lower().split()),
                )
                self.db.add(vendor)
                self.db.flush()
            vendor_id = vendor.id

        invoice = Invoice(
            organization_id=organization_id,
            vendor_id=vendor_id,
            uploaded_by_user_id=user_id,
            invoice_number=invoice_number.strip() if invoice_number else None,
            purchase_order_number=(
                purchase_order_number.strip() if purchase_order_number else None
            ),
            source_channel=source_channel,
            status="uploaded",
            current_stage="upload",
        )
        self.invoices.create_invoice(invoice)

        doc_type = "pdf" if validated.extension == ".pdf" else "image"
        document = InvoiceDocument(
            organization_id=organization_id,
            invoice_id=invoice.id,
            uploaded_by_user_id=user_id,
            original_filename=validated.original_filename,
            stored_filename=stored.stored_filename,
            storage_path=stored.relative_storage_path,
            mime_type=validated.detected_mime_type,
            file_extension=validated.extension,
            file_size_bytes=validated.file_size_bytes,
            file_sha256=validated.file_sha256,
            document_type=doc_type,
            upload_status="stored",
            email_message_id=email_message_id,
            email_sender=email_sender,
        )
        self.invoices.create_document(document)

        self.audit.log_event(
            action="invoice.uploaded",
            resource_type="invoice",
            resource_id=invoice.id,
            organization_id=organization_id,
            user_id=user_id,
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
            request_id=meta.request_id,
            details={
                "document_id": document.id,
                "filename": validated.original_filename,
                "file_sha256": validated.file_sha256,
                "source_channel": source_channel,
            },
        )
        self.db.commit()
        self.db.refresh(invoice)
        self.db.refresh(document)

        return InvoiceUploadResponse(
            invoice=InvoiceListItem.model_validate(invoice),
            document=InvoiceDocumentResponse.model_validate(document),
            message="Invoice uploaded and stored securely.",
        )

    async def upload_single(
        self,
        current_user: User,
        file: UploadFile,
        *,
        meta: RequestContextMeta,
        organization_id: int | None = None,
        invoice_number: str | None = None,
        purchase_order_number: str | None = None,
        vendor_name: str | None = None,
    ) -> InvoiceUploadResponse:
        """Validate and store a single uploaded invoice file."""
        org_id = self._require_org_id(current_user, organization_id)
        content = await file.read()
        try:
            return self._persist_validated_bytes(
                organization_id=org_id,
                user_id=current_user.id,
                filename=file.filename,
                content=content,
                source_channel="manual_upload",
                meta=meta,
                invoice_number=invoice_number,
                purchase_order_number=purchase_order_number,
                vendor_name=vendor_name,
            )
        except AppException as exc:
            self._record_failed_upload(
                organization_id=org_id,
                user_id=current_user.id,
                filename=file.filename or "unknown",
                reason=exc.message,
                source_channel="manual_upload",
                meta=meta,
            )
            raise

    async def upload_bulk(
        self,
        current_user: User,
        files: Sequence[UploadFile],
        *,
        meta: RequestContextMeta,
        organization_id: int | None = None,
    ) -> BulkUploadResponse:
        """Upload multiple invoice files in one batch, tracking individual failures."""
        if not files:
            raise BadRequestException("At least one file must be provided for bulk upload.")
        if len(files) > 50:
            raise BadRequestException("Bulk upload supports at most 50 files per request.")

        org_id = self._require_org_id(current_user, organization_id)
        uploaded: list[InvoiceUploadResponse] = []
        failed: list[BulkUploadFailure] = []

        for upload_file in files:
            content = await upload_file.read()
            fname = upload_file.filename or "unnamed"
            try:
                res = self._persist_validated_bytes(
                    organization_id=org_id,
                    user_id=current_user.id,
                    filename=fname,
                    content=content,
                    source_channel="bulk_upload",
                    meta=meta,
                )
                uploaded.append(res)
            except AppException as exc:
                self._record_failed_upload(
                    organization_id=org_id,
                    user_id=current_user.id,
                    filename=fname,
                    reason=exc.message,
                    source_channel="bulk_upload",
                    meta=meta,
                )
                failed.append(
                    BulkUploadFailure(
                        filename=fname,
                        error_code=exc.error_code,
                        reason=exc.message,
                    )
                )

        return BulkUploadResponse(
            total_files=len(files),
            uploaded_count=len(uploaded),
            failed_count=len(failed),
            uploaded=uploaded,
            failed=failed,
        )

    def ingest_from_email(
        self,
        current_user: User,
        *,
        meta: RequestContextMeta,
        provider: EmailIntakeProvider | None = None,
        organization_id: int | None = None,
        limit: int = 25,
    ) -> EmailSyncResponse:
        """Fetch unread invoice attachments via an `EmailIntakeProvider` and ingest them."""
        org_id = self._require_org_id(current_user, organization_id)
        active_provider = provider or IMAPEmailIntakeProvider(self.settings)
        messages = active_provider.fetch_unread_messages(limit=limit)

        ingested_ids: list[int] = []
        failures: list[BulkUploadFailure] = []

        for msg in messages:
            for att in msg.attachments:
                try:
                    res = self._persist_validated_bytes(
                        organization_id=org_id,
                        user_id=current_user.id,
                        filename=att.filename,
                        content=att.content,
                        source_channel="email_intake",
                        meta=meta,
                        email_message_id=msg.message_id,
                        email_sender=msg.sender,
                    )
                    ingested_ids.append(res.invoice.id)
                except AppException as exc:
                    self._record_failed_upload(
                        organization_id=org_id,
                        user_id=current_user.id,
                        filename=att.filename,
                        reason=exc.message,
                        source_channel="email_intake",
                        meta=meta,
                    )
                    failures.append(
                        BulkUploadFailure(
                            filename=att.filename,
                            error_code=exc.error_code,
                            reason=exc.message,
                        )
                    )

        return EmailSyncResponse(
            messages_scanned=len(messages),
            invoices_ingested=len(ingested_ids),
            attachments_failed=len(failures),
            ingested_invoice_ids=ingested_ids,
            failures=failures,
            details={"provider": type(active_provider).__name__},
        )

    def list_invoices(
        self,
        current_user: User,
        *,
        page: int,
        page_size: int,
        organization_id: int | None = None,
        status: str | None = None,
        source_channel: str | None = None,
        vendor_id: int | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        search: str | None = None,
        sort_by: str = "created_at",
        sort_order: str = "desc",
    ) -> PaginatedInvoicesResponse:
        org_id = self._require_org_id(current_user, organization_id)
        offset = (page - 1) * page_size
        items, total = self.invoices.list_for_org(
            org_id,
            offset=offset,
            limit=page_size,
            status=status,
            source_channel=source_channel,
            vendor_id=vendor_id,
            date_from=date_from,
            date_to=date_to,
            search=search,
            sort_by=sort_by,
            sort_order=sort_order,
        )
        return PaginatedInvoicesResponse(
            items=[InvoiceListItem.model_validate(inv) for inv in items],
            total=total,
            page=page,
            page_size=page_size,
        )

    def get_invoice_detail(
        self,
        current_user: User,
        invoice_id: int,
        *,
        organization_id: int | None = None,
    ) -> InvoiceDetailResponse:
        org_id = self._require_org_id(current_user, organization_id)
        invoice = self.invoices.get_by_id_for_org(invoice_id, org_id, include_children=True)
        if invoice is None:
            raise NotFoundException(f"Invoice {invoice_id} was not found.")
        return InvoiceDetailResponse.model_validate(invoice)

    def resolve_document_download(
        self,
        current_user: User,
        invoice_id: int,
        document_id: int,
        *,
        organization_id: int | None = None,
    ) -> tuple[Path, InvoiceDocument]:
        org_id = self._require_org_id(current_user, organization_id)
        doc = self.invoices.get_document_for_org(invoice_id, document_id, org_id)
        if doc is None:
            raise NotFoundException(f"Document {document_id} for invoice {invoice_id} not found.")
        file_path = self.storage.resolve_path(doc.storage_path)
        if not file_path.exists():
            raise NotFoundException("Stored invoice file could not be found on disk.")
        return file_path, doc

    def list_upload_history(
        self,
        current_user: User,
        *,
        page: int,
        page_size: int,
        organization_id: int | None = None,
        include_failed: bool = True,
    ) -> PaginatedUploadHistoryResponse:
        org_id = self._require_org_id(current_user, organization_id)

        docs = list(
            self.db.scalars(
                select(InvoiceDocument)
                .where(InvoiceDocument.organization_id == org_id)
                .order_by(InvoiceDocument.created_at.desc())
            ).all()
        )
        invoice_map = {
            inv.id: inv.source_channel
            for inv in self.db.scalars(
                select(Invoice).where(Invoice.organization_id == org_id)
            ).all()
        }

        events: list[UploadHistoryItem] = [
            UploadHistoryItem(
                event_type="stored",
                filename=doc.original_filename,
                invoice_id=doc.invoice_id,
                document_id=doc.id,
                file_sha256=doc.file_sha256,
                file_size_bytes=doc.file_size_bytes,
                source_channel=invoice_map.get(doc.invoice_id, "manual_upload"),
                failure_reason=doc.failure_reason,
                uploaded_by_user_id=doc.uploaded_by_user_id,
                timestamp=doc.created_at,
            )
            for doc in docs
        ]

        if include_failed:
            failed_logs = list(
                self.db.scalars(
                    select(AuditLog)
                    .where(
                        AuditLog.organization_id == org_id,
                        AuditLog.action == "invoice.upload_failed",
                    )
                    .order_by(AuditLog.created_at.desc())
                ).all()
            )
            for log in failed_logs:
                details = log.details or {}
                events.append(
                    UploadHistoryItem(
                        event_type="failed",
                        filename=str(details.get("filename", "unknown")),
                        source_channel=details.get("source_channel"),
                        failure_reason=details.get("reason"),
                        uploaded_by_user_id=log.user_id,
                        timestamp=log.created_at,
                    )
                )

        events.sort(key=lambda item: item.timestamp, reverse=True)
        total = len(events)
        offset = (page - 1) * page_size
        return PaginatedUploadHistoryResponse(
            items=events[offset : offset + page_size],
            total=total,
            page=page,
            page_size=page_size,
        )

    def delete_invoice(
        self,
        current_user: User,
        invoice_id: int,
        *,
        meta: RequestContextMeta,
        organization_id: int | None = None,
    ) -> None:
        org_id = self._require_org_id(current_user, organization_id)
        invoice = self.invoices.get_by_id_for_org(invoice_id, org_id, include_children=True)
        if invoice is None:
            raise NotFoundException(f"Invoice {invoice_id} was not found.")

        # Protect approved / ERP-synced financial records from deletion.
        if invoice.status in ("approved", "erp_synced"):
            raise BadRequestException(
                f"Cannot delete an invoice in '{invoice.status}' status."
            )

        storage_paths = [doc.storage_path for doc in invoice.documents]
        self.db.delete(invoice)
        self.audit.log_event(
            action="invoice.deleted",
            resource_type="invoice",
            resource_id=invoice_id,
            organization_id=org_id,
            user_id=current_user.id,
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
            request_id=meta.request_id,
        )
        self.db.commit()

        for rel_path in storage_paths:
            self.storage.delete_file(rel_path)

    def update_invoice_fields(
        self,
        current_user: User,
        invoice_id: int,
        payload: InvoiceUpdateRequest,
        *,
        meta: RequestContextMeta,
        organization_id: int | None = None,
    ) -> InvoiceDetailResponse:
        """Manually correct invoice header fields or line items before re-validation."""
        org_id = self._require_org_id(current_user, organization_id)
        invoice = self.invoices.get_by_id_for_org(invoice_id, org_id, include_children=True)
        if invoice is None:
            raise NotFoundException(f"Invoice {invoice_id} was not found.")

        if invoice.status in ("approved", "erp_synced"):
            raise BadRequestException(
                f"Cannot modify invoice fields once status is '{invoice.status}'."
            )

        if payload.vendor_id is not None:
            vendor = self.db.scalar(
                select(Vendor).where(
                    Vendor.id == payload.vendor_id,
                    Vendor.organization_id == org_id,
                )
            )
            if vendor is None:
                raise NotFoundException(f"Vendor {payload.vendor_id} was not found.")
            invoice.vendor_id = vendor.id

        if payload.invoice_number is not None:
            invoice.invoice_number = payload.invoice_number.strip()
        if payload.purchase_order_number is not None:
            invoice.purchase_order_number = payload.purchase_order_number.strip()
        if payload.invoice_date is not None:
            invoice.invoice_date = payload.invoice_date
        if payload.due_date is not None:
            invoice.due_date = payload.due_date
        if payload.currency is not None:
            invoice.currency = payload.currency.strip().upper()
        if payload.subtotal_amount is not None:
            invoice.subtotal_amount = payload.subtotal_amount
        if payload.cgst_amount is not None:
            invoice.cgst_amount = payload.cgst_amount
        if payload.sgst_amount is not None:
            invoice.sgst_amount = payload.sgst_amount
        if payload.igst_amount is not None:
            invoice.igst_amount = payload.igst_amount
        if payload.total_tax_amount is not None:
            invoice.total_tax_amount = payload.total_tax_amount
        if payload.total_amount is not None:
            invoice.total_amount = payload.total_amount
        if payload.payment_terms is not None:
            invoice.payment_terms = payload.payment_terms.strip()

        if payload.items is not None:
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
                        description=item.description.strip(),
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

        # Reset lifecycle stage to allow clean re-validation
        invoice.status = "extracted"
        invoice.current_stage = "manual_correction"
        invoice.processing_error = None

        self.audit.log_event(
            action="invoice.corrected",
            resource_type="invoice",
            resource_id=invoice.id,
            organization_id=org_id,
            user_id=current_user.id,
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
            request_id=meta.request_id,
            details={
                "updated_fields": [
                    k
                    for k, v in payload.model_dump().items()
                    if v is not None and k != "correction_note"
                ],
                "correction_note": (
                    payload.correction_note.strip() if payload.correction_note else None
                ),
            },
        )
        self.db.commit()
        self.db.expire_all()
        refreshed = self.invoices.get_by_id_for_org(invoice.id, org_id, include_children=True)
        assert refreshed is not None
        return InvoiceDetailResponse.model_validate(refreshed)
