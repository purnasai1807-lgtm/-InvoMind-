"""
Phase 10 & 11 Automated Tests:
Approval workflow lifecycle (pending queue, reviewer assignment, approve, reject,
request corrections, critical-validation/duplicate approval guards, notifications,
approval history) and ERP integration (payload mapping, unapproved block, mock ERP
export, simulated failure + retry, sync status tracking, and tenant isolation).
"""

import pymupdf
from fastapi.testclient import TestClient

from app.agents.llm_client import OllamaClient


def _build_pdf(lines: list[str]) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    y = 50
    for line in lines:
        page.insert_text((40, y), line, fontsize=11)
        y += 18
    return doc.tobytes()


def _register_org(client: TestClient, email: str, org_name: str) -> dict:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "Org Admin",
            "password": "StrongPassword1",
            "organization_name": org_name,
        },
    )
    assert resp.status_code == 201
    return resp.json()


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_approval_workflow_guards_decisions_history_and_notifications(
    client: TestClient, monkeypatch
) -> None:
    """Tests full approval lifecycle, validation guard, corrections, rejection, and notifications."""
    monkeypatch.setattr(OllamaClient, "is_available", lambda self: False)

    reg = _register_org(client, "app_admin@alpha.example", "Approval Co")
    admin_token = reg["tokens"]["access_token"]

    # Create employee (submitter) and invoice_reviewer
    emp = client.post(
        "/api/v1/users",
        headers=_auth(admin_token),
        json={
            "email": "sub@alpha.example",
            "full_name": "Sam Submitter",
            "password": "StrongPassword1",
            "role_name": "employee",
        },
    ).json()
    rev = client.post(
        "/api/v1/users",
        headers=_auth(admin_token),
        json={
            "email": "rev@alpha.example",
            "full_name": "Rita Reviewer",
            "password": "StrongPassword1",
            "role_name": "invoice_reviewer",
        },
    ).json()

    emp_token = client.post(
        "/api/v1/auth/login",
        json={"email": "sub@alpha.example", "password": "StrongPassword1"},
    ).json()["tokens"]["access_token"]
    rev_token = client.post(
        "/api/v1/auth/login",
        json={"email": "rev@alpha.example", "password": "StrongPassword1"},
    ).json()["tokens"]["access_token"]

    # 1. Invalid invoice (missing invoice number/date) uploaded & validated -> CANNOT be approved!
    bad_pdf = _build_pdf(["DRAFT", "Vendor Name: Test Vendor", "Grand Total: INR 500.00"])
    bad_inv_id = client.post(
        "/api/v1/invoices/upload",
        headers=_auth(emp_token),
        files={"file": ("bad.pdf", bad_pdf, "application/pdf")},
    ).json()["invoice"]["id"]
    client.post(f"/api/v1/invoices/{bad_inv_id}/run-pipeline", headers=_auth(admin_token))

    # Employee cannot approve (403 RBAC)
    assert (
        client.post(
            f"/api/v1/approvals/{bad_inv_id}/approve",
            headers=_auth(emp_token),
            json={"comment": "Self approve attempt"},
        ).status_code
        == 403
    )

    # Reviewer also blocked from approving failed validation invoice (400 Business Rule!)
    blocked_app = client.post(
        f"/api/v1/approvals/{bad_inv_id}/approve",
        headers=_auth(rev_token),
        json={"comment": "Try approving invalid invoice"},
    )
    assert blocked_app.status_code == 400
    assert "critical validation failures" in blocked_app.json()["error"]["message"]

    # Request corrections instead
    corr_resp = client.post(
        f"/api/v1/approvals/{bad_inv_id}/request-corrections",
        headers=_auth(rev_token),
        json={"comment": "Please upload invoice with invoice number and date"},
    )
    assert corr_resp.status_code == 200
    assert corr_resp.json()["status"] == "corrections_requested"

    # Reject invoice
    rej_resp = client.post(
        f"/api/v1/approvals/{bad_inv_id}/reject",
        headers=_auth(rev_token),
        json={"comment": "Missing mandatory tax details"},
    )
    assert rej_resp.status_code == 200
    assert rej_resp.json()["status"] == "rejected"

    # Submitter received notifications for corrections & rejection
    notifs = client.get("/api/v1/notifications", headers=_auth(emp_token)).json()
    assert notifs["unread_count"] >= 2
    first_notif_id = notifs["items"][0]["id"]
    mark_resp = client.post(
        f"/api/v1/notifications/{first_notif_id}/read", headers=_auth(emp_token)
    )
    assert mark_resp.status_code == 200
    assert mark_resp.json()["is_read"] is True

    mark_all_resp = client.post("/api/v1/notifications/read-all", headers=_auth(emp_token))
    assert mark_all_resp.status_code == 200
    after_all = client.get("/api/v1/notifications", headers=_auth(emp_token)).json()
    assert after_all["unread_count"] == 0

    # 2. Valid invoice passes validation -> assign reviewer -> approve cleanly!
    good_pdf = _build_pdf(
        [
            "TAX INVOICE",
            "Invoice No: INV-GOOD-200",
            "Invoice Date: 2026-12-01",
            "Due Date: 2026-12-20",
            "PO Number: PO-200",
            "Vendor Name: CleanBooks SaaS",
            "Vendor Address: Bengaluru",
            "Vendor GSTIN: 29AABCC1111A1Z5",
            "Buyer Name: Approval Co",
            "Buyer GSTIN: 27AAACA2222B1Z9",
            "Payment Terms: Net 15 Days",
            "Subtotal: INR 1000.00",
            "CGST: INR 90.00",
            "SGST: INR 90.00",
            "Total Tax: INR 180.00",
            "Grand Total: INR 1180.00",
        ]
    )
    good_inv_id = client.post(
        "/api/v1/invoices/upload",
        headers=_auth(emp_token),
        files={"file": ("good_200.pdf", good_pdf, "application/pdf")},
    ).json()["invoice"]["id"]
    client.post(f"/api/v1/invoices/{good_inv_id}/run-pipeline", headers=_auth(admin_token))

    # Pending queue includes the invoice
    pending = client.get("/api/v1/approvals/pending", headers=_auth(rev_token)).json()
    assert any(item["invoice_id"] == good_inv_id for item in pending["items"])

    # Assign explicitly to reviewer
    assign_resp = client.post(
        f"/api/v1/approvals/{good_inv_id}/assign",
        headers=_auth(admin_token),
        json={"reviewer_user_id": rev["id"], "priority": "high", "comment": "Priority check"},
    )
    assert assign_resp.status_code == 200
    assert assign_resp.json()["assigned_reviewer_id"] == rev["id"]

    # Reviewer approves
    app_resp = client.post(
        f"/api/v1/approvals/{good_inv_id}/approve",
        headers=_auth(rev_token),
        json={"comment": "Verified amounts and GSTIN"},
    )
    assert app_resp.status_code == 200
    assert app_resp.json()["status"] == "approved"
    assert len(app_resp.json()["history_entries"]) >= 3

    # History endpoint returns complete audit trail
    hist = client.get(f"/api/v1/approvals/{good_inv_id}/history", headers=_auth(emp_token))
    assert hist.status_code == 200
    assert hist.json()["status"] == "approved"


