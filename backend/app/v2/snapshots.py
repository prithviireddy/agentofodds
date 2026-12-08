"""Raw source snapshots in Postgres. Each call opens a short connection, like store.PostgresStore."""
import hashlib

import psycopg
from psycopg.types.json import Jsonb


class SnapshotStore:
    def __init__(self, url: str):
        self.url = url

    def save(self, source: str, symbol: str, kind: str, params: dict, payload: bytes,
             library_version: str | None = None) -> str:
        """Store the payload once per (source, symbol, kind, sha256). Return the payload's sha256."""
        digest = hashlib.sha256(payload).hexdigest()
        with psycopg.connect(self.url) as conn:
            conn.execute(
                "INSERT INTO source_snapshots (source, symbol, kind, params, library_version, sha256, payload) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (source, symbol, kind, sha256) DO NOTHING",
                (source, symbol, kind, Jsonb(params), library_version, digest, payload))
        return digest

    def latest(self, source: str, symbol: str, kind: str) -> dict | None:
        """Return the newest stored snapshot of this kind, or None."""
        with psycopg.connect(self.url) as conn:
            row = conn.execute(
                "SELECT sha256, params, fetched_at, library_version, payload FROM source_snapshots "
                "WHERE source = %s AND symbol = %s AND kind = %s ORDER BY fetched_at DESC, id DESC LIMIT 1",
                (source, symbol, kind)).fetchone()
        if row is None:
            return None
        sha256, params, fetched_at, library_version, payload = row
        return {"sha256": sha256, "params": params, "fetched_at": fetched_at.isoformat(),
                "library_version": library_version, "payload": bytes(payload)}

    def counts(self) -> dict[str, dict[str, int]]:
        """Return {symbol: {"source:kind": number of stored snapshots}}."""
        with psycopg.connect(self.url) as conn:
            rows = conn.execute(
                "SELECT symbol, source || ':' || kind, count(*) FROM source_snapshots GROUP BY symbol, 2 "
                "ORDER BY symbol, 2").fetchall()
        result: dict[str, dict[str, int]] = {}
        for symbol, label, n in rows:
            result.setdefault(symbol, {})[label] = n
        return result
