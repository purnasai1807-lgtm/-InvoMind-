"""
Phases 13, 14 & 15 Automated Tests:
- Real-time Analytics endpoints (overview, invoice breakdown, processing performance)
- Audit Logs querying, filtering, and multi-tenant isolation
- Admin role catalog & Super Admin platform overview
- Security hardening (rate limiting 429, security headers, sensitive data redaction)
- Full End-to-End business journey using synthetic sample invoices in `backend/samples/`
"""

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.agents.llm_client import OllamaClient
from app.core.config import BASE_DIR, Settings
from app.core.logging import redact_sensitive_data
from app.core.security import hash_password
from app.db.base import Base
from app.db.models.user import User
from app.db.seed import seed_roles_and_permissions
from app.main import create_application
from app.repositories.user_repository import UserRepository


def _register(client: TestClient, email: str, org_name: str) -> tuple[dict[str, str], int]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "E2E Admin",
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


def test_end_to_end_synthetic_invoices_analytics_and_audit(
    client: TestClient, monkeypatch
) -> None:
    """
    Full E2E flow with real synthetic PDFs from `backend/samples/`:
    Register -> Upload valid & invalid samples -> Run Agent Pipeline ->
    Confirm invalid sample blocked from approval -> Approve valid sample ->
    Export to Mock ERP -> Verify Analytics & Audit Logs match exact DB state.
    """
    monkeypatch.setattr(OllamaClient, "is_available", lambda self: False)

    samples_dir = BASE_DIR / "samples"
    valid_pdf = samples_dir / "sample_valid_invoice.pdf"
    invalid_pdf = samples_dir / "sample_invalid_math_invoice.pdf"
    assert valid_pdf.exists() and invalid_pdf.exists()

    headers_a, org_a_id = _register(client, "e2e_a@alpha.example", "E2E Alpha Corp")
    headers_b, org_b_id = _register(client, "e2e_b@beta.example", "E2E Beta Corp")

    # 1. Upload both synthetic invoices
    up_valid = client.post(
        "/api/v1/invoices/upload",
        headers=headers_a,
        files={"file": (valid_pdf.name, valid_pdf.read_bytes(), "application/pdf")},
    )
    up_invalid = client.post(
        "/api/v1/invoices/upload",
        headers=headers_a,
        files={"file": (invalid_pdf.name, invalid_pdf.read_bytes(), "application/pdf")},
    )
    assert up_valid.status_code == 201
    assert up_invalid.status_code == 201
    valid_id = up_valid.json()["invoice"]["id"]
    invalid_id = up_invalid.json()["invoice"]["id"]

    # 2. Run agentic pipeline on both
    pipe_valid = client.post(
        f"/api/v1/invoices/{valid_id}/run-pipeline", headers=headers_a
    )
    pipe_invalid = client.post(
        f"/api/v1/invoices/{invalid_id}/run-pipeline", headers=headers_a
    )
    assert pipe_valid.status_code == 200
    assert pipe_invalid.status_code == 200
    assert pipe_valid.json()["validation"]["validation_status"] == "passed"
    assert pipe_invalid.json()["validation"]["validation_status"] == "failed"

    # 3. Invalid synthetic invoice cannot be approved
    assert (
        client.post(
            f"/api/v1/approvals/{invalid_id}/approve",
            headers=headers_a,
            json={"comment": "Should fail"},
        ).status_code
        == 400
    )

    # 4. Approve valid synthetic invoice and export to Mock ERP
    assert (
        client.post(
            f"/api/v1/approvals/{valid_id}/approve",
            headers=headers_a,
            json={"comment": "All checks passed"},
        ).status_code
        == 200
    )
    export_resp = client.post(f"/api/v1/erp/export/{valid_id}", headers=headers_a)
    assert export_resp.status_code == 200
    assert export_resp.json()["sync_status"] == "synced"

    # 5. Verify Analytics reflect exact real numbers
    overview = client.get("/api/v1/analytics/overview", headers=headers_a)
    assert overview.status_code == 200
    ov_data = overview.json()
    assert ov_data["total_invoices"] == 2
    assert ov_data["erp_synced_count"] == 1
    assert ov_data["total_amount"] == "21799.00"  # 11800.00 + 9999.00
    assert ov_data["approved_amount"] == "11800.00"

    breakdown = client.get("/api/v1/analytics/invoices", headers=headers_a)
    assert breakdown.status_code == 200
    assert breakdown.json()["by_source_channel"]["manual_upload"] == 2
    assert len(breakdown.json()["top_vendors"]) >= 2

    perf = client.get("/api/v1/analytics/processing-performance", headers=headers_a)
    assert perf.status_code == 200
    perf_data = perf.json()
    assert perf_data["validation_passed_count"] == 1
    assert perf_data["validation_failed_count"] == 1
    assert perf_data["erp_sync_succeeded"] == 1
    assert len(perf_data["top_validation_errors"]) >= 1
    assert len(perf_data["agent_performance"]) >= 5

    # Org B cannot query Org A's analytics or audit logs
    assert (
        client.get(
            f"/api/v1/analytics/overview?organization_id={org_a_id}", headers=headers_b
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/v1/audit-logs?organization_id={org_a_id}", headers=headers_b
        ).status_code
        == 403
    )
    assert org_b_id != org_a_id

    # 6. Audit logs endpoint records full trail with action filtering
    audit_resp = client.get(
        "/api/v1/audit-logs?action=erp.export_succeeded", headers=headers_a
    )
    assert audit_resp.status_code == 200
    assert audit_resp.json()["total"] == 1


