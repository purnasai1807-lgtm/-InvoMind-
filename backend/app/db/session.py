"""
Database engine, session management, and health-check utilities.

Why this file exists:
- An `Engine` manages the pool of database connections.
- A `Session` represents a single unit of work (one API request or background job).
- Using `get_db()` as a FastAPI dependency ensures every request opens a fresh
  session and ALWAYS closes it afterward, even if an exception occurs.
"""

from collections.abc import Iterator
from typing import Any

from fastapi import Request
from sqlalchemy import Engine, create_engine, event, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


def _configure_sqlite_pragmas(dbapi_connection: Any, _connection_record: Any) -> None:
    """
    Enable foreign key enforcement in SQLite.

    By default, SQLite ignores `FOREIGN KEY (...) ON DELETE CASCADE` unless
    `PRAGMA foreign_keys=ON` is executed on every new connection.
    """
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def build_engine(database_url: str, *, echo: bool = False) -> Engine:
    """Create a configured SQLAlchemy Engine for PostgreSQL or SQLite."""
    is_sqlite = database_url.startswith("sqlite")
    connect_args = {"check_same_thread": False} if is_sqlite else {}

    engine_kwargs: dict[str, Any] = {
        "echo": echo,
        "connect_args": connect_args,
        "future": True,
    }
    if not is_sqlite:
        # `pool_pre_ping` checks stale PostgreSQL connections before executing queries.
        engine_kwargs["pool_pre_ping"] = True

    engine = create_engine(database_url, **engine_kwargs)

    if is_sqlite:
        event.listen(engine, "connect", _configure_sqlite_pragmas)

    return engine


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create a `sessionmaker` bound to the given engine."""
    return sessionmaker(
        bind=engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )


# Default engine & session factory used by CLI scripts and Alembic.
_default_settings = get_settings()
engine: Engine = build_engine(
    _default_settings.resolved_database_url,
    echo=_default_settings.DB_ECHO,
)
SessionLocal: sessionmaker[Session] = create_session_factory(engine)


def get_db(request: Request) -> Iterator[Session]:
    """
    FastAPI dependency that provides an isolated SQLAlchemy session per request.

    Prefers `request.app.state.db_session_factory` when set (so isolated tests
    automatically use their own test database), falling back to `SessionLocal`.
    """
    session_factory: sessionmaker[Session] = getattr(
        request.app.state, "db_session_factory", SessionLocal
    )
    db = session_factory()
    try:
        yield db
    finally:
        db.close()


def check_database_health(target_engine: Engine) -> tuple[str, str]:
    """
    Run a real `SELECT 1` query and verify whether schema tables exist.

    Returns:
        `(status, detail)` where `status` is `"ok"` or `"error"`.
    """
    try:
        with target_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            tables = inspect(conn).get_table_names()

        dialect = target_engine.dialect.name
        if not tables:
            return (
                "ok",
                f"Connected to '{dialect}' database, but no tables exist yet (run Alembic migrations).",
            )
        return (
            "ok",
            f"Connected to '{dialect}' database ({len(tables)} table(s) available).",
        )
    except Exception as exc:
        # Never expose raw connection strings/credentials in the error message.
        return (
            "error",
            f"Database connectivity check failed ({type(exc).__name__}).",
        )
