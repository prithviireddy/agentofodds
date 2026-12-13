"""Tests for FEAT-0012 multiple portfolios: migration 0007, store rules, API ownership and rules, and parallel isolation.

Offline tests use MemoryStore, FixtureLLM and a stubbed OAuth client. Database classes use only AOO_TEST_DATABASE_URL and
skip when it is not set.
"""
import hashlib
import threading
import time
import unittest
import uuid
from datetime import UTC, datetime
from fractions import Fraction

import psycopg
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from backend.app.llm import usage
from backend.app.llm.fixture import FixtureLLM
from backend.app.llm.usage import UsageEvent
from backend.app.v2 import db, fixture_data, settings
from backend.app.v2.api import create_app
from backend.app.v2.auth import AuthSettings
from backend.app.v2.graph import build_graph
from backend.app.v2.service import RunService
from backend.app.v2.store import MemoryStore, PortfolioNameTaken, PostgresStore, default_portfolio_id

BASE_URL = "http://localhost:8770"
AUTH = AuthSettings(public_url=BASE_URL, session_secret="test-secret", client_id="cid", client_secret="csec",
                    allowed_emails=frozenset())
URL = None
DEFAULT_NAME = "My portfolio"


def setUpModule():
    global URL
    settings.load_env()
    URL = settings.database_url(test=True)
    if not URL:
        return
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS paper_books, price_bars, llm_calls, runs, portfolios, users, passages, "
                     "query_vectors, source_snapshots, alembic_version")
    db.upgrade(URL)


class FakeOAuth:
    """Stands in for Google sign-in: each test sets the identity the callback will read."""

    def __init__(self):
        self.userinfo = {}

    async def authorize_access_token(self, request):
        return {"userinfo": self.userinfo}


class GatedLLM(FixtureLLM):
    """Scripted model that can hold every call until a gate opens, and records usage like the real adapters do.
    `in_flight` and `peak` count calls running at the same time."""

    def __init__(self, responder, gate=None):
        super().__init__(responder)
        self.gate = gate
        self.lock = threading.Lock()
        self.in_flight = 0
        self.peak = 0

    def generate_json(self, *, role, system, user, schema, max_output_tokens):
        with self.lock:
            self.in_flight += 1
            self.peak = max(self.peak, self.in_flight)
        try:
            if self.gate is not None:
                self.gate.wait(15)
            time.sleep(0.03)  # a slow model: runs overlap in time
            usage.record(UsageEvent(provider="fixture", model="fixture-scripted", purpose=role, status="ok",
                                    input_tokens=10, output_tokens=5, duration_ms=30))
            return super().generate_json(role=role, system=system, user=user, schema=schema,
                                         max_output_tokens=max_output_tokens)
        finally:
            with self.lock:
                self.in_flight -= 1


class FlatPrices:
    """Price stub for the value tests: every purchase close is 100 and the last price is 125."""

    def daily_close(self, symbol, day):
        return Fraction(100)

    def quote(self, symbol):
        return {"last_price": 125.0, "last_bar_at": datetime(2026, 12, 11, 20, 0, tzinfo=UTC)}


def build(background=False, llm=None, prices=None):
    store = MemoryStore()
    graph = build_graph(llm or FixtureLLM(fixture_data.default_responder), store, InMemorySaver())
    service = RunService(graph, store, background=background, prices=prices)
    fake = FakeOAuth()
    return store, service, create_app(service, AUTH, fake), fake


def signed_in(app, fake, sub="sub-a", email="a@example.com"):
    client = TestClient(app, base_url=BASE_URL)
    fake.userinfo = {"sub": sub, "email": email, "email_verified": True, "name": sub}
    response = client.get("/auth/callback?code=x&state=y", follow_redirects=False)
    assert response.status_code == 302, response.status_code
    return client


# --- migration 0007 ----------------------------------------------------------------------------------------------

