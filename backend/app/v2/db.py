"""Schema migrations for the v2 database, run through Alembic."""
import psycopg

from alembic import command
from alembic.config import Config
from backend.app.v2.settings import ROOT

ALEMBIC_INI = ROOT / "alembic.ini"


def _config(url: str) -> Config:
    config = Config(str(ALEMBIC_INI))
    # ConfigParser interpolation: a literal percent sign must be doubled.
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return config


def upgrade(url: str) -> None:
    """Apply all migrations up to head. Running it again is a no-op."""
    command.upgrade(_config(url), "head")


def current_revision(url: str) -> str | None:
    """Return the revision recorded in alembic_version, or None when no migration has run."""
    with psycopg.connect(url) as conn:
        exists = conn.execute("SELECT to_regclass('alembic_version') IS NOT NULL").fetchone()[0]
        if not exists:
            return None
        row = conn.execute("SELECT version_num FROM alembic_version").fetchone()
    return None if row is None else row[0]
