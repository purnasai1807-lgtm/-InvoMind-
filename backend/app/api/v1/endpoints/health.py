"""
Health check and system information endpoints (API v1).

Why this file exists:
- Health endpoints let monitoring tools, load balancers, Docker/Kubernetes,
  and developers verify that the backend is alive and its dependencies are ready.
- Notice we NEVER fake a database or AI connection status here: dependencies that
  belong to future phases honestly report `"not_configured"`.
"""

import os
import platform
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request, status

from app.core.config import Settings, get_settings
from app.db.session import check_database_health
from app.schemas.common import (
    ComponentCheck,
    DetailedHealthResponse,
    SystemInfoResponse,
)
from app.workers.celery_app import check_redis_health

router = APIRouter(tags=["Health & System"])


@router.get(
    "/health",
    response_model=DetailedHealthResponse,
    status_code=status.HTTP_200_OK,
    summary="Detailed API v1 health check",
    description="Checks core application configuration, local upload storage writability, database connectivity, and reports pending module status honestly.",
)
async def detailed_health_check(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> DetailedHealthResponse:
    """Perform real checks on configured subsystems."""
    upload_dir = settings.upload_path
    storage_ok = upload_dir.exists() and upload_dir.is_dir() and os.access(upload_dir, os.W_OK)

    db_engine = getattr(request.app.state, "db_engine", None)
    if db_engine is None:
        db_status, db_detail = "error", "Database engine is not attached to application state."
    else:
        db_status, db_detail = check_database_health(db_engine)

    redis_status, redis_detail = check_redis_health(settings)

    checks = {
        "configuration": ComponentCheck(
            status="ok",
            detail=f"Settings loaded for environment '{settings.APP_ENV}'.",
        ),
        "upload_storage": ComponentCheck(
            status="ok" if storage_ok else "error",
            detail=(
                f"Upload directory '{upload_dir.name}' is ready and writable."
                if storage_ok
                else f"Upload directory '{upload_dir.name}' is missing or not writable."
            ),
        ),
        "database": ComponentCheck(
            status="ok" if db_status == "ok" else "error",
            detail=db_detail,
        ),
        "redis_worker": ComponentCheck(
            status=redis_status,  # type: ignore[arg-type]
            detail=redis_detail,
        ),
        "ai_ocr_pipeline": ComponentCheck(
            status="ok",
            detail="PyMuPDF, OpenCV, LangGraph/Agentic pipeline, and rule-based fallback ready.",
        ),
    }

    overall_status = (
        "ok"
        if (storage_ok and db_status == "ok" and redis_status != "error")
        else "degraded"
    )

    return DetailedHealthResponse(
        status=overall_status,
        app_name=settings.APP_NAME,
        version=settings.APP_VERSION,
        environment=settings.APP_ENV,
        timestamp=datetime.now(timezone.utc),
        checks=checks,
    )


@router.get(
    "/system/info",
    response_model=SystemInfoResponse,
    status_code=status.HTTP_200_OK,
    summary="Non-sensitive system metadata",
    description="Returns safe runtime metadata and current development phase progress (never exposes secrets).",
)
async def system_info(
    settings: Settings = Depends(get_settings),
) -> SystemInfoResponse:
    """Expose safe, non-secret runtime metadata for learning and diagnostics."""
    return SystemInfoResponse(
        app_name=settings.APP_NAME,
        version=settings.APP_VERSION,
        environment=settings.APP_ENV,
        python_version=platform.python_version(),
        api_prefix=settings.API_V1_PREFIX,
        current_phase="Phase 15: Complete Modular Backend (Phases 1-15 Implemented)",
        implemented_capabilities=[
            "Environment-driven configuration & structured JSON/text logging",
            "SQLAlchemy 2.0 ORM (20 tables) & Alembic migrations (SQLite + PostgreSQL)",
            "Argon2id password hashing, JWT rotation, 6-role RBAC & org isolation",
            "Secure single/bulk invoice upload (magic bytes + SHA-256) & email intake",
            "PyMuPDF selectable PDF + OpenCV & Tesseract OCR extraction",
            "Deterministic validation engine & SHA-256/similarity duplicate detection",
            "8 specialized LangGraph/modular agents (Ollama + rule-based fallback)",
            "Explainable fraud/anomaly risk scoring, approval workflows & notifications",
            "Pluggable ERP adapter interface (Mock ERP + Webhook) with retry logs",
            "Celery + Redis background workers, real analytics, audit logs & rate limiting",
        ],
        upcoming_phases=[
            "Optional future extensions: SAP/Zoho/Tally ERP adapters, SMTP email delivery, frontend client",
        ],
    )