class MigrationTests(unittest.TestCase):
    def setUp(self):
        if not URL:
            self.skipTest("AOO_TEST_DATABASE_URL is not set")

    def test_data_step_gives_each_user_my_portfolio_and_moves_their_runs(self):
        from alembic import command
        config = db._config(URL)
        command.downgrade(config, "0006")  # drops the table and the column, as the downgrade must
        try:
            with psycopg.connect(URL) as conn:
                self.assertIsNone(conn.execute("SELECT to_regclass('portfolios')").fetchone()[0])
                self.assertEqual(conn.execute("SELECT count(*) FROM information_schema.columns WHERE "
                                              "table_name = 'runs' AND column_name = 'portfolio_id'").fetchone()[0], 0)
            with_runs, without_runs = "user-mig-a-" + uuid.uuid4().hex, "user-mig-b-" + uuid.uuid4().hex
            with psycopg.connect(URL, autocommit=True) as conn:
                for user_id in (with_runs, without_runs):
                    conn.execute("INSERT INTO users (user_id, google_sub, email) VALUES (%s, %s, %s)",
                                 (user_id, "sub-" + user_id, user_id + "@example.com"))
                run_ids = ["run-mig-" + uuid.uuid4().hex for _ in range(3)]
                for run_id, user_id in ((run_ids[0], with_runs), (run_ids[1], with_runs), (run_ids[2], None)):
                    conn.execute("INSERT INTO runs (run_id, profile, status, user_id) VALUES (%s, 'moderate', 'completed', %s)",
                                 (run_id, user_id))
        finally:
            command.upgrade(config, "head")
        self.assertEqual(db.current_revision(URL), "0007")
        expected = "pf-" + hashlib.md5(with_runs.encode()).hexdigest()
        self.assertEqual(expected, default_portfolio_id(with_runs))
        with psycopg.connect(URL) as conn:
            for user_id in (with_runs, without_runs):
                rows = conn.execute("SELECT portfolio_id, name FROM portfolios WHERE user_id = %s", (user_id,)).fetchall()
                self.assertEqual(rows, [(default_portfolio_id(user_id), DEFAULT_NAME)])
            moved = conn.execute("SELECT run_id, portfolio_id FROM runs WHERE run_id = ANY(%s) ORDER BY run_id",
                                 (run_ids,)).fetchall()
        by_run = dict(moved)
        self.assertEqual(by_run[run_ids[0]], expected)
        self.assertEqual(by_run[run_ids[1]], expected)
        self.assertIsNone(by_run[run_ids[2]])  # a run without a user stays out of every portfolio


# --- store rules, run against both stores ------------------------------------------------------------------------

