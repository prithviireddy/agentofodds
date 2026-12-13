"""Searchable 10-K passages in pgvector. Search is an exact cosine scan filtered by symbol and filed date."""
import datetime

import numpy as np
import psycopg
from pgvector.psycopg import register_vector


class IndexMismatch(Exception):
    """The query's embedding index has no stored passages (model, dimensions, chunker or corpus differ)."""


def chunk_words(text: str, size: int = 180, overlap: int = 30) -> list[str]:
    """Split on whitespace into windows of `size` words, stepping by `size - overlap`, as v1 does."""
    words = text.split()
    step = size - overlap
    chunks = []
    for start in range(0, len(words), step):
        chunk = " ".join(words[start:start + size]).strip()
        if chunk:
            chunks.append(chunk)
        if start + size >= len(words):
            break
    return chunks


class PassageStore:
    def __init__(self, url: str):
        self.url = url

    def _connect(self):
        conn = psycopg.connect(self.url)
        register_vector(conn)  # needs the vector extension, which migration 0002 creates
        return conn

    def existing_ids(self, index_key: str) -> set[str]:
        with self._connect() as conn:
            rows = conn.execute("SELECT passage_id FROM passages WHERE index_key = %s", (index_key,)).fetchall()
        return {row[0] for row in rows}

    def add(self, index_key: str, rows: list[dict]) -> None:
        """Insert passages; a passage_id that already exists in this index is left unchanged."""
        if not rows:
            return
        with self._connect() as conn:
            for row in rows:
                conn.execute(
                    "INSERT INTO passages (index_key, passage_id, symbol, filing_id, section, filed, source_url, text, embedding) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (index_key, passage_id) DO NOTHING",
                    (index_key, row["passage_id"], row["symbol"], row["filing_id"], row["section"],
                     datetime.date.fromisoformat(row["filed"]), row["source_url"], row["text"],
                     np.array(row["embedding"], dtype=np.float32)))

    def save_query(self, index_key: str, query_id: str, query: str, embedding: list[float]) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO query_vectors (index_key, query_id, query, embedding) VALUES (%s, %s, %s, %s) "
                "ON CONFLICT (index_key, query_id) DO UPDATE SET query = EXCLUDED.query, embedding = EXCLUDED.embedding",
                (index_key, query_id, query, np.array(embedding, dtype=np.float32)))

    def query_vector(self, index_key: str, query_id: str) -> list[float] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT embedding FROM query_vectors WHERE index_key = %s AND query_id = %s",
                               (index_key, query_id)).fetchone()
        return None if row is None else [float(value) for value in row[0].to_list()]

    def search(self, index_key: str, symbol: str, cutoff_date: str, embedding: list[float], k: int = 5,
               filing_id: str | None = None) -> list[dict]:
        """Return the k closest passages for one symbol filed on or before cutoff_date, nearest first.

        With filing_id, only passages of that one filing (accession) are searched (FEAT-0006: latest 10-K only).
        """
        query = np.array(embedding, dtype=np.float32)
        cutoff = datetime.date.fromisoformat(cutoff_date)
        filing_sql = " AND filing_id = %s" if filing_id is not None else ""
        filing_params = (filing_id,) if filing_id is not None else ()
        with self._connect() as conn:
            found = conn.execute("SELECT 1 FROM passages WHERE index_key = %s LIMIT 1", (index_key,)).fetchone()
            if found is None:
                raise IndexMismatch("index_mismatch: no passages for this embedding index")
            rows = conn.execute(
                "SELECT passage_id, symbol, filing_id, section, filed, source_url, text, embedding <=> %s AS distance "
                "FROM passages WHERE index_key = %s AND symbol = %s AND filed <= %s" + filing_sql +
                " ORDER BY embedding <=> %s LIMIT %s",
                (query, index_key, symbol, cutoff, *filing_params, query, k)).fetchall()
        return [{"passage_id": r[0], "symbol": r[1], "filing_id": r[2], "section": r[3], "filed": r[4].isoformat(),
                 "source_url": r[5], "text": r[6], "distance": float(r[7])} for r in rows]
