"""
FastAPI application entry point for InvoMind.

Run locally from the `backend/` folder using:
    .venv\\Scripts\\python.exe -m uvicorn app.main:app --reload
"""

from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import inspect, select

from app.api.v1.endpoints.http_demo import router as http_demo_router
from app.api.v1.router import api_v1_router
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import get_logger, setup_logging
from app.core.middleware import RequestContextMiddleware
from app.core.rate_limit import RateLimitMiddleware
from app.db.models.rbac import Role
from app.db.seed import seed_roles_and_permissions
from app.db.session import build_engine, create_session_factory
from app.schemas.common import BasicHealthResponse, RootResponse

OPENAPI_TAGS = [
    {
        "name": "Root & Liveness",
        "description": "Top-level service check and lightweight liveness endpoints.",
    },
    {
        "name": "Health & System",
        "description": "Detailed dependency health checks and non-sensitive runtime info.",
    },
    {
        "name": "Authentication",
        "description": "Registration, JWT login/refresh/logout, password change & reset.",
    },
    {
        "name": "Users",
        "description": "Profile, RBAC user management, and account activation/deactivation.",
    },
    {
        "name": "Organizations",
        "description": "Multi-tenant organization management and isolation.",
    },
    {
        "name": "Vendors",
        "description": "Vendor master directory, GSTIN validation, verification & ERP mapping codes.",
    },
    {
        "name": "Invoices",
        "description": "Single/bulk invoice uploads, document storage, email intake, processing & validation.",
    },
    {
        "name": "Approvals",
        "description": "Approval queues, approve/reject/corrections, reviewer assignment & history.",
    },
    {
        "name": "Notifications",
        "description": "In-app notifications for invoice reviewers and submitters.",
    },
    {
        "name": "ERP Integration",
        "description": "ERP adapter configurations, invoice export, sync logs & retries.",
    },
    {
        "name": "Background Jobs",
        "description": "Asynchronous Celery/Redis invoice queueing and job status tracking.",
    },
    {
        "name": "Analytics",
        "description": "Real-time invoice, financial, vendor, and processing performance analytics.",
    },
    {
        "name": "Audit Logs",
        "description": "Organization-scoped security and compliance audit trail.",
    },
    {
        "name": "Admin Management",
        "description": "Role catalog and Super Admin platform metrics.",
    },
    {
        "name": "HTTP Methods Demo",
        "description": "Existing beginner HTTP methods practice endpoints preserved from initial setup.",
    },
]


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """
    Application startup and shutdown lifecycle hook.

    Why `lifespan` is used:
    - Code before `yield` runs ONCE when the server starts (e.g., logging setup,
      creating required local directories, later checking DB pools).
    - Code after `yield` runs ONCE when the server shuts down cleanly.
    """
    settings: Settings = app.state.settings
    setup_logging(log_level=settings.LOG_LEVEL, log_format=settings.LOG_FORMAT)
    logger = get_logger(__name__)

    # Ensure the local invoice upload directory exists at startup.
    settings.upload_path.mkdir(parents=True, exist_ok=True)

    # Auto-seed system RBAC roles if database tables already exist and roles table is empty.
    db_engine = getattr(app.state, "db_engine", None)
    session_factory = getattr(app.state, "db_session_factory", None)
    if db_engine is not None and session_factory is not None:
        try:
            if "roles" in inspect(db_engine).get_table_names():
                with session_factory() as db:
                    if db.scalar(select(Role.id)) is None:
                        seed_roles_and_permissions(db)
                        logger.info("Auto-seeded initial RBAC roles and permissions")
        except Exception as exc:
            logger.warning("Skipped startup role seeding (%s)", type(exc).__name__)

    logger.info(
        "Starting %s v%s in '%s' mode",
        settings.APP_NAME,
        settings.APP_VERSION,
        settings.APP_ENV,
    )

    yield

    # Cleanly close pooled database connections on shutdown.
    db_engine = getattr(app.state, "db_engine", None)
    if db_engine is not None:
        db_engine.dispose()
    logger.info("Shutting down %s cleanly", settings.APP_NAME)


def create_application(settings: Settings | None = None) -> FastAPI:
    """
    Application factory function.

    Why a factory function is a best practice:
    - Makes automated testing easy because tests can create an isolated app
      instance with test settings without modifying global state.
    """
    active_settings = settings or get_settings()

    application = FastAPI(
        title=active_settings.APP_NAME,
        description=active_settings.APP_DESCRIPTION,
        version=active_settings.APP_VERSION,
        # Keep FastAPI/Starlette debug=False so global JSON error handlers always run
        # and raw stack traces are never leaked in HTTP responses (full tracebacks
        # are still safely written to server logs via `logger.exception`).
        debug=False,
        openapi_tags=OPENAPI_TAGS,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )
    application.state.settings = active_settings

    # Initialize SQLAlchemy engine & session factory isolated to this app instance.
    db_engine = build_engine(
        active_settings.resolved_database_url,
        echo=active_settings.DB_ECHO,
    )
    application.state.db_engine = db_engine
    application.state.db_session_factory = create_session_factory(db_engine)

    # Ensure endpoints using `Depends(get_settings)` receive `active_settings`
    # when a test or script passes custom settings into `create_application(...)`.
    if settings is not None:
        application.dependency_overrides[get_settings] = lambda: active_settings

    # 1. Configure CORS so approved clients/browsers can safely call the API.
    application.add_middleware(
        CORSMiddleware,
        allow_origins=active_settings.allowed_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # 2. Enforce sliding-window rate limits per IP (Phase 14).
    application.add_middleware(
        RateLimitMiddleware,
        max_requests_per_minute=active_settings.RATE_LIMIT_PER_MINUTE,
        redis_url=active_settings.REDIS_URL,
    )

    # 3. Add correlation ID (`X-Request-ID`), security headers & timing.
    application.add_middleware(RequestContextMiddleware)

    # 3. Register consistent global error handlers.
    register_exception_handlers(application)

    # 4. Register top-level endpoints (preserving existing routes).
    @application.get(
        "/",
        response_model=RootResponse,
        status_code=status.HTTP_200_OK,
        tags=["Root & Liveness"],
        summary="API root endpoint",
    )
    async def root() -> RootResponse:
        return RootResponse(
            message="InvoMind backend is running",
            app_name=active_settings.APP_NAME,
            version=active_settings.APP_VERSION,
            docs_url="/docs",
        )

    @application.get(
        "/health",
        response_model=BasicHealthResponse,
        status_code=status.HTTP_200_OK,
        tags=["Root & Liveness"],
        summary="Basic liveness probe",
    )
    async def health_check() -> BasicHealthResponse:
        return BasicHealthResponse(
            status="ok",
            app_name=active_settings.APP_NAME,
            version=active_settings.APP_VERSION,
        )

    # 5. Mount versioned API v1 routes and preserve the existing demo router.
    application.include_router(api_v1_router, prefix=active_settings.API_V1_PREFIX)
    application.include_router(http_demo_router)

    return application


# Module-level ASGI instance used by Uvicorn: `uvicorn app.main:app`
app = create_application()
