"""
Phase 2 Automated Tests: SQLAlchemy ORM models, relationships, constraints,
tenant isolation, Alembic migrations, RBAC seeding, and DB health checks.
"""

from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import BASE_DIR, Settings
from app.db.models import (
    AgentExecution,
    AnomalyResult,
    ApprovalHistory,
    ApprovalWorkflow,
    AuditLog,
    DuplicateRecord,
    ERPIntegration,
    ERPSyncLog,
    ExtractedInvoiceData,
    Invoice,
    InvoiceDocument,
    InvoiceItem,
    Notification,
    Organization,
    Permission,
    Role,
    User,
    ValidationResult,
    Vendor,
)
from app.db.seed import seed_roles_and_permissions
from app.db.session import build_engine
from app.repositories.base import TenantRepository

REQUIRED_TABLES = {
    "users",
    "organizations",
    "roles",
    "permissions",
    "role_permissions",
    "vendors",
    "invoices",
    "invoice_items",
    "invoice_documents",
    "extracted_invoice_data",
    "validation_results",
    "duplicate_records",
    "anomaly_results",
    "agent_executions",
    "approval_workflows",
    "approval_history",
    "erp_integrations",
    "erp_sync_logs",
    "notifications",
    "audit_logs",
    "background_jobs",
}


def test_all_required_tables_created(test_app: FastAPI) -> None:
    """All 19 required domain tables plus role_permissions must exist in the schema."""
    table_names = set(inspect(test_app.state.db_engine).get_table_names())
    missing = REQUIRED_TABLES - table_names
    assert not missing, f"Missing tables: {missing}"


