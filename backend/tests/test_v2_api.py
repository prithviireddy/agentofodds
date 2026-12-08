"""Tests for the v2 HTTP API. Offline tests use InMemorySaver and MemoryStore; one test uses the test database."""
import json
import unittest
import uuid

import psycopg
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg_pool import ConnectionPool

from backend.app.llm.fixture import FixtureLLM
from backend.app.v2 import db, fixture_data, settings
from backend.app.v2.api import create_app
from backend.app.v2.graph import build_graph
from backend.app.v2.service import RunService
from backend.app.v2.store import MemoryStore, PostgresStore

BASE_URL = "http://127.0.0.1:8770"
TEST_URL = None


def setUpModule():
    global TEST_URL
    settings.load_env()
    TEST_URL = settings.database_url(test=True)
    if not TEST_URL:
        return
    with psycopg.connect(TEST_URL, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS paper_books, runs, passages, query_vectors, source_snapshots, alembic_version")
    db.upgrade(TEST_URL)


def memory_client():
    service = RunService(build_graph(FixtureLLM(fixture_data.default_responder), MemoryStore(), InMemorySaver()),
                         MemoryStore())
    return TestClient(create_app(service, port=8770), base_url=BASE_URL)


class MemoryApiTests(unittest.TestCase):
    def setUp(self):
        self.store = MemoryStore()
        graph = build_graph(FixtureLLM(fixture_data.default_responder), self.store, InMemorySaver())
        self.service = RunService(graph, self.store)
        self.client = TestClient(create_app(self.service, port=8770), base_url=BASE_URL)

    def start_awaiting(self):
        response = self.client.post("/api/v2/runs", json={"profile": "moderate"})
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_start_then_approve_completes(self):
        run = self.start_awaiting()
        self.assertEqual(run["status"], "awaiting_approval")
        approved = self.client.post(f"/api/v2/runs/{run['run_id']}/approve",
                                    json={"proposal_id": run["proposal_id"], "approved": True})
        self.assertEqual(approved.status_code, 200)
        self.assertEqual(approved.json()["status"], "completed")
        self.assertIsNotNone(approved.json()["book"])

    def test_get_returns_the_same_view_as_post(self):
        run = self.start_awaiting()
        self.assertEqual(self.client.get(f"/api/v2/runs/{run['run_id']}").json(), run)

    def test_approving_twice_returns_the_same_book(self):
        run = self.start_awaiting()
        body = {"proposal_id": run["proposal_id"], "approved": True}
        first = self.client.post(f"/api/v2/runs/{run['run_id']}/approve", json=body)
        second = self.client.post(f"/api/v2/runs/{run['run_id']}/approve", json=body)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.json()["book"], first.json()["book"])
        self.assertEqual(self.store.get_book(run["run_id"])["proposal_id"], run["proposal_id"])

    def test_approval_with_different_proposal_is_stale(self):
        run = self.start_awaiting()
        response = self.client.post(f"/api/v2/runs/{run['run_id']}/approve",
                                    json={"proposal_id": "other", "approved": True})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["error"]["status"], "stale_proposal")
        self.assertIsNone(self.store.get_book(run["run_id"]))

    def test_foreign_host_is_forbidden(self):
        response = self.client.get("/api/v2/health", headers={"host": "evil.example"})
        self.assertEqual(response.status_code, 403)

    def test_foreign_origin_is_forbidden(self):
        response = self.client.get("/api/v2/health", headers={"origin": "http://evil.example"})
        self.assertEqual(response.status_code, 403)

    def test_local_origin_and_host_are_allowed(self):
        response = self.client.get("/api/v2/health", headers={"origin": BASE_URL})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")

    def test_oversized_body_is_rejected(self):
        response = self.client.post("/api/v2/runs", content=b"x" * 16385,
                                    headers={"content-type": "application/json"})
        self.assertEqual(response.status_code, 413)

    def test_unknown_run_is_not_found(self):
        response = self.client.get("/api/v2/runs/run-does-not-exist")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["error"]["status"], "run_not_found")

    def test_invalid_profile_is_refused(self):
        response = self.client.post("/api/v2/runs", json={"profile": "reckless"})
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["error"]["status"], "invalid_profile")


class PostgresApiTests(unittest.TestCase):
    def setUp(self):
        if not TEST_URL:
            self.skipTest("AOO_TEST_DATABASE_URL is not set")

    def test_full_run_and_approval_reload_book_from_database(self):
        store = PostgresStore(TEST_URL)
        pool = ConnectionPool(conninfo=TEST_URL, open=True, kwargs={"autocommit": True, "prepare_threshold": 0})
        try:
            saver = PostgresSaver(pool)
            saver.setup()
            graph = build_graph(FixtureLLM(fixture_data.default_responder), store, saver)
            client = TestClient(create_app(RunService(graph, store), port=8770), base_url=BASE_URL)

            run = client.post("/api/v2/runs", json={"profile": "moderate"}).json()
            self.assertEqual(run["status"], "awaiting_approval")
            done = client.post(f"/api/v2/runs/{run['run_id']}/approve",
                               json={"proposal_id": run["proposal_id"], "approved": True}).json()
            self.assertEqual(done["status"], "completed")

            reloaded = store.get_book(run["run_id"])
            self.assertEqual(json.dumps(reloaded, sort_keys=True), json.dumps(done["book"], sort_keys=True))
            self.assertEqual(store.get_run(run["run_id"])["status"], "completed")
        finally:
            pool.close()


if __name__ == "__main__":
    unittest.main()
