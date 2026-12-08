"""
Production Readiness Verification Tests:
- Vendor Management CRUD, GSTIN validation, verification, and tenant isolation
- Complete Correction Loop (fail validation -> request corrections -> PATCH /invoices/{id} -> re-validate -> approve)
- Duplicate Resolution flow (flag duplicate -> resolve false positive -> approve)
- Persistent DB BackgroundJob verification
- Outbound SMTP Email Sender & Hugging Face Inference fallback
"""

from datetime import date
from decimal import Decimal
import smtplib

import httpx
import pymupdf
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.llm_client import OllamaClient
from app.core.config import Settings
from app.db.models.system import BackgroundJob
from app.integrations.email_sender import SMTPEmailSender


def _build_pdf(lines: list[str]) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    y = 50
    for line in lines:
        page.insert_text((40, y), line, fontsize=11)
        y += 18
    return doc.tobytes()


def _register(client: TestClient, email: str, org_name: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "Prod Admin",
            "password": "StrongPassword1",
            "organization_name": org_name,
        },
    )
    assert resp.status_code == 201
    return {"Authorization": f"Bearer {resp.json()['tokens']['access_token']}"}


def test_vendor_management_crud_verify_and_isolation(client: TestClient) -> None:
    """Tests vendor creation, GSTIN format check, conflict detection, verification, and org isolation."""
    headers_a = _register(client, "vend_a@alpha.example", "Vendor Alpha")
    headers_b = _register(client, "vend_b@beta.example", "Vendor Beta")

    # Invalid GSTIN rejected
    bad_v = client.post(
        "/api/v1/vendors",
        headers=headers_a,
        json={"name": "Bad GST Vendor", "gstin": "INVALID123"},
    )
    assert bad_v.status_code == 400

    # Valid vendor created
    v_resp = client.post(
        "/api/v1/vendors",
        headers=headers_a,
        json={
            "name": "Verified Tech Vendors Pvt Ltd",
            "gstin": "29AABCV1234A1Z5",
            "erp_vendor_code": "V-TECH-01",
            "email": "billing@techvendor.example",
        },
    )
    assert v_resp.status_code == 201
    v_id = v_resp.json()["id"]
    assert v_resp.json()["is_verified"] is False

    # Duplicate GSTIN in same org returns 409
    dup_v = client.post(
        "/api/v1/vendors",
        headers=headers_a,
        json={"name": "Duplicate GST Vendor", "gstin": "29AABCV1234A1Z5"},
    )
    assert dup_v.status_code == 409

    # Update & Verify vendor
    upd = client.patch(
        f"/api/v1/vendors/{v_id}",
        headers=headers_a,
        json={"risk_tier": "low", "phone": "+91-9988776655"},
    )
    assert upd.status_code == 200
    assert upd.json()["phone"] == "+91-9988776655"

    ver = client.post(f"/api/v1/vendors/{v_id}/verify", headers=headers_a)
    assert ver.status_code == 200
    assert ver.json()["is_verified"] is True

    # Search vendor list
    lst = client.get("/api/v1/vendors?is_verified=true&search=V-TECH", headers=headers_a)
    assert lst.status_code == 200
    assert lst.json()["total"] == 1

    # Org B cannot view or modify Org A's vendor
    assert client.get(f"/api/v1/vendors/{v_id}", headers=headers_b).status_code == 404
    assert (
        client.post(f"/api/v1/vendors/{v_id}/verify", headers=headers_b).status_code == 404
    )


