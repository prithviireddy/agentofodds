"""Run and paper-book storage. PostgresStore is the application store; MemoryStore serves tests."""
import copy
import threading
import uuid
from datetime import datetime, timezone

import psycopg
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb


class BookConflict(Exception):
    """A run already has a different paper book, or the proposal belongs to another run."""


def _book(run_id: str, proposal_id: str, plan) -> dict:
    return {"run_id": run_id, "proposal_id": proposal_id, "plan": plan}


def _check_book(existing: dict | None, run_id: str, proposal_id: str) -> dict:
    """Return the stored book when it matches the proposal; otherwise raise BookConflict."""
    if existing is None or existing["proposal_id"] != proposal_id:
        raise BookConflict(f"Run {run_id} already has a different paper book or the proposal is used elsewhere")
    return existing


class PostgresStore:
    """Stores runs and paper books in Postgres. Each call opens a short connection."""

    def __init__(self, url: str):
        self.url = url

    def upsert_user(self, google_sub: str, email: str, name: str | None) -> str:
        """Create the user for this Google subject, or refresh the stored profile. Returns the user_id."""
        with psycopg.connect(self.url) as conn:
            row = conn.execute(
                "INSERT INTO users (user_id, google_sub, email, name) VALUES (%s, %s, %s, %s) "
                "ON CONFLICT (google_sub) DO UPDATE SET email = EXCLUDED.email, name = EXCLUDED.name, "
                "last_login_at = now() RETURNING user_id",
                ("user-" + uuid.uuid4().hex, google_sub, email, name)).fetchone()
        return row[0]

    def get_user(self, user_id: str) -> dict | None:
        with psycopg.connect(self.url) as conn:
            row = conn.execute("SELECT user_id, email, name FROM users WHERE user_id = %s", (user_id,)).fetchone()
        return None if row is None else {"user_id": row[0], "email": row[1], "name": row[2]}

    def create_run(self, run_id: str, profile: str, user_id: str) -> None:
        with psycopg.connect(self.url) as conn:
            conn.execute("INSERT INTO runs (run_id, profile, status, user_id) VALUES (%s, %s, %s, %s)",
                         (run_id, profile, "running", user_id))

    def set_status(self, run_id: str, status: str) -> None:
        with psycopg.connect(self.url) as conn:
            conn.execute("UPDATE runs SET status = %s, updated_at = now() WHERE run_id = %s", (status, run_id))

    def get_run(self, run_id: str) -> dict | None:
        with psycopg.connect(self.url) as conn:
            row = conn.execute(
                "SELECT run_id, profile, status, created_at, updated_at, user_id FROM runs WHERE run_id = %s",
                (run_id,)).fetchone()
        if row is None:
            return None
        run_id, profile, status, created_at, updated_at, user_id = row
        return {"run_id": run_id, "profile": profile, "status": status,
                "created_at": created_at.isoformat(), "updated_at": updated_at.isoformat(), "user_id": user_id}

    def list_runs(self, user_id: str, limit: int) -> list[dict]:
        """The user's newest runs, newest first."""
        with psycopg.connect(self.url) as conn:
            rows = conn.execute(
                "SELECT run_id, profile, status, created_at FROM runs WHERE user_id = %s "
                "ORDER BY created_at DESC, run_id DESC LIMIT %s", (user_id, limit)).fetchall()
        return [{"run_id": r[0], "profile": r[1], "status": r[2], "created_at": r[3].isoformat()} for r in rows]

    def latest_book(self, user_id: str) -> dict | None:
        """The user's newest paper book with its run and opening time, or None."""
        with psycopg.connect(self.url) as conn:
            row = conn.execute(
                "SELECT p.run_id, r.profile, p.plan, p.created_at FROM paper_books p "
                "JOIN runs r ON r.run_id = p.run_id WHERE r.user_id = %s "
                "ORDER BY p.created_at DESC, p.run_id DESC LIMIT 1", (user_id,)).fetchone()
        if row is None:
            return None
        return {"run_id": row[0], "profile": row[1], "plan": row[2], "opened_at": row[3].isoformat()}

    def fail_interrupted_runs(self) -> int:
        """Runs still marked running after a server stop become failed. Other statuses are not touched."""
        with psycopg.connect(self.url) as conn:
            cursor = conn.execute(
                "UPDATE runs SET status = 'failed', updated_at = now() WHERE status = 'running'")
            return cursor.rowcount

    def open_book(self, run_id: str, proposal_id: str, plan: dict) -> dict:
        """Create the run's paper book once. Repeating the same proposal returns the stored book."""
        with psycopg.connect(self.url) as conn:
            row = self._select_book(conn, run_id, lock=True)
            if row is not None:
                return _check_book(_book(run_id, *row), run_id, proposal_id)
            try:
                with conn.transaction():  # savepoint: a failed insert leaves the outer transaction usable
                    conn.execute("INSERT INTO paper_books (run_id, proposal_id, plan) VALUES (%s, %s, %s)",
                                 (run_id, proposal_id, Jsonb(plan)))
                return _book(run_id, proposal_id, plan)
            except UniqueViolation:
                # A concurrent request for this run won, or the proposal belongs to another run.
                row = self._select_book(conn, run_id, lock=False)
                return _check_book(None if row is None else _book(run_id, *row), run_id, proposal_id)

    def get_book(self, run_id: str) -> dict | None:
        with psycopg.connect(self.url) as conn:
            row = self._select_book(conn, run_id, lock=False)
        return None if row is None else _book(run_id, *row)

    @staticmethod
    def _select_book(conn, run_id: str, *, lock: bool):
        suffix = " FOR UPDATE" if lock else ""
        row = conn.execute("SELECT proposal_id, plan FROM paper_books WHERE run_id = %s" + suffix, (run_id,)).fetchone()
        return None if row is None else (row[0], row[1])


