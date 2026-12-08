"""Phase 2 schema: raw source snapshots and pgvector passages with query vectors.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-08

"""
from typing import Sequence, Union

from alembic import op

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("""
        CREATE TABLE source_snapshots (
            id bigserial PRIMARY KEY,
            source text NOT NULL,
            symbol text NOT NULL,
            kind text NOT NULL,
            params jsonb NOT NULL,
            fetched_at timestamptz NOT NULL DEFAULT now(),
            library_version text,
            sha256 text NOT NULL,
            payload bytea NOT NULL,
            UNIQUE (source, symbol, kind, sha256)
        )
    """)
    op.execute("""
        CREATE TABLE passages (
            index_key text NOT NULL,
            passage_id text NOT NULL,
            symbol text NOT NULL,
            filing_id text NOT NULL,
            section text NOT NULL,
            filed date NOT NULL,
            source_url text NOT NULL,
            text text NOT NULL,
            embedding vector(1536) NOT NULL,
            PRIMARY KEY (index_key, passage_id)
        )
    """)
    op.execute("""
        CREATE TABLE query_vectors (
            index_key text NOT NULL,
            query_id text NOT NULL,
            query text NOT NULL,
            embedding vector(1536) NOT NULL,
            PRIMARY KEY (index_key, query_id)
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS query_vectors")
    op.execute("DROP TABLE IF EXISTS passages")
    op.execute("DROP TABLE IF EXISTS source_snapshots")
