"""
ERP integration configuration and sync audit log models:
- `erp_integrations`
- `erp_sync_logs`
"""

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.db.models.invoice import Invoice
    from app.db.models.organization import Organization


class ERPIntegration(Base, TimestampMixin):
    """Stores organization-specific ERP connection profiles (without hardcoded secrets)."""

    __tablename__ = "erp_integrations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    adapter_type: Mapped[str] = mapped_column(String(50), default="mock_erp", nullable=False)
    base_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    auth_type: Mapped[str] = mapped_column(String(40), default="api_key", nullable=False)
    config_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_tested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    organization: Mapped["Organization"] = relationship(
        "Organization", back_populates="erp_integrations"
    )
    sync_logs: Mapped[list["ERPSyncLog"]] = relationship(
        "ERPSyncLog", back_populates="integration"
    )

    def __repr__(self) -> str:
        return (
            f"<ERPIntegration id={self.id} org_id={self.organization_id} "
            f"adapter={self.adapter_type!r}>"
        )


class ERPSyncLog(Base, TimestampMixin):
    """Records every ERP export attempt, mapped payload, retry count, and result."""

    __tablename__ = "erp_sync_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    invoice_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("invoices.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    integration_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("erp_integrations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    sync_status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False, index=True)
    external_reference_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    mapped_payload: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    response_payload: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    invoice: Mapped["Invoice"] = relationship("Invoice", back_populates="erp_sync_logs")
    integration: Mapped["ERPIntegration | None"] = relationship(
        "ERPIntegration", back_populates="sync_logs"
    )

    def __repr__(self) -> str:
        return (
            f"<ERPSyncLog id={self.id} invoice_id={self.invoice_id} "
            f"status={self.sync_status!r}>"
        )
