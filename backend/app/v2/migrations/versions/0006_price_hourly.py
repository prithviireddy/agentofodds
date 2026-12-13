"""Hourly price bars for the scroll-back history (FEAT-0007): allow interval '1h' in price_bars.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-13

Additive only: the CHECK constraint is replaced by one that also allows '1h'. The downgrade deletes the '1h' rows first,
so the old constraint can be restored.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0006"
down_revision: Union[str, None] = "0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# The interval CHECK is found by its definition, not by a guessed name, because Postgres names inline checks itself.
DROP_INTERVAL_CHECK = """
    DO $$
    DECLARE check_name text;
    BEGIN
        SELECT conname INTO STRICT check_name FROM pg_constraint
        WHERE conrelid = 'price_bars'::regclass AND contype = 'c' AND pg_get_constraintdef(oid) LIKE '%interval%';
        EXECUTE format('ALTER TABLE price_bars DROP CONSTRAINT %I', check_name);
    END $$
"""


def upgrade() -> None:
    op.execute(DROP_INTERVAL_CHECK)
    op.execute("ALTER TABLE price_bars ADD CONSTRAINT price_bars_interval_check "
               "CHECK (interval IN ('1m', '5m', '1h', '1d'))")


def downgrade() -> None:
    op.execute("DELETE FROM price_bars WHERE interval = '1h'")
    op.execute(DROP_INTERVAL_CHECK)
    op.execute("ALTER TABLE price_bars ADD CONSTRAINT price_bars_interval_check "
               "CHECK (interval IN ('1m', '5m', '1d'))")
