"""
HTTP middleware components for InvoMind.

Why this file exists:
- Middleware runs before and after every HTTP request automatically.
- Here we assign each request a unique `X-Request-ID` and measure how fast
  the endpoint responded (`X-Process-Time-Ms`), which helps diagnose slow routes
  and correlate logs when processing 5,000+ invoices per month.
"""

import re
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.core.logging import get_logger, request_id_context

logger = get_logger(__name__)

# Only accept safe alphanumeric/hyphen/underscore request IDs from callers.
_SAFE_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Attach a correlation ID (`X-Request-ID`) and response timing to every request."""

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        incoming_id = request.headers.get("X-Request-ID", "").strip()
        request_id = (
            incoming_id
            if _SAFE_REQUEST_ID_PATTERN.match(incoming_id)
            else str(uuid.uuid4())
        )
        request.state.request_id = request_id

        token = request_id_context.set(request_id)
        start_time = time.perf_counter()

        try:
            response = await call_next(request)
        except Exception:
            duration_ms = (time.perf_counter() - start_time) * 1000
            logger.error(
                "%s %s -> unhandled error (%.2f ms)",
                request.method,
                request.url.path,
                duration_ms,
            )
            raise
        finally:
            request_id_context.reset(token)

        duration_ms = (time.perf_counter() - start_time) * 1000
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Process-Time-Ms"] = f"{duration_ms:.2f}"

        # Phase 14 Security Headers
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if "/auth/" in request.url.path:
            response.headers.setdefault("Cache-Control", "no-store")

        logger.info(
            "%s %s -> %s (%.2f ms)",
            request.method,
            request.url.path,
            response.status_code,
            duration_ms,
        )
        return response
