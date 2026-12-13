"""Tests for FEAT-0009 backend: background runs, progress, figures, run list, watchlist, portfolio and market hours.

Offline except the PostgresStore class, which uses only AOO_TEST_DATABASE_URL and skips without it. The fixture model
is scripted; a responder can block or fail one company to test concurrency and crashes."""
import contextlib
import io
import json
import math
import threading
import time
import unittest
import uuid
from datetime import date, datetime, timedelta, timezone
from fractions import Fraction

import psycopg
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from backend.app.llm import usage
from backend.app.llm.fixture import FixtureLLM
from backend.app.llm.port import LLMError
from backend.app.llm.usage import UsageEvent
from backend.app.v2 import db, fixture_data, market_hours, prices, settings, universe
from backend.app.v2.api import create_app
from backend.app.v2.auth import AuthSettings
from backend.app.v2.graph import build_graph, initial_state
from backend.app.v2.market_hours import NEW_YORK, next_open
from backend.app.v2.progress import ProgressStore
from backend.app.v2.service import CRASH_ERROR, INTERRUPTED_ERROR, RUN_IN_PROGRESS, RunService, ServiceError
from backend.app.v2.store import MemoryStore, PostgresStore, default_portfolio_id
from backend.tests.test_v2_api import FakeOAuth, sign_in

BASE_URL = "http://localhost:8770"
AUTH = AuthSettings(public_url=BASE_URL, session_secret="test-secret", client_id="cid", client_secret="csec",
                    allowed_emails=frozenset())
UTC = timezone.utc
URL = None


def setUpModule():
    global URL
    settings.load_env()
    URL = settings.database_url(test=True)
    if URL:  # same reset as the other DB-backed test modules
        with psycopg.connect(URL, autocommit=True) as conn:
            conn.execute("DROP TABLE IF EXISTS paper_books, price_bars, llm_calls, runs, portfolios, passages, query_vectors, "
                         "source_snapshots, users, alembic_version")
        db.upgrade(URL)


def make_service(responder, *, background=True, prices=None):
    store = MemoryStore()
    progress = ProgressStore()
    graph = build_graph(FixtureLLM(responder), store, InMemorySaver(), progress=progress)
    return RunService(graph, store, progress=progress, prices=prices, background=background), store


def money_text(value: Fraction) -> str:
    """Independent expectation: half-up rounding to cents of an exact value, written by hand."""
    sign = "-" if value < 0 else ""
    cents = math.floor(abs(value) * 100 + Fraction(1, 2))
    return f"{sign}{cents // 100}.{cents % 100:02d}"


def six_places(value: Fraction) -> float:
    return math.floor(abs(value) * 10**6 + Fraction(1, 2)) / 10**6 * (-1 if value < 0 else 1)


def gated(blocked: dict, *, delay: dict | None = None, fail: set = frozenset()):
    """A responder that waits on the Event for each blocked company, sleeps for delayed ones and fails `fail`."""
    def responder(role, system, user):
        if role == "analyst":
            company = json.loads(user)["company"]
            if company in fail:
                raise LLMError("provider_error", "Provider unavailable.")
            gate = blocked.get(company)
            if gate is not None:
                gate.wait(10)
            if delay and company in delay:
                time.sleep(delay[company])
        return fixture_data.default_responder(role, system, user)
    return responder


