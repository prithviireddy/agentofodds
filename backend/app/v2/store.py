"""Run, portfolio and paper-book storage. PostgresStore is the application store; MemoryStore serves tests."""
import copy
import hashlib
import threading
import uuid
from datetime import datetime, timezone

import psycopg
from psycopg.errors import UniqueViolation
from psycopg.types.json import Jsonb

DEFAULT_PORTFOLIO_NAME = "My portfolio"


class BookConflict(Exception):
    """A run already has a different paper book, or the proposal belongs to another run."""


class PortfolioNameTaken(Exception):
    """An active portfolio of the same user already has this name, ignoring case."""


def default_portfolio_id(user_id: str) -> str:
    """Deterministic id of the user's first portfolio, so two requests that create it at once make the same row."""
    return "pf-" + hashlib.md5(user_id.encode()).hexdigest()


def _book(run_id: str, proposal_id: str, plan) -> dict:
    return {"run_id": run_id, "proposal_id": proposal_id, "plan": plan}


def _check_book(existing: dict | None, run_id: str, proposal_id: str) -> dict:
    """Return the stored book when it matches the proposal; otherwise raise BookConflict."""
    if existing is None or existing["proposal_id"] != proposal_id:
        raise BookConflict(f"Run {run_id} already has a different paper book or the proposal is used elsewhere")
    return existing


# Active portfolios of one user, oldest first, with the run count, newest run and whether a book exists.
LIST_PORTFOLIOS_SQL = """
    SELECT p.portfolio_id, p.name, p.created_at,
           (SELECT count(*) FROM runs r WHERE r.portfolio_id = p.portfolio_id) AS run_count,
           lr.run_id, lr.status, lr.created_at AS run_created_at,
           EXISTS (SELECT 1 FROM paper_books b JOIN runs r ON r.run_id = b.run_id
                   WHERE r.portfolio_id = p.portfolio_id) AS has_book
    FROM portfolios p
    LEFT JOIN LATERAL (SELECT r.run_id, r.status, r.created_at FROM runs r
                       WHERE r.portfolio_id = p.portfolio_id
                       ORDER BY r.created_at DESC, r.run_id DESC LIMIT 1) lr ON true
    WHERE p.user_id = %s AND p.archived_at IS NULL
    ORDER BY p.created_at, p.portfolio_id
"""


def _summary(row) -> dict:
    portfolio_id, name, created_at, run_count, run_id, status, run_created_at, has_book = row
    latest = None if run_id is None else {"run_id": run_id, "status": status,
                                          "created_at": run_created_at.isoformat()}
    return {"portfolio_id": portfolio_id, "name": name, "created_at": created_at.isoformat(),
            "run_count": int(run_count), "latest_run": latest, "has_book": bool(has_book)}


