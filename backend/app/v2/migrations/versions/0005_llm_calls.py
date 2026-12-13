"""LLM usage log (FEAT-0008): one row per provider request, with tokens, estimated cost and status.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-13

Additive only. Stores no prompts, replies or keys. run_id has no foreign key, so usage from runs
that are later removed still counts toward spending.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0005"
down_revision: Union[str, None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE llm_calls (
            call_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            created_at timestamptz NOT NULL DEFAULT now(),
            provider text NOT NULL,
            model text NOT NULL,
            purpose text NOT NULL,
            run_id text NULL,
            symbol text NULL,
            status text NOT NULL CHECK (status IN ('ok', 'invalid_output', 'truncated', 'refused', 'error', 'uncertain')),
            input_tokens bigint NOT NULL DEFAULT 0,
            output_tokens bigint NOT NULL DEFAULT 0,
            cache_read_tokens bigint NOT NULL DEFAULT 0,
            cache_write_tokens bigint NOT NULL DEFAULT 0,
            cost_usd numeric(14,8) NULL,
            duration_ms integer NOT NULL
        )
    """)
    op.execute("CREATE INDEX llm_calls_created_at_idx ON llm_calls (created_at)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS llm_calls")
