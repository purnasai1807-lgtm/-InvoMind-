"""
Vendor master record model (`vendors` table).

Why this table exists:
- Storing known suppliers per organization enables vendor verification, GSTIN checks,
  duplicate/anomaly comparison, and clean ERP vendor code mapping.
"""

from typing import TYPE_CHECKING

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.db.models.invoice import Invoice
    from app.db.models.organization import Organization


class Vendor(Base, TimestampMixin):
    """Organization-isolated supplier/vendor profile."""

    __tablename__ = "vendors"
    __table_args__ = (
        UniqueConstraint("organization_id", "gstin", name="uq_vendors_org_gstin"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    normalized_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    gstin: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    pan: Mapped[str | None] = mapped_column(String(20), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    erp_vendor_code: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    risk_tier: Mapped[str] = mapped_column(String(20), default="low", nullable=False)

    # Relationships
    organization: Mapped["Organization"] = relationship("Organization", back_populates="vendors")
    invoices: Mapped[list["Invoice"]] = relationship("Invoice", back_populates="vendor")

    def __repr__(self) -> str:
        return f"<Vendor id={self.id} org_id={self.organization_id} name={self.name!r}>"
