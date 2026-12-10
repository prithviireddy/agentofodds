"""Tests for the v2 HTTP API and Google sign-in. Offline tests use InMemorySaver, MemoryStore and a stubbed OAuth client; one test uses the test database."""
import asyncio
import json
import os
import unittest
import unittest.mock

import httpx
import psycopg
from authlib.integrations.starlette_client import OAuthError
from fastapi.responses import RedirectResponse
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg_pool import ConnectionPool

from backend.app.llm.fixture import FixtureLLM
from backend.app.v2 import db, fixture_data, settings
from backend.app.v2.api import create_app
from backend.app.v2.auth import AuthSettings, auth_settings_from_env, email_allowed, make_oauth_client
from backend.app.v2.graph import build_graph
from backend.app.v2.service import RunService
from backend.app.v2.store import MemoryStore, PostgresStore

BASE_URL = "http://localhost:8770"
AUTH = AuthSettings(public_url=BASE_URL, session_secret="test-secret", client_id="cid", client_secret="csec",
                    allowed_emails=frozenset())
TEST_URL = None


def setUpModule():
    global TEST_URL
    settings.load_env()
    TEST_URL = settings.database_url(test=True)
    if not TEST_URL:
        return
    with psycopg.connect(TEST_URL, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS paper_books, runs, passages, query_vectors, source_snapshots, users, "
                     "alembic_version")
    db.upgrade(TEST_URL)


class FakeOAuth:
    """Stands in for Authlib's Google client: no network. Each test sets the identity Google would return."""

    def __init__(self):
        self.userinfo = {}
        self.error = None
        self.redirect_uri = None

    async def authorize_redirect(self, request, redirect_uri):
        self.redirect_uri = redirect_uri
        return RedirectResponse("https://accounts.google.com/fake")

    async def authorize_access_token(self, request):
        if self.error is not None:
            raise self.error
        return {"userinfo": self.userinfo}


def sign_in(client, fake, sub="sub-a", email="a@example.com", name="Alice", verified=True):
    fake.error = None
    fake.userinfo = {"sub": sub, "email": email, "email_verified": verified, "name": name}
    return client.get("/auth/callback?code=x&state=y", follow_redirects=False)


def memory_app(auth=AUTH, with_login=True):
    store = MemoryStore()
    service = RunService(build_graph(FixtureLLM(fixture_data.default_responder), store, InMemorySaver()), store)
    fake = FakeOAuth()
    return create_app(service, auth, fake if with_login else None), store, fake