class PortfolioStoreCases:
    """Rules every store must follow. Subclasses set self.store."""

    def new_user(self):
        return self.store.upsert_user("sub-" + uuid.uuid4().hex, "u@example.com", "U")

    def new_run(self, user_id, portfolio_id):
        run_id = "run-" + uuid.uuid4().hex
        self.store.create_run(run_id, "moderate", user_id, portfolio_id)
        return run_id

    def test_default_portfolio_is_created_once_and_named_my_portfolio(self):
        user = self.new_user()
        self.store.ensure_default_portfolio(user)
        self.store.ensure_default_portfolio(user)
        listed = self.store.list_portfolios(user)
        self.assertEqual([p["name"] for p in listed], [DEFAULT_NAME])
        self.assertEqual(listed[0]["portfolio_id"], default_portfolio_id(user))

    def test_two_requests_creating_the_default_at_once_make_one(self):
        user = self.new_user()
        barrier = threading.Barrier(4)
        errors = []

        def first_read():
            try:
                barrier.wait()
                self.store.ensure_default_portfolio(user)
            except Exception as exc:  # collected and re-raised in the test thread
                errors.append(exc)

        threads = [threading.Thread(target=first_read) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(15)
        self.assertEqual(errors, [])
        self.assertEqual([p["name"] for p in self.store.list_portfolios(user)], [DEFAULT_NAME])

    def test_names_are_unique_ignoring_case_and_archived_names_are_free(self):
        user = self.new_user()
        self.store.create_portfolio("pf-1-" + uuid.uuid4().hex, user, "Growth")
        first = self.store.list_portfolios(user)[0]["portfolio_id"]
        with self.assertRaises(PortfolioNameTaken):
            self.store.create_portfolio("pf-2-" + uuid.uuid4().hex, user, "growth")
        self.store.rename_portfolio(first, "GROWTH")  # renaming a portfolio to its own name in other case is fine
        self.store.archive_portfolio(first)
        self.store.create_portfolio("pf-3-" + uuid.uuid4().hex, user, "Growth")
        self.assertEqual([p["name"] for p in self.store.list_portfolios(user)], ["Growth"])

    def test_list_is_oldest_first_with_run_count_latest_run_and_book_flag(self):
        user = self.new_user()
        self.store.ensure_default_portfolio(user)
        newer = "pf-" + uuid.uuid4().hex
        self.store.create_portfolio(newer, user, "Second")
        first_run = self.new_run(user, newer)
        second_run = self.new_run(user, newer)
        listed = self.store.list_portfolios(user)
        self.assertEqual([p["portfolio_id"] for p in listed], [default_portfolio_id(user), newer])
        self.assertEqual(listed[0]["run_count"], 0)
        self.assertIsNone(listed[0]["latest_run"])
        self.assertEqual((listed[1]["run_count"], listed[1]["latest_run"]["run_id"], listed[1]["has_book"]),
                         (2, second_run, False))
        self.assertIsNone(self.store.latest_book(newer))
        self.store.open_book(first_run, "prop-" + uuid.uuid4().hex, {"balances": {"cash": "1"}})
        self.assertTrue(self.store.list_portfolios(user)[1]["has_book"])
        self.assertEqual(self.store.latest_book(newer)["run_id"], first_run)

    def test_books_and_runs_are_listed_per_portfolio(self):
        user = self.new_user()
        self.store.ensure_default_portfolio(user)
        other = "pf-" + uuid.uuid4().hex
        self.store.create_portfolio(other, user, "Other")
        mine = self.new_run(user, default_portfolio_id(user))
        theirs = self.new_run(user, other)
        self.assertEqual([r["run_id"] for r in self.store.list_runs(default_portfolio_id(user), 30)], [mine])
        self.assertEqual([r["run_id"] for r in self.store.list_runs(other, 30)], [theirs])
        self.store.open_book(mine, "prop-a-" + uuid.uuid4().hex, {"balances": {"cash": "1"}})
        self.store.open_book(theirs, "prop-b-" + uuid.uuid4().hex, {"balances": {"cash": "2"}})
        self.assertEqual(self.store.latest_book(default_portfolio_id(user))["plan"]["balances"]["cash"], "1")
        self.assertEqual(self.store.latest_book(other)["plan"]["balances"]["cash"], "2")


class MemoryPortfolioStoreTests(PortfolioStoreCases, unittest.TestCase):
    def setUp(self):
        self.store = MemoryStore()


class PostgresPortfolioStoreTests(PortfolioStoreCases, unittest.TestCase):
    def setUp(self):
        if not URL:
            self.skipTest("AOO_TEST_DATABASE_URL is not set")
        self.store = PostgresStore(URL)

    def new_run(self, user_id, portfolio_id):
        self.store.ensure_default_portfolio(user_id)  # the foreign key needs the portfolio row
        return super().new_run(user_id, portfolio_id)


# --- API: ownership, names, archive, per-portfolio runs, values ---------------------------------------------------

class PortfolioApiTests(unittest.TestCase):
    def setUp(self):
        self.store, self.service, self.app, self.fake = build()
        self.client = signed_in(self.app, self.fake, "sub-a", "a@example.com")
        self.other = signed_in(self.app, self.fake, "sub-b", "b@example.com")

    def listed(self, client=None):
        return (client or self.client).get("/api/v2/portfolios").json()["portfolios"]

    def create(self, name, client=None):
        response = (client or self.client).post("/api/v2/portfolios", json={"name": name})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def start(self, portfolio_id=None, client=None, **extra):
        body = {"profile": "moderate", **extra}
        if portfolio_id is not None:
            body["portfolio_id"] = portfolio_id
        return (client or self.client).post("/api/v2/runs", json=body)

    def test_new_user_gets_my_portfolio_at_sign_in(self):
        user_id = self.store.upsert_user("sub-a", "a@example.com", "sub-a")  # the same user the sign-in created
        self.assertEqual([p["name"] for p in self.store.list_portfolios(user_id)], [DEFAULT_NAME])
        portfolios = self.listed()
        self.assertEqual([(p["name"], p["run_count"], p["latest_run"], p["has_book"], p["value"], p["gain_pct"])
                          for p in portfolios], [(DEFAULT_NAME, 0, None, False, None, None)])

    def test_create_returns_201_with_the_object_and_trims_the_name(self):
        created = self.create("  Trade ideas  ")
        self.assertEqual((created["name"], created["run_count"], created["latest_run"], created["has_book"]),
                         ("Trade ideas", 0, None, False))
        self.assertEqual(set(created), {"portfolio_id", "name", "created_at", "run_count", "latest_run", "has_book",
                                        "value", "gain_pct"})

    def test_name_rules_refuse_blank_long_and_control_characters(self):
        for bad in ("   ", "x" * 41, "a\tb", "line\nbreak"):
            response = self.client.post("/api/v2/portfolios", json={"name": bad})
            self.assertEqual(response.status_code, 422, bad)
            self.assertEqual(response.json()["error"]["status"], "invalid_name")
        self.assertEqual(self.create("x" * 40)["name"], "x" * 40)

    def test_duplicate_names_ignoring_case_are_refused(self):
        first = self.create("Growth")
        response = self.client.post("/api/v2/portfolios", json={"name": "growth"})
        self.assertEqual((response.status_code, response.json()["error"]["status"]), (409, "name_taken"))
        renamed = self.client.patch(f"/api/v2/portfolios/{first['portfolio_id']}", json={"name": "GROWTH"})
        self.assertEqual(renamed.status_code, 200)
        clash = self.client.patch(f"/api/v2/portfolios/{self.listed()[0]['portfolio_id']}", json={"name": "growth"})
        self.assertEqual((clash.status_code, clash.json()["error"]["status"]), (409, "name_taken"))

    def test_twenty_active_portfolios_is_the_limit(self):
        for number in range(19):  # "My portfolio" plus 19 makes 20
            self.create(f"Portfolio {number}")
        self.assertEqual(len(self.listed()), 20)
        response = self.client.post("/api/v2/portfolios", json={"name": "One too many"})
        self.assertEqual((response.status_code, response.json()["error"]["status"]), (409, "too_many_portfolios"))

    def test_other_users_unknown_and_archived_portfolios_look_missing(self):
        mine = self.create("Mine")
        self.assertEqual(self.other.get("/api/v2/portfolios").json()["portfolios"][0]["name"], DEFAULT_NAME)
        archived = self.create("Old")
        self.assertEqual(self.client.delete(f"/api/v2/portfolios/{archived['portfolio_id']}").status_code, 204)
        for pid in (mine["portfolio_id"], archived["portfolio_id"], "pf-unknown"):
            calls = [
                lambda: self.start(pid, client=self.other),
                lambda: self.other.get("/api/v2/runs", params={"portfolio_id": pid}),
                lambda: self.other.get("/api/v2/portfolio", params={"portfolio_id": pid}),
                lambda: self.other.patch(f"/api/v2/portfolios/{pid}", json={"name": "Stolen"}),
                lambda: self.other.delete(f"/api/v2/portfolios/{pid}"),
            ]
            for call in calls:
                response = call()
                self.assertEqual(response.status_code, 404, pid)
                self.assertEqual(response.json()["error"]["status"], "portfolio_not_found")
        # The owner gets 404 for the archived one too, not only for other users' portfolios.
        self.assertEqual(self.start(archived["portfolio_id"]).status_code, 404)
        self.assertEqual(self.client.patch(f"/api/v2/portfolios/{archived['portfolio_id']}",
                                           json={"name": "Back"}).status_code, 404)
        self.assertEqual(self.client.get("/api/v2/runs", params={"portfolio_id": archived["portfolio_id"]}).status_code, 404)
        self.assertEqual([p["name"] for p in self.listed()], [DEFAULT_NAME, "Mine"])

    def test_the_last_portfolio_cannot_be_archived(self):
        only = self.listed()[0]["portfolio_id"]
        response = self.client.delete(f"/api/v2/portfolios/{only}")
        self.assertEqual((response.status_code, response.json()["error"]["status"]), (409, "last_portfolio"))

    def test_archive_hides_the_portfolio_and_keeps_its_runs_and_approval(self):
        second = self.create("Second")
        run = self.start(second["portfolio_id"]).json()
        response = self.client.delete(f"/api/v2/portfolios/{second['portfolio_id']}")
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.content, b"")
        self.assertNotIn(second["portfolio_id"], [p["portfolio_id"] for p in self.listed()])
        opened = self.client.get(f"/api/v2/runs/{run['run_id']}")
        self.assertEqual((opened.status_code, opened.json()["portfolio_id"]), (200, second["portfolio_id"]))
        approved = self.client.post(f"/api/v2/runs/{run['run_id']}/approve",
                                    json={"proposal_id": run["proposal_id"], "approved": True})
        self.assertEqual(approved.status_code, 200)

    def test_runs_without_a_portfolio_use_the_oldest_active_one(self):
        second = self.create("Second")
        default = self.listed()[0]["portfolio_id"]
        self.assertEqual(self.start().json()["portfolio_id"], default)  # no id: the oldest active one
        self.assertEqual(self.client.delete(f"/api/v2/portfolios/{default}").status_code, 204)  # archive the oldest
        run = self.start().json()
        self.assertEqual(run["portfolio_id"], second["portfolio_id"])
        listed = self.client.get("/api/v2/runs").json()["runs"]
        self.assertEqual([r["run_id"] for r in listed], [run["run_id"]])
        self.assertEqual(listed[0]["portfolio_id"], second["portfolio_id"])

    def test_run_list_and_run_view_carry_the_portfolio_id(self):
        run = self.start().json()
        self.assertEqual(run["portfolio_id"], self.listed()[0]["portfolio_id"])
        listed = self.client.get("/api/v2/runs").json()["runs"]
        self.assertEqual(listed[0]["portfolio_id"], run["portfolio_id"])

    def test_portfolio_routes_need_sign_in(self):
        anonymous = TestClient(self.app, base_url=BASE_URL)
        pid = self.listed()[0]["portfolio_id"]
        self.assertEqual(anonymous.get("/api/v2/portfolios").status_code, 401)
        self.assertEqual(anonymous.post("/api/v2/portfolios", json={"name": "X"}).status_code, 401)
        self.assertEqual(anonymous.patch(f"/api/v2/portfolios/{pid}", json={"name": "X"}).status_code, 401)
        self.assertEqual(anonymous.delete(f"/api/v2/portfolios/{pid}").status_code, 401)
        self.assertEqual(anonymous.get("/api/v2/portfolio").status_code, 401)

    def test_patch_and_delete_are_host_and_origin_guarded(self):
        pid = self.create("Guarded")["portfolio_id"]
        self.assertEqual(self.client.patch(f"/api/v2/portfolios/{pid}", json={"name": "X"},
                                           headers={"host": "evil.example"}).status_code, 403)
        self.assertEqual(self.client.delete(f"/api/v2/portfolios/{pid}",
                                            headers={"origin": "https://evil.example"}).status_code, 403)
        self.assertIn("Guarded", [p["name"] for p in self.listed()])


