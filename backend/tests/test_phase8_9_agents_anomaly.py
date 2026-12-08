"""
Phase 8 & 9 Automated Tests:
LangGraph multi-agent pipeline orchestration, 8 specialized agents,
Ollama integration + retry/rule-based fallback, execution history,
and Phase 9 Fraud/Anomaly risk detection (without accusing vendors).
"""

from datetime import date
from decimal import Decimal

import pymupdf
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.agents.invoice_agents import (
    DataExtractionAgent,
    ERPIntegrationAgent,
    ReportingAgent,
)
from app.agents.llm_client import LLMUnavailableError, OllamaClient
from app.agents.schemas import (
    ERPAgentInput,
    ExtractionAgentInput,
    ReportingAgentInput,
)
from app.core.config import Settings
from app.db.models.invoice import Invoice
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
            "full_name": "Agent Pipeline Admin",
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


def test_full_langgraph_agent_pipeline_with_rule_based_fallback(
    client: TestClient, monkeypatch
) -> None:
    """Executes the complete LangGraph workflow offline (Ollama unavailable -> rule fallback)."""
    monkeypatch.setattr(OllamaClient, "is_available", lambda self: False)

    headers, org_id = _register_org(client, "agents1@alpha.example", "Agentic Org")

    # Create a finance_manager inside the org to verify intelligent reviewer routing
    fm_resp = client.post(
        "/api/v1/users",
        headers=headers,
        json={
            "email": "fm@alpha.example",
            "full_name": "Fiona Finance",
            "password": "StrongPassword1",
            "role_name": "finance_manager",
        },
    )
    assert fm_resp.status_code == 201
    fm_id = fm_resp.json()["id"]

    pdf = _build_pdf(
        [
            "TAX INVOICE",
            "Invoice No: INV-CLOUD-701",
            "Invoice Date: 2026-12-01",
            "Due Date: 2026-12-20",
            "PO Number: PO-9901",
            "Vendor Name: Nimbus Cloud Infrastructure Ltd",
            "Vendor Address: Hyderabad",
            "Vendor GSTIN: 36AABCN1234G1Z3",
            "Buyer Name: Agentic Org",
            "Buyer GSTIN: 27AAACA1234H1Z5",
            "Payment Terms: Net 20 Days",
            "1. Kubernetes Nodes | Qty: 10 | Unit Price: 5000.00 | Tax: 18% | Total: 59000.00",
            "Subtotal: INR 50000.00",
            "CGST: INR 4500.00",
            "SGST: INR 4500.00",
            "Total Tax: INR 9000.00",
            "Grand Total: INR 59000.00",
        ]
    )
    up = client.post(
        "/api/v1/invoices/upload",
        headers=headers,
        files={"file": ("cloud_701.pdf", pdf, "application/pdf")},
    )
    inv_id = up.json()["invoice"]["id"]

    pipe_resp = client.post(f"/api/v1/invoices/{inv_id}/run-pipeline", headers=headers)
    assert pipe_resp.status_code == 200, pipe_resp.text
    body = pipe_resp.json()

    assert body["final_invoice_status"] == "pending_review"
    assert body["classification"]["invoice_type"] == "tax_invoice"
    assert body["classification"]["expense_category"] == "cloud_infrastructure"
    assert body["validation"]["validation_status"] == "passed"
    assert body["duplicate"]["status"] == "no_duplicate"
    # High value >= 50,000 routes directly to finance_manager and NEVER auto-approves
    assert body["approval_routing"]["required_role"] == "finance_manager"
    assert body["approval_routing"]["assigned_reviewer_id"] == fm_id
    assert body["approval_routing"]["auto_approval_permitted"] is False

    execs = client.get(f"/api/v1/invoices/{inv_id}/agents", headers=headers).json()
    agent_names = [e["agent_name"] for e in execs]
    assert agent_names == [
        "InvoiceClassificationAgent",
        "DuplicateDetectionAgent",
        "ValidationAgent",
        "FraudAndAnomalyAgent",
        "ApprovalRoutingAgent",
    ]
    assert execs[0]["used_fallback"] is True
    assert execs[0]["model_used"] == "rule_based_fallback"


def test_ollama_retry_then_fallback_and_ollama_success(
    client: TestClient, monkeypatch
) -> None:
    """Verifies AI retry mechanism falls back on error and succeeds when Ollama returns valid JSON."""
    headers, _ = _register_org(client, "agents2@alpha.example", "Ollama Test Org")
    pdf = _build_pdf(["TAX INVOICE", "Invoice No: OLL-1", "Grand Total: INR 1000.00"])
    inv_id = client.post(
        "/api/v1/invoices/upload",
        headers=headers,
        files={"file": ("oll.pdf", pdf, "application/pdf")},
    ).json()["invoice"]["id"]

    # Case A: Ollama claims available, fails every attempt -> retries then falls back
    call_counter = {"count": 0}

    def failing_generate(self, prompt, system_prompt=""):
        call_counter["count"] += 1
        raise LLMUnavailableError("simulated timeout")

    monkeypatch.setattr(OllamaClient, "is_available", lambda self: True)
    monkeypatch.setattr(OllamaClient, "generate_json", failing_generate)

    resp_fb = client.post(f"/api/v1/invoices/{inv_id}/run-pipeline", headers=headers)
    assert resp_fb.status_code == 200
    assert call_counter["count"] == 3  # 1 initial + 2 retries
    assert resp_fb.json()["agent_executions"][0]["attempt_count"] == 3
    assert resp_fb.json()["agent_executions"][0]["used_fallback"] is True

    # Case B: Ollama succeeds with valid structured JSON
    monkeypatch.setattr(
        OllamaClient,
        "generate_json",
        lambda self, prompt, system_prompt="": {
            "invoice_type": "tax_invoice",
            "expense_category": "professional_services",
            "confidence": 0.94,
        },
    )
    resp_ok = client.post(f"/api/v1/invoices/{inv_id}/run-pipeline", headers=headers)
    assert resp_ok.status_code == 200
    latest_class_exec = [
        e
        for e in resp_ok.json()["agent_executions"]
        if e["agent_name"] == "InvoiceClassificationAgent"
    ][-1]
    assert latest_class_exec["used_fallback"] is False
    assert latest_class_exec["model_used"].startswith("ollama:")


