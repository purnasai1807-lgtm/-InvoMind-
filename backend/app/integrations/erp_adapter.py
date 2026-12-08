"""
Generic ERP Adapter Interface and Mock ERP Adapter (Phase 11).

Why this file exists:
- Isolates InvoMind's core database/services from external ERP API formats
  (SAP, Zoho Books, QuickBooks, Tally, Oracle NetSuite).
- Adding a real ERP later only requires writing a new subclass of `BaseERPAdapter`
  and registering it in `get_erp_adapter(...)`.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any
import uuid

import httpx

from app.db.models.invoice import Invoice
from app.db.models.vendor import Vendor


@dataclass(frozen=True)
class ERPExportResult:
    """Normalized response returned by any ERP adapter."""

    success: bool
    external_reference_id: str | None
    response_payload: dict[str, Any]
    error_message: str | None = None


class BaseERPAdapter(ABC):
    """Abstract interface every ERP adapter must implement."""

    adapter_name: str = "base_erp"

    def map_invoice(self, invoice: Invoice, vendor: Vendor | None) -> dict[str, Any]:
        """Map an approved InvoMind invoice + vendor + PO + line items into a portable ERP JSON payload."""
        return {
            "source_system": "InvoMind",
            "invoice_id": invoice.id,
            "organization_id": invoice.organization_id,
            "invoice_number": invoice.invoice_number,
            "purchase_order_number": invoice.purchase_order_number,
            "invoice_date": invoice.invoice_date.isoformat() if invoice.invoice_date else None,
            "due_date": invoice.due_date.isoformat() if invoice.due_date else None,
            "currency": invoice.currency,
            "vendor": {
                "vendor_id": vendor.id if vendor else None,
                "name": vendor.name if vendor else None,
                "gstin": vendor.gstin if vendor else None,
                "erp_vendor_code": vendor.erp_vendor_code if vendor else f"VEND-{vendor.id}" if vendor else None,
            },
            "amounts": {
                "subtotal": str(invoice.subtotal_amount),
                "cgst": str(invoice.cgst_amount),
                "sgst": str(invoice.sgst_amount),
                "igst": str(invoice.igst_amount),
                "total_tax": str(invoice.total_tax_amount),
                "total_amount": str(invoice.total_amount),
            },
            "payment_terms": invoice.payment_terms,
            "line_items": [
                {
                    "line_number": item.line_number,
                    "description": item.description,
                    "quantity": str(item.quantity),
                    "unit_price": str(item.unit_price),
                    "tax_percentage": str(item.tax_percentage),
                    "line_total": str(item.line_total),
                }
                for item in invoice.items
            ],
        }

    @abstractmethod
    def export_invoice(self, mapped_payload: dict[str, Any]) -> ERPExportResult:
        """Send mapped invoice payload to the ERP endpoint."""


class MockERPAdapter(BaseERPAdapter):
    """
    Deterministic Mock ERP adapter for local development and automated testing.

    Note: If `mapped_payload["simulate_failure"]` or `config["simulate_failure"]`
    is set, simulates an ERP failure cleanly so retry and error-logging paths can be tested.
    """

    adapter_name = "mock_erp"

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        self.config = config or {}

    def export_invoice(self, mapped_payload: dict[str, Any]) -> ERPExportResult:
        if self.config.get("simulate_failure") or mapped_payload.get("simulate_failure"):
            return ERPExportResult(
                success=False,
                external_reference_id=None,
                response_payload={"status": "rejected_by_mock_erp"},
                error_message="Simulated ERP API timeout or validation rejection.",
            )

        ext_ref = f"MOCK-ERP-{mapped_payload.get('invoice_id')}-{uuid.uuid4().hex[:8].upper()}"
        return ERPExportResult(
            success=True,
            external_reference_id=ext_ref,
            response_payload={
                "status": "posted",
                "erp_voucher_id": ext_ref,
                "adapter": self.adapter_name,
            },
        )


class GenericWebhookERPAdapter(BaseERPAdapter):
    """Real HTTP JSON webhook ERP adapter for connecting external REST ERPs via URL."""

    adapter_name = "generic_webhook"

    def __init__(self, base_url: str, *, auth_header_value: str | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.auth_header_value = auth_header_value

    def export_invoice(self, mapped_payload: dict[str, Any]) -> ERPExportResult:
        if not self.base_url:
            return ERPExportResult(
                success=False,
                external_reference_id=None,
                response_payload={},
                error_message="ERP base_url is not configured.",
            )

        headers = {"Content-Type": "application/json"}
        if self.auth_header_value:
            headers["Authorization"] = self.auth_header_value

        try:
            resp = httpx.post(
                f"{self.base_url}/invoices",
                json=mapped_payload,
                headers=headers,
                timeout=10.0,
            )
            resp.raise_for_status()
            data = resp.json() if resp.content else {}
            ref_id = str(data.get("id") or data.get("reference_id") or f"WEBHOOK-{uuid.uuid4().hex[:8]}")
            return ERPExportResult(
                success=True,
                external_reference_id=ref_id,
                response_payload=data if isinstance(data, dict) else {"raw": str(data)},
            )
        except Exception as exc:
            return ERPExportResult(
                success=False,
                external_reference_id=None,
                response_payload={},
                error_message=f"Webhook ERP request failed ({type(exc).__name__}): {exc}",
            )


def build_erp_adapter(
    adapter_type: str,
    *,
    base_url: str | None = None,
    config: dict[str, Any] | None = None,
) -> BaseERPAdapter:
    """Factory that instantiates the right ERP adapter from configuration."""
    if adapter_type == "generic_webhook":
        return GenericWebhookERPAdapter(base_url=base_url or "")
    return MockERPAdapter(config=config)