class MemoryApiTests(unittest.TestCase):
    def setUp(self):
        self.app, self.store, self.fake = memory_app()
        self.client = TestClient(self.app, base_url=BASE_URL)
        self.assertEqual(sign_in(self.client, self.fake).status_code, 302)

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

    def test_loopback_ip_host_is_forbidden(self):
        response = self.client.get("/api/v2/health", headers={"host": "127.0.0.1:8770"})
        self.assertEqual(response.status_code, 403)

    def test_foreign_origin_is_forbidden(self):
        response = self.client.get("/api/v2/health", headers={"origin": "http://evil.example"})
        self.assertEqual(response.status_code, 403)

    def test_foreign_origin_on_logout_is_forbidden(self):
        response = self.client.post("/auth/logout", headers={"origin": "http://evil.example"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.get("/api/v2/me").status_code, 200)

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

    def test_callback_signs_in_and_me_returns_the_user(self):
        fresh = TestClient(self.app, base_url=BASE_URL)
        response = sign_in(fresh, self.fake, sub="sub-new", email="new@example.com", name="Newcomer")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["location"], "/v2/")
        me = fresh.get("/api/v2/me")
        self.assertEqual(me.status_code, 200)
        self.assertTrue(me.json()["user_id"].startswith("user-"))
        self.assertEqual(me.json()["email"], "new@example.com")
        self.assertEqual(me.json()["name"], "Newcomer")

    def test_same_google_account_keeps_its_user_id(self):
        first = self.client.get("/api/v2/me").json()["user_id"]
        sign_in(self.client, self.fake, sub="sub-a", email="a@example.com")
        self.assertEqual(self.client.get("/api/v2/me").json()["user_id"], first)

    def test_unverified_email_is_not_allowed(self):
        fresh = TestClient(self.app, base_url=BASE_URL)
        response = sign_in(fresh, self.fake, sub="sub-x", email="x@example.com", verified=False)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["location"], "/v2/?login_error=not_allowed")
        self.assertEqual(fresh.get("/api/v2/me").status_code, 401)

    def test_oauth_error_is_login_failed(self):
        fresh = TestClient(self.app, base_url=BASE_URL)
        self.fake.error = OAuthError(error="mismatching_state")
        response = fresh.get("/auth/callback?code=x&state=bad")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"]["status"], "login_failed")

    def test_google_error_redirects_with_failed(self):
        fresh = TestClient(self.app, base_url=BASE_URL)
        response = fresh.get("/auth/callback?error=access_denied", follow_redirects=False)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["location"], "/v2/?login_error=failed")

    def test_tampered_cookie_is_signed_out(self):
        fresh = TestClient(self.app, base_url=BASE_URL)
        sign_in(fresh, self.fake)
        self.assertEqual(fresh.get("/api/v2/me").status_code, 200)
        real = fresh.cookies.get("aoo_session")
        tampered = TestClient(self.app, base_url=BASE_URL)
        tampered.cookies.set("aoo_session", real[:-1] + ("A" if real[-1] != "A" else "B"), domain="localhost")
        self.assertEqual(tampered.get("/api/v2/me").status_code, 401)

    def test_runs_endpoints_require_sign_in(self):
        fresh = TestClient(self.app, base_url=BASE_URL)
        self.assertEqual(fresh.post("/api/v2/runs", json={"profile": "moderate"}).json()["error"]["status"],
                         "not_signed_in")
        self.assertEqual(fresh.get("/api/v2/runs/run-x").status_code, 401)
        response = fresh.post("/api/v2/runs/run-x/approve", json={"proposal_id": "p"})
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["error"]["status"], "not_signed_in")

    def test_other_users_run_looks_missing_and_their_book_is_unchanged(self):
        run = self.start_awaiting()
        approved = self.client.post(f"/api/v2/runs/{run['run_id']}/approve",
                                    json={"proposal_id": run["proposal_id"], "approved": True}).json()
        book_before = self.store.get_book(run["run_id"])

        other = TestClient(self.app, base_url=BASE_URL)
        sign_in(other, self.fake, sub="sub-b", email="b@example.com", name="Bob")
        viewed = other.get(f"/api/v2/runs/{run['run_id']}")
        self.assertEqual(viewed.status_code, 404)
        self.assertEqual(viewed.json()["error"]["status"], "run_not_found")
        approved_by_other = other.post(f"/api/v2/runs/{run['run_id']}/approve",
                                       json={"proposal_id": run["proposal_id"], "approved": True})
        self.assertEqual(approved_by_other.status_code, 404)
        self.assertEqual(approved_by_other.json()["error"]["status"], "run_not_found")

        self.assertEqual(self.store.get_book(run["run_id"]), book_before)
        owner_view = self.client.get(f"/api/v2/runs/{run['run_id']}").json()
        self.assertEqual(owner_view["status"], "completed")
        self.assertEqual(owner_view["book"], approved["book"])

    def test_logout_clears_the_session(self):
        response = self.client.post("/auth/logout")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "signed_out"})
        self.assertEqual(self.client.get("/api/v2/me").status_code, 401)

    def test_login_redirects_to_google_with_the_callback_url(self):
        response = self.client.get("/auth/login", follow_redirects=False)
        self.assertEqual(response.headers["location"], "https://accounts.google.com/fake")
        self.assertEqual(self.fake.redirect_uri, BASE_URL + "/auth/callback")

    def test_login_when_google_is_unreachable_is_502(self):
        async def unreachable(request, redirect_uri):
            raise httpx.ConnectError("connection reset")

        self.fake.authorize_redirect = unreachable
        response = self.client.get("/auth/login", follow_redirects=False)
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json()["error"]["status"], "login_unavailable")

    def test_callback_network_failure_redirects_with_failed_and_no_session(self):
        async def unreachable(request):
            raise httpx.ConnectError("connection reset")

        self.fake.authorize_access_token = unreachable
        response = self.client.get("/auth/callback?code=x&state=y", follow_redirects=False)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["location"], "/v2/?login_error=failed")
        self.assertEqual(self.client.get("/api/v2/me").status_code, 401)

    def test_health_reports_whether_login_is_configured(self):
        self.assertTrue(self.client.get("/api/v2/health").json()["login_configured"])
        unconfigured = AuthSettings(public_url=BASE_URL, session_secret="s", client_id=None, client_secret=None,
                                    allowed_emails=frozenset())
        app, _, _ = memory_app(auth=unconfigured, with_login=False)
        response = TestClient(app, base_url=BASE_URL).get("/api/v2/health")
        self.assertFalse(response.json()["login_configured"])