class MemoryStore:
    """Dict-backed store with the same rules as PostgresStore. For tests without a database."""

    def __init__(self):
        self._runs: dict[str, dict] = {}
        self._books: dict[str, dict] = {}
        self._book_times: dict[str, str] = {}
        self._users: dict[str, dict] = {}  # user_id -> {"user_id", "google_sub", "email", "name"}
        self._lock = threading.Lock()

    def upsert_user(self, google_sub: str, email: str, name: str | None) -> str:
        with self._lock:
            for user in self._users.values():
                if user["google_sub"] == google_sub:
                    user["email"], user["name"] = email, name
                    return user["user_id"]
            user_id = "user-" + uuid.uuid4().hex
            self._users[user_id] = {"user_id": user_id, "google_sub": google_sub, "email": email, "name": name}
            return user_id

    def get_user(self, user_id: str) -> dict | None:
        with self._lock:
            user = self._users.get(user_id)
            return None if user is None else {"user_id": user_id, "email": user["email"], "name": user["name"]}

    def create_run(self, run_id: str, profile: str, user_id: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            self._runs[run_id] = {"run_id": run_id, "profile": profile, "status": "running",
                                  "created_at": now, "updated_at": now, "user_id": user_id}

    def set_status(self, run_id: str, status: str) -> None:
        with self._lock:
            self._runs[run_id]["status"] = status
            self._runs[run_id]["updated_at"] = datetime.now(timezone.utc).isoformat()

    def get_run(self, run_id: str) -> dict | None:
        with self._lock:
            run = self._runs.get(run_id)
            return None if run is None else dict(run)

    def open_book(self, run_id: str, proposal_id: str, plan: dict) -> dict:
        with self._lock:
            existing = self._books.get(run_id)
            if existing is not None:
                return copy.deepcopy(_check_book(existing, run_id, proposal_id))
            if any(book["proposal_id"] == proposal_id for book in self._books.values()):
                _check_book(None, run_id, proposal_id)
            book = _book(run_id, proposal_id, copy.deepcopy(plan))
            self._books[run_id] = book
            self._book_times[run_id] = datetime.now(timezone.utc).isoformat()
            return copy.deepcopy(book)

    def get_book(self, run_id: str) -> dict | None:
        with self._lock:
            book = self._books.get(run_id)
            return None if book is None else copy.deepcopy(book)

    def list_runs(self, user_id: str, limit: int) -> list[dict]:
        with self._lock:
            runs = [r for r in self._runs.values() if r["user_id"] == user_id]
        runs.sort(key=lambda r: (r["created_at"], r["run_id"]), reverse=True)
        return [{"run_id": r["run_id"], "profile": r["profile"], "status": r["status"],
                 "created_at": r["created_at"]} for r in runs[:limit]]

    def latest_book(self, user_id: str) -> dict | None:
        with self._lock:
            owned = [(self._book_times[run_id], run_id, book) for run_id, book in self._books.items()
                     if self._runs.get(run_id, {}).get("user_id") == user_id]
            if not owned:
                return None
            opened_at, run_id, book = max(owned, key=lambda item: (item[0], item[1]))
            return {"run_id": run_id, "profile": self._runs[run_id]["profile"], "plan": copy.deepcopy(book["plan"]),
                    "opened_at": opened_at}

    def fail_interrupted_runs(self) -> int:
        count = 0
        with self._lock:
            for run in self._runs.values():
                if run["status"] == "running":
                    run["status"] = "failed"
                    count += 1
        return count