def wait_until(predicate, timeout=10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


class BackgroundRunTests(unittest.TestCase):
    def setUp(self):
        self.gate = threading.Event()
        self.addCleanup(self.gate.set)  # never leave a background thread blocked

    def test_start_returns_a_running_view_at_once(self):
        service, _ = make_service(gated({"JNJ": self.gate}))
        started = time.monotonic()
        view = service.start("moderate", user_id="user-a")
        self.assertLess(time.monotonic() - started, 5)
        self.assertEqual(view["status"], "running")
        self.assertEqual(view["progress"]["phase"], "research")
        self.assertEqual(view["progress"]["events"][0]["kind"], "run_started")
        self.gate.set()
        service.wait(view["run_id"], 10)
        self.assertEqual(service.view(view["run_id"], user_id="user-a")["status"], "awaiting_approval")

    def test_progress_and_partial_cards_are_visible_mid_run_and_end_at_approval(self):
        service, _ = make_service(gated({"JNJ": self.gate}))
        run_id = service.start("moderate", user_id="user-a")["run_id"]

        def two_done():
            companies = service.view(run_id, user_id="user-a")["progress"]["companies"]
            return companies["MSFT"] == "done" and companies["JPM"] == "done"

        self.assertTrue(wait_until(two_done))
        mid = service.view(run_id, user_id="user-a")  # JNJ is still blocked: the view is not held up by the run
        self.assertEqual(mid["status"], "running")
        self.assertEqual(mid["progress"]["companies"]["JNJ"], "working")
        self.assertEqual(set(mid["cards"]), {"MSFT", "JPM"})
        self.assertIsNotNone(mid["figures"]["MSFT"]["revenue_growth"])
        self.gate.set()
        service.wait(run_id, 10)
        done = service.view(run_id, user_id="user-a")
        self.assertEqual(done["status"], "awaiting_approval")
        self.assertEqual(done["progress"]["phase"], "critic")
        self.assertEqual(done["progress"]["calls_done"], 5)  # three analysts, one rationale, one critic
        self.assertTrue(all(state == "done" for state in done["progress"]["companies"].values()))
        kinds = [event["kind"] for event in done["progress"]["events"]]
        for kind in ("company_started", "company_done", "allocation_started", "allocation_done", "critic_started",
                     "critic_done"):
            self.assertIn(kind, kinds)
        self.assertIsNone(done["progress"]["finished_at"])
        approved = service.approve(run_id, done["proposal_id"], True, user_id="user-a")
        self.assertEqual(approved["status"], "completed")
        self.assertEqual(approved["progress"]["phase"], "done")
        self.assertIsNotNone(approved["progress"]["finished_at"])
        self.assertEqual(approved["progress"]["events"][-1]["kind"], "run_finished")

    def test_second_run_by_the_same_user_is_refused_while_one_runs(self):
        service, _ = make_service(gated({"JNJ": self.gate}))
        service.start("moderate", user_id="user-a")
        with self.assertRaises(ServiceError) as raised:
            service.start("conservative", user_id="user-a")
        self.assertEqual((raised.exception.http_code, raised.exception.status), (409, "run_in_progress"))
        self.assertEqual(str(raised.exception), RUN_IN_PROGRESS)
        self.gate.set()

    def test_a_finished_run_no_longer_blocks_the_next_one(self):
        service, _ = make_service(gated({}), background=False)
        first = service.start("moderate", user_id="user-a")
        self.assertEqual(first["status"], "awaiting_approval")  # awaiting approval is not running
        second = service.start("moderate", user_id="user-a")
        self.assertNotEqual(first["run_id"], second["run_id"])

    def test_different_users_can_run_at_the_same_time(self):
        service, _ = make_service(gated({"JNJ": self.gate}))
        first = service.start("moderate", user_id="user-a")["run_id"]
        second = service.start("moderate", user_id="user-b")["run_id"]
        self.assertEqual(service.view(first, user_id="user-a")["status"], "running")
        self.assertEqual(service.view(second, user_id="user-b")["status"], "running")
        self.gate.set()
        service.wait(first, 10)
        service.wait(second, 10)

    def test_unexpected_crash_marks_the_run_failed_and_prints_only_the_class(self):
        def crash(role, system, user):
            if role == "analyst":
                raise RuntimeError("secret detail that must not be printed")
            return fixture_data.default_responder(role, system, user)

        service, store = make_service(crash)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            run_id = service.start("moderate", user_id="user-a")["run_id"]
            service.wait(run_id, 10)
        view = service.view(run_id, user_id="user-a")
        self.assertEqual(view["status"], "failed")
        self.assertEqual(view["error"], CRASH_ERROR)
        self.assertEqual(store.get_run(run_id)["status"], "failed")
        self.assertEqual(view["progress"]["events"][-1]["kind"], "run_failed")
        printed = output.getvalue()
        self.assertIn(f"run {run_id} stopped unexpectedly: RuntimeError", printed)
        self.assertNotIn("secret detail", printed)

    def test_parallel_research_keeps_order_and_one_failure_does_not_stop_the_others(self):
        barrier = threading.Barrier(3, timeout=5)  # all three analysts must be running together

        def responder(role, system, user):
            if role == "analyst":
                barrier.wait()  # raises BrokenBarrierError (a crash) if the calls were sequential
                if json.loads(user)["company"] == "JPM":
                    raise LLMError("provider_error", "Provider unavailable.")
            return fixture_data.default_responder(role, system, user)

        service, _ = make_service(responder, background=False)
        view = service.start("moderate", user_id="user-a")
        self.assertEqual(list(view["cards"]), ["MSFT", "JPM", "JNJ"])
        self.assertEqual(view["cards"]["JPM"]["status"], "failed")
        self.assertEqual(view["cards"]["MSFT"]["status"], "success")
        self.assertEqual(view["cards"]["JNJ"]["status"], "success")
        self.assertEqual(view["progress"]["companies"], {"MSFT": "done", "JPM": "failed", "JNJ": "done"})
        self.assertNotEqual(view["status"], "running")

    def test_critic_revision_sends_one_company_back_to_working(self):
        checks = ("evidence_support", "skill_coverage", "stance_consistency", "risk_disclosure", "portfolio_fit")
        revisions = [{"decision": "REVISE", "target": "research:JPM", "feedback": "Look again at JPM.", "notes": []}]

        def responder(role, system, user):
            if role == "critic":
                decision = revisions.pop(0) if revisions else {"decision": "APPROVE", "target": None,
                                                              "feedback": "", "notes": []}
                return dict(decision, checks=[{"name": name, "result": "pass", "note": "Test check."}
                                              for name in checks])
            return fixture_data.default_responder(role, system, user)

        service, _ = make_service(responder, background=False)
        view = service.start("moderate", user_id="user-a")
        self.assertEqual(view["status"], "awaiting_approval")
        progress = view["progress"]
        revision = [event for event in progress["events"] if event["kind"] == "revision_requested"]
        self.assertEqual([event["symbol"] for event in revision], ["JPM"])
        # three analysts, rationale, critic, one JPM re-research, rationale, critic
        self.assertEqual(progress["calls_done"], 8)
        self.assertEqual(progress["companies"]["JPM"], "done")
        self.assertEqual(progress["phase"], "critic")

    def test_usage_rows_keep_the_run_and_the_company_under_parallelism(self):
        events = []
        usage.set_recorder(events.append)
        self.addCleanup(usage.set_recorder, None)
        barrier = threading.Barrier(3, timeout=5)

        def responder(role, system, user):
            if role == "analyst":
                company = json.loads(user)["company"]
                barrier.wait()
                usage.record(UsageEvent(provider="fixture", model=f"model-{company}", purpose="analyst", status="ok"))
            return fixture_data.default_responder(role, system, user)

        service, _ = make_service(responder, background=False)
        run_id = service.start("moderate", user_id="user-a")["run_id"]
        analyst_events = [event for event in events if event.purpose == "analyst"]
        self.assertEqual(len(analyst_events), 3)
        for event in analyst_events:
            self.assertEqual(event.run_id, run_id)
            self.assertEqual(event.model, f"model-{event.symbol}")


class FiguresAndRunListTests(unittest.TestCase):
    def test_new_run_figures_come_from_the_data_module(self):
        service, _ = make_service(fixture_data.default_responder, background=False)
        view = service.start("moderate", user_id="user-a")
        tools = {item["id"]: item for symbol in fixture_data.SYMBOLS
                 for item in fixture_data.price_statistics()["tools"][symbol]}
        for symbol in fixture_data.SYMBOLS:
            figures = view["figures"][symbol]
            self.assertEqual(figures["revenue_growth"], tools[f"tool:fundamentals:{symbol}"]["revenue_growth"])
            self.assertEqual(figures["return_12m"], tools[f"tool:technicals:{symbol}"]["return_12m"])
            self.assertEqual(figures["excess_return_vs_benchmark"],
                             tools[f"tool:market:{symbol}"]["excess_return_vs_benchmark"])
            self.assertEqual(figures["news_count"], 1)  # the fixture supplies one news item per company

    def test_old_run_without_stored_figures_derives_them_from_sources_and_report(self):
        service, store = make_service(fixture_data.default_responder, background=False)
        expected = service.start("moderate", user_id="user-a")["figures"]
        run_id = "run-old-" + uuid.uuid4().hex
        store.create_run(run_id, "moderate", "user-a", default_portfolio_id("user-a"))
        state = initial_state(run_id, "moderate", fixture_data)
        del state["figures"]  # a run saved before figures were stored
        service.graph.invoke(state, {"configurable": {"thread_id": run_id}})
        proposal = service.view(run_id, user_id="user-a")["proposal_id"]
        approved = service.approve(run_id, proposal, True, user_id="user-a")
        self.assertEqual(approved["status"], "completed")
        self.assertEqual(approved["figures"], expected)

    def test_run_list_is_newest_first_and_only_shows_the_users_runs(self):
        service, _ = make_service(fixture_data.default_responder, background=False)
        first = service.start("moderate", user_id="user-a")["run_id"]
        second = service.start("conservative", user_id="user-a")["run_id"]
        service.start("moderate", user_id="user-b")
        runs = service.list_runs("user-a")["runs"]
        self.assertEqual([run["run_id"] for run in runs], [second, first])
        self.assertEqual(set(runs[0]), {"run_id", "profile", "status", "created_at", "portfolio_id"})
        self.assertEqual(runs[0]["profile"], "conservative")
        self.assertEqual(service.list_runs("user-c")["runs"], [])

    def test_interrupted_runs_show_failed_and_other_statuses_are_untouched(self):
        service, store = make_service(fixture_data.default_responder)
        interrupted = "run-int-" + uuid.uuid4().hex
        waiting = "run-wait-" + uuid.uuid4().hex
        store.create_run(interrupted, "moderate", "user-a", default_portfolio_id("user-a"))
        store.create_run(waiting, "moderate", "user-a", default_portfolio_id("user-a"))
        store.set_status(waiting, "awaiting_approval")
        self.assertEqual(service.view(interrupted, user_id="user-a")["status"], "running")
        self.assertEqual(store.fail_interrupted_runs(), 1)
        view = service.view(interrupted, user_id="user-a")
        self.assertEqual(view["status"], "failed")
        self.assertEqual(view["error"], INTERRUPTED_ERROR)
        self.assertEqual(store.get_run(waiting)["status"], "awaiting_approval")

    def test_other_users_runs_look_missing(self):
        service, _ = make_service(fixture_data.default_responder, background=False)
        run_id = service.start("moderate", user_id="user-a")["run_id"]
        with self.assertRaises(ServiceError) as raised:
            service.view(run_id, user_id="user-b")
        self.assertEqual(raised.exception.http_code, 404)


# --- watchlist and portfolio ---------------------------------------------------------------------------------

def ny(year, month, day, hour=0, minute=0):
    return datetime(year, month, day, hour, minute, tzinfo=NEW_YORK).astimezone(UTC)


def bar(ts, close):
    return {"ts": ts, "open": close, "high": close + 0.5, "low": close - 0.5, "close": close, "volume": 100}


class FakePriceStore:
    """Same reads as PriceStore, from lists in memory."""

    def __init__(self, minute=None, daily=None):
        self.minute = minute or {}
        self.daily = daily or {}

    def bars(self, symbol, interval, since=None):
        rows = self.minute.get(symbol, []) if interval == "1m" else self.daily.get(symbol, [])
        return sorted(rows, key=lambda row: row["ts"])

    def recent_bars(self, symbol, interval, limit):
        return self.bars(symbol, interval)[-limit:]

    def daily_close(self, symbol, day):
        for row in self.daily.get(symbol, []):
            if row["ts"].date() == day:
                return row["close"]
        return None

    generation = 0  # the real store counts writes; the fake never writes

    def recent_bars_many(self, symbols, interval, limit):
        return {symbol: self.recent_bars(symbol, interval, limit) for symbol in symbols
                if self.bars(symbol, interval)}

    def daily_closes_on(self, symbols, day):
        rows = {symbol: row["close"] for symbol in symbols for row in self.daily.get(symbol, [])
                if row["ts"].date() == day}
        return rows


def session_minutes(day, count, start_close):
    """1-minute bars from 09:30 New York on `day`, one per minute, rising by 0.01 each minute."""
    start = datetime.combine(day, datetime.min.time().replace(hour=9, minute=30), tzinfo=NEW_YORK)
    return [bar((start + timedelta(minutes=i)).astimezone(UTC), start_close + 0.01 * i) for i in range(count)]


OPEN_DAY = date(2026, 6, 16)  # a Tuesday
PREVIOUS = date(2026, 6, 15)


def price_fixture(*, closed_session_close=None):
    minute = {"AAA": session_minutes(OPEN_DAY, 390, 100.0), "BBB": session_minutes(OPEN_DAY, 60, 50.0)}
    daily = {
        "AAA": [bar(ny(2026, 6, 12).astimezone(UTC).replace(hour=0), 98.0),
                bar(datetime(2026, 6, 15, tzinfo=UTC), 99.0)],
        "BBB": [bar(datetime(2026, 6, 15, tzinfo=UTC), 49.0)],
    }
    if closed_session_close is not None:
        daily["AAA"].append(bar(datetime(2026, 6, 16, tzinfo=UTC), closed_session_close))
    return minute, daily


class WatchlistTests(unittest.TestCase):
    def service(self, now, **kwargs):
        minute, daily = price_fixture(**kwargs)
        store = FakePriceStore(minute, daily)
        return prices.PriceService(store, ["AAA", "BBB", "CCC"], now=lambda: now)

    def test_watchlist_rows_equal_chart_one_day_while_open(self):
        service = self.service(ny(2026, 6, 16, 11, 0))
        view = service.watchlist()
        self.assertTrue(view["market_open"])
        self.assertIsNone(view["next_open"])
        for entry in view["companies"][:2]:
            chart = service.chart(entry["symbol"], "1d")
            self.assertEqual(entry["last_price"], chart["last_price"])
            self.assertEqual(entry["change"], chart["change"])
            self.assertEqual(entry["change_pct"], chart["change_pct"])
        self.assertEqual(view["companies"][0]["change"], round(view["companies"][0]["last_price"] - 99.0, 4))

    def test_watchlist_uses_the_stored_daily_close_after_the_session_and_matches_chart(self):
        service = self.service(ny(2026, 6, 16, 17, 0), closed_session_close=101.25)
        view = service.watchlist()
        self.assertFalse(view["market_open"])
        self.assertEqual(view["next_open"], ny(2026, 6, 17, 9, 30).isoformat())
        first = view["companies"][0]
        self.assertEqual(first["last_price"], service.chart("AAA", "1d")["last_price"])
        self.assertEqual(first["last_price"], 101.25)
        self.assertEqual(first["change"], round(101.25 - 99.0, 4))

    def test_line_has_at_most_26_points_and_ends_on_the_last_candle(self):
        service = self.service(ny(2026, 6, 16, 17, 0))
        companies = {c["symbol"]: c for c in service.watchlist()["companies"]}
        self.assertEqual(len(companies["AAA"]["line"]), prices.LINE_POINTS)  # 78 five-minute candles
        self.assertEqual(companies["AAA"]["line"][-1], service.chart("AAA", "1d")["candles"][-1]["close"])
        self.assertEqual(len(companies["BBB"]["line"]), 12)  # 60 minutes make 12 five-minute candles
        self.assertEqual(companies["CCC"], {"symbol": "CCC", "name": universe.NAMES.get("CCC"),
                                            "sector": universe.SECTORS.get("CCC"), "last_price": None,
                                            "change": None, "change_pct": None, "line": []})

    def test_as_of_is_the_newest_bar_and_null_without_bars(self):
        service = self.service(ny(2026, 6, 16, 17, 0))
        view = service.watchlist()
        self.assertEqual(view["as_of"], session_minutes(OPEN_DAY, 390, 100.0)[-1]["ts"].isoformat())
        empty = prices.PriceService(FakePriceStore(), ["AAA"], now=lambda: ny(2026, 6, 16, 17, 0)).watchlist()
        self.assertIsNone(empty["as_of"])


def book_for(execution_day, holdings, cash):
    plan = {"execution_at": ny(execution_day.year, execution_day.month, execution_day.day, 15, 0).isoformat(),
            "balances": {"cash": cash, "holdings": holdings}}
    return {"run_id": "run-book", "profile": "moderate", "opened_at": "2026-06-15T19:00:00+00:00", "plan": plan}


class PortfolioTests(unittest.TestCase):
    def setUp(self):
        self.minute_now = ny(2026, 6, 16, 17, 0)  # closed, so the last price is the newest minute close

    def valuation(self, daily_aaa, last_aaa, daily_bbb=None, last_bbb=45.0):
        minute = {"AAA": [bar(ny(2026, 6, 16, 9, 30), last_aaa)] if last_aaa is not None else [],
                  "BBB": [bar(ny(2026, 6, 16, 9, 30), last_bbb)] if last_bbb is not None else []}
        daily = {"AAA": [bar(datetime(2026, 6, 15, tzinfo=UTC), daily_aaa)] if daily_aaa else [],
                 "BBB": [bar(datetime(2026, 6, 15, tzinfo=UTC), daily_bbb)] if daily_bbb else []}
        return prices.PriceService(FakePriceStore(minute, daily), ["AAA", "BBB"], now=lambda: self.minute_now)

    def view(self, service, holdings, cash="250.00"):
        book = book_for(PREVIOUS, holdings, cash)
        from backend.app.v2.service import build_portfolio
        return build_portfolio(book, {}, service)

    def test_holdings_are_valued_by_hand_at_the_purchase_day_close(self):
        service = self.valuation(daily_aaa=100.0, last_aaa=110.0, daily_bbb=50.0, last_bbb=45.0)
        view = self.view(service, {"AAA": {"quantity": "10", "cost": "1000"},
                                   "BBB": {"quantity": "10", "cost": "500"}})
        self.assertEqual(view["start_value"], "1750.00")
        self.assertEqual(view["value"], "1800.00")
        self.assertEqual(view["gain"], "50.00")
        self.assertEqual(view["gain_pct"], round(50 / 1750, 6))
        self.assertEqual(view["cash"], "250.00")
        first, second = view["holdings"]
        self.assertEqual([first["symbol"], second["symbol"]], ["AAA", "BBB"])  # largest value first
        self.assertEqual((first["cost"], first["bought_at"], first["last_price"]), ("1000.00", "100.00", "110.00"))
        self.assertEqual((first["value"], first["gain"]), ("1100.00", "100.00"))
        self.assertEqual(first["gain_pct"], 0.1)
        self.assertEqual(first["weight"], round(1000 / 1750, 6))
        self.assertEqual(first["shares"], 10.0)
        self.assertEqual((second["value"], second["gain"]), ("450.00", "-50.00"))
        self.assertEqual(second["gain_pct"], -0.1)

    def test_opened_at_is_the_execution_day_not_the_approval_day(self):
        service = self.valuation(daily_aaa=100.0, last_aaa=110.0)
        book = book_for(PREVIOUS, {"AAA": {"quantity": "10", "cost": "1000"}}, "0.00")
        book["opened_at"] = "2026-06-16T17:00:00+00:00"  # approved later, on 16 June
        from backend.app.v2.service import build_portfolio
        view = build_portfolio(book, {}, service)
        self.assertEqual(view["opened_at"], book["plan"]["execution_at"])
        self.assertTrue(view["opened_at"].startswith(PREVIOUS.isoformat()))

    def test_a_two_for_one_split_after_purchase_does_not_change_the_value(self):
        before = self.view(self.valuation(100.0, 110.0), {"AAA": {"quantity": "10", "cost": "1000"}}, cash="0.00")
        # After a 2-for-1 split the stored history is adjusted: the purchase close halves and the last price halves.
        after = self.view(self.valuation(50.0, 55.0), {"AAA": {"quantity": "10", "cost": "1000"}}, cash="0.00")
        self.assertEqual(before["holdings"][0]["value"], after["holdings"][0]["value"])
        self.assertEqual(after["holdings"][0]["value"], "1100.00")
        self.assertEqual(after["holdings"][0]["bought_at"], "50.00")
        self.assertEqual(after["holdings"][0]["shares"], 20.0)

    def test_missing_purchase_close_keeps_the_recorded_quantity_and_only_a_missing_price_nulls(self):
        service = self.valuation(daily_aaa=100.0, last_aaa=110.0, daily_bbb=None)
        view = self.view(service, {"AAA": {"quantity": "10", "cost": "1000"},
                                   "BBB": {"quantity": "10", "cost": "500"}})
        by_symbol = {holding["symbol"]: holding for holding in view["holdings"]}
        self.assertEqual((by_symbol["BBB"]["shares"], by_symbol["BBB"]["bought_at"]), (10.0, "50.00"))
        self.assertEqual(by_symbol["BBB"]["value"], "450.00")  # quantity 10 x last 45
        self.assertEqual(view["value"], "1800.00")
        self.assertEqual(view["gain"], "50.00")
        # A missing last price is the case that nulls the holding and the totals.
        no_last = self.valuation(daily_aaa=100.0, last_aaa=110.0, daily_bbb=50.0, last_bbb=None)
        view = self.view(no_last, {"AAA": {"quantity": "10", "cost": "1000"},
                                   "BBB": {"quantity": "10", "cost": "500"}})
        by_symbol = {holding["symbol"]: holding for holding in view["holdings"]}
        self.assertIsNone(by_symbol["BBB"]["value"])
        self.assertIsNone(view["value"])
        self.assertIsNone(view["gain"])
        self.assertIsNone(view["gain_pct"])
        self.assertEqual(view["start_value"], "1750.00")

    def test_a_small_difference_from_the_close_uses_the_ledger_price_and_quantity(self):
        # The ledger paid 442.690002 (an intraday price) and the stored close is 441.60: no split, so the recorded
        # quantity stands and the purchase price shown is the ledger's.
        service = self.valuation(daily_aaa=441.60, last_aaa=450.0)
        view = self.view(service, {"AAA": {"quantity": "10", "cost": "4426.90002"}}, cash="0.00")
        holding = view["holdings"][0]
        self.assertEqual(holding["bought_at"], "442.69")
        self.assertEqual(holding["shares"], 10.0)
        self.assertEqual(holding["value"], "4500.00")  # 10 x 450, not 4426.90002 x 450 / 441.60

    def test_a_one_for_ten_reverse_split_after_purchase_does_not_change_the_value(self):
        # 100 shares at 10 each. A 1-for-10 reverse split makes the adjusted history 100 per share and the holding
        # 10 shares, so the value is 10 x 120 whatever the recorded quantity says.
        before = self.view(self.valuation(10.0, 12.0), {"AAA": {"quantity": "100", "cost": "1000"}}, cash="0.00")
        after = self.view(self.valuation(100.0, 120.0), {"AAA": {"quantity": "100", "cost": "1000"}}, cash="0.00")
        self.assertEqual(before["holdings"][0]["value"], "1200.00")
        self.assertEqual(after["holdings"][0]["value"], "1200.00")
        self.assertEqual(after["holdings"][0]["shares"], 10.0)
        self.assertEqual(after["holdings"][0]["bought_at"], "100.00")

    def test_purchase_uses_the_new_york_date_of_the_execution_time(self):
        seen = []
        service = self.valuation(daily_aaa=100.0, last_aaa=110.0)
        original = service.store.daily_closes_on

        def spy(symbols, day):  # PriceService reads the closes of a date in one call
            seen.append(day)
            return original(symbols, day)

        service.store.daily_closes_on = spy
        # 02:30 UTC on 16 June is still 15 June in New York.
        book = {"run_id": "run-x", "profile": "moderate", "opened_at": "x",
                "plan": {"execution_at": "2026-06-16T02:30:00+00:00",
                         "balances": {"cash": "0", "holdings": {"AAA": {"quantity": "1", "cost": "100"}}}}}
        from backend.app.v2.service import build_portfolio
        build_portfolio(book, {}, service)
        self.assertEqual(seen, [date(2026, 6, 15)])


class ExactBookTests(unittest.TestCase):
    """Book numbers are exact strings (fractions from opening_plan). The values must not go through floats."""

    def test_fraction_strings_are_valued_exactly(self):
        cost = Fraction(47291026837, 1250000)
        cash = Fraction(1, 3)
        book = book_for(PREVIOUS, {"AAA": {"quantity": "9", "cost": "47291026837/1250000"}}, "1/3")
        minute = {"AAA": [bar(ny(2026, 6, 16, 9, 30), 110.0)]}
        daily = {"AAA": [bar(datetime(2026, 6, 15, tzinfo=UTC), 100.0)]}
        service = prices.PriceService(FakePriceStore(minute, daily), ["AAA"], now=lambda: ny(2026, 6, 16, 17, 0))
        from backend.app.v2.service import build_portfolio
        view = build_portfolio(book, {}, service)
        start = cost + cash
        value = cost * Fraction(110) / Fraction(100)
        self.assertEqual(view["start_value"], money_text(start))
        self.assertEqual(view["value"], money_text(value + cash))
        self.assertEqual(view["gain"], money_text(value - cost))
        holding = view["holdings"][0]
        self.assertEqual(holding["cost"], money_text(cost))
        self.assertEqual(holding["value"], money_text(value))
        self.assertEqual(holding["weight"], six_places(cost / start))
        self.assertEqual(holding["shares"], six_places(cost / 100))
        self.assertEqual(view["cash"], money_text(cash))

    def test_book_from_a_full_fixture_run_through_approve_is_valued_from_its_ledger(self):
        fill = fixture_data.fill()
        fill_day = datetime.fromisoformat(fill["execution_at"]).astimezone(NEW_YORK).date()
        buy = {symbol: Fraction(str(quote["price"])) for symbol, quote in fill["quotes"].items()}

        class FillPrices:
            """Purchase closes are the fixture fill prices; the last price is 25% higher."""

            def daily_close(self, symbol, day):
                return buy.get(symbol) if day == fill_day else None

            def quote(self, symbol):
                if symbol not in buy:
                    return None
                return {"last_price": float(buy[symbol]) * 1.25,
                        "last_bar_at": datetime(2026, 12, 11, 20, 0, tzinfo=UTC)}

        service, store = make_service(fixture_data.default_responder, background=False, prices=FillPrices())
        view = service.start("moderate", user_id="user-a")
        service.approve(view["run_id"], view["proposal_id"], True, user_id="user-a")
        balances = store.get_book(view["run_id"])["plan"]["balances"]
        result = service.portfolio("user-a")
        cash = Fraction(balances["cash"])
        capital = Fraction(balances["capital"])
        # The ledger reconciles exactly: cash plus the cost of the holdings equals the capital.
        self.assertEqual(result["start_value"], money_text(capital))
        values = []
        by_symbol = {holding["symbol"]: holding for holding in result["holdings"]}
        for symbol, held in balances["holdings"].items():
            cost = Fraction(held["cost"])
            last = Fraction(repr(float(buy[symbol]) * 1.25))
            value = cost * last / buy[symbol]
            values.append(value)
            self.assertEqual(by_symbol[symbol]["cost"], money_text(cost))
            self.assertEqual(by_symbol[symbol]["bought_at"], money_text(buy[symbol]))
            self.assertEqual(by_symbol[symbol]["value"], money_text(value))
        total = sum(values, Fraction(0)) + cash
        self.assertEqual(result["value"], money_text(total))
        self.assertEqual(result["gain"], money_text(total - capital))
        ordered = [float(h["value"]) for h in result["holdings"]]
        self.assertEqual(ordered, sorted(ordered, reverse=True))  # largest value first


class MarketHoursNextOpenTests(unittest.TestCase):
    def test_next_open_cases(self):
        cases = {
            "saturday noon": (ny(2026, 12, 12, 12, 0), ny(2026, 12, 14, 9, 30)),
            "before the open": (ny(2026, 12, 15, 8, 0), ny(2026, 12, 15, 9, 30)),
            "after the close": (ny(2026, 12, 15, 17, 0), ny(2026, 12, 16, 9, 30)),
            "christmas day": (ny(2026, 12, 25, 10, 0), ny(2026, 12, 28, 9, 30)),
            "day before christmas after early close": (ny(2026, 12, 24, 14, 0), ny(2026, 12, 28, 9, 30)),
        }
        for name, (now, expected) in cases.items():
            with self.subTest(name):
                self.assertEqual(next_open(now), expected)

    def test_no_next_open_while_the_market_is_open(self):
        self.assertIsNone(next_open(ny(2026, 12, 15, 10, 0)))


class LiveDownloadGateTests(unittest.TestCase):
    """The fill session must be complete before any live price download (FEAT-0009 data guard)."""

    def test_session_completion_time_and_non_trading_days(self):
        self.assertEqual(market_hours.complete_at(date(2026, 12, 10)), ny(2026, 12, 10, 16, 15))
        self.assertIsNone(market_hours.complete_at(date(2026, 12, 25)))  # Christmas
        self.assertIsNone(market_hours.complete_at(date(2026, 12, 12)))  # Saturday

    def test_live_refusal_before_and_after_the_session_is_complete(self):
        from unittest import mock
        from backend.app.v2 import ingest
        with mock.patch.object(universe, "FILL_DATE", "2026-12-10"):
            self.assertIn("not complete", ingest.live_refusal(ny(2026, 12, 10, 16, 0)))
            self.assertIsNone(ingest.live_refusal(ny(2026, 12, 10, 16, 15)))
        with mock.patch.object(universe, "FILL_DATE", "2026-12-25"):
            self.assertIn("not a trading day", ingest.live_refusal(ny(2026, 12, 28, 12, 0)))

    def test_live_price_download_exits_non_zero_before_the_session_completes(self):
        from unittest import mock
        from backend.app.v2 import ingest
        future = date(2100, 1, 1)
        while future.weekday() != 0:  # a Monday, so the day is a trading day
            future += timedelta(days=1)
        with mock.patch.object(universe, "FILL_DATE", future.isoformat()), \
                mock.patch.object(ingest, "fetch_live") as fetch, contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(ingest.main(["--live", "--benchmark"]), 2)
            self.assertEqual(ingest.main(["--live"]), 2)
        fetch.assert_not_called()
        self.assertIn("not complete", err.getvalue())


# --- HTTP ---------------------------------------------------------------------------------------------------

class DashboardApiTests(unittest.TestCase):
    def setUp(self):
        self.gate = threading.Event()
        self.addCleanup(self.gate.set)
        store = MemoryStore()
        progress = ProgressStore()
        graph = build_graph(FixtureLLM(gated({"JNJ": self.gate})), store, InMemorySaver(), progress=progress)
        self.service = RunService(graph, store, progress=progress)
        self.fake = FakeOAuth()
        self.client = TestClient(create_app(self.service, AUTH, self.fake), base_url=BASE_URL)

    def test_signed_out_requests_are_refused(self):
        for path in ("/api/v2/runs", "/api/v2/watchlist", "/api/v2/portfolio"):
            with self.subTest(path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.json()["error"]["status"], "not_signed_in")

    def test_portfolio_is_404_until_a_book_exists(self):
        sign_in(self.client, self.fake)
        response = self.client.get("/api/v2/portfolio")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["error"], {"status": "no_portfolio",
                                                    "message": "Approve a portfolio to see it here"})

    def test_post_while_running_returns_409_and_runs_list_is_shaped(self):
        sign_in(self.client, self.fake)
        first = self.client.post("/api/v2/runs", json={"profile": "moderate"})
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json()["status"], "running")
        second = self.client.post("/api/v2/runs", json={"profile": "moderate"})
        self.assertEqual(second.status_code, 409)
        self.assertEqual(second.json()["error"]["status"], "run_in_progress")
        runs = self.client.get("/api/v2/runs").json()["runs"]
        self.assertEqual([run["run_id"] for run in runs], [first.json()["run_id"]])
        self.gate.set()
        self.service.wait(first.json()["run_id"], 10)


