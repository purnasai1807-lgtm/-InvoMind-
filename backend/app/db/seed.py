"""
Idempotent seed helper for system RBAC roles and permissions.

Why this file exists:
- Every InvoMind deployment needs the 6 standard roles defined in the system
  architecture (`super_admin`, `organization_admin`, `finance_manager`,
  `accountant`, `invoice_reviewer`, `employee`) and their permissions.
- Being *idempotent* means you can run `seed_roles_and_permissions(db)` once or
  ten times without creating duplicate rows or crashing.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.rbac import Permission, Role

DEFAULT_PERMISSIONS: list[tuple[str, str, str]] = [
    # (code, module, description)
    ("organizations:manage", "organizations", "Create, update, and deactivate organizations"),
    ("users:read", "users", "View users within the organization"),
    ("users:manage", "users", "Create, update, activate, or deactivate users"),
    ("invoices:upload", "invoices", "Upload single or bulk invoices"),
    ("invoices:read", "invoices", "View invoices and extracted invoice data"),
    ("invoices:process", "invoices", "Trigger OCR, validation, duplicate, and agent pipelines"),
    ("invoices:delete", "invoices", "Delete draft or rejected invoices"),
    ("approvals:review", "approvals", "View pending approvals and request corrections"),
    ("approvals:decide", "approvals", "Approve or reject invoices"),
    ("erp:configure", "erp", "Configure ERP connection profiles"),
    ("erp:export", "erp", "Export approved invoices to ERP systems"),
    ("analytics:read", "analytics", "View invoice and processing analytics"),
    ("audit:read", "audit", "View organization audit logs"),
]

DEFAULT_ROLES: list[tuple[str, str, str, list[str]]] = [
    (
        "super_admin",
        "Super Admin",
        "Platform administrator with cross-organization system management access.",
        [code for code, _, _ in DEFAULT_PERMISSIONS],
    ),
    (
        "organization_admin",
        "Organization Admin",
        "Manages users, roles, ERP settings, and invoices within their organization.",
        [
            "users:read",
            "users:manage",
            "invoices:upload",
            "invoices:read",
            "invoices:process",
            "invoices:delete",
            "approvals:review",
            "approvals:decide",
            "erp:configure",
            "erp:export",
            "analytics:read",
            "audit:read",
        ],
    ),
    (
        "finance_manager",
        "Finance Manager",
        "Oversees approvals, high-risk reviews, ERP exports, and financial analytics.",
        [
            "users:read",
            "invoices:upload",
            "invoices:read",
            "invoices:process",
            "approvals:review",
            "approvals:decide",
            "erp:export",
            "analytics:read",
            "audit:read",
        ],
    ),
    (
        "accountant",
        "Accountant",
        "Processes invoices, validates tax/calculations, and prepares ERP exports.",
        [
            "invoices:upload",
            "invoices:read",
            "invoices:process",
            "approvals:review",
            "erp:export",
            "analytics:read",
        ],
    ),
    (
        "invoice_reviewer",
        "Invoice Reviewer",
        "Reviews flagged invoices and submits approval or correction decisions.",
        [
            "invoices:read",
            "approvals:review",
            "approvals:decide",
        ],
    ),
    (
        "employee",
        "Employee / Invoice Submitter",
        "Submits invoices and tracks processing status for their submissions.",
        [
            "invoices:upload",
            "invoices:read",
        ],
    ),
]


def seed_roles_and_permissions(db: Session) -> dict[str, int]:
    """
    Insert missing system permissions and roles, returning counts of inserted rows.
    """
    existing_perms = {
        perm.code: perm
        for perm in db.scalars(select(Permission)).all()
    }
    perms_created = 0
    for code, module, description in DEFAULT_PERMISSIONS:
        if code not in existing_perms:
            perm = Permission(code=code, module=module, description=description)
            db.add(perm)
            existing_perms[code] = perm
            perms_created += 1

    db.flush()

    existing_roles = {
        role.name: role
        for role in db.scalars(select(Role)).all()
    }
    roles_created = 0
    for name, display_name, description, perm_codes in DEFAULT_ROLES:
        role = existing_roles.get(name)
        if role is None:
            role = Role(
                name=name,
                display_name=display_name,
                description=description,
                is_system=True,
            )
            db.add(role)
            existing_roles[name] = role
            roles_created += 1
        role.permissions = [existing_perms[code] for code in perm_codes]

    db.commit()
    return {"permissions_created": perms_created, "roles_created": roles_created}
