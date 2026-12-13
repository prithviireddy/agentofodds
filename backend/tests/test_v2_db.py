"""Database tests for the v2 store. They use only AOO_TEST_DATABASE_URL and never the application database."""
import json
import unittest
import uuid

import psycopg
from langgraph.checkpoint.memory import InMemorySaver

from backend.app.llm.fixture import FixtureLLM
from backend.app.v2 import db, fixture_data, settings
from backend.app.v2.graph import build_graph
from backend.app.v2.service import RunService, ServiceError
from backend.app.v2.store import BookConflict, MemoryStore, PostgresStore, default_portfolio_id

URL = None


def setUpModule():
    global URL
    settings.load_env()
    URL = settings.database_url(test=True)
    if not URL:
        raise unittest.SkipTest("AOO_TEST_DATABASE_URL is not set")
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS paper_books, price_bars, llm_calls, runs, portfolios, users, passages, query_vectors, source_snapshots, alembic_version")
    db.upgrade(URL)
    db.upgrade(URL)


class PostgresStoreTests(unittest.TestCase):
    def setUp(self):
        self.store = PostgresStore(URL)
        self.user_id = self.store.upsert_user("sub-a", "a@example.com", "A")
        self.run_id = "run-" + uuid.uuid4().hex
        self.other_run_id = "run-" + uuid.uuid4().hex
        self.store.ensure_default_portfolio(self.user_id)
        portfolio_id = default_portfolio_id(self.user_id)
        self.store.create_run(self.run_id, "moderate", self.user_id, portfolio_id)
        self.store.create_run(self.other_run_id, "moderate", self.user_id, portfolio_id)
        self.proposal = "prop-" + uuid.uuid4().hex

    def count_books(self, run_id):
        with psycopg.connect(URL) as conn:
            return conn.execute("SELECT count(*) FROM paper_books WHERE run_id = %s", (run_id,)).fetchone()[0]

    def test_revision_is_0007_after_repeated_upgrade(self):
        self.assertEqual(db.current_revision(URL), "0007")

    def test_upsert_user_keeps_user_id_and_updates_email(self):
        first = self.store.upsert_user("sub-c", "c@example.com", "C")
        second = self.store.upsert_user("sub-c", "c2@example.com", "C2")
        self.assertEqual(first, second)
        self.assertEqual(self.store.get_user(first), {"user_id": first, "email": "c2@example.com", "name": "C2"})

    def test_get_user_missing_returns_none(self):
        self.assertIsNone(self.store.get_user("user-missing-" + uuid.uuid4().hex))

    def test_run_records_its_owner(self):
        self.assertEqual(self.store.get_run(self.run_id)["user_id"], self.user_id)

    def test_open_book_twice_with_same_proposal_stores_one_row(self):
        first = self.store.open_book(self.run_id, self.proposal, {"balances": {"cash": "0"}})
        second = self.store.open_book(self.run_id, self.proposal, {"balances": {"cash": "0"}})
        self.assertEqual(first, second)
        self.assertEqual(self.count_books(self.run_id), 1)

    def test_open_book_with_different_proposal_conflicts(self):
        self.store.open_book(self.run_id, self.proposal, {"balances": {"cash": "0"}})
        with self.assertRaises(BookConflict):
            self.store.open_book(self.run_id, "prop-other-" + uuid.uuid4().hex, {"balances": {"cash": "0"}})
        self.assertEqual(self.count_books(self.run_id), 1)

    def test_plan_with_fraction_strings_reloads_byte_identical(self):
        plan = {"holdings": {"MSFT": {"quantity": "100000/3", "cost": "33333.33"}}, "cash": "0.1", "fee": "0"}
        self.store.open_book(self.run_id, self.proposal, plan)
        loaded = self.store.get_book(self.run_id)["plan"]
        self.assertEqual(loaded, plan)
        self.assertEqual(json.dumps(loaded, sort_keys=True), json.dumps(plan, sort_keys=True))

    def test_proposal_id_is_unique_across_runs(self):
        self.store.open_book(self.run_id, self.proposal, {"cash": "1"})
        with self.assertRaises(BookConflict):
            self.store.open_book(self.other_run_id, self.proposal, {"cash": "1"})
        self.assertEqual(self.count_books(self.other_run_id), 0)

    def test_get_book_missing_returns_none(self):
        self.assertIsNone(self.store.get_book(self.run_id))

    def test_run_status_is_updated(self):
        self.store.set_status(self.run_id, "completed")
        run = self.store.get_run(self.run_id)
        self.assertEqual(run["status"], "completed")
        self.assertIsNone(self.store.get_run("missing-" + uuid.uuid4().hex))

    def test_pre_phase3_run_without_owner_is_invisible_to_every_user(self):
        legacy_id = "run-legacy-" + uuid.uuid4().hex
        with psycopg.connect(URL) as conn:  # a row as it existed before migration 0003: no owner
            conn.execute("INSERT INTO runs (run_id, profile, status) VALUES (%s, %s, %s)",
                         (legacy_id, "moderate", "completed"))
        self.assertIsNone(self.store.get_run(legacy_id)["user_id"])
        service = RunService(None, self.store)  # the ownership check fails before the graph is used
        for call in (lambda: service.view(legacy_id, user_id=self.user_id),
                     lambda: service.approve(legacy_id, "prop-legacy", user_id=self.user_id)):
            with self.assertRaises(ServiceError) as ctx:
                call()
            self.assertEqual(ctx.exception.http_code, 404)
            self.assertEqual(ctx.exception.status, "run_not_found")


class MemoryStoreOwnershipTests(unittest.TestCase):
    def setUp(self):
        self.store = MemoryStore()
        graph = build_graph(FixtureLLM(fixture_data.default_responder), self.store, InMemorySaver())
        self.service = RunService(graph, self.store, background=False)

    def test_upsert_user_is_stable_and_updates_profile(self):
        first = self.store.upsert_user("sub-a", "a@example.com", "A")
        self.assertEqual(self.store.upsert_user("sub-a", "a2@example.com", None), first)
        self.assertEqual(self.store.get_user(first), {"user_id": first, "email": "a2@example.com", "name": None})
        self.assertIsNone(self.store.get_user("user-missing"))

    def test_other_user_cannot_view_or_approve_and_book_is_unchanged(self):
        view = self.service.start("moderate", user_id="user-a")
        run_id, proposal = view["run_id"], view["proposal_id"]
        self.assertIsNone(self.store.get_book(run_id))
        for call in (lambda: self.service.view(run_id, user_id="user-b"),
                     lambda: self.service.approve(run_id, proposal, user_id="user-b")):
            with self.assertRaises(ServiceError) as ctx:
                call()
            self.assertEqual(ctx.exception.http_code, 404)
            self.assertEqual(ctx.exception.status, "run_not_found")
        self.assertIsNone(self.store.get_book(run_id))

        approved = self.service.approve(run_id, proposal, user_id="user-a")
        self.assertEqual(approved["status"], "completed")
        book = self.store.get_book(run_id)
        with self.assertRaises(ServiceError):
            self.service.approve(run_id, proposal, user_id="user-b")
        self.assertEqual(self.store.get_book(run_id), book)
        self.assertEqual(self.service.view(run_id, user_id="user-a")["book"], approved["book"])


if __name__ == "__main__":
    unittest.main()
