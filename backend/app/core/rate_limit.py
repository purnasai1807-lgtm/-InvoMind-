"""
Sliding-Window Rate Limiting Middleware (Redis-backed when available, in-memory fallback).
"""

from collections import defaultdict, deque
from datetime import datetime, timezone
import threading
import time

from fastapi import status
from fastapi.responses import JSONResponse
import redis
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Per-client-IP rate limiter supporting distributed Redis or single-node in-memory mode."""

    def __init__(
        self, app, *, max_requests_per_minute: int = 120, redis_url: str = ""
    ) -> None:
        super().__init__(app)
        self.max_requests = max_requests_per_minute
        self.window_seconds = 60
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()
        self._redis_client: redis.Redis | None = None
        cleaned_url = redis_url.strip()
        if cleaned_url and not cleaned_url.startswith("memory://"):
            try:
                self._redis_client = redis.Redis.from_url(
                    cleaned_url, socket_connect_timeout=0.5, socket_timeout=0.5
                )
            except Exception:
                self._redis_client = None

    def _check_redis(self, client_ip: str) -> tuple[bool, int, int] | None:
        if self._redis_client is None:
            return None
        try:
            minute_bucket = int(time.time() // self.window_seconds)
            key = f"invmind:rl:{client_ip}:{minute_bucket}"
            count = int(self._redis_client.incr(key))
            if count == 1:
                self._redis_client.expire(key, self.window_seconds)
            if count > self.max_requests:
                ttl = int(self._redis_client.ttl(key))
                return (False, max(1, ttl), 0)
            return (True, 0, max(0, self.max_requests - count))
        except Exception:
            return None

    def _check_memory(self, client_ip: str) -> tuple[bool, int, int]:
        now = time.monotonic()
        cutoff = now - float(self.window_seconds)
        with self._lock:
            timestamps = self._hits[client_ip]
            while timestamps and timestamps[0] <= cutoff:
                timestamps.popleft()
            if len(timestamps) >= self.max_requests:
                retry_after = max(1, int(self.window_seconds - (now - timestamps[0])))
                return (False, retry_after, 0)
            timestamps.append(now)
            return (True, 0, max(0, self.max_requests - len(timestamps)))

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        if request.url.path in ("/", "/health"):
            return await call_next(request)

        client_ip = request.client.host if request.client else "unknown"
        outcome = self._check_redis(client_ip)
        if outcome is None:
            outcome = self._check_memory(client_ip)

        allowed, retry_after, remaining = outcome
        if not allowed:
            req_id = getattr(request.state, "request_id", "-")
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={
                    "success": False,
                    "error": {
                        "code": "RATE_LIMIT_EXCEEDED",
                        "message": "Too many requests. Please slow down and try again shortly.",
                        "details": {"retry_after_seconds": retry_after},
                    },
                    "request_id": req_id,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                },
                headers={"Retry-After": str(retry_after)},
            )

        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(self.max_requests)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        return response
