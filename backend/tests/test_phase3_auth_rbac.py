"""
Phase 3 Automated Tests:
Authentication, Argon2 password hashing, JWT access/refresh token rotation,
logout, change/forgot/reset password, RBAC permissions, user activation,
and strict multi-tenant organization data isolation.
"""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.api.dependencies import RequestContextMeta
from app.core.config import Settings
from app.core.security import hash_password
from app.db.base import utc_now
from app.db.models.system import AuditLog
from app.db.models.user import User
from app.db.seed import seed_roles_and_permissions
from app.repositories.user_repository import UserRepository
from app.services.auth_service import AuthService


def _register_org_admin(
    client: TestClient,
    *,
    email: str = "admin@alpha.example",
    full_name: str = "Alice Admin",
    password: str = "StrongPass123",
    org_name: str = "Alpha Finance Ltd",
    org_slug: str | None = None,
) -> dict:
    payload: dict = {
        "email": email,
        "full_name": full_name,
        "password": password,
        "organization_name": org_name,
    }
    if org_slug:
        payload["organization_slug"] = org_slug
    resp = client.post("/api/v1/auth/register", json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_register_login_profile_and_no_secret_leak(
    client: TestClient, db_session: Session
) -> None:
    """Registration creates org + org_admin, issues tokens, and never exposes password hashes."""
    reg_data = _register_org_admin(client)
    user = reg_data["user"]
    tokens = reg_data["tokens"]

    assert user["email"] == "admin@alpha.example"
    assert user["role_name"] == "organization_admin"
    assert user["organization"]["name"] == "Alpha Finance Ltd"
    assert "password_hash" not in user
    assert "refresh_token_jti" not in user
    assert tokens["token_type"] == "bearer"

    # Duplicate email must fail with 409
    dup_resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": "ADMIN@alpha.example",
            "full_name": "Duplicate",
            "password": "StrongPass123",
            "organization_name": "Another Org",
        },
    )
    assert dup_resp.status_code == 409

    # Login with valid credentials succeeds
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@alpha.example", "password": "StrongPass123"},
    )
    assert login_resp.status_code == 200
    access_token = login_resp.json()["tokens"]["access_token"]

    # Profile endpoint returns user & permissions
    me_resp = client.get("/api/v1/users/me", headers=_auth_header(access_token))
    assert me_resp.status_code == 200
    assert "users:manage" in me_resp.json()["permissions"]

    # Audit logs recorded registration & login
    actions = [row.action for row in db_session.query(AuditLog).all()]
    assert "auth.registered" in actions
    assert "auth.login" in actions


def test_weak_password_and_invalid_login_rejected(client: TestClient) -> None:
    """Weak passwords fail registration; wrong login password returns 401."""
    weak_resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": "weak@test.com",
            "full_name": "Weak User",
            "password": "weakpassword",
            "organization_name": "Weak Org",
        },
    )
    assert weak_resp.status_code == 400
    assert weak_resp.json()["error"]["code"] == "BAD_REQUEST"

    _register_org_admin(client)
    bad_login = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@alpha.example", "password": "WrongPassword99"},
    )
    assert bad_login.status_code == 401


def test_refresh_token_rotation_and_logout_revocation(client: TestClient) -> None:
    """Refresh rotates tokens (invalidating old refresh token); logout revokes active refresh."""
    reg_data = _register_org_admin(client)
    first_access = reg_data["tokens"]["access_token"]
    first_refresh = reg_data["tokens"]["refresh_token"]

    # Refresh tokens must NOT be accepted on Bearer access endpoints
    wrong_type_resp = client.get("/api/v1/users/me", headers=_auth_header(first_refresh))
    assert wrong_type_resp.status_code == 401

    # Rotate refresh token
    refresh_resp = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": first_refresh},
    )
    assert refresh_resp.status_code == 200
    second_refresh = refresh_resp.json()["refresh_token"]
    second_access = refresh_resp.json()["access_token"]
    assert second_refresh != first_refresh

    # Replaying old refresh token must fail
    replay_resp = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": first_refresh},
    )
    assert replay_resp.status_code == 401

    # Logout revokes active refresh token
    logout_resp = client.post("/api/v1/auth/logout", headers=_auth_header(second_access))
    assert logout_resp.status_code == 200

    after_logout_refresh = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": second_refresh},
    )
    assert after_logout_refresh.status_code == 401
    assert first_access != ""


