"""
Phase 5 Automated Tests:
PyMuPDF selectable PDF extraction, OpenCV preprocessing, Tesseract OCR path &
graceful fallback when Tesseract binary is absent, structured JSON parsing,
confidence scoring, missing-field detection, and database persistence.
"""

import io

import numpy as np
import pymupdf
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
import pytesseract
from sqlalchemy.orm import Session

from app.processors import ocr_processor
from app.processors.ocr_processor import preprocess_image_for_ocr


def _build_selectable_invoice_pdf(lines: list[str]) -> bytes:
    """Create a real multi-line selectable PDF invoice in memory via PyMuPDF."""
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    y = 50
    for line in lines:
        page.insert_text((45, y), line, fontsize=11)
        y += 18
    return doc.tobytes()


def _build_invoice_image_bytes(text_lines: list[str]) -> bytes:
    """Render an invoice image in memory (simulating a scanned/photographed bill)."""
    img = Image.new("RGB", (800, 600), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    y = 30
    for line in text_lines:
        draw.text((25, y), line, fill=(20, 20, 20))
        y += 28
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _register_user(client: TestClient, email: str, org_name: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "Accountant User",
            "password": "StrongPassword1",
            "organization_name": org_name,
        },
    )
    assert resp.status_code == 201
    return {"Authorization": f"Bearer {resp.json()['tokens']['access_token']}"}


def test_selectable_pdf_extraction_persists_all_fields_and_items(
    client: TestClient, db_session: Session
) -> None:
    """Real PyMuPDF PDF extraction populates header, line items, GST, vendor, and confidence."""
    headers = _register_user(client, "ocr1@alpha.example", "Alpha Extraction Co")

    pdf_bytes = _build_selectable_invoice_pdf(
        [
            "TAX INVOICE",
            "Invoice No: INV-2026-8842",
            "Invoice Date: 2026-12-01",
            "Due Date: 2026-12-31",
            "PO Number: PO-7781",
            "Vendor Name: CloudScale Infrastructure Pvt Ltd",
            "Vendor Address: 42 Residency Road, Bengaluru",
            "Vendor GSTIN: 29AABCC1234D1Z5",
            "Buyer Name: Alpha Extraction Co",
            "Buyer Address: 100 MG Road, Pune",
            "Buyer GSTIN: 27AAACA5678B1Z2",
            "Payment Terms: Net 30 Days",
            "1. Managed Kubernetes Cluster | Qty: 2 | Unit Price: 5000.00 | Tax: 18% | Total: 11800.00",
            "2. Dedicated Support Plan | Qty: 1 | Unit Price: 2000.00 | Tax: 18% | Total: 2360.00",
            "Subtotal: INR 12000.00",
            "CGST: INR 1080.00",
            "SGST: INR 1080.00",
            "IGST: INR 0.00",
            "Total Tax: INR 2160.00",
            "Grand Total: INR 14160.00",
        ]
    )

    upload_resp = client.post(
        "/api/v1/invoices/upload",
        headers=headers,
        files={"file": ("cloudscale_inv.pdf", pdf_bytes, "application/pdf")},
    )
    assert upload_resp.status_code == 201
    invoice_id = upload_resp.json()["invoice"]["id"]

    proc_resp = client.post(f"/api/v1/invoices/{invoice_id}/process", headers=headers)
    assert proc_resp.status_code == 200, proc_resp.text
    ext = proc_resp.json()

    assert ext["extraction_method"] == "pymupdf_text"
    assert ext["confidence_score"] >= 0.85
    assert ext["missing_fields"] == []
    payload = ext["structured_payload"]
    assert payload["invoice_number"] == "INV-2026-8842"
    assert payload["purchase_order_number"] == "PO-7781"
    assert payload["vendor_gstin"] == "29AABCC1234D1Z5"
    assert payload["buyer_gstin"] == "27AAACA5678B1Z2"
    assert payload["currency"] == "INR"
    assert payload["subtotal_amount"] == "12000.00"
    assert payload["cgst_amount"] == "1080.00"
    assert payload["sgst_amount"] == "1080.00"
    assert payload["total_tax_amount"] == "2160.00"
    assert payload["total_amount"] == "14160.00"
    assert len(payload["items"]) == 2

    # Check invoice detail + status + extraction GET endpoints
    detail = client.get(f"/api/v1/invoices/{invoice_id}", headers=headers).json()
    assert detail["invoice_number"] == "INV-2026-8842"
    assert detail["status"] == "extracted"
    assert len(detail["items"]) == 2
    assert detail["vendor_id"] is not None

    status_data = client.get(f"/api/v1/invoices/{invoice_id}/status", headers=headers).json()
    assert status_data["extraction_available"] is True
    assert status_data["validation_available"] is False

    get_ext = client.get(f"/api/v1/invoices/{invoice_id}/extraction", headers=headers)
    assert get_ext.status_code == 200
    assert get_ext.json()["id"] == ext["id"]