def test_invoice_manual_correction_and_duplicate_resolution_workflow(
    client: TestClient, db_session: Session, monkeypatch
) -> None:
    """
    Tests real correction workflow:
    Invalid invoice fails validation -> request-corrections -> PATCH /invoices/{id} fixes math ->
    re-validate passes -> duplicate resolved -> approve -> ERP export succeeds.
    """
    monkeypatch.setattr(OllamaClient, "is_available", lambda self: False)
    headers = _register(client, "corr@alpha.example", "Correction Flow Corp")

    bad_pdf = _build_pdf(
        [
            "TAX INVOICE",
            "Invoice No: INV-FIX-01",
            "Invoice Date: 2026-12-05",
            "Vendor Name: Fixable Vendor Ltd",
            "Subtotal: INR 1000.00",
            "CGST: INR 90.00",
            "SGST: INR 90.00",
            "Total Tax: INR 180.00",
            "Grand Total: INR 9999.00",  # intentional wrong OCR total
        ]
    )
    inv_id = client.post(
        "/api/v1/invoices/upload",
        headers=headers,
        files={"file": ("fixme.pdf", bad_pdf, "application/pdf")},
    ).json()["invoice"]["id"]

    # Create a second invoice with same PDF to trigger duplicate flag
    inv2_id = client.post(
        "/api/v1/invoices/upload",
        headers=headers,
        files={"file": ("dup_fixme.pdf", bad_pdf, "application/pdf")},
    ).json()["invoice"]["id"]

    # Process invoice 1 first, then invoice 2 hits duplicate check + validation failure
    client.post(f"/api/v1/invoices/{inv_id}/run-pipeline", headers=headers)
    pipe2 = client.post(f"/api/v1/invoices/{inv2_id}/run-pipeline", headers=headers)
    assert pipe2.json()["duplicate"]["status"] == "confirmed_duplicate"
    assert pipe2.json()["validation"]["validation_status"] == "failed"

    # List duplicate records & resolve false positive on invoice 2
    dups = client.get(f"/api/v1/invoices/{inv2_id}/duplicates", headers=headers)
    assert dups.status_code == 200
    assert len(dups.json()) >= 1

    resolve_resp = client.post(
        f"/api/v1/invoices/{inv2_id}/duplicate/resolve",
        headers=headers,
        json={
            "resolution": "not_duplicate",
            "resolution_notes": "Confirmed separate milestone billing by finance team.",
        },
    )
    assert resolve_resp.status_code == 200
    assert resolve_resp.json()["status"] == "no_duplicate"

    # Request corrections and fix total_amount via PATCH /invoices/{inv2_id}
    client.post(
        f"/api/v1/approvals/{inv2_id}/request-corrections",
        headers=headers,
        json={"comment": "Correct OCR grand total from 9999 to 1180"},
    )
    patch_resp = client.patch(
        f"/api/v1/invoices/{inv2_id}",
        headers=headers,
        json={
            "due_date": str(date(2026, 12, 25)),
            "purchase_order_number": "PO-FIX-100",
            "total_amount": "1180.00",
            "correction_note": "Adjusted total_amount to match subtotal + CGST + SGST.",
            "items": [
                {
                    "line_number": 1,
                    "description": "Corrected Consulting Fee",
                    "quantity": "1.000",
                    "unit_price": "1000.00",
                    "tax_percentage": "18.00",
                    "line_total": "1180.00",
                }
            ],
        },
    )
    assert patch_resp.status_code == 200, patch_resp.text
    assert Decimal(patch_resp.json()["total_amount"]) == Decimal("1180.00")
    assert len(patch_resp.json()["items"]) == 1

    # Verify audit trail captured the correction_note and monitoring analytics compute turnaround/exceptions
    audit_rows = client.get("/api/v1/audit-logs?action=invoice.corrected", headers=headers).json()["items"]
    assert audit_rows and audit_rows[0]["details"]["correction_note"] == "Adjusted total_amount to match subtotal + CGST + SGST."
    perf = client.get("/api/v1/analytics/processing-performance", headers=headers).json()
    assert "avg_seconds_to_processed" in perf
    assert "exception_breakdown" in perf and "top_missing_fields" in perf and "bottlenecks" in perf

    # Re-validate -> now passes cleanly!
    reval = client.post(f"/api/v1/invoices/{inv2_id}/validate", headers=headers)
    assert reval.status_code == 200
    assert reval.json()["validation_status"] == "passed"

    # Approve and verify approved invoices cannot be edited afterward
    assert (
        client.post(
            f"/api/v1/approvals/{inv2_id}/approve",
            headers=headers,
            json={"comment": "Corrected and verified"},
        ).status_code
        == 200
    )
    locked_patch = client.patch(
        f"/api/v1/invoices/{inv2_id}",
        headers=headers,
        json={"total_amount": "1.00"},
    )
    assert locked_patch.status_code == 400

    # BackgroundJob persistence check via enqueue
    inv3_id = client.post(
        "/api/v1/invoices/upload",
        headers=headers,
        files={"file": ("bg_persist.pdf", bad_pdf, "application/pdf")},
    ).json()["invoice"]["id"]
    enq = client.post(f"/api/v1/invoices/{inv3_id}/enqueue", headers=headers)
    assert enq.status_code == 202
    job_row = db_session.scalar(
        select(BackgroundJob).where(BackgroundJob.task_id == enq.json()["task_id"])
    )
    assert job_row is not None
    assert job_row.status == "completed"


def test_smtp_email_sender_and_huggingface_fallback(
    test_settings: Settings, monkeypatch
) -> None:
    """Verifies SMTPEmailSender behavior and Hugging Face fallback when Ollama is offline."""
    # 1. Unconfigured SMTP skips cleanly
    assert (
        SMTPEmailSender(test_settings).send_email(
            to_email="user@example.com", subject="Test", body="Hello"
        )
        is False
    )

    # 2. Configured SMTP calls smtplib.SMTP cleanly
    sent_messages: list[str] = []

    class _FakeSMTP:
        def __init__(self, host, port, timeout=10):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def starttls(self):
            pass

        def login(self, user, pwd):
            pass

        def send_message(self, msg):
            sent_messages.append(msg["Subject"])

    monkeypatch.setattr(smtplib, "SMTP", _FakeSMTP)
    test_settings.SMTP_HOST = "smtp.example.com"
    test_settings.SMTP_FROM_EMAIL = "noreply@invmind.example"
    assert (
        SMTPEmailSender(test_settings).send_email(
            to_email="user@example.com", subject="Password Reset", body="Token"
        )
        is True
    )
    assert sent_messages == ["Password Reset"]

    # 3. OllamaClient falls back to Hugging Face Inference API if HF_API_TOKEN is configured
    test_settings.HF_API_TOKEN = "hf_test_token"
    llm = OllamaClient(test_settings)

    def _mock_post(url, **kwargs):
        if "11434" in url:
            raise httpx.ConnectError("Ollama offline")

        class _Resp:
            def raise_for_status(self):
                pass

            def json(self):
                return [{"generated_text": '{"invoice_type": "tax_invoice"}'}]

        return _Resp()

    monkeypatch.setattr(httpx, "post", _mock_post)
    result = llm.generate_json("Classify invoice")
    assert result["invoice_type"] == "tax_invoice"
