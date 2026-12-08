"""Database tests for the v2 store. They use only AOO_TEST_DATABASE_URL and never the application database."""
import json
import unittest
import uuid

import psycopg

from backend.app.v2 import db, settings
from backend.app.v2.store import BookConflict, PostgresStore

URL = None


def setUpModule():
    global URL
    settings.load_env()
    URL = settings.database_url(test=True)
    if not URL:
        raise unittest.SkipTest("AOO_TEST_DATABASE_URL is not set")
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS paper_books, runs, passages, query_vectors, source_snapshots, alembic_version")
    db.upgrade(URL)
    db.upgrade(URL)


class PostgresStoreTests(unittest.TestCase):
    def setUp(self):
        self.store = PostgresStore(URL)
        self.run_id = "run-" + uuid.uuid4().hex
        self.other_run_id = "run-" + uuid.uuid4().hex
        self.store.create_run(self.run_id, "moderate")
        self.store.create_run(self.other_run_id, "moderate")
        self.proposal = "prop-" + uuid.uuid4().hex

    def count_books(self, run_id):
        with psycopg.connect(URL) as conn:
            return conn.execute("SELECT count(*) FROM paper_books WHERE run_id = %s", (run_id,)).fetchone()[0]

    def test_revision_is_0002_after_repeated_upgrade(self):
        self.assertEqual(db.current_revision(URL), "0002")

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


if __name__ == "__main__":
    unittest.main()
