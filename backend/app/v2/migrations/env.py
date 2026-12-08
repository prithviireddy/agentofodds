"""Alembic environment: reads the database URL from .env and runs migrations online with no ORM metadata."""
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

from backend.app.v2 import settings

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)


def _database_url() -> str:
    settings.load_env()
    url = config.get_main_option("sqlalchemy.url") or settings.database_url()
    if not url:
        raise RuntimeError("Set AOO_DATABASE_URL in .env (or pass sqlalchemy.url) before running migrations")
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def run_migrations_online() -> None:
    engine = create_engine(_database_url(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=None)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    raise RuntimeError("Offline migration mode is not supported; run migrations online")
run_migrations_online()
