"""
Centralized logging setup for InvoMind.

Why this file exists:
- Beginners often use `print()` for debugging, which does not include timestamps,
  severity levels (`INFO`, `ERROR`), module names, or request IDs.
- Python's built-in `logging` module solves all of this and works cleanly with
  Uvicorn, Celery workers, and cloud monitoring tools.
- Never log passwords, JWT tokens, API keys, or sensitive invoice contents.
"""

import json
import logging
import sys
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any

# ContextVar keeps each concurrent HTTP request's ID isolated, even with async/await.
request_id_context: ContextVar[str] = ContextVar("request_id", default="-")


class RequestContextFilter(logging.Filter):
    """Attach the current `request_id` to every log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_context.get("-")
        return True


class JsonLogFormatter(logging.Formatter):
    """Format log records as single-line JSON objects for production log collectors."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "request_id": getattr(record, "request_id", "-"),
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def setup_logging(log_level: str = "INFO", log_format: str = "text") -> None:
    """
    Configure root logging handlers and formatters.

    Args:
        log_level: Minimum severity level (`DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`).
        log_format: `'text'` for human-readable console logs or `'json'` for structured logs.
    """
    level = getattr(logging, log_level.upper(), logging.INFO)

    if log_format.lower() == "json":
        formatter: logging.Formatter = JsonLogFormatter()
    else:
        formatter = logging.Formatter(
            fmt="%(asctime)s | %(levelname)-8s | req=%(request_id)s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )

    handler = logging.StreamHandler(sys.stdout)
    handler.setLevel(level)
    handler.setFormatter(formatter)
    handler.addFilter(RequestContextFilter())

    root_logger = logging.getLogger()
    root_logger.setLevel(level)
    # Clear existing handlers so repeated app creation (like in tests) never duplicates log lines.
    root_logger.handlers.clear()
    root_logger.addHandler(handler)

    # Keep Uvicorn access logs tidy and avoid overly verbose third-party debug spam.
    logging.getLogger("uvicorn.error").setLevel(level)
    logging.getLogger("uvicorn.access").setLevel(level)


def get_logger(name: str) -> logging.Logger:
    """Return a module-scoped logger instance."""
    return logging.getLogger(name)


_SENSITIVE_KEYS = frozenset(
    {
        "password",
        "password_hash",
        "current_password",
        "new_password",
        "token",
        "access_token",
        "refresh_token",
        "secret",
        "jwt_secret_key",
        "api_key",
        "authorization",
    }
)


def redact_sensitive_data(data: Any) -> Any:
    """Recursively mask sensitive keys before logging or recording diagnostic metadata."""
    if isinstance(data, dict):
        return {
            k: ("***REDACTED***" if str(k).lower() in _SENSITIVE_KEYS else redact_sensitive_data(v))
            for k, v in data.items()
        }
    if isinstance(data, list):
        return [redact_sensitive_data(item) for item in data]
    return data