class PostgresDashboardStoreTests(unittest.TestCase):
    """The new SQL against the test database. Skipped when AOO_TEST_DATABASE_URL is not set."""

    def setUp(self):
        if not URL:
            self.skipTest("AOO_TEST_DATABASE_URL is not set")
        self.store = PostgresStore(URL)
        self.user = self.store.upsert_user("sub-" + uuid.uuid4().hex, "t@example.com", "Test")
        self.store.ensure_default_portfolio(self.user)

    def test_list_book_and_interrupted_runs(self):
        first, second = "run-" + uuid.uuid4().hex, "run-" + uuid.uuid4().hex
        self.store.create_run(first, "moderate", self.user, default_portfolio_id(self.user))
        self.store.create_run(second, "conservative", self.user, default_portfolio_id(self.user))
        runs = self.store.list_runs(default_portfolio_id(self.user), 30)
        self.assertEqual([run["run_id"] for run in runs], [second, first])
        self.assertIsNone(self.store.latest_book(default_portfolio_id(self.user)))
        self.store.open_book(first, "proposal-" + uuid.uuid4().hex, {"execution_at": "x", "balances": {}})
        book = self.store.latest_book(default_portfolio_id(self.user))
        self.assertEqual((book["run_id"], book["profile"]), (first, "moderate"))
        self.store.set_status(second, "awaiting_approval")
        self.store.set_status(first, "running")
        self.assertGreaterEqual(self.store.fail_interrupted_runs(), 1)
        self.assertEqual(self.store.get_run(first)["status"], "failed")
        self.assertEqual(self.store.get_run(second)["status"], "awaiting_approval")

    def test_daily_close_reads_the_bar_stamped_at_midnight_utc(self):
        symbol = "T" + uuid.uuid4().hex[:8]
        with psycopg.connect(URL, autocommit=True) as conn:
            conn.execute("INSERT INTO price_bars (symbol, interval, ts, open, high, low, close, volume) "
                         "VALUES (%s, '1d', %s, 1, 1, 1, 12.5, 1)", (symbol, datetime(2026, 6, 15, tzinfo=UTC)))
        bars = prices.PriceStore(URL)
        self.assertEqual(bars.daily_close(symbol, date(2026, 6, 15)), 12.5)
        self.assertIsNone(bars.daily_close(symbol, date(2026, 6, 16)))


if __name__ == "__main__":
    unittest.main()