class PortfolioRunRuleTests(unittest.TestCase):
    """Background runs held open by a gate: one run at a time per portfolio, and archive refused while running."""

    def setUp(self):
        self.gate = threading.Event()
        self.llm = GatedLLM(fixture_data.default_responder, self.gate)
        self.store, self.service, self.app, self.fake = build(background=True, llm=self.llm)
        self.client = signed_in(self.app, self.fake)

    def tearDown(self):
        self.gate.set()
        for run_id in list(self.service._threads):
            self.service.wait(run_id, 15)

    def test_second_run_in_a_portfolio_is_refused_but_another_portfolio_runs_at_once(self):
        default = self.client.get("/api/v2/portfolios").json()["portfolios"][0]["portfolio_id"]
        other = self.client.post("/api/v2/portfolios", json={"name": "Other"}).json()["portfolio_id"]
        first = self.client.post("/api/v2/runs", json={"profile": "moderate", "portfolio_id": default})
        self.assertEqual(first.status_code, 200)
        again = self.client.post("/api/v2/runs", json={"profile": "moderate", "portfolio_id": default})
        self.assertEqual((again.status_code, again.json()["error"]["status"]), (409, "run_in_progress"))
        second = self.client.post("/api/v2/runs", json={"profile": "moderate", "portfolio_id": other})
        self.assertEqual(second.status_code, 200)
        self.assertEqual(self.client.delete(f"/api/v2/portfolios/{other}").status_code, 409)  # running
        self.gate.set()
        for run in (first.json(), second.json()):
            self.service.wait(run["run_id"], 15)
            self.assertEqual(self.client.get(f"/api/v2/runs/{run['run_id']}").json()["status"], "awaiting_approval")
        self.assertEqual(self.client.delete(f"/api/v2/portfolios/{other}").status_code, 204)