def test_erp_integration_mapping_export_failure_retry_and_isolation(
    client: TestClient, monkeypatch
) -> None:
    """Verifies unapproved invoices cannot export, mock ERP succeeds, and failed syncs can retry."""
    monkeypatch.setattr(OllamaClient, "is_available", lambda self: False)

    reg_a = _register_org(client, "erp_a@alpha.example", "ERP Alpha")
    reg_b = _register_org(client, "erp_b@beta.example", "ERP Beta")
    tok_a = reg_a["tokens"]["access_token"]
    tok_b = reg_b["tokens"]["access_token"]

    good_pdf = _build_pdf(
        [
            "TAX INVOICE",
            "Invoice No: ERP-8801",
            "Invoice Date: 2026-12-01",
            "Due Date: 2026-12-20",
            "PO Number: PO-8801",
            "Vendor Name: SteelParts Pvt Ltd",
            "Vendor GSTIN: 27AABCS5555C1Z3",
            "Buyer GSTIN: 29AAACB4444D1Z8",
            "Subtotal: INR 10000.00",
            "IGST: INR 1800.00",
            "Total Tax: INR 1800.00",
            "Grand Total: INR 11800.00",
        ]
    )
    inv_id = client.post(
        "/api/v1/invoices/upload",
        headers=_auth(tok_a),
        files={"file": ("erp_8801.pdf", good_pdf, "application/pdf")},
    ).json()["invoice"]["id"]

    # 1. Exporting unapproved invoice MUST be blocked
    unapproved_export = client.post(f"/api/v1/erp/export/{inv_id}", headers=_auth(tok_a))
    assert unapproved_export.status_code == 400
    assert "Only approved invoices" in unapproved_export.json()["error"]["message"]

    # Run pipeline & approve
    client.post(f"/api/v1/invoices/{inv_id}/run-pipeline", headers=_auth(tok_a))
    assert (
        client.post(
            f"/api/v1/approvals/{inv_id}/approve",
            headers=_auth(tok_a),
            json={"comment": "Approved for ERP sync"},
        ).status_code
        == 200
    )

    # 2. Configure failing mock ERP first -> records failed sync log with retry_count
    failing_cfg = client.post(
        "/api/v1/erp/integrations",
        headers=_auth(tok_a),
        json={
            "name": "Failing Sandbox ERP",
            "adapter_type": "mock_erp",
            "extra_config": {"simulate_failure": True},
        },
    ).json()

    fail_sync = client.post(
        f"/api/v1/erp/export/{inv_id}?integration_id={failing_cfg['id']}",
        headers=_auth(tok_a),
    )
    assert fail_sync.status_code == 200
    assert fail_sync.json()["sync_status"] == "failed"
    assert fail_sync.json()["retry_count"] == 2
    assert fail_sync.json()["mapped_payload"]["invoice_number"] == "ERP-8801"

    # 3. Configure working Mock ERP and export cleanly
    good_cfg = client.post(
        "/api/v1/erp/integrations",
        headers=_auth(tok_a),
        json={"name": "Working Mock ERP", "adapter_type": "mock_erp"},
    ).json()
    ok_sync = client.post(
        f"/api/v1/erp/export/{inv_id}?integration_id={good_cfg['id']}",
        headers=_auth(tok_a),
    )
    assert ok_sync.status_code == 200
    assert ok_sync.json()["sync_status"] == "synced"
    assert ok_sync.json()["external_reference_id"].startswith("MOCK-ERP-")

    # 4. Sync status endpoint returns full history and updated status
    status_resp = client.get(f"/api/v1/erp/sync-status/{inv_id}", headers=_auth(tok_a))
    assert status_resp.status_code == 200
    assert status_resp.json()["invoice_status"] == "erp_synced"
    assert len(status_resp.json()["attempts"]) == 2

    # 5. Re-exporting already synced invoice returns 409 Conflict
    assert (
        client.post(f"/api/v1/erp/export/{inv_id}", headers=_auth(tok_a)).status_code == 409
    )

    # 6. Org B cannot export or view Org A's ERP sync status
    assert (
        client.get(f"/api/v1/erp/sync-status/{inv_id}", headers=_auth(tok_b)).status_code
        == 404
    )