class AllowlistAndLoginTests(unittest.TestCase):
    def test_login_without_google_config_is_503(self):
        app, _, _ = memory_app(with_login=False)
        client = TestClient(app, base_url=BASE_URL)
        for path in ("/auth/login", "/auth/callback?code=x&state=y"):
            response = client.get(path, follow_redirects=False)
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json()["error"]["status"], "login_not_configured")

    def test_email_outside_allowlist_is_not_allowed(self):
        allowlisted = AuthSettings(public_url=BASE_URL, session_secret="test-secret", client_id="cid",
                                   client_secret="csec", allowed_emails=frozenset({"friend@example.com"}))
        app, _, fake = memory_app(auth=allowlisted)
        client = TestClient(app, base_url=BASE_URL)
        response = sign_in(client, fake, sub="sub-a", email="a@example.com")
        self.assertEqual(response.headers["location"], "/v2/?login_error=not_allowed")
        self.assertEqual(client.get("/api/v2/me").status_code, 401)

        friend = TestClient(app, base_url=BASE_URL)
        response = sign_in(friend, fake, sub="sub-f", email="Friend@Example.com")
        self.assertEqual(response.headers["location"], "/v2/")
        self.assertEqual(friend.get("/api/v2/me").status_code, 200)


class AuthSettingsTests(unittest.TestCase):
    def test_email_allowed_with_empty_list_allows_everyone(self):
        self.assertTrue(email_allowed("anyone@example.com", frozenset()))

    def test_email_allowed_checks_the_list_case_insensitively(self):
        allowed = frozenset({"friend@example.com"})
        self.assertTrue(email_allowed("Friend@Example.com", allowed))
        self.assertFalse(email_allowed("other@example.com", allowed))

    def test_settings_are_read_from_the_environment(self):
        env = {"AOO_SESSION_SECRET": "s3cret", "GOOGLE_CLIENT_ID": "cid", "GOOGLE_CLIENT_SECRET": "csec",
               "AOO_ALLOWED_EMAILS": " Friend@Example.com, ,other@example.com "}
        with unittest.mock.patch.dict(os.environ, env, clear=True):
            auth = auth_settings_from_env()
        self.assertEqual(auth.public_url, "http://localhost:8770")
        self.assertEqual(auth.session_secret, "s3cret")
        self.assertEqual(auth.allowed_emails, frozenset({"friend@example.com", "other@example.com"}))
        self.assertTrue(auth.login_configured)
        self.assertIsNotNone(make_oauth_client(auth))

    def test_public_url_override_drops_trailing_slash(self):
        env = {"AOO_SESSION_SECRET": "s3cret", "AOO_PUBLIC_URL": "http://localhost:9000/"}
        with unittest.mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(auth_settings_from_env().public_url, "http://localhost:9000")

    def test_empty_session_secret_is_refused(self):
        with unittest.mock.patch.dict(os.environ, {"AOO_SESSION_SECRET": ""}, clear=True):
            with self.assertRaises(ValueError):
                auth_settings_from_env()

    def test_google_client_uses_static_metadata_without_discovery(self):
        # No discovery URL is set, so Authlib never fetches it; the static metadata is read without a network call.
        client = make_oauth_client(AUTH)
        self.assertIsNone(client._server_metadata_url)
        metadata = asyncio.run(client.load_server_metadata())
        self.assertEqual(metadata["issuer"], "https://accounts.google.com")
        self.assertEqual(metadata["jwks_uri"], "https://www.googleapis.com/oauth2/v3/certs")
        self.assertEqual(client.authorize_url, "https://accounts.google.com/o/oauth2/v2/auth")

    def test_missing_google_config_disables_login(self):
        with unittest.mock.patch.dict(os.environ, {"AOO_SESSION_SECRET": "s3cret"}, clear=True):
            auth = auth_settings_from_env()
        self.assertFalse(auth.login_configured)
        self.assertIsNone(make_oauth_client(auth))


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
            fake = FakeOAuth()
            client = TestClient(create_app(RunService(graph, store), AUTH, fake), base_url=BASE_URL)
            self.assertEqual(sign_in(client, fake, sub="sub-pg", email="pg@example.com").status_code, 302)

            run = client.post("/api/v2/runs", json={"profile": "moderate"}).json()
            self.assertEqual(run["status"], "awaiting_approval")
            done = client.post(f"/api/v2/runs/{run['run_id']}/approve",
                               json={"proposal_id": run["proposal_id"], "approved": True}).json()
            self.assertEqual(done["status"], "completed")

            reloaded = store.get_book(run["run_id"])
            self.assertEqual(json.dumps(reloaded, sort_keys=True), json.dumps(done["book"], sort_keys=True))
            self.assertEqual(store.get_run(run["run_id"])["status"], "completed")
            self.assertEqual(store.get_run(run["run_id"])["user_id"], client.get("/api/v2/me").json()["user_id"])
        finally:
            pool.close()


if __name__ == "__main__":
    unittest.main()