def test_incomplete_pdf_identifies_missing_fields_and_flags_review(
    client: TestClient,
) -> None:
    """Missing critical/standard invoice fields reduce confidence and trigger manual review."""
    headers = _register_user(client, "ocr2@alpha.example", "Partial Invoice Org")

    incomplete_pdf = _build_selectable_invoice_pdf(
        [
            "INVOICE DRAFT",
            "Vendor Name: Mystery Stationery Store",
            "Description: Office Supplies",
            "Grand Total: USD 450.00",
        ]
    )

    upload_resp = client.post(
        "/api/v1/invoices/upload",
        headers=headers,
        files={"file": ("partial.pdf", incomplete_pdf, "application/pdf")},
    )
    invoice_id = upload_resp.json()["invoice"]["id"]

    proc_resp = client.post(f"/api/v1/invoices/{invoice_id}/process", headers=headers)
    assert proc_resp.status_code == 200
    data = proc_resp.json()

    assert "invoice_number" in data["missing_fields"]
    assert "invoice_date" in data["missing_fields"]
    assert data["confidence_score"] < 0.75

    status_resp = client.get(f"/api/v1/invoices/{invoice_id}/status", headers=headers).json()
    assert status_resp["requires_manual_review"] is True


def test_opencv_preprocessing_and_ocr_pipeline(
    client: TestClient, monkeypatch
) -> None:
    """OpenCV preprocesses invoice images; OCR pipeline computes confidence cleanly."""
    headers = _register_user(client, "ocr3@alpha.example", "Scanned OCR Org")
    other_headers = _register_user(client, "other@beta.example", "Other Tenant Org")

    png_bytes = _build_invoice_image_bytes(
        ["Invoice No: SCAN-900", "Vendor: PrintWorks", "Grand Total: INR 590.00"]
    )
    # 1. Verify real OpenCV preprocessing produces binary uint8 grayscale image
    processed_arr = preprocess_image_for_ocr(png_bytes)
    assert isinstance(processed_arr, np.ndarray)
    assert processed_arr.ndim == 2
    assert processed_arr.dtype == np.uint8

    upload_resp = client.post(
        "/api/v1/invoices/upload",
        headers=headers,
        files={"file": ("scan_bill.png", png_bytes, "image/png")},
    )
    assert upload_resp.status_code == 201
    invoice_id = upload_resp.json()["invoice"]["id"]

    # 2. Simulate Tesseract missing -> graceful diagnostic without 500 crash
    monkeypatch.setattr(ocr_processor, "resolve_tesseract_binary", lambda *_args, **_kw: None)
    no_ocr_resp = client.post(f"/api/v1/invoices/{invoice_id}/process", headers=headers)
    assert no_ocr_resp.status_code == 200
    assert no_ocr_resp.json()["extraction_method"] == "ocr_unavailable"

    # 3. Simulate Tesseract installed & returning OCR words + confidence
    monkeypatch.setattr(
        ocr_processor, "resolve_tesseract_binary", lambda *_args, **_kw: "tesseract"
    )
    monkeypatch.setattr(
        pytesseract,
        "image_to_data",
        lambda *_args, **_kw: {
            "text": ["Invoice", "No:", "SCAN-900", "Grand", "Total:", "590.00"],
            "conf": ["91", "88", "94", "90", "89", "92"],
        },
    )
    monkeypatch.setattr(
        pytesseract,
        "image_to_string",
        lambda *_args, **_kw: (
            "Invoice No: SCAN-900\n"
            "Invoice Date: 2026-12-02\n"
            "Vendor Name: PrintWorks India\n"
            "Subtotal: INR 500.00\n"
            "CGST: INR 45.00\n"
            "SGST: INR 45.00\n"
            "Total Tax: INR 90.00\n"
            "Grand Total: INR 590.00\n"
        ),
    )

    ocr_resp = client.post(f"/api/v1/invoices/{invoice_id}/process", headers=headers)
    assert ocr_resp.status_code == 200
    body = ocr_resp.json()
    assert body["extraction_method"] == "tesseract_ocr"
    assert body["structured_payload"]["invoice_number"] == "SCAN-900"
    assert body["structured_payload"]["total_amount"] == "590.00"
    assert body["confidence_score"] > 0.6

    # 4. Cross-tenant access to process/status/extraction must return 404
    assert (
        client.post(f"/api/v1/invoices/{invoice_id}/process", headers=other_headers).status_code
        == 404
    )
    assert (
        client.get(f"/api/v1/invoices/{invoice_id}/status", headers=other_headers).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/v1/invoices/{invoice_id}/extraction", headers=other_headers
        ).status_code
        == 404
    )
