"""Phase 3 schema: Google-login users and the owner of each run.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-09

Runs created before this revision keep a NULL owner and are visible to nobody.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE users (
            user_id text PRIMARY KEY,
            google_sub text NOT NULL UNIQUE,
            email text NOT NULL,
            name text NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            last_login_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("ALTER TABLE runs ADD COLUMN user_id text NULL REFERENCES users(user_id)")


def downgrade() -> None:
    op.execute("ALTER TABLE runs DROP COLUMN IF EXISTS user_id")
    op.execute("DROP TABLE IF EXISTS users")
