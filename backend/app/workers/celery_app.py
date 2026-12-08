"""
Celery Application Configuration & Redis Health Utilities (Phase 12).

Why this file exists:
- OCR and multi-agent LLM processing can take several seconds per invoice.
- Running them inside HTTP handlers would block web workers and cause timeouts
  when handling 5,000+ invoices/month or bulk uploads.
- Celery + Redis offload heavy jobs to background worker processes with
  automatic exponential backoff retries.
"""

from celery import Celery
import redis

from app.core.config import Settings, get_settings


def create_celery_app(settings: Settings | None = None) -> Celery:
    """Create and configure a Celery instance from `Settings`."""
    cfg = settings or get_settings()
    broker = cfg.CELERY_BROKER_URL.strip() or cfg.REDIS_URL.strip() or "memory://"
    backend = (
        cfg.CELERY_RESULT_BACKEND.strip()
        or cfg.REDIS_URL.strip()
        or "cache+memory://"
    )

    app = Celery(
        "invmind_workers",
        broker=broker,
        backend=backend,
        include=["app.workers.tasks"],
    )
    app.conf.update(
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        timezone="UTC",
        enable_utc=True,
        task_track_started=True,
        task_always_eager=cfg.CELERY_TASK_ALWAYS_EAGER or broker == "memory://",
        task_eager_propagates=False,
        broker_connection_retry_on_startup=True,
        result_expires=3600,
    )
    return app


def check_redis_health(settings: Settings) -> tuple[str, str]:
    """
    Ping Redis if `REDIS_URL` / `CELERY_BROKER_URL` is configured.
    Reports `"not_configured"` honestly when no Redis URL is set.
    """
    redis_url = settings.REDIS_URL.strip() or settings.CELERY_BROKER_URL.strip()
    if not redis_url or redis_url.startswith("memory://"):
        return (
            "not_configured",
            "Redis URL not set; background tasks use local eager/FastAPI fallback mode.",
        )

    try:
        client = redis.Redis.from_url(redis_url, socket_connect_timeout=1.5, socket_timeout=1.5)
        try:
            if client.ping():
                return ("ok", "Connected to Redis broker/result backend.")
            return ("error", "Redis ping returned unexpected response.")
        finally:
            client.close()
    except Exception as exc:
        return ("error", f"Redis connection failed ({type(exc).__name__}).")


celery_app = create_celery_app()
