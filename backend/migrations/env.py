"""
Alembic migration environment script.

Why this file exists:
- Alembic uses this script whenever you run `alembic revision --autogenerate`
  or `alembic upgrade head`.
- It reads `DATABASE_URL` from our FastAPI `Settings` and imports `Base.metadata`
  along with all 19+ ORM models so Alembic knows the target schema.
"""

from logging.config import fileConfig

from alembic import context

import app.db.models  # noqa: F401 - Registers all ORM models onto Base.metadata
from app.core.config import get_settings
from app.db.base import Base
from app.db.session import build_engine

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

settings = get_settings()
database_url = settings.resolved_database_url
config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode (outputs SQL without opening a DB connection)."""
    url = settings.resolved_database_url
    is_sqlite = url.startswith("sqlite")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        render_as_batch=is_sqlite,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode (connects directly to SQLite or PostgreSQL)."""
    url = settings.resolved_database_url
    is_sqlite = url.startswith("sqlite")
    connectable = build_engine(url, echo=settings.DB_ECHO)

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            render_as_batch=is_sqlite,
        )

        with context.begin_transaction():
            context.run_migrations()

    connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
