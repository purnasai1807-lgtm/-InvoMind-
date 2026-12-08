"""
Shared Pytest fixtures for testing the InvoMind backend.

Why this file exists:
- Pytest automatically discovers `conftest.py` and makes its fixtures available
  to all test files without needing manual imports.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

import app.db.models  # noqa: F401 - Ensure all ORM tables are registered
from app.core.config import Settings
from app.db.base import Base
from app.main import create_application


@pytest.fixture
def test_settings(tmp_path: Path) -> Settings:
    """Create isolated test settings with temporary upload dir and temporary SQLite DB."""
    db_file = (tmp_path / "test_invmind.db").as_posix()
    return Settings(
        APP_ENV="development",
        DEBUG=True,
        LOG_LEVEL="WARNING",
        LOG_FORMAT="text",
        UPLOAD_DIR=str(tmp_path / "test_uploads"),
        DATABASE_URL=f"sqlite:///{db_file}",
        DB_ECHO=False,
        JWT_SECRET_KEY="test-only-jwt-secret-key-for-automated-pytest-suite",
    )


@pytest.fixture
def test_app(test_settings: Settings) -> FastAPI:
    """Create a fresh FastAPI app instance with isolated database tables."""
    application = create_application(settings=test_settings)
    Base.metadata.create_all(bind=application.state.db_engine)
    return application


@pytest.fixture
def db_session(test_app: FastAPI) -> Iterator[Session]:
    """Provide an isolated SQLAlchemy session bound to the test app's temporary database."""
    session = test_app.state.db_session_factory()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def client(test_app: FastAPI) -> Iterator[TestClient]:
    """
    Provide a synchronous HTTP test client backed by HTTPX.

    Using `with TestClient(...)` guarantees FastAPI's `lifespan` startup and
    shutdown hooks execute cleanly during tests.
    """
    with TestClient(test_app) as test_client:
        yield test_client
