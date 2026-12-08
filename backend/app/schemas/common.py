"""
Shared Pydantic response schemas used across API modules.

Why this file exists:
- Pydantic models define the exact JSON shape returned by our endpoints.
- FastAPI uses these schemas to validate outgoing data and automatically
  generate interactive Swagger documentation at `/docs`.
"""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class RootResponse(BaseModel):
    """Response returned by the root endpoint `GET /`."""

    message: str = Field(..., examples=["InvoMind backend is running"])
    app_name: str = Field(..., examples=["InvoMind API"])
    version: str = Field(..., examples=["0.1.0"])
    docs_url: str = Field(..., examples=["/docs"])


class BasicHealthResponse(BaseModel):
    """Lightweight liveness check response returned by `GET /health`."""

    status: Literal["ok"] = Field(default="ok")
    app_name: str
    version: str


class ComponentCheck(BaseModel):
    """Honest status report for a single subsystem or dependency."""

    status: Literal["ok", "not_configured", "error"]
    detail: str


class DetailedHealthResponse(BaseModel):
    """Detailed health check returned by `GET /api/v1/health`."""

    status: Literal["ok", "degraded"]
    app_name: str
    version: str
    environment: str
    timestamp: datetime
    checks: dict[str, ComponentCheck]


class SystemInfoResponse(BaseModel):
    """Non-sensitive runtime metadata returned by `GET /api/v1/system/info`."""

    app_name: str
    version: str
    environment: str
    python_version: str
    api_prefix: str
    current_phase: str
    implemented_capabilities: list[str]
    upcoming_phases: list[str]


class ErrorDetail(BaseModel):
    """Structured error body returned by all error handlers."""

    code: str = Field(..., examples=["VALIDATION_ERROR"])
    message: str = Field(..., examples=["Request validation failed"])
    details: dict[str, Any] | list[Any] | None = None


class ErrorResponse(BaseModel):
    """Standardized API error envelope."""

    success: bool = False
    error: ErrorDetail
    request_id: str
    timestamp: datetime