class PortfolioValueTests(unittest.TestCase):
    def setUp(self):
        self.store, self.service, self.app, self.fake = build(prices=FlatPrices())
        self.client = signed_in(self.app, self.fake)

    def approved_run(self, portfolio_id, symbols):
        run = self.client.post("/api/v2/runs", json={"profile": "moderate", "portfolio_id": portfolio_id,
                                                     "symbols": symbols}).json()
        return self.client.post(f"/api/v2/runs/{run['run_id']}/approve",
                                json={"proposal_id": run["proposal_id"], "approved": True}).json()

    def test_list_value_and_gain_equal_get_portfolio_and_latest_book_is_per_portfolio(self):
        first = self.client.get("/api/v2/portfolios").json()["portfolios"][0]["portfolio_id"]
        second = self.client.post("/api/v2/portfolios", json={"name": "Second"}).json()["portfolio_id"]
        run_one = self.approved_run(first, ["MSFT", "JNJ"])
        run_two = self.approved_run(second, ["JPM", "JNJ"])
        listed = {p["portfolio_id"]: p for p in self.client.get("/api/v2/portfolios").json()["portfolios"]}
        for pid, run in ((first, run_one), (second, run_two)):
            book = self.client.get("/api/v2/portfolio", params={"portfolio_id": pid})
            self.assertEqual(book.status_code, 200)
            self.assertEqual(book.json()["run_id"], run["run_id"])
            self.assertIsNotNone(listed[pid]["value"])
            self.assertEqual(listed[pid]["value"], book.json()["value"])
            self.assertEqual(listed[pid]["gain_pct"], book.json()["gain_pct"])
            self.assertEqual(listed[pid]["latest_run"]["run_id"], run["run_id"])
            self.assertTrue(listed[pid]["has_book"])
        self.assertEqual(self.client.get("/api/v2/portfolio").json()["run_id"], run_one["run_id"])  # oldest

    def test_portfolio_without_a_book_has_null_value_and_no_book_is_404(self):
        second = self.client.post("/api/v2/portfolios", json={"name": "Empty"}).json()
        self.assertIsNone(second["value"])
        self.assertIsNone(second["gain_pct"])
        response = self.client.get("/api/v2/portfolio", params={"portfolio_id": second["portfolio_id"]})
        self.assertEqual((response.status_code, response.json()["error"]["status"]), (404, "no_portfolio"))

    def test_value_is_null_without_prices_and_the_book_is_503(self):
        store, service, app, fake = build(prices=None)
        client = signed_in(app, fake)
        run = client.post("/api/v2/runs", json={"profile": "moderate"}).json()
        client.post(f"/api/v2/runs/{run['run_id']}/approve", json={"proposal_id": run["proposal_id"], "approved": True})
        listed = client.get("/api/v2/portfolios").json()["portfolios"][0]
        self.assertTrue(listed["has_book"])
        self.assertIsNone(listed["value"])
        self.assertEqual(client.get("/api/v2/portfolio").status_code, 503)