def test_admin_endpoints_and_rbac_enforcement(
    client: TestClient, db_session: Session
) -> None:
    """Role catalog works for authenticated users; platform overview requires super_admin."""
    headers_a, _ = _register(client, "adm_test@alpha.example", "Admin Test Org")

    roles_resp = client.get("/api/v1/admin/roles", headers=headers_a)
    assert roles_resp.status_code == 200
    assert len(roles_resp.json()) == 6

    # Non-super-admin blocked from platform overview
    assert client.get("/api/v1/admin/overview", headers=headers_a).status_code == 403

    # Create Super Admin and verify platform overview
    seed_roles_and_permissions(db_session)
    sa_role = UserRepository(db_session).get_role_by_name("super_admin")
    assert sa_role is not None
    db_session.add(
        User(
            organization_id=None,
            role_id=sa_role.id,
            email="platform_sa@invmind.example",
            full_name="Platform Super Admin",
            password_hash=hash_password("SuperAdminPass123"),
            is_active=True,
            is_verified=True,
        )
    )
    db_session.commit()

    sa_token = client.post(
        "/api/v1/auth/login",
        json={"email": "platform_sa@invmind.example", "password": "SuperAdminPass123"},
    ).json()["tokens"]["access_token"]

    plat_resp = client.get(
        "/api/v1/admin/overview", headers={"Authorization": f"Bearer {sa_token}"}
    )
    assert plat_resp.status_code == 200
    assert plat_resp.json()["total_organizations"] == 1
    assert plat_resp.json()["total_users"] == 2


def test_security_headers_rate_limiting_and_redaction(tmp_path: Path) -> None:
    """Verifies Phase 14 rate limiting (429), security headers, and sensitive key redaction."""
    db_file = (tmp_path / "ratelimit.db").as_posix()
    strict_settings = Settings(
        APP_ENV="development",
        LOG_LEVEL="WARNING",
        UPLOAD_DIR=str(tmp_path / "uploads"),
        DATABASE_URL=f"sqlite:///{db_file}",
        JWT_SECRET_KEY="test-only-jwt-secret-key-for-rate-limit-tests",
        RATE_LIMIT_PER_MINUTE=10,
    )
    app = create_application(settings=strict_settings)
    Base.metadata.create_all(bind=app.state.db_engine)

    with TestClient(app) as rl_client:
        # First 10 requests succeed and carry security & rate-limit headers
        for _ in range(10):
            r = rl_client.get("/api/v1/system/info")
            assert r.status_code == 200
            assert r.headers["X-Content-Type-Options"] == "nosniff"
            assert r.headers["X-Frame-Options"] == "DENY"
            assert "X-RateLimit-Remaining" in r.headers

        # 11th request exceeds limit of 10/minute -> 429 Too Many Requests
        blocked = rl_client.get("/api/v1/system/info")
        assert blocked.status_code == 429
        assert blocked.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
        assert "Retry-After" in blocked.headers

    # Sensitive data redaction helper check
    sanitized = redact_sensitive_data(
        {
            "email": "user@example.com",
            "password": "MySecretPassword1!",
            "nested": {"access_token": "jwt.secret.token", "amount": "100.00"},
        }
    )
    assert sanitized["email"] == "user@example.com"
    assert sanitized["password"] == "***REDACTED***"
    assert sanitized["nested"]["access_token"] == "***REDACTED***"
    assert sanitized["nested"]["amount"] == "100.00"
