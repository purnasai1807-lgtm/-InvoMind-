"""
Application configuration management for InvoMind.

Why this file exists:
- A real backend should NEVER hardcode settings like database passwords, ports,
  debug flags, or allowed frontend URLs inside Python source files.
- Instead, we read configuration from environment variables (or a local `.env` file)
  using `pydantic-settings`.
- Pydantic automatically validates types (for example, turning `"8000"` into integer `8000`)
  and raises a clear startup error if a setting has an invalid value.
"""

import secrets
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# `BASE_DIR` points to the `backend/` folder regardless of which folder you run
# `uvicorn` or `pytest` from.
# File path: backend/app/core/config.py -> parent(0)=core, parent(1)=app, parent(2)=backend
BASE_DIR: Path = Path(__file__).resolve().parents[2]
DEFAULT_ENV_FILE: Path = BASE_DIR / ".env"


def _detect_postgres_driver() -> str:
    """Choose an available PostgreSQL DBAPI driver (`psycopg` or pure-Python `pg8000`)."""
    try:
        import psycopg  # noqa: F401

        return "psycopg"
    except Exception:
        return "pg8000"


class Settings(BaseSettings):
    """
    Central application settings loaded from environment variables and `.env`.

    Note on naming:
    Pydantic matches class attribute names to environment variable names
    case-insensitively (e.g. `APP_ENV` in `.env` populates `settings.APP_ENV`).
    """

    # --- Application Metadata ---
    APP_NAME: str = Field(
        default="InvoMind API",
        description="Human-readable application name shown in OpenAPI/Swagger docs.",
    )
    APP_DESCRIPTION: str = Field(
        default="Agentic AI-Based Intelligent Invoice Processing System Backend",
        description="API description displayed in Swagger UI.",
    )
    APP_VERSION: str = Field(
        default="0.1.0",
        description="Semantic version of the backend API.",
    )
    APP_ENV: Literal["development", "staging", "production"] = Field(
        default="development",
        description="Current runtime environment.",
    )
    DEBUG: bool = Field(
        default=True,
        description="Enable debug mode (should be False in production).",
    )
    API_V1_PREFIX: str = Field(
        default="/api/v1",
        description="Base URL prefix for all version-1 REST endpoints.",
    )

    # --- Server Configuration ---
    HOST: str = Field(default="127.0.0.1", description="Bind host for local dev server.")
    PORT: int = Field(default=8000, ge=1, le=65535, description="Bind port for local dev server.")

    # --- Logging Configuration ---
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = Field(
        default="INFO",
        description="Minimum severity level written to logs.",
    )
    LOG_FORMAT: Literal["text", "json"] = Field(
        default="text",
        description="Log output format: readable 'text' for students or structured 'json' for production.",
    )

    # --- Security & CORS (Phases 1, 3, and 14) ---
    # Stored as a comma-separated string so `.env` stays simple for beginners.
    ALLOWED_ORIGINS: str = Field(
        default="http://localhost:3000,http://127.0.0.1:3000",
        description="Comma-separated list of origins allowed by CORS.",
    )
    JWT_SECRET_KEY: str = Field(
        default="",
        description="Secret key used to sign JWT access/refresh tokens (min 32 chars in production).",
    )
    JWT_ALGORITHM: str = Field(
        default="HS256",
        description="HMAC signing algorithm for JWT tokens.",
    )
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(
        default=30,
        ge=1,
        le=1440,
        description="Lifetime of short-lived JWT access tokens in minutes.",
    )
    REFRESH_TOKEN_EXPIRE_DAYS: int = Field(
        default=7,
        ge=1,
        le=90,
        description="Lifetime of JWT refresh tokens in days.",
    )
    PASSWORD_RESET_TOKEN_EXPIRE_MINUTES: int = Field(
        default=30,
        ge=5,
        le=1440,
        description="Expiration window for forgot-password reset tokens.",
    )

    # --- Local File Storage & Upload Limits (Phases 1 & 4) ---
    UPLOAD_DIR: str = Field(
        default="uploads",
        description="Folder (relative to backend/ or absolute) where uploaded invoices are stored.",
    )
    MAX_UPLOAD_SIZE_MB: int = Field(
        default=15,
        ge=1,
        le=100,
        description="Maximum allowed file size per uploaded invoice in megabytes.",
    )
    ALLOWED_UPLOAD_EXTENSIONS: str = Field(
        default=".pdf,.jpg,.jpeg,.png,.tif,.tiff",
        description="Comma-separated list of permitted invoice file extensions.",
    )

    # --- Email Intake Configuration (Phase 4 - never hardcode credentials) ---
    EMAIL_IMAP_HOST: str = Field(default="")
    EMAIL_IMAP_PORT: int = Field(default=993, ge=1, le=65535)
    EMAIL_USERNAME: str = Field(default="")
    EMAIL_PASSWORD: str = Field(default="")
    EMAIL_FOLDER: str = Field(default="INBOX")
    EMAIL_USE_SSL: bool = Field(default=True)

    # --- Outbound SMTP Email Configuration (Optional; password reset & alerts) ---
    SMTP_HOST: str = Field(default="")
    SMTP_PORT: int = Field(default=587, ge=1, le=65535)
    SMTP_USERNAME: str = Field(default="")
    SMTP_PASSWORD: str = Field(default="")
    SMTP_FROM_EMAIL: str = Field(default="")
    SMTP_USE_TLS: bool = Field(default=True)

    # --- OCR & AI Settings (Phases 5 & 8) ---
    TESSERACT_CMD: str = Field(
        default="",
        description="Optional full path to tesseract.exe when not in system PATH.",
    )
    OLLAMA_BASE_URL: str = Field(
        default="http://127.0.0.1:11434",
        description="Base URL for local Ollama server (optional; rule-based fallback used when unavailable).",
    )
    OLLAMA_MODEL: str = Field(
        default="llama3.2",
        description="Local Ollama model tag used when Ollama is available.",
    )
    HF_API_TOKEN: str = Field(
        default="",
        description="Optional Hugging Face Inference API token for open-source hosted models.",
    )
    HF_MODEL_ID: str = Field(
        default="mistralai/Mistral-7B-Instruct-v0.3",
        description="Optional Hugging Face model ID used when HF_API_TOKEN is configured.",
    )
    AI_TIMEOUT_SECONDS: int = Field(default=15, ge=2, le=120)
    AI_MAX_RETRIES: int = Field(default=2, ge=0, le=5)

    # --- Background Processing: Redis & Celery (Phase 12) ---
    REDIS_URL: str = Field(
        default="",
        description="Redis connection URL (e.g. redis://localhost:6379/0). Leave empty for eager local dev without Redis.",
    )
    CELERY_BROKER_URL: str = Field(default="")
    CELERY_RESULT_BACKEND: str = Field(default="")
    CELERY_TASK_ALWAYS_EAGER: bool = Field(
        default=False,
        description="When True, Celery executes tasks synchronously in-process (ideal for tests).",
    )
    RATE_LIMIT_PER_MINUTE: int = Field(
        default=120,
        ge=10,
        le=10000,
        description="Default per-IP API rate limit per minute (Phase 14).",
    )

    # --- Database Settings (Phase 2) ---
    # Keeping these fields in Phase 1/2 ensures PostgreSQL or SQLite configs load cleanly.
    POSTGRES_HOST: str = Field(default="localhost")
    POSTGRES_PORT: int = Field(default=5432, ge=1, le=65535)
    POSTGRES_DB: str = Field(default="invmind_db")
    POSTGRES_USER: str = Field(default="invmind_user")
    POSTGRES_PASSWORD: str = Field(default="")
    DATABASE_URL: str | None = Field(
        default=None,
        description="SQLAlchemy database URL (PostgreSQL or beginner-friendly SQLite).",
    )
    DB_ECHO: bool = Field(
        default=False,
        description="Set True to print generated SQL statements to logs while learning.",
    )

    model_config = SettingsConfigDict(
        env_file=str(DEFAULT_ENV_FILE),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @field_validator("API_V1_PREFIX")
    @classmethod
    def normalize_api_prefix(cls, value: str) -> str:
        """Ensure API prefix always starts with `/` and has no trailing `/`."""
        cleaned = value.strip()
        if not cleaned.startswith("/"):
            cleaned = f"/{cleaned}"
        return cleaned.rstrip("/") or "/api/v1"

    @model_validator(mode="after")
    def validate_jwt_secret(self) -> "Settings":
        """
        Enforce strong JWT secrets in production while keeping dev setups smooth.

        - In production/staging, refuse weak or placeholder keys immediately.
        - In local development, if JWT_SECRET_KEY is empty, generate a secure
          ephemeral per-process key so tests/dev never fail unexpectedly.
        """
        secret = self.JWT_SECRET_KEY.strip()
        is_placeholder = "CHANGE_ME" in secret or secret in {"secret", "changeme"}
        if self.APP_ENV in ("production", "staging"):
            if len(secret) < 32 or is_placeholder:
                raise ValueError(
                    "JWT_SECRET_KEY must be set to a strong random secret (>= 32 chars) in staging/production."
                )
        elif not secret or is_placeholder:
            self.JWT_SECRET_KEY = secrets.token_urlsafe(48)
        return self

    @property
    def allowed_origins_list(self) -> list[str]:
        """Convert comma-separated `ALLOWED_ORIGINS` string into a clean Python list."""
        return [origin.strip() for origin in self.ALLOWED_ORIGINS.split(",") if origin.strip()]

    @property
    def upload_path(self) -> Path:
        """Return an absolute `Path` for the invoice upload directory."""
        candidate = Path(self.UPLOAD_DIR)
        if candidate.is_absolute():
            return candidate
        return (BASE_DIR / candidate).resolve()

    @property
    def max_upload_size_bytes(self) -> int:
        """Convert MAX_UPLOAD_SIZE_MB to bytes."""
        return self.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    @property
    def allowed_extensions_set(self) -> set[str]:
        """Return normalized lowercase file extensions with leading dots."""
        return {
            ext.strip().lower() if ext.strip().startswith(".") else f".{ext.strip().lower()}"
            for ext in self.ALLOWED_UPLOAD_EXTENSIONS.split(",")
            if ext.strip()
        }

    @property
    def email_intake_configured(self) -> bool:
        """True only when IMAP host, username, and password are all configured."""
        return bool(
            self.EMAIL_IMAP_HOST.strip()
            and self.EMAIL_USERNAME.strip()
            and self.EMAIL_PASSWORD.strip()
        )

    @property
    def smtp_configured(self) -> bool:
        """True only when outbound SMTP host and sender address are configured."""
        return bool(self.SMTP_HOST.strip() and (self.SMTP_FROM_EMAIL.strip() or self.SMTP_USERNAME.strip()))

    @property
    def resolved_database_url(self) -> str:
        """
        Return a clean SQLAlchemy database URL ready for psycopg v3 or SQLite.

        - Defaults to a local SQLite database inside `backend/` if `DATABASE_URL` is unset.
        - Converts `postgresql://` into `postgresql+psycopg://` automatically so
          SQLAlchemy uses the installed psycopg v3 driver instead of looking for psycopg2.
        - Anchors relative `sqlite:///./...` paths to `BASE_DIR` (`backend/`).
        """
        raw_url = (self.DATABASE_URL or "").strip()
        if not raw_url:
            default_sqlite = (BASE_DIR / "invmind_dev.db").as_posix()
            return f"sqlite:///{default_sqlite}"

        if raw_url.startswith("postgresql://") or raw_url.startswith("postgres://"):
            suffix = raw_url.split("://", 1)[1]
            driver = _detect_postgres_driver()
            return f"postgresql+{driver}://{suffix}"

        if raw_url.startswith("sqlite:///./"):
            relative_part = raw_url.removeprefix("sqlite:///./")
            resolved_path = (BASE_DIR / relative_part).as_posix()
            return f"sqlite:///{resolved_path}"

        return raw_url


@lru_cache
def get_settings() -> Settings:
    """
    Return a cached `Settings` instance.

    Using `@lru_cache` means `.env` is read once at startup instead of on every
    API request. Tests can call `get_settings.cache_clear()` if they override env vars.
    """
    return Settings()