class RunListAcrossPortfoliosTests(unittest.TestCase):
    """GET /api/v2/runs without portfolio_id: every run of the user's active portfolios, newest first, each named."""

    def setUp(self):
        self.store, self.service, self.app, self.fake = build()
        self.client = signed_in(self.app, self.fake, "sub-a", "a@example.com")
        self.other = signed_in(self.app, self.fake, "sub-b", "b@example.com")

    def start(self, portfolio_id, client=None):
        response = (client or self.client).post("/api/v2/runs", json={"profile": "moderate",
                                                                      "portfolio_id": portfolio_id})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["run_id"]

    def test_lists_runs_of_all_active_portfolios_newest_first_with_their_portfolio(self):
        first = self.client.get("/api/v2/portfolios").json()["portfolios"][0]["portfolio_id"]
        second = self.client.post("/api/v2/portfolios", json={"name": "Second"}).json()["portfolio_id"]
        run_1 = self.start(first)
        run_2 = self.start(second)
        run_3 = self.start(first)
        listed = self.client.get("/api/v2/runs").json()["runs"]
        self.assertEqual([r["run_id"] for r in listed], [run_3, run_2, run_1])
        self.assertEqual([r["portfolio_id"] for r in listed], [first, second, first])
        self.assertEqual(set(listed[0]), {"run_id", "portfolio_id", "profile", "status", "created_at"})

    def test_archived_portfolio_runs_are_left_out_and_other_users_runs_never_appear(self):
        first = self.client.get("/api/v2/portfolios").json()["portfolios"][0]["portfolio_id"]
        archived = self.client.post("/api/v2/portfolios", json={"name": "Old"}).json()["portfolio_id"]
        kept = self.start(first)
        self.start(archived)
        other_user = self.other.get("/api/v2/portfolios").json()["portfolios"][0]["portfolio_id"]
        self.start(other_user, client=self.other)
        self.assertEqual(self.client.delete(f"/api/v2/portfolios/{archived}").status_code, 204)
        listed = self.client.get("/api/v2/runs").json()["runs"]
        self.assertEqual([r["run_id"] for r in listed], [kept])
        other_listed = self.other.get("/api/v2/runs").json()["runs"]
        self.assertEqual([r["portfolio_id"] for r in other_listed], [other_user])

    def test_portfolio_filter_still_lists_only_that_portfolio(self):
        first = self.client.get("/api/v2/portfolios").json()["portfolios"][0]["portfolio_id"]
        second = self.client.post("/api/v2/portfolios", json={"name": "Second"}).json()["portfolio_id"]
        self.start(first)
        run_2 = self.start(second)
        filtered = self.client.get("/api/v2/runs", params={"portfolio_id": second}).json()["runs"]
        self.assertEqual([(r["run_id"], r["portfolio_id"]) for r in filtered], [(run_2, second)])
        self.assertEqual(self.client.get("/api/v2/runs", params={"portfolio_id": "pf-missing"}).status_code, 404)

    def test_all_runs_list_is_capped_at_200(self):
        first = self.client.get("/api/v2/portfolios").json()["portfolios"][0]["portfolio_id"]
        user_id = self.store.upsert_user("sub-a", "a@example.com", "sub-a")
        for index in range(205):  # written to the store directly: a full run per row would be slow
            self.store.create_run(f"run-cap-{index:03d}", "moderate", user_id, first)
        self.assertEqual(len(self.client.get("/api/v2/runs").json()["runs"]), 200)
        self.assertEqual(len(self.client.get("/api/v2/runs", params={"portfolio_id": first}).json()["runs"]), 30)


