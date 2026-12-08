"""
Repository for Invoice, InvoiceDocument, and upload history database operations.
All queries enforce strict `organization_id` isolation.
"""

from datetime import date

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.db.models.invoice import Invoice, InvoiceDocument
from app.db.models.vendor import Vendor


class InvoiceRepository:
    """Encapsulates tenant-scoped invoice & document SQLAlchemy queries."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id_for_org(
        self, invoice_id: int, organization_id: int, *, include_children: bool = True
    ) -> Invoice | None:
        stmt = select(Invoice).where(
            Invoice.id == invoice_id,
            Invoice.organization_id == organization_id,
        )
        if include_children:
            stmt = stmt.options(
                selectinload(Invoice.documents),
                selectinload(Invoice.items),
            ).execution_options(populate_existing=True)
        return self.db.scalar(stmt)

    def get_document_for_org(
        self, invoice_id: int, document_id: int, organization_id: int
    ) -> InvoiceDocument | None:
        stmt = select(InvoiceDocument).where(
            InvoiceDocument.id == document_id,
            InvoiceDocument.invoice_id == invoice_id,
            InvoiceDocument.organization_id == organization_id,
        )
        return self.db.scalar(stmt)

    def find_vendor_by_name_or_gstin(
        self, organization_id: int, *, vendor_name: str | None = None, gstin: str | None = None
    ) -> Vendor | None:
        if gstin:
            found = self.db.scalar(
                select(Vendor).where(
                    Vendor.organization_id == organization_id,
                    Vendor.gstin == gstin.strip().upper(),
                )
            )
            if found:
                return found
        if vendor_name:
            normalized = " ".join(vendor_name.strip().lower().split())
            return self.db.scalar(
                select(Vendor).where(
                    Vendor.organization_id == organization_id,
                    Vendor.normalized_name == normalized,
                )
            )
        return None

    def list_for_org(
        self,
        organization_id: int,
        *,
        offset: int = 0,
        limit: int = 20,
        status: str | None = None,
        source_channel: str | None = None,
        vendor_id: int | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        search: str | None = None,
        sort_by: str = "created_at",
        sort_order: str = "desc",
    ) -> tuple[list[Invoice], int]:
        stmt = select(Invoice)
        count_stmt = select(func.count(Invoice.id))

        filters = [Invoice.organization_id == organization_id]
        if status:
            filters.append(Invoice.status == status.strip().lower())
        if source_channel:
            filters.append(Invoice.source_channel == source_channel.strip().lower())
        if vendor_id is not None:
            filters.append(Invoice.vendor_id == vendor_id)
        if date_from is not None:
            filters.append(Invoice.invoice_date >= date_from)
        if date_to is not None:
            filters.append(Invoice.invoice_date <= date_to)
        if search and search.strip():
            term = f"%{search.strip()}%"
            filters.append(
                or_(
                    Invoice.invoice_number.ilike(term),
                    Invoice.purchase_order_number.ilike(term),
                )
            )

        stmt = stmt.where(*filters)
        count_stmt = count_stmt.where(*filters)

        sort_column_map = {
            "id": Invoice.id,
            "created_at": Invoice.created_at,
            "invoice_date": Invoice.invoice_date,
            "total_amount": Invoice.total_amount,
            "status": Invoice.status,
        }
        sort_col = sort_column_map.get(sort_by, Invoice.created_at)
        order_expr = sort_col.asc() if sort_order.lower() == "asc" else sort_col.desc()

        total = self.db.scalar(count_stmt) or 0
        items = list(
            self.db.scalars(
                stmt.order_by(order_expr, Invoice.id.desc()).offset(offset).limit(limit)
            ).all()
        )
        return items, int(total)

    def create_invoice(self, invoice: Invoice) -> Invoice:
        self.db.add(invoice)
        self.db.flush()
        return invoice

    def create_document(self, doc: InvoiceDocument) -> InvoiceDocument:
        self.db.add(doc)
        self.db.flush()
        return doc