def test_anomaly_detection_flags_outliers_without_accusing_vendor(
    client: TestClient, db_session: Session
) -> None:
    """Phase 9 anomaly detector catches statistical spike, unverified vendor, weekend date, and split billing."""
    headers, org_id = _register_org(client, "anom@alpha.example", "Anomaly Org")

    vendor = Vendor(
        organization_id=org_id,
        name="Unverified Parts Co",
        normalized_name="unverified parts co",
        is_verified=False,
    )
    db_session.add(vendor)
    db_session.flush()

    # 4 normal invoices of ~1000.00
    for i in range(4):
        db_session.add(
            Invoice(
                organization_id=org_id,
                vendor_id=vendor.id,
                invoice_number=f"NORM-{i}",
                invoice_date=date(2026, 11, 10 + i),
                total_amount=Decimal("1000.00"),
            )
        )

    # 2 extra invoices on the same weekend day (2026-12-06 = Sunday) to trigger split-billing check
    weekend_date = date(2026, 12, 6)
    for j in range(2):
        db_session.add(
            Invoice(
                organization_id=org_id,
                vendor_id=vendor.id,
                invoice_number=f"SPLIT-{j}",
                invoice_date=weekend_date,
                total_amount=Decimal("1100.00"),
            )
        )

    target_inv = Invoice(
        organization_id=org_id,
        vendor_id=vendor.id,
        invoice_number="OUTLIER-99",
        invoice_date=weekend_date,
        subtotal_amount=Decimal("80000.00"),
        total_tax_amount=Decimal("0.00"),
        total_amount=Decimal("80000.00"),  # exact round >= 25k, >= 50k no GSTIN, unverified, statistical spike
    )
    db_session.add(target_inv)
    db_session.commit()

    resp = client.post(
        f"/api/v1/invoices/{target_inv.id}/detect-anomalies", headers=headers
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["risk_score"] >= 0.50
    assert body["risk_level"] in ("high", "critical")
    assert body["requires_manual_review"] is True
    assert "fraud" not in body["explanation"].lower()
    flag_codes = {f["code"] for f in body["flags"]}
    assert "STATISTICAL_AMOUNT_OUTLIER" in flag_codes
    assert "HIGH_VALUE_MISSING_GSTIN" in flag_codes
    assert "UNVERIFIED_VENDOR_HIGH_VALUE" in flag_codes
    assert "WEEKEND_INVOICE_DATE" in flag_codes
    assert "SAME_DAY_MULTIPLE_INVOICES" in flag_codes

    fetched = client.get(
        f"/api/v1/invoices/{target_inv.id}/anomalies", headers=headers
    )
    assert fetched.status_code == 200
    assert fetched.json()["id"] == body["id"]


def test_remaining_standalone_agents_data_erp_and_reporting(
    client: TestClient, db_session: Session, test_settings: Settings, monkeypatch
) -> None:
    """Verify Agents 2 (Extraction), 7 (ERP Policy Guard), and 8 (Reporting) execute cleanly."""
    monkeypatch.setattr(OllamaClient, "is_available", lambda self: False)
    headers, org_id = _register_org(client, "other3@alpha.example", "Reporting Org")

    pdf = _build_pdf(["Invoice No: REP-1", "Vendor Name: DeskCo", "Grand Total: INR 500.00"])
    inv_id = client.post(
        "/api/v1/invoices/upload",
        headers=headers,
        files={"file": ("rep.pdf", pdf, "application/pdf")},
    ).json()["invoice"]["id"]

    # Agent 2: DataExtractionAgent fallback
    ext_agent = DataExtractionAgent(db_session, test_settings)
    ext_out, _ = ext_agent.execute(
        ExtractionAgentInput(
            invoice_id=inv_id,
            raw_text="Invoice No: REP-1\nVendor Name: DeskCo\nGrand Total: INR 500.00",
        ),
        organization_id=org_id,
        invoice_id=inv_id,
    )
    assert ext_out.structured_payload["invoice_number"] == "REP-1"

    # Agent 7: ERPIntegrationAgent blocks unapproved invoice
    erp_agent = ERPIntegrationAgent(db_session, test_settings)
    erp_out, _ = erp_agent.execute(
        ERPAgentInput(invoice_id=inv_id, organization_id=org_id, invoice_status="uploaded"),
        organization_id=org_id,
        invoice_id=inv_id,
    )
    assert erp_out.eligible_for_export is False
    assert erp_out.sync_status == "blocked_unapproved"

    # Agent 8: ReportingAgent computes real DB counts
    rep_agent = ReportingAgent(db_session, test_settings)
    rep_out, _ = rep_agent.execute(
        ReportingAgentInput(organization_id=org_id),
        organization_id=org_id,
    )
    assert rep_out.total_invoices == 1
    db_session.commit()