class ParallelIsolationTests(unittest.TestCase):
    """Two portfolios run at the same time through one graph, one LLM client and one data module."""

    def test_runs_in_two_portfolios_finish_without_mixing_cards_usage_or_books(self):
        store = MemoryStore()
        llm = GatedLLM(fixture_data.default_responder)
        service = RunService(build_graph(llm, store, InMemorySaver()), store, background=True)
        events = []
        usage.set_recorder(events.append)
        try:
            alpha = service.create_portfolio("user-p", "Alpha")["portfolio_id"]
            beta = service.create_portfolio("user-p", "Beta")["portfolio_id"]
            symbols_a, symbols_b = ["MSFT", "JNJ"], ["JPM", "JNJ"]
            run_a = service.start("moderate", user_id="user-p", portfolio_id=alpha, symbols=symbols_a)["run_id"]
            run_b = service.start("moderate", user_id="user-p", portfolio_id=beta, symbols=symbols_b)["run_id"]
            service.wait(run_a, 30)
            service.wait(run_b, 30)
        finally:
            usage.set_recorder(None)
        self.assertGreaterEqual(llm.peak, 2, "the two runs never overlapped")
        for run_id in (run_a, run_b):
            self.assertEqual(service.view(run_id, user_id="user-p")["status"], "awaiting_approval")
        view_a, view_b = service.view(run_a, user_id="user-p"), service.view(run_b, user_id="user-p")
        self.assertEqual(set(view_a["cards"]), set(symbols_a))
        self.assertEqual(set(view_b["cards"]), set(symbols_b))
        self.assertEqual(set(view_a["progress"]["companies"]), set(symbols_a))
        self.assertEqual(set(view_b["progress"]["companies"]), set(symbols_b))
        for event in events:
            self.assertIn(event.run_id, {run_a, run_b})
            allowed = symbols_a if event.run_id == run_a else symbols_b
            if event.purpose == "analyst":
                self.assertIn(event.symbol, allowed)
        self.assertEqual({e.run_id for e in events if e.purpose == "analyst"}, {run_a, run_b})
        approved_a = service.approve(run_a, view_a["proposal_id"], True, user_id="user-p")
        approved_b = service.approve(run_b, view_b["proposal_id"], True, user_id="user-p")
        self.assertEqual((approved_a["status"], approved_b["status"]), ("completed", "completed"))
        self.assertEqual(store.latest_book(alpha)["run_id"], run_a)
        self.assertEqual(store.latest_book(beta)["run_id"], run_b)
        self.assertTrue(set(store.get_book(run_a)["plan"]["balances"]["holdings"]) <= set(symbols_a))
        self.assertTrue(set(store.get_book(run_b)["plan"]["balances"]["holdings"]) <= set(symbols_b))


if __name__ == "__main__":
    unittest.main()
