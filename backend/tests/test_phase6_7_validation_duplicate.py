"""
Phase 6 & 7 Automated Tests:
Comprehensive invoice validation rules (math, GST, dates, GSTIN, negative quantities,
vendor/PO mismatches, unusual amount spikes) and duplicate detection
(SHA-256 file hash, metadata similarity, probability, and organization isolation).
"""

from datetime import date
from decimal import Decimal

import pymupdf
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.models.invoice import Invoice, InvoiceItem
from app.db.models.vendor import Vendor


def _build_pdf(lines: list[str]) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    y = 50
    for line in lines:
        page.insert_text((40, y), line, fontsize=11)
        y += 18
    return doc.tobytes()


def _register_org(client: TestClient, email: str, org_name: str) -> tuple[dict[str, str], int]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "Finance Lead",
            "password": "StrongPassword1",
            "organization_name": org_name,
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    return (
        {"Authorization": f"Bearer {data['tokens']['access_token']}"},
        data["user"]["organization_id"],
    )


def test_validation_passes_on_consistent_extracted_invoice(client: TestClient) -> None:
    """Clean invoice with valid GSTIN, math, PO, and dates passes validation."""
    headers, _ = _register_org(client, "val1@alpha.example", "Val Pass Corp")
    pdf_bytes = _build_pdf(
        [
            "Invoice No: INV-PASS-01",
            "Invoice Date: 2026-12-01",
            "Due Date: 2026-12-20",
            "PO Number: PO-1001",
            "Vendor Name: Reliable Cloud Services",
            "Vendor Address: Chennai",
            "Vendor GSTIN: 33AABCR1234E1Z9",
            "Buyer Name: Val Pass Corp",
            "Buyer GSTIN: 27AAACV5678F1Z1",
            "Payment Terms: Net 20 Days",
            "1. Server Support | Qty: 2 | Unit Price: 1000.00 | Tax: 18% | Total: 2360.00",
            "Subtotal: INR 2000.00",
            "CGST: INR 180.00",
            "SGST: INR 180.00",
            "Total Tax: INR 360.00",
            "Grand Total: INR 2360.00",
        ]
    )
    up = client.post(
        "/api/v1/invoices/upload",
        headers=headers,
        files={"file": ("good.pdf", pdf_bytes, "application/pdf")},
    )
    inv_id = up.json()["invoice"]["id"]
    assert client.post(f"/api/v1/invoices/{inv_id}/process", headers=headers).status_code == 200

    val = client.post(f"/api/v1/invoices/{inv_id}/validate", headers=headers)
    assert val.status_code == 200, val.text
    body = val.json()
    assert body["validation_status"] == "passed"
    assert body["errors"] == []
    assert body["requires_manual_review"] is False

    fetched = client.get(f"/api/v1/invoices/{inv_id}/validation", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["id"] == body["id"]


def test_validation_catches_math_gstin_date_and_negative_errors(
    client: TestClient, db_session: Session
) -> None:
    """Validation detects bad GSTIN, mixed CGST+IGST, bad total math, reversed dates, and negative qty."""
    headers, org_id = _register_org(client, "val2@alpha.example", "Val Errors Corp")

    vendor = Vendor(
        organization_id=org_id,
        name="Vendor One",
        normalized_name="vendor one",
        gstin="INVALIDGSTIN123",
    )
    db_session.add(vendor)
    db_session.flush()

    bad_inv = Invoice(
        organization_id=org_id,
        vendor_id=vendor.id,
        invoice_number="INV-BAD-99",
        invoice_date=date(2026, 12, 10),
        due_date=date(2026, 12, 1),  # earlier than invoice_date
        subtotal_amount=Decimal("1000.00"),
        cgst_amount=Decimal("90.00"),
        sgst_amount=Decimal("90.00"),
        igst_amount=Decimal("180.00"),  # invalid mix with CGST/SGST
        total_tax_amount=Decimal("200.00"),  # mismatch
        total_amount=Decimal("1500.00"),  # 1000 + 200 != 1500
    )
    db_session.add(bad_inv)
    db_session.flush()

    db_session.add(
        InvoiceItem(
            organization_id=org_id,
            invoice_id=bad_inv.id,
            line_number=1,
            description="Negative qty item",
            quantity=Decimal("-2.000"),
            unit_price=Decimal("500.00"),
            line_total=Decimal("-1000.00"),
        )
    )
    db_session.commit()

    resp = client.post(f"/api/v1/invoices/{bad_inv.id}/validate", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["validation_status"] == "failed"
    assert data["requires_manual_review"] is True

    error_codes = {err["code"] for err in data["errors"]}
    assert "INVALID_DUE_DATE" in error_codes
    assert "INVALID_ITEM_QUANTITY" in error_codes
    assert "INVALID_VENDOR_GSTIN" in error_codes
    assert "MIXED_INTRA_INTER_GST" in error_codes
    assert "TAX_SUM_MISMATCH" in error_codes
    assert "TOTAL_MISMATCH" in error_codes


def test_validation_detects_unusual_amount_spike_against_vendor_history(
    client: TestClient, db_session: Session
) -> None:
    """An invoice >3x the vendor's historical average triggers a warning & manual review."""
    headers, org_id = _register_org(client, "val3@alpha.example", "Spike Check Org")
    vendor = Vendor(
        organization_id=org_id,
        name="Stationery Hub",
        normalized_name="stationery hub",
        gstin="27AABCS1234F1Z2",
    )
    db_session.add(vendor)
    db_session.flush()

    for idx in range(3):
        db_session.add(
            Invoice(
                organization_id=org_id,
                vendor_id=vendor.id,
                invoice_number=f"HIST-{idx}",
                invoice_date=date(2026, 11, idx + 1),
                subtotal_amount=Decimal("1000.00"),
                total_tax_amount=Decimal("0.00"),
                total_amount=Decimal("1000.00"),
            )
        )

    spike = Invoice(
        organization_id=org_id,
        vendor_id=vendor.id,
        invoice_number="SPIKE-1",
        purchase_order_number="PO-900",
        invoice_date=date(2026, 12, 1),
        due_date=date(2026, 12, 15),
        subtotal_amount=Decimal("9500.00"),
        total_tax_amount=Decimal("0.00"),
        total_amount=Decimal("9500.00"),
    )
    db_session.add(spike)
    db_session.commit()

    resp = client.post(f"/api/v1/invoices/{spike.id}/validate", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["validation_status"] == "passed_with_warnings"
    assert any(w["code"] == "UNUSUAL_AMOUNT_SPIKE" for w in body["warnings"])
    assert body["requires_manual_review"] is True


def test_duplicate_detection_hash_similarity_and_org_isolation(client: TestClient) -> None:
    """Checks SHA-256 duplicate, metadata duplicate, near-duplicate, and cross-org isolation."""
    headers_a, _ = _register_org(client, "dupA@alpha.example", "Dup Org A")
    headers_b, _ = _register_org(client, "dupB@beta.example", "Dup Org B")

    pdf_original = _build_pdf(
        [
            "Invoice No: INV-DUP-500",
            "Invoice Date: 2026-12-01",
            "Vendor Name: Beta Hardware Pvt Ltd",
            "Vendor GSTIN: 29AABCB9999K1Z4",
            "Subtotal: INR 5000.00",
            "Total Tax: INR 0.00",
            "Grand Total: INR 5000.00",
        ]
    )

    up1 = client.post(
        "/api/v1/invoices/upload",
        headers=headers_a,
        files={"file": ("orig.pdf", pdf_original, "application/pdf")},
    )
    inv1_id = up1.json()["invoice"]["id"]
    client.post(f"/api/v1/invoices/{inv1_id}/process", headers=headers_a)

    # First invoice has no prior duplicates
    dup1 = client.post(f"/api/v1/invoices/{inv1_id}/check-duplicate", headers=headers_a)
    assert dup1.status_code == 200
    assert dup1.json()["status"] == "no_duplicate"

    # Exact same PDF uploaded again in Org A -> confirmed_duplicate via SHA-256
    up2 = client.post(
        "/api/v1/invoices/upload",
        headers=headers_a,
        files={"file": ("copy.pdf", pdf_original, "application/pdf")},
    )
    inv2_id = up2.json()["invoice"]["id"]
    dup2 = client.post(f"/api/v1/invoices/{inv2_id}/check-duplicate", headers=headers_a)
    assert dup2.status_code == 200
    assert dup2.json()["status"] == "confirmed_duplicate"
    assert dup2.json()["hash_matched"] is True
    assert dup2.json()["duplicate_probability"] == 1.0
    assert dup2.json()["matched_invoice_id"] == inv1_id

    # Validation after confirmed duplicate must fail with CONFIRMED_DUPLICATE
    client.post(f"/api/v1/invoices/{inv2_id}/process", headers=headers_a)
    val2 = client.post(f"/api/v1/invoices/{inv2_id}/validate", headers=headers_a)
    assert val2.json()["validation_status"] == "failed"
    assert any(e["code"] == "CONFIRMED_DUPLICATE" for e in val2.json()["errors"])

    # Slightly modified PDF bytes (different hash) with same vendor + invoice number + amount
    pdf_reprint = _build_pdf(
        [
            "Invoice No: INV-DUP-500",
            "Invoice Date: 2026-12-01",
            "Vendor Name: Beta Hardware Pvt Ltd",
            "Vendor GSTIN: 29AABCB9999K1Z4",
            "Subtotal: INR 5000.00",
            "Total Tax: INR 0.00",
            "Grand Total: INR 5000.00",
            "Reprint Note: Copy 2",
        ]
    )
    up3 = client.post(
        "/api/v1/invoices/upload",
        headers=headers_a,
        files={"file": ("reprint.pdf", pdf_reprint, "application/pdf")},
    )
    inv3_id = up3.json()["invoice"]["id"]
    client.post(f"/api/v1/invoices/{inv3_id}/process", headers=headers_a)
    dup3 = client.post(f"/api/v1/invoices/{inv3_id}/check-duplicate", headers=headers_a)
    assert dup3.status_code == 200
    assert dup3.json()["hash_matched"] is False
    assert dup3.json()["status"] == "confirmed_duplicate"
    assert dup3.json()["duplicate_probability"] >= 0.85

    # Uploading the exact same PDF into Org B must NOT match Org A (strict org isolation!)
    up_b = client.post(
        "/api/v1/invoices/upload",
        headers=headers_b,
        files={"file": ("orgb.pdf", pdf_original, "application/pdf")},
    )
    inv_b_id = up_b.json()["invoice"]["id"]
    dup_b = client.post(f"/api/v1/invoices/{inv_b_id}/check-duplicate", headers=headers_b)
    assert dup_b.json()["status"] == "no_duplicate"
