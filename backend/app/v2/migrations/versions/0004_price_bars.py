"""Price bars for the price charts (FEAT-0007): 1-minute, 5-minute and daily Yahoo bars, stored in UTC.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-13

Additive only. Writes are upserts keyed by (symbol, interval, ts), so refetching a bar corrects it.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE price_bars (
            symbol text NOT NULL,
            interval text NOT NULL CHECK (interval IN ('1m', '5m', '1d')),
            ts timestamptz NOT NULL,
            open double precision NOT NULL,
            high double precision NOT NULL,
            low double precision NOT NULL,
            close double precision NOT NULL,
            volume bigint NOT NULL,
            PRIMARY KEY (symbol, interval, ts)
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS price_bars")