def test_change_password_and_forgot_reset_workflow(
    client: TestClient, db_session: Session, test_settings: Settings
) -> None:
    """Tests authenticated password change and single-use forgot/reset password flow."""
    reg_data = _register_org_admin(client)
    access_token = reg_data["tokens"]["access_token"]
    refresh_token = reg_data["tokens"]["refresh_token"]

    # Wrong current password fails
    bad_change = client.post(
        "/api/v1/auth/change-password",
        headers=_auth_header(access_token),
        json={"current_password": "WrongCurrent1", "new_password": "NewStrongPassword1"},
    )
    assert bad_change.status_code == 401

    # Valid change succeeds and revokes refresh token
    ok_change = client.post(
        "/api/v1/auth/change-password",
        headers=_auth_header(access_token),
        json={"current_password": "StrongPass123", "new_password": "NewStrongPassword1"},
    )
    assert ok_change.status_code == 200

    assert (
        client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token}).status_code
        == 401
    )

    # HTTP forgot-password never exposes token or whether email exists
    forgot_http = client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "nonexistent@nowhere.example"},
    )
    assert forgot_http.status_code == 200
    assert "If an active account matches" in forgot_http.json()["message"]

    # Simulate out-of-band reset token delivery via AuthService
    raw_token = AuthService(db_session, test_settings).request_password_reset(
        "admin@alpha.example",
        meta=RequestContextMeta(ip_address="127.0.0.1", user_agent="pytest", request_id="t1"),
    )
    assert raw_token is not None

    # Complete reset via REST API
    reset_resp = client.post(
        "/api/v1/auth/reset-password",
        json={"token": raw_token, "new_password": "FinalResetPass99"},
    )
    assert reset_resp.status_code == 200

    # Reusing the same reset token must fail
    reuse_resp = client.post(
        "/api/v1/auth/reset-password",
        json={"token": raw_token, "new_password": "AnotherPass99"},
    )
    assert reuse_resp.status_code == 400

    # Expired reset token must fail
    expired_token = AuthService(db_session, test_settings).request_password_reset(
        "admin@alpha.example",
        meta=RequestContextMeta(ip_address="127.0.0.1", user_agent="pytest", request_id="t2"),
    )
    assert expired_token is not None
    user_obj = UserRepository(db_session).get_by_email("admin@alpha.example")
    assert user_obj is not None
    user_obj.password_reset_expires_at = utc_now() - timedelta(minutes=5)
    db_session.commit()

    expired_resp = client.post(
        "/api/v1/auth/reset-password",
        json={"token": expired_token, "new_password": "ExpiredFail99"},
    )
    assert expired_resp.status_code == 400

    # Login works with the reset password
    final_login = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@alpha.example", "password": "FinalResetPass99"},
    )
    assert final_login.status_code == 200


def test_rbac_user_management_and_activation_lifecycle(client: TestClient) -> None:
    """Tests Org Admin creating employees, RBAC blocking unauthorized actions, and deactivation."""
    reg_data = _register_org_admin(client)
    admin_token = reg_data["tokens"]["access_token"]
    admin_id = reg_data["user"]["id"]

    # Org Admin creates an employee inside the same org
    create_emp = client.post(
        "/api/v1/users",
        headers=_auth_header(admin_token),
        json={
            "email": "emp@alpha.example",
            "full_name": "Bob Employee",
            "password": "EmpPassword123",
            "role_name": "employee",
        },
    )
    assert create_emp.status_code == 201
    emp_id = create_emp.json()["id"]

    # Org Admin CANNOT assign super_admin role
    esc_resp = client.post(
        "/api/v1/users",
        headers=_auth_header(admin_token),
        json={
            "email": "hacker@alpha.example",
            "full_name": "Escalation Attempt",
            "password": "EmpPassword123",
            "role_name": "super_admin",
        },
    )
    assert esc_resp.status_code == 403

    # Employee logs in and can view/update own profile, but CANNOT list/create users
    emp_login = client.post(
        "/api/v1/auth/login",
        json={"email": "emp@alpha.example", "password": "EmpPassword123"},
    )
    assert emp_login.status_code == 200
    emp_token = emp_login.json()["tokens"]["access_token"]

    assert client.get("/api/v1/users/me", headers=_auth_header(emp_token)).status_code == 200
    assert (
        client.patch(
            "/api/v1/users/me",
            headers=_auth_header(emp_token),
            json={"full_name": "Bob Updated"},
        ).json()["full_name"]
        == "Bob Updated"
    )
    assert client.get("/api/v1/users", headers=_auth_header(emp_token)).status_code == 403
    assert client.get("/api/v1/organizations", headers=_auth_header(emp_token)).status_code == 403

    # Admin cannot deactivate themselves
    self_deact = client.post(
        f"/api/v1/users/{admin_id}/deactivate",
        headers=_auth_header(admin_token),
    )
    assert self_deact.status_code == 400

    # Admin deactivates employee -> employee token & login immediately blocked
    deact_resp = client.post(
        f"/api/v1/users/{emp_id}/deactivate",
        headers=_auth_header(admin_token),
    )
    assert deact_resp.status_code == 200
    assert deact_resp.json()["is_active"] is False

    assert client.get("/api/v1/users/me", headers=_auth_header(emp_token)).status_code == 403
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email": "emp@alpha.example", "password": "EmpPassword123"},
        ).status_code
        == 403
    )

    # Admin reactivates employee -> login works again
    act_resp = client.post(
        f"/api/v1/users/{emp_id}/activate",
        headers=_auth_header(admin_token),
    )
    assert act_resp.status_code == 200
    assert act_resp.json()["is_active"] is True