def test_alembic_upgrade_and_downgrade_cycle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Alembic migrations should cleanly upgrade from empty DB and downgrade back."""
    migration_db = tmp_path / "alembic_test.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{migration_db.as_posix()}")

    # Clear cached settings so `migrations/env.py` picks up the temporary test DB URL.
    from app.core.config import get_settings

    get_settings.cache_clear()
    try:
        alembic_cfg = Config(str(BASE_DIR / "alembic.ini"))
        alembic_cfg.set_main_option("script_location", str(BASE_DIR / "migrations"))

        command.upgrade(alembic_cfg, "head")

        check_engine = build_engine(f"sqlite:///{migration_db.as_posix()}")
        try:
            upgraded_tables = set(inspect(check_engine).get_table_names())
            assert REQUIRED_TABLES.issubset(upgraded_tables)
            assert "alembic_version" in upgraded_tables
        finally:
            check_engine.dispose()

        command.downgrade(alembic_cfg, "base")

        check_engine_after = build_engine(f"sqlite:///{migration_db.as_posix()}")
        try:
            remaining_tables = set(inspect(check_engine_after).get_table_names())
            assert REQUIRED_TABLES.isdisjoint(remaining_tables)
        finally:
            check_engine_after.dispose()
    finally:
        get_settings.cache_clear()


def test_seed_roles_and_permissions_is_idempotent(db_session: Session) -> None:
    """Running RBAC seed twice must create 6 roles and 13 permissions once without duplicating."""
    first = seed_roles_and_permissions(db_session)
    assert first["roles_created"] == 6
    assert first["permissions_created"] == 13

    second = seed_roles_and_permissions(db_session)
    assert second["roles_created"] == 0
    assert second["permissions_created"] == 0

    roles = db_session.query(Role).all()
    perms = db_session.query(Permission).all()
    assert len(roles) == 6
    assert len(perms) == 13


def test_full_invoice_lifecycle_relationships_and_cascade(db_session: Session) -> None:
    """Create linked records across all core invoice tables and verify Decimal precision & cascade."""
    seed_roles_and_permissions(db_session)
    reviewer_role = db_session.query(Role).filter_by(name="invoice_reviewer").one()

    org = Organization(name="Acme Labs Pvt Ltd", slug="acme-labs", gstin="27AAACA1234A1Z5")
    db_session.add(org)
    db_session.flush()

    user = User(
        organization_id=org.id,
        role_id=reviewer_role.id,
        email="reviewer@acmelabs.example",
        full_name="Aarav Sharma",
        password_hash="hashed_placeholder_phase2_only",
    )
    vendor = Vendor(
        organization_id=org.id,
        name="CloudTech Supplies",
        normalized_name="cloudtech supplies",
        gstin="29AABCU9603R1ZM",
    )
    db_session.add_all([user, vendor])
    db_session.flush()

    invoice = Invoice(
        organization_id=org.id,
        vendor_id=vendor.id,
        uploaded_by_user_id=user.id,
        invoice_number="INV-2026-001",
        purchase_order_number="PO-445",
        invoice_date=date(2026, 12, 1),
        due_date=date(2026, 12, 31),
        currency="INR",
        subtotal_amount=Decimal("1000.00"),
        cgst_amount=Decimal("90.00"),
        sgst_amount=Decimal("90.00"),
        igst_amount=Decimal("0.00"),
        total_tax_amount=Decimal("180.00"),
        total_amount=Decimal("1180.00"),
        status="pending_review",
    )
    db_session.add(invoice)
    db_session.flush()

    item = InvoiceItem(
        organization_id=org.id,
        invoice_id=invoice.id,
        line_number=1,
        description="Annual Cloud Hosting",
        quantity=Decimal("1.000"),
        unit_price=Decimal("1000.00"),
        tax_percentage=Decimal("18.00"),
        cgst_amount=Decimal("90.00"),
        sgst_amount=Decimal("90.00"),
        igst_amount=Decimal("0.00"),
        line_total=Decimal("1180.00"),
    )
    doc = InvoiceDocument(
        organization_id=org.id,
        invoice_id=invoice.id,
        uploaded_by_user_id=user.id,
        original_filename="inv_001.pdf",
        stored_filename="uuid_inv_001.pdf",
        storage_path="uploads/1/uuid_inv_001.pdf",
        mime_type="application/pdf",
        file_extension=".pdf",
        file_size_bytes=42100,
        file_sha256="a" * 64,
    )
    extracted = ExtractedInvoiceData(
        organization_id=org.id,
        invoice_id=invoice.id,
        document_id=doc.id,
        extraction_method="pymupdf_text",
        structured_payload={"invoice_number": "INV-2026-001", "total_amount": "1180.00"},
        confidence_score=0.95,
    )
    validation = ValidationResult(
        organization_id=org.id,
        invoice_id=invoice.id,
        validation_status="passed",
        errors=[],
        warnings=[],
        checks_executed=["required_fields", "gst_math"],
        confidence_score=0.95,
        requires_manual_review=False,
    )
    dup = DuplicateRecord(
        organization_id=org.id,
        invoice_id=invoice.id,
        matched_invoice_id=None,
        status="no_duplicate",
        duplicate_probability=0.0,
        match_reasons=[],
    )
    anomaly = AnomalyResult(
        organization_id=org.id,
        invoice_id=invoice.id,
        risk_score=0.1,
        risk_level="low",
        requires_manual_review=False,
        flags=[],
    )
    agent_run = AgentExecution(
        organization_id=org.id,
        invoice_id=invoice.id,
        agent_name="ValidationAgent",
        execution_status="completed",
        model_used="rule_based_fallback",
        used_fallback=True,
        started_at=datetime.now(timezone.utc),
        completed_at=datetime.now(timezone.utc),
    )
    workflow = ApprovalWorkflow(
        organization_id=org.id,
        invoice_id=invoice.id,
        assigned_reviewer_id=user.id,
        status="pending",
        required_role="invoice_reviewer",
    )
    erp_cfg = ERPIntegration(
        organization_id=org.id,
        name="Mock ERP",
        adapter_type="mock_erp",
    )
    db_session.add_all(
        [item, doc, extracted, validation, dup, anomaly, agent_run, workflow, erp_cfg]
    )
    db_session.flush()

    history = ApprovalHistory(
        organization_id=org.id,
        workflow_id=workflow.id,
        invoice_id=invoice.id,
        actor_user_id=user.id,
        action="assigned",
        previous_status=None,
        new_status="pending",
        comment="Routed to reviewer",
    )
    sync_log = ERPSyncLog(
        organization_id=org.id,
        invoice_id=invoice.id,
        integration_id=erp_cfg.id,
        sync_status="pending",
    )
    notif = Notification(
        organization_id=org.id,
        user_id=user.id,
        invoice_id=invoice.id,
        notification_type="approval_assigned",
        title="New invoice to review",
        message="Invoice INV-2026-001 requires review.",
    )
    audit = AuditLog(
        organization_id=org.id,
        user_id=user.id,
        action="invoice.created",
        resource_type="invoice",
        resource_id=str(invoice.id),
    )
    db_session.add_all([history, sync_log, notif, audit])
    db_session.commit()

    db_session.refresh(invoice)
    assert invoice.total_amount == Decimal("1180.00")
    assert len(invoice.items) == 1
    assert len(invoice.documents) == 1
    assert invoice.approval_workflow is not None

    # Deleting the invoice must cascade-delete child line items & validation results
    invoice_id = invoice.id
    db_session.delete(invoice)
    db_session.commit()

    assert db_session.query(InvoiceItem).filter_by(invoice_id=invoice_id).count() == 0
    assert db_session.query(ValidationResult).filter_by(invoice_id=invoice_id).count() == 0


def test_foreign_key_and_unique_constraints_enforced(db_session: Session) -> None:
    """Invalid foreign keys and duplicate unique columns must be rejected by the DB."""
    # 1. Invalid foreign key must raise IntegrityError (proving SQLite PRAGMA foreign_keys=ON)
    bad_invoice = Invoice(
        organization_id=999999,
        invoice_number="INV-ORPHAN",
    )
    db_session.add(bad_invoice)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()

    # 2. Duplicate organization slug must raise IntegrityError
    org1 = Organization(name="Org One", slug="shared-slug")
    org2 = Organization(name="Org Two", slug="shared-slug")
    db_session.add(org1)
    db_session.flush()
    db_session.add(org2)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_tenant_repository_enforces_organization_isolation(db_session: Session) -> None:
    """TenantRepository must prevent Org B from accessing Org A's invoices."""
    org_a = Organization(name="Alpha Corp", slug="alpha-corp")
    org_b = Organization(name="Beta Corp", slug="beta-corp")
    db_session.add_all([org_a, org_b])
    db_session.flush()

    inv_a = Invoice(organization_id=org_a.id, invoice_number="ALPHA-100")
    db_session.add(inv_a)
    db_session.commit()

    repo = TenantRepository(db_session, Invoice)
    assert repo.get_by_id_for_org(inv_a.id, org_a.id) is not None
    assert repo.get_by_id_for_org(inv_a.id, org_b.id) is None
    assert repo.list_for_org(org_a.id) == [inv_a]
    assert repo.list_for_org(org_b.id) == []


def test_health_endpoint_detects_database_failure_honestly(
    client: TestClient, test_app: FastAPI, test_settings: Settings
) -> None:
    """Proves `/api/v1/health` runs a real DB query and reports degraded if DB engine fails."""
    ok_resp = client.get("/api/v1/health")
    assert ok_resp.status_code == 200
    assert "21 table(s)" in ok_resp.json()["checks"]["database"]["detail"]

    # Point app.state.db_engine at a nonexistent directory path so connection fails cleanly
    broken_engine = build_engine("sqlite:///Z:/nonexistent_drive_path/cannot_open.db")
    original_engine = test_app.state.db_engine
    test_app.state.db_engine = broken_engine
    try:
        err_resp = client.get("/api/v1/health")
        assert err_resp.status_code == 200
        body = err_resp.json()
        assert body["status"] == "degraded"
        assert body["checks"]["database"]["status"] == "error"
    finally:
        broken_engine.dispose()
        test_app.state.db_engine = original_engine
