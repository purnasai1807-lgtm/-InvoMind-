"""
Phase 1 Automated Tests: FastAPI foundation, config, health checks, middleware,
error handlers, and backwards compatibility with existing demo routes.
"""

import asyncio
import shutil

import httpx
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.exceptions import NotFoundException
from app.main import create_application


def test_root_endpoint_and_request_headers(client: TestClient) -> None:
    """Root endpoint should return app info and attach correlation/timing headers."""
    response = client.get("/")

    assert response.status_code == 200
    data = response.json()
    assert data["message"] == "InvoMind backend is running"
    assert data["app_name"] == "InvoMind API"
    assert data["docs_url"] == "/docs"
    assert "X-Request-ID" in response.headers
    assert "X-Process-Time-Ms" in response.headers


def test_basic_liveness_health_endpoint(client: TestClient) -> None:
    """Lightweight `/health` endpoint should return status ok."""
    response = client.get("/health")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["app_name"] == "InvoMind API"


def test_detailed_v1_health_endpoint(client: TestClient) -> None:
    """Detailed health check should verify real storage & DB and report unconfigured future services honestly."""
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["checks"]["configuration"]["status"] == "ok"
    assert data["checks"]["upload_storage"]["status"] == "ok"
    assert data["checks"]["database"]["status"] == "ok"
    assert "sqlite" in data["checks"]["database"]["detail"].lower()
    assert data["checks"]["redis_worker"]["status"] == "not_configured"


def test_detailed_health_detects_missing_upload_dir(
    client: TestClient, test_settings: Settings
) -> None:
    """Proves health check inspects real filesystem state instead of hardcoding `ok`."""
    shutil.rmtree(test_settings.upload_path)

    response = client.get("/api/v1/health")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "degraded"
    assert data["checks"]["upload_storage"]["status"] == "error"


def test_system_info_never_exposes_secrets(client: TestClient) -> None:
    """System info endpoint should return runtime details without sensitive credentials."""
    response = client.get("/api/v1/system/info")

    assert response.status_code == 200
    body_text = response.text
    data = response.json()
    assert data["current_phase"].startswith("Phase 15:")
    assert len(data["implemented_capabilities"]) >= 4
    assert "POSTGRES_PASSWORD" not in body_text
    assert "CHANGE_ME" not in body_text


def test_custom_request_id_header_is_preserved(client: TestClient) -> None:
    """Valid incoming `X-Request-ID` header should be echoed back in the response."""
    response = client.get("/health", headers={"X-Request-ID": "student-trace-001"})

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "student-trace-001"


def test_invalid_request_payload_returns_structured_validation_error(
    client: TestClient,
) -> None:
    """Missing required fields should produce a standardized 422 ErrorResponse."""
    response = client.post("/demo/items", json={"name": "Calculator"})

    assert response.status_code == 422
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "VALIDATION_ERROR"
    assert isinstance(data["error"]["details"], list)
    assert any("quantity" in err["field"] for err in data["error"]["details"])


def test_unknown_route_returns_structured_404_error(client: TestClient) -> None:
    """Requesting an unknown URL should return standardized 404 JSON."""
    response = client.get("/api/v1/does-not-exist")

    assert response.status_code == 404
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "HTTP_404"


def test_custom_and_unhandled_exception_handlers(test_settings: Settings) -> None:
    """Custom exceptions return clean business errors; unhandled crashes hide internal details."""
    isolated_app = create_application(settings=test_settings)

    @isolated_app.get("/_test/not-found")
    async def raise_not_found() -> None:
        raise NotFoundException("Invoice #999 does not exist")

    @isolated_app.get("/_test/crash")
    async def raise_crash() -> None:
        raise RuntimeError("SECRET_INTERNAL_CONNECTION_STRING")

    with TestClient(isolated_app, raise_server_exceptions=False) as isolated_client:
        not_found_resp = isolated_client.get("/_test/not-found")
        assert not_found_resp.status_code == 404
        assert not_found_resp.json()["error"]["code"] == "NOT_FOUND"
        assert "Invoice #999" in not_found_resp.json()["error"]["message"]

        crash_resp = isolated_client.get(
            "/_test/crash", headers={"X-Request-ID": "crash-trace-42"}
        )
        assert crash_resp.status_code == 500
        assert crash_resp.json()["error"]["code"] == "INTERNAL_SERVER_ERROR"
        assert crash_resp.json()["request_id"] == "crash-trace-42"
        assert crash_resp.headers["X-Request-ID"] == "crash-trace-42"
        assert "SECRET_INTERNAL_CONNECTION_STRING" not in crash_resp.text


def test_openapi_and_swagger_docs_available(client: TestClient) -> None:
    """Swagger UI (`/docs`) and OpenAPI JSON (`/openapi.json`) should load cleanly."""
    docs_resp = client.get("/docs")
    schema_resp = client.get("/openapi.json")

    assert docs_resp.status_code == 200
    assert schema_resp.status_code == 200
    schema = schema_resp.json()
    assert schema["info"]["title"] == "InvoMind API"
    assert "/api/v1/health" in schema["paths"]
    assert "/api/v1/system/info" in schema["paths"]


def test_async_httpx_client_integration(test_app) -> None:
    """Verify async HTTPX testing works cleanly against the ASGI app."""

    async def _run_request() -> httpx.Response:
        transport = httpx.ASGITransport(app=test_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
            return await ac.get("/api/v1/health")

    response = asyncio.run(_run_request())
    assert response.status_code == 200
    assert response.json()["app_name"] == "InvoMind API"


def test_existing_http_demo_crud_preserved(client: TestClient) -> None:
    """Ensure pre-existing `/demo/items` routes still work after Phase 1 refactor."""
    list_resp = client.get("/demo/items")
    assert list_resp.status_code == 200
    initial_count = len(list_resp.json()["items"])

    create_resp = client.post("/demo/items", json={"name": "Marker", "quantity": 3})
    assert create_resp.status_code == 201
    created_id = create_resp.json()["id"]

    patch_resp = client.patch(f"/demo/items/{created_id}", json={"quantity": 10})
    assert patch_resp.status_code == 200
    assert patch_resp.json()["quantity"] == 10

    delete_resp = client.delete(f"/demo/items/{created_id}")
    assert delete_resp.status_code == 200

    final_list_resp = client.get("/demo/items")
    assert len(final_list_resp.json()["items"]) == initial_count