class PostgresStore:
    """Stores users, portfolios, runs and paper books in Postgres. Each call opens a short connection."""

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

    def ensure_default_portfolio(self, user_id: str) -> None:
        """Create the user's "My portfolio" when the user has no portfolio at all. Safe when two requests race:
        both insert the same deterministic id and the second one does nothing."""
        with psycopg.connect(self.url) as conn:
            conn.execute(
                "INSERT INTO portfolios (portfolio_id, user_id, name) "
                "SELECT 'pf-' || md5(%s), %s, %s WHERE NOT EXISTS "
                "(SELECT 1 FROM portfolios WHERE user_id = %s) ON CONFLICT DO NOTHING",
                (user_id, user_id, DEFAULT_PORTFOLIO_NAME, user_id))

    def create_portfolio(self, portfolio_id: str, user_id: str, name: str) -> None:
        with psycopg.connect(self.url) as conn:
            try:
                with conn.transaction():
                    conn.execute("INSERT INTO portfolios (portfolio_id, user_id, name) VALUES (%s, %s, %s)",
                                 (portfolio_id, user_id, name))
            except UniqueViolation as exc:
                raise PortfolioNameTaken(name) from exc

    def get_portfolio(self, portfolio_id: str) -> dict | None:
        """The portfolio in any state (active or archived), or None when the id is unknown."""
        with psycopg.connect(self.url) as conn:
            row = conn.execute(
                "SELECT portfolio_id, user_id, name, created_at, archived_at FROM portfolios WHERE portfolio_id = %s",
                (portfolio_id,)).fetchone()
        if row is None:
            return None
        return {"portfolio_id": row[0], "user_id": row[1], "name": row[2], "created_at": row[3].isoformat(),
                "archived_at": None if row[4] is None else row[4].isoformat()}

    def list_portfolios(self, user_id: str) -> list[dict]:
        """The user's active portfolios, oldest first, with their run count, newest run and book flag."""
        with psycopg.connect(self.url) as conn:
            rows = conn.execute(LIST_PORTFOLIOS_SQL, (user_id,)).fetchall()
        return [_summary(row) for row in rows]

    def rename_portfolio(self, portfolio_id: str, name: str) -> None:
        with psycopg.connect(self.url) as conn:
            try:
                with conn.transaction():
                    conn.execute("UPDATE portfolios SET name = %s WHERE portfolio_id = %s AND archived_at IS NULL",
                                 (name, portfolio_id))
            except UniqueViolation as exc:
                raise PortfolioNameTaken(name) from exc

    def archive_portfolio(self, portfolio_id: str) -> None:
        """Hide the portfolio. Its runs and books stay."""
        with psycopg.connect(self.url) as conn:
            conn.execute("UPDATE portfolios SET archived_at = now() WHERE portfolio_id = %s AND archived_at IS NULL",
                         (portfolio_id,))

    def create_run(self, run_id: str, profile: str, user_id: str, portfolio_id: str) -> None:
        with psycopg.connect(self.url) as conn:
            conn.execute("INSERT INTO runs (run_id, profile, status, user_id, portfolio_id) "
                         "VALUES (%s, %s, %s, %s, %s)",
                         (run_id, profile, "running", user_id, portfolio_id))

    def set_status(self, run_id: str, status: str) -> None:
        with psycopg.connect(self.url) as conn:
            conn.execute("UPDATE runs SET status = %s, updated_at = now() WHERE run_id = %s", (status, run_id))

    def get_run(self, run_id: str) -> dict | None:
        with psycopg.connect(self.url) as conn:
            row = conn.execute(
                "SELECT run_id, profile, status, created_at, updated_at, user_id, portfolio_id "
                "FROM runs WHERE run_id = %s", (run_id,)).fetchone()
        if row is None:
            return None
        run_id, profile, status, created_at, updated_at, user_id, portfolio_id = row
        return {"run_id": run_id, "profile": profile, "status": status,
                "created_at": created_at.isoformat(), "updated_at": updated_at.isoformat(), "user_id": user_id,
                "portfolio_id": portfolio_id}

    def list_runs(self, portfolio_id: str, limit: int) -> list[dict]:
        """The portfolio's newest runs, newest first."""
        with psycopg.connect(self.url) as conn:
            rows = conn.execute(
                "SELECT run_id, profile, status, created_at FROM runs WHERE portfolio_id = %s "
                "ORDER BY created_at DESC, run_id DESC LIMIT %s", (portfolio_id, limit)).fetchall()
        return [{"run_id": r[0], "profile": r[1], "status": r[2], "created_at": r[3].isoformat()} for r in rows]

    def latest_book(self, portfolio_id: str) -> dict | None:
        """The portfolio's newest paper book with its run and opening time, or None."""
        with psycopg.connect(self.url) as conn:
            row = conn.execute(
                "SELECT p.run_id, r.profile, p.plan, p.created_at FROM paper_books p "
                "JOIN runs r ON r.run_id = p.run_id WHERE r.portfolio_id = %s "
                "ORDER BY p.created_at DESC, p.run_id DESC LIMIT 1", (portfolio_id,)).fetchone()
        if row is None:
            return None
        return {"run_id": row[0], "profile": row[1], "plan": row[2], "opened_at": row[3].isoformat()}

    def latest_books(self, portfolio_ids) -> dict[str, dict]:
        """The newest paper book of each portfolio that has one, in one query: {portfolio_id: book}."""
        ids = list(dict.fromkeys(portfolio_ids))
        if not ids:
            return {}
        with psycopg.connect(self.url) as conn:
            rows = conn.execute(
                "SELECT DISTINCT ON (r.portfolio_id) r.portfolio_id, p.run_id, r.profile, p.plan, p.created_at "
                "FROM paper_books p JOIN runs r ON r.run_id = p.run_id WHERE r.portfolio_id = ANY(%s) "
                "ORDER BY r.portfolio_id, p.created_at DESC, p.run_id DESC", (ids,)).fetchall()
        return {row[0]: {"run_id": row[1], "profile": row[2], "plan": row[3], "opened_at": row[4].isoformat()}
                for row in rows}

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
        self._portfolios: dict[str, dict] = {}  # portfolio_id -> {"portfolio_id", "user_id", "name", ...}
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

    def ensure_default_portfolio(self, user_id: str) -> None:
        with self._lock:
            if any(p["user_id"] == user_id for p in self._portfolios.values()):
                return
            self._insert_portfolio(default_portfolio_id(user_id), user_id, DEFAULT_PORTFOLIO_NAME)

    def create_portfolio(self, portfolio_id: str, user_id: str, name: str) -> None:
        with self._lock:
            self._insert_portfolio(portfolio_id, user_id, name)

    def _insert_portfolio(self, portfolio_id: str, user_id: str, name: str) -> None:
        """Caller holds the lock."""
        if self._name_taken(user_id, name, exclude=None):
            raise PortfolioNameTaken(name)
        self._portfolios[portfolio_id] = {"portfolio_id": portfolio_id, "user_id": user_id, "name": name,
                                          "created_at": datetime.now(timezone.utc), "archived_at": None}

    def _name_taken(self, user_id: str, name: str, exclude: str | None) -> bool:
        """Caller holds the lock. Compares active portfolios of the user, ignoring case."""
        return any(p["user_id"] == user_id and p["archived_at"] is None and p["portfolio_id"] != exclude
                   and p["name"].lower() == name.lower() for p in self._portfolios.values())

    def get_portfolio(self, portfolio_id: str) -> dict | None:
        with self._lock:
            portfolio = self._portfolios.get(portfolio_id)
            return None if portfolio is None else self._public_portfolio(portfolio)

    @staticmethod
    def _public_portfolio(portfolio: dict) -> dict:
        archived = portfolio["archived_at"]
        return {"portfolio_id": portfolio["portfolio_id"], "user_id": portfolio["user_id"],
                "name": portfolio["name"], "created_at": portfolio["created_at"].isoformat(),
                "archived_at": None if archived is None else archived.isoformat()}

    def list_portfolios(self, user_id: str) -> list[dict]:
        with self._lock:
            active = [p for p in self._portfolios.values() if p["user_id"] == user_id and p["archived_at"] is None]
            active.sort(key=lambda p: (p["created_at"], p["portfolio_id"]))
            result = []
            for portfolio in active:
                runs = [r for r in self._runs.values() if r["portfolio_id"] == portfolio["portfolio_id"]]
                runs.sort(key=lambda r: (r["created_at"], r["run_id"]), reverse=True)
                run_ids = {r["run_id"] for r in runs}
                latest = None
                if runs:
                    latest = {"run_id": runs[0]["run_id"], "status": runs[0]["status"],
                              "created_at": runs[0]["created_at"]}
                result.append({"portfolio_id": portfolio["portfolio_id"], "name": portfolio["name"],
                               "created_at": portfolio["created_at"].isoformat(), "run_count": len(runs),
                               "latest_run": latest, "has_book": any(run_id in self._books for run_id in run_ids)})
            return result

    def rename_portfolio(self, portfolio_id: str, name: str) -> None:
        with self._lock:
            portfolio = self._portfolios[portfolio_id]
            if self._name_taken(portfolio["user_id"], name, exclude=portfolio_id):
                raise PortfolioNameTaken(name)
            portfolio["name"] = name

    def archive_portfolio(self, portfolio_id: str) -> None:
        with self._lock:
            portfolio = self._portfolios[portfolio_id]
            if portfolio["archived_at"] is None:
                portfolio["archived_at"] = datetime.now(timezone.utc)

    def create_run(self, run_id: str, profile: str, user_id: str, portfolio_id: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            self._runs[run_id] = {"run_id": run_id, "profile": profile, "status": "running",
                                  "created_at": now, "updated_at": now, "user_id": user_id,
                                  "portfolio_id": portfolio_id}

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

    def list_runs(self, portfolio_id: str, limit: int) -> list[dict]:
        with self._lock:
            runs = [r for r in self._runs.values() if r["portfolio_id"] == portfolio_id]
        runs.sort(key=lambda r: (r["created_at"], r["run_id"]), reverse=True)
        return [{"run_id": r["run_id"], "profile": r["profile"], "status": r["status"],
                 "created_at": r["created_at"]} for r in runs[:limit]]

    def latest_book(self, portfolio_id: str) -> dict | None:
        with self._lock:
            owned = [(self._book_times[run_id], run_id, book) for run_id, book in self._books.items()
                     if self._runs.get(run_id, {}).get("portfolio_id") == portfolio_id]
            if not owned:
                return None
            opened_at, run_id, book = max(owned, key=lambda item: (item[0], item[1]))
            return {"run_id": run_id, "profile": self._runs[run_id]["profile"], "plan": copy.deepcopy(book["plan"]),
                    "opened_at": opened_at}

    def latest_books(self, portfolio_ids) -> dict[str, dict]:
        return {pid: book for pid in dict.fromkeys(portfolio_ids)
                if (book := self.latest_book(pid)) is not None}

    def fail_interrupted_runs(self) -> int:
        count = 0
        with self._lock:
            for run in self._runs.values():
                if run["status"] == "running":
                    run["status"] = "failed"
                    count += 1
        return count
