"""
Central API v1 router aggregator.
"""

from fastapi import APIRouter

from app.api.v1.endpoints.admin import router as admin_router
from app.api.v1.endpoints.analytics import router as analytics_router
from app.api.v1.endpoints.approvals import router as approvals_router
from app.api.v1.endpoints.audit import router as audit_router
from app.api.v1.endpoints.auth import router as auth_router
from app.api.v1.endpoints.erp import router as erp_router
from app.api.v1.endpoints.health import router as health_router
from app.api.v1.endpoints.invoices import router as invoices_router
from app.api.v1.endpoints.jobs import router as jobs_router
from app.api.v1.endpoints.notifications import router as notifications_router
from app.api.v1.endpoints.organizations import router as organizations_router
from app.api.v1.endpoints.users import router as users_router
from app.api.v1.endpoints.vendors import router as vendors_router

api_v1_router = APIRouter()

# Phase 1 & 2 endpoints
api_v1_router.include_router(health_router)

# Phase 3 endpoints
api_v1_router.include_router(auth_router)
api_v1_router.include_router(users_router)
api_v1_router.include_router(organizations_router)

# Phase 4-9 endpoints
api_v1_router.include_router(vendors_router)
api_v1_router.include_router(invoices_router)

# Phase 10-12 endpoints
api_v1_router.include_router(approvals_router)
api_v1_router.include_router(notifications_router)
api_v1_router.include_router(erp_router)
api_v1_router.include_router(jobs_router)

# Phase 13 endpoints
api_v1_router.include_router(analytics_router)
api_v1_router.include_router(audit_router)
api_v1_router.include_router(admin_router)

# Future phases will register routers here:
# Phase 4-7: invoices_router
# Phase 10: approvals_router
# Phase 11: erp_router
# Phase 13: analytics_router, audit_router