def test_organization_isolation_and_super_admin_controls(
    client: TestClient, db_session: Session
) -> None:
    """Enforces strict isolation between Org A and Org B, plus Super Admin management."""
    org_a = _register_org_admin(
        client, email="admin@orga.example", org_name="Org Alpha", org_slug="org-alpha"
    )
    org_b = _register_org_admin(
        client, email="admin@orgb.example", org_name="Org Beta", org_slug="org-beta"
    )

    token_a = org_a["tokens"]["access_token"]
    org_a_id = org_a["user"]["organization_id"]
    org_b_id = org_b["user"]["organization_id"]
    user_b_id = org_b["user"]["id"]

    # Org A admin cannot list Org B users, view User B, modify User B, or update Org B
    assert (
        client.get(
            f"/api/v1/users?organization_id={org_b_id}", headers=_auth_header(token_a)
        ).status_code
        == 403
    )
    assert (
        client.get(f"/api/v1/users/{user_b_id}", headers=_auth_header(token_a)).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/v1/users/{user_b_id}",
            headers=_auth_header(token_a),
            json={"full_name": "Tampered"},
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/v1/organizations/{org_b_id}",
            headers=_auth_header(token_a),
            json={"name": "Hijacked Org"},
        ).status_code
        == 403
    )

    # Org A admin CAN update their own org profile, but CANNOT change `is_active`
    own_update = client.patch(
        f"/api/v1/organizations/{org_a_id}",
        headers=_auth_header(token_a),
        json={"phone": "+91-9876543210"},
    )
    assert own_update.status_code == 200
    assert own_update.json()["phone"] == "+91-9876543210"

    assert (
        client.patch(
            f"/api/v1/organizations/{org_a_id}",
            headers=_auth_header(token_a),
            json={"is_active": False},
        ).status_code
        == 403
    )

    # Create a Super Admin directly in DB to verify cross-org administration
    seed_roles_and_permissions(db_session)
    super_role = UserRepository(db_session).get_role_by_name("super_admin")
    assert super_role is not None
    super_admin = User(
        organization_id=None,
        role_id=super_role.id,
        email="superadmin@invmind.example",
        full_name="Platform Super Admin",
        password_hash=hash_password("SuperAdminPass123"),
        is_active=True,
        is_verified=True,
    )
    db_session.add(super_admin)
    db_session.commit()

    sa_login = client.post(
        "/api/v1/auth/login",
        json={"email": "superadmin@invmind.example", "password": "SuperAdminPass123"},
    )
    assert sa_login.status_code == 200
    sa_token = sa_login.json()["tokens"]["access_token"]

    # Super Admin can list all organizations and deactivate Org A
    orgs_resp = client.get("/api/v1/organizations", headers=_auth_header(sa_token))
    assert orgs_resp.status_code == 200
    assert orgs_resp.json()["total"] == 2

    deact_org = client.patch(
        f"/api/v1/organizations/{org_a_id}",
        headers=_auth_header(sa_token),
        json={"is_active": False},
    )
    assert deact_org.status_code == 200
    assert deact_org.json()["is_active"] is False

    # Once Org A is deactivated, Org A's admin is immediately blocked from API access
    assert client.get("/api/v1/users/me", headers=_auth_header(token_a)).status_code == 403


def test_production_settings_reject_weak_jwt_secret() -> None:
    """Production environment must refuse to start with empty or placeholder JWT secrets."""
    with pytest.raises(ValidationError):
        Settings(APP_ENV="production", JWT_SECRET_KEY="CHANGE_ME_too_weak")
