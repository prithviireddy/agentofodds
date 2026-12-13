"""Multiple portfolios (FEAT-0012): named portfolios per user, and the portfolio of each run.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-13

Additive only. Every existing user gets one portfolio called "My portfolio", with a deterministic id ("pf-" + md5 of the
user id), and that user's runs move into it. Runs without a user stay NULL. The downgrade drops the column and the table.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0007"
down_revision: Union[str, None] = "0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE portfolios (
            portfolio_id text PRIMARY KEY,
            user_id text NOT NULL REFERENCES users(user_id),
            name text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            archived_at timestamptz NULL
        )
    """)
    op.execute("CREATE UNIQUE INDEX portfolios_user_name_active_idx ON portfolios (user_id, lower(name)) "
               "WHERE archived_at IS NULL")
    op.execute("ALTER TABLE runs ADD COLUMN portfolio_id text NULL REFERENCES portfolios(portfolio_id)")
    # Data step: one default portfolio per existing user, then that user's runs move into it.
    op.execute("INSERT INTO portfolios (portfolio_id, user_id, name) "
               "SELECT 'pf-' || md5(user_id), user_id, 'My portfolio' FROM users")
    op.execute("UPDATE runs SET portfolio_id = 'pf-' || md5(user_id) WHERE user_id IS NOT NULL")


def downgrade() -> None:
    op.execute("ALTER TABLE runs DROP COLUMN IF EXISTS portfolio_id")
    op.execute("DROP TABLE IF EXISTS portfolios")
