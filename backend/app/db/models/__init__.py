"""
Central model registry.

Why importing every model here is critical:
- Alembic reads `Base.metadata` when generating migrations.
- Importing all ORM models in this file guarantees SQLAlchemy registers every
  table and foreign key relationship as soon as `app.db.models` is imported.
"""

from app.db.models.analysis import (
    AgentExecution,
    AnomalyResult,
    DuplicateRecord,
    ValidationResult,
)
from app.db.models.erp import ERPIntegration, ERPSyncLog
from app.db.models.invoice import (
    ExtractedInvoiceData,
    Invoice,
    InvoiceDocument,
    InvoiceItem,
)
from app.db.models.organization import Organization
from app.db.models.rbac import Permission, Role, RolePermission
from app.db.models.system import AuditLog, BackgroundJob, Notification
from app.db.models.user import User
from app.db.models.vendor import Vendor
from app.db.models.workflow import ApprovalHistory, ApprovalWorkflow

__all__ = [
    "Organization",
    "Role",
    "Permission",
    "RolePermission",
    "User",
    "Vendor",
    "Invoice",
    "InvoiceItem",
    "InvoiceDocument",
    "ExtractedInvoiceData",
    "ValidationResult",
    "DuplicateRecord",
    "AnomalyResult",
    "AgentExecution",
    "ApprovalWorkflow",
    "ApprovalHistory",
    "ERPIntegration",
    "ERPSyncLog",
    "Notification",
    "AuditLog",
    "BackgroundJob",
]
