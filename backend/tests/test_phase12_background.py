"""
Phase 12 Automated Tests:
Background task queueing, idempotency, bulk enqueue, task status tracking,
cross-organization isolation, Celery eager execution, and Redis health checks.
"""

import pymupdf
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.agents.llm_client import OllamaClient
from app.core.config import Settings
from app.db.models.invoice import Invoice
from app.workers.celery_app import check_redis_health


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
            "full_name": "Ops User",
            "password": "StrongPassword1",
            "organization_name": org_name,
        },
    )
    assert resp.status_code == 201
    return {"Authorization": f"Bearer {resp.json()['tokens']['access_token']}"}


def test_enqueue_background_processing_and_job_status_tracking(
    client: TestClient, monkeypatch
) -> None:
    """Enqueuing runs background processing and tracks completion via `/api/v1/jobs/{task_id}`."""
    monkeypatch.setattr(OllamaClient, "is_available", lambda self: False)

    headers_a = _register(client, "bg_a@alpha.example", "Background Alpha")
    headers_b = _register(client, "bg_b@beta.example", "Background Beta")

    pdf = _build_pdf(
        [
            "TAX INVOICE",
            "Invoice No: BG-101",
            "Invoice Date: 2026-12-01",
            "Due Date: 2026-12-20",
            "PO Number: PO-101",
            "Vendor Name: Async Supplies Ltd",
            "Vendor GSTIN: 29AABCA1234E1Z1",
            "Subtotal: INR 2000.00",
            "CGST: INR 180.00",
            "SGST: INR 180.00",
            "Total Tax: INR 360.00",
            "Grand Total: INR 2360.00",
        ]
    )
    inv_id = client.post(
        "/api/v1/invoices/upload",
        headers=headers_a,
        files={"file": ("bg101.pdf", pdf, "application/pdf")},
    ).json()["invoice"]["id"]

    enq = client.post(f"/api/v1/invoices/{inv_id}/enqueue", headers=headers_a)
    assert enq.status_code == 202, enq.text
    task_id = enq.json()["task_id"]
    assert enq.json()["status"] == "queued"

    # FastAPI TestClient executes BackgroundTasks before returning, so job is completed!
    job_resp = client.get(f"/api/v1/jobs/{task_id}", headers=headers_a)
    assert job_resp.status_code == 200
    assert job_resp.json()["status"] == "completed"
    assert job_resp.json()["result"]["final_invoice_status"] == "pending_review"

    # Org B cannot view Org A's background job status
    assert client.get(f"/api/v1/jobs/{task_id}", headers=headers_b).status_code == 404


def test_idempotent_enqueue_and_bulk_enqueue(
    client: TestClient, db_session: Session, monkeypatch
) -> None:
    """Already queued invoices reuse active task ID; bulk-enqueue queues batches cleanly."""
    monkeypatch.setattr(OllamaClient, "is_available", lambda self: False)
    headers = _register(client, "bg_bulk@alpha.example", "Bulk Queue Org")

    pdf1 = _build_pdf(["TAX INVOICE", "Invoice No: BQ-1", "Grand Total: INR 100.00"])
    pdf2 = _build_pdf(["TAX INVOICE", "Invoice No: BQ-2", "Grand Total: INR 200.00"])
    id1 = client.post(
        "/api/v1/invoices/upload",
        headers=headers,
        files={"file": ("bq1.pdf", pdf1, "application/pdf")},
    ).json()["invoice"]["id"]
    id2 = client.post(
        "/api/v1/invoices/upload",
        headers=headers,
        files={"file": ("bq2.pdf", pdf2, "application/pdf")},
    ).json()["invoice"]["id"]

    # Simulate invoice 1 currently queued and tracked in persisted background_jobs table
    from app.db.models.system import BackgroundJob

    inv1 = db_session.get(Invoice, id1)
    assert inv1 is not None
    inv1.status = "queued"
    db_session.add(
        BackgroundJob(
            task_id="active-job-1",
            organization_id=inv1.organization_id,
            invoice_id=id1,
            task_name="invmind.process_invoice",
            backend_mode="fastapi_background",
            status="queued",
        )
    )
    db_session.commit()

    re_enq = client.post(f"/api/v1/invoices/{id1}/enqueue", headers=headers)
    assert re_enq.status_code == 202
    assert re_enq.json()["task_id"] == "active-job-1"
    assert re_enq.json()["idempotent_reuse"] is True

    # Bulk enqueue on invoice 2
    bulk_resp = client.post(
        "/api/v1/invoices/bulk-enqueue",
        headers=headers,
        json={"invoice_ids": [id2]},
    )
    assert bulk_resp.status_code == 202
    assert bulk_resp.json()["queued_count"] == 1


def test_redis_health_check_reports_honestly(test_settings: Settings) -> None:
    """Unset Redis URL reports not_configured; unreachable Redis URL reports error."""
    status1, _ = check_redis_health(test_settings)
    assert status1 == "not_configured"

    test_settings.REDIS_URL = "redis://127.0.0.1:63999/0"
    status2, detail2 = check_redis_health(test_settings)
    assert status2 == "error"
    assert "failed" in detail2.lower()
