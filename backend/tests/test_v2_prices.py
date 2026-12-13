"""Price chart tests (FEAT-0007). Offline except the DB-backed classes, which use only AOO_TEST_DATABASE_URL.

No test calls Yahoo: fetch_bars gets a fake download, and poller tests use a fake fetch and clock."""
import math
import random
import unittest
import uuid
from datetime import date, datetime, time, timedelta, timezone
from fractions import Fraction
from pathlib import Path

import pandas as pd
import psycopg
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from backend.app.v2 import db, market_hours, prices, settings
from backend.app.v2.api import create_app
from backend.app.v2.auth import AuthSettings
from backend.app.v2.market_hours import NEW_YORK
from backend.app.v2.service import RunService, ServiceError
from backend.app.v2.sources import SourceError, yahoo
from backend.app.v2.store import MemoryStore
from backend.tests.test_v2_api import FakeOAuth, sign_in

URL = None
BASE_URL = "http://localhost:8770"
AUTH = AuthSettings(public_url=BASE_URL, session_secret="test-secret", client_id="cid", client_secret="csec",
                    allowed_emails=frozenset())
UTC = timezone.utc


def setUpModule():
    global URL
    settings.load_env()
    URL = settings.database_url(test=True)
    if not URL:
        raise unittest.SkipTest("AOO_TEST_DATABASE_URL is not set")
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS paper_books, price_bars, llm_calls, runs, portfolios, users, passages, query_vectors, "
                     "source_snapshots, alembic_version")
    db.upgrade(URL)


def ny(year, month, day, hour=0, minute=0):
    """A New York wall-clock time as an aware UTC datetime."""
    return datetime(year, month, day, hour, minute, tzinfo=NEW_YORK).astimezone(UTC)


def bar(ts, o, h, l, c, v=100):
    return {"ts": ts, "open": o, "high": h, "low": l, "close": c, "volume": v}


def make_frame(index, per_symbol):
    """A yfinance-shaped frame: MultiIndex columns (ticker, field), one row per index entry."""
    fields = ["Open", "High", "Low", "Close", "Volume"]
    columns = pd.MultiIndex.from_product([list(per_symbol), fields])
    data = [sum((list(per_symbol[s][i]) for s in per_symbol), []) for i in range(len(index))]
    return pd.DataFrame(data, index=index, columns=columns)


NAN = float("nan")


class MarketHoursTests(unittest.TestCase):
    def test_regular_weekday_closes_at_16(self):
        self.assertEqual(market_hours.session_close(date(2026, 12, 14)).hour, 16)

    def test_holiday_is_closed(self):
        self.assertIsNone(market_hours.session_close(date(2026, 12, 25)))
        self.assertFalse(market_hours.is_open(ny(2027, 1, 1, 10)))

    def test_early_close_at_13(self):
        self.assertEqual(market_hours.session_close(date(2026, 12, 24)).hour, 13)
        self.assertTrue(market_hours.is_open(ny(2026, 12, 24, 12)))
        self.assertFalse(market_hours.is_open(ny(2026, 12, 24, 13, 0)))

    def test_weekend_is_closed(self):
        self.assertIsNone(market_hours.session_close(date(2026, 12, 12)))
        self.assertFalse(market_hours.is_open(ny(2026, 12, 12, 10)))

    def test_open_boundaries(self):
        self.assertFalse(market_hours.is_open(ny(2026, 12, 14, 9, 29)))
        self.assertTrue(market_hours.is_open(ny(2026, 12, 14, 9, 30)))
        self.assertFalse(market_hours.is_open(ny(2026, 12, 14, 16, 0)))

    def test_dst_shifts_the_utc_open(self):
        # DST starts 14 March 2027: 09:30 New York is 14:30 UTC before it and 13:30 UTC after it.
        self.assertTrue(market_hours.is_open(datetime(2027, 3, 12, 14, 30, tzinfo=UTC)))
        self.assertFalse(market_hours.is_open(datetime(2027, 3, 12, 13, 30, tzinfo=UTC)))
        self.assertTrue(market_hours.is_open(datetime(2027, 3, 15, 13, 30, tzinfo=UTC)))


class FetchBarsTests(unittest.TestCase):
    def fetch(self, index, per_symbol, symbols=("AAA", "BBB"), interval="1m"):
        calls = []

        def download(requested, **kwargs):
            calls.append((requested, kwargs))
            return make_frame(index, per_symbol)

        result = yahoo.fetch_bars(list(symbols), "8d", interval, download=download)
        return result, calls

    def test_intraday_drops_nan_outside_hours_and_converts_to_utc(self):
        index = pd.DatetimeIndex([
            pd.Timestamp("2026-12-14 09:29", tz=NEW_YORK), pd.Timestamp("2026-12-14 09:30", tz=NEW_YORK),
            pd.Timestamp("2026-12-14 10:00", tz=NEW_YORK), pd.Timestamp("2026-12-14 10:01", tz=NEW_YORK),
            pd.Timestamp("2026-12-14 15:59", tz=NEW_YORK), pd.Timestamp("2026-12-14 16:00", tz=NEW_YORK)])
        aaa = [(1, 2, 0.5, 1.5, 10), (3, 4, 2.5, 3.5, 20), (NAN, 5, 4, 4.5, 30), (6, 7, 5.5, 6.5, NAN),
               (7, 8, 6.5, 7.5, 40), (9, 9, 8.5, 8.5, 50)]
        bbb = [(NAN, NAN, NAN, NAN, NAN)] * 6
        result, calls = self.fetch(index, {"AAA": aaa, "BBB": bbb})
        self.assertEqual(set(result), {"AAA"})  # BBB is all NaN, so it is omitted
        bars = result["AAA"]
        self.assertEqual([b["ts"] for b in bars], [ny(2026, 12, 14, 9, 30), ny(2026, 12, 14, 10, 1),
                                                   ny(2026, 12, 14, 15, 59)])
        self.assertEqual(bars[0]["ts"], datetime(2026, 12, 14, 14, 30, tzinfo=UTC))
        self.assertEqual(bars[1]["volume"], 0)  # NaN volume counts as zero
        self.assertIsInstance(bars[0]["volume"], int)
        self.assertIsInstance(bars[0]["close"], float)
        requested, kwargs = calls[0]
        self.assertEqual(requested, ["AAA", "BBB"])
        self.assertEqual(kwargs, {"period": "8d", "interval": "1m", "auto_adjust": False, "progress": False,
                                  "threads": True, "group_by": "ticker", "timeout": 15})

    def test_daily_date_is_not_shifted_by_time_zone(self):
        index = pd.DatetimeIndex([pd.Timestamp("2026-12-10", tz=NEW_YORK)])
        result, _ = self.fetch(index, {"AAA": [(9, 10, 8.5, 9.5, 1000)], "BBB": [(NAN,) * 5]}, interval="1d")
        self.assertEqual(result["AAA"], [bar(datetime(2026, 12, 10, tzinfo=UTC), 9, 10, 8.5, 9.5, 1000)])

    def test_every_symbol_empty_raises_no_prices(self):
        index = pd.DatetimeIndex([pd.Timestamp("2026-12-14 10:00", tz=NEW_YORK)])
        with self.assertRaises(SourceError) as raised:
            self.fetch(index, {"AAA": [(NAN,) * 5], "BBB": [(NAN,) * 5]})
        self.assertEqual(raised.exception.status, "no_prices")

    def test_download_failure_is_network_error_without_the_cause(self):
        def broken(*args, **kwargs):
            raise RuntimeError("secret-token-123 at https://example.invalid")

        with self.assertRaises(SourceError) as raised:
            yahoo.fetch_bars(["AAA"], "1d", "1m", download=broken)
        self.assertEqual(raised.exception.status, "network_error")
        self.assertNotIn("secret-token", str(raised.exception))
        self.assertTrue(raised.exception.__suppress_context__)


class AggregateTests(unittest.TestCase):
    def test_ohlcv_rules_by_hand(self):
        bars = [bar(ny(2026, 12, 14, 9, 30), 10, 11, 9, 10.5, 100),
                bar(ny(2026, 12, 14, 9, 31), 10.5, 12, 10, 11, 50),
                bar(ny(2026, 12, 14, 9, 34), 11, 11.5, 10.8, 11.2, 10)]
        result = prices.aggregate(bars, prices._intraday_key(5))
        self.assertEqual(len(result), 1)
        candle = result[0][1]
        self.assertEqual((candle["open"], candle["high"], candle["low"], candle["close"]), (10, 12, 9, 11.2))
        self.assertEqual(candle["volume"], 160)  # the 9:35 bucket is the next one
        self.assertEqual(candle["ts"], ny(2026, 12, 14, 9, 30))

    def test_daily_candle_is_stamped_with_its_first_bar(self):
        bars = [bar(ny(2026, 12, 14, 9, 31), 2, 3, 1, 2.5), bar(ny(2026, 12, 14, 15, 59), 2.5, 4, 2, 3.5)]
        candle = prices.aggregate(bars, prices._ny_day_key)[0][1]
        self.assertEqual(candle["ts"], ny(2026, 12, 14, 9, 31))
        self.assertEqual((candle["high"], candle["low"], candle["close"]), (4, 1, 3.5))

    def test_thirty_minute_buckets_anchor_at_0930(self):
        times = [ny(2026, 12, 14, 9, 31), ny(2026, 12, 14, 9, 59), ny(2026, 12, 14, 10, 0),
                 ny(2026, 12, 14, 15, 59)]
        bars = [bar(t, 1, 1, 1, 1) for t in times]
        starts = [candle["ts"] for _, candle in prices.aggregate(bars, prices._intraday_key(30))]
        self.assertEqual(starts, [ny(2026, 12, 14, 9, 30), ny(2026, 12, 14, 10, 0), ny(2026, 12, 14, 15, 30)])

    def test_sixty_minute_buckets_anchor_at_0930(self):
        bars = [bar(ny(2026, 12, 14, 10, 29), 1, 1, 1, 1), bar(ny(2026, 12, 14, 10, 30), 1, 1, 1, 1)]
        starts = [candle["ts"] for _, candle in prices.aggregate(bars, prices._intraday_key(60))]
        self.assertEqual(starts, [ny(2026, 12, 14, 9, 30), ny(2026, 12, 14, 10, 30)])

    def test_subtract_months_clamps_the_day(self):
        self.assertEqual(prices._subtract_months(date(2026, 3, 31), 1), date(2026, 2, 28))
        self.assertEqual(prices._subtract_months(date(2028, 3, 31), 1), date(2028, 2, 29))
        self.assertEqual(prices._subtract_months(date(2026, 12, 14), 12), date(2025, 12, 14))
        self.assertEqual(prices._subtract_months(date(2026, 1, 15), 3), date(2025, 10, 15))


class FakeStore:
    """Stands in for PriceStore in poller tests that need no database."""

    def __init__(self):
        self.rows = []

    def upsert(self, symbol, interval, bars):
        self.rows.append((symbol, interval, len(bars)))
        return len(bars)

    def recent_bars_many(self, symbols, interval, limit):
        return {}  # nothing stored yet, so every daily row is written

    def mark_changed(self):
        self.rows.append("changed")


def poller_fetch(fail=False):
    calls = []

    def fetch(symbols, period, interval):
        calls.append((period, interval))
        if fail:
            raise SourceError("network_error", "down")
        return {"AAA": [bar(ny(2026, 12, 14, 10, 0), 1, 1, 1, 1)]}

    fetch.calls = calls
    return fetch


class PollerTests(unittest.TestCase):
    def poller(self, fetch=None, poll_seconds=60):
        return prices.PricePoller(FakeStore(), ["AAA"], poll_seconds, fetch or poller_fetch())

    def test_closed_market_makes_no_fetch(self):
        fetch = poller_fetch()
        poller = self.poller(fetch)
        poller.last_refresh_at = ny(2026, 12, 14, 17)
        self.assertEqual(poller.decide(ny(2026, 12, 14, 20)), "idle")
        self.assertEqual(poller.tick(ny(2026, 12, 12, 10)), 60.0)
        self.assertEqual(fetch.calls, [])

    def test_open_market_polls(self):
        poller = self.poller()
        poller.last_refresh_at = ny(2026, 12, 14, 9)
        self.assertEqual(poller.decide(ny(2026, 12, 14, 10)), "poll")
        self.assertEqual(poller.decide(ny(2026, 12, 14, 16, 2)), "poll")  # 5-minute post-close window
        self.assertEqual(poller.decide(ny(2026, 12, 14, 16, 6)), "idle")

    def test_refresh_once_after_the_close(self):
        poller = self.poller()
        poller.last_refresh_at = ny(2026, 12, 14, 9)
        self.assertEqual(poller.decide(ny(2026, 12, 14, 16, 9)), "idle")
        self.assertEqual(poller.decide(ny(2026, 12, 14, 16, 10)), "refresh")
        poller.tick(ny(2026, 12, 14, 16, 10))
        self.assertEqual(poller.decide(ny(2026, 12, 14, 17)), "idle")
        self.assertEqual(poller.decide(ny(2026, 12, 15, 16, 12)), "refresh")

    def test_no_successful_refresh_retries_outside_the_window(self):
        poller = self.poller()
        self.assertEqual(poller.decide(ny(2026, 12, 12, 10)), "refresh")  # Saturday
        self.assertEqual(poller.decide(ny(2026, 12, 25, 10)), "refresh")  # holiday
        self.assertEqual(poller.decide(ny(2026, 12, 14, 20)), "refresh")  # weeknight after the window
        self.assertEqual(poller.decide(ny(2026, 12, 14, 10)), "poll")  # polling keeps priority while open

    def test_after_a_success_a_closed_market_stays_idle(self):
        poller = self.poller()
        poller.last_refresh_at = ny(2026, 12, 14, 17)
        self.assertEqual(poller.decide(ny(2026, 12, 12, 10)), "idle")
        self.assertEqual(poller.decide(ny(2026, 12, 14, 20)), "idle")

    def test_startup_refresh_after_the_point_skips_the_daily_one(self):
        poller = self.poller()
        poller.last_refresh_at = ny(2026, 12, 14, 17)
        self.assertEqual(poller.decide(ny(2026, 12, 14, 17, 30)), "idle")

    def test_failure_doubles_the_wait_to_fifteen_minutes_then_resets(self):
        fetch = poller_fetch(fail=True)
        poller = self.poller(fetch)
        now = ny(2026, 12, 14, 10)
        waits = [poller.tick(now) for _ in range(5)]
        self.assertEqual(waits, [120.0, 240.0, 480.0, 900.0, 900.0])
        fetch.calls.clear()
        healthy = poller_fetch()
        poller.fetch = healthy
        self.assertEqual(poller.tick(now), 60.0)
        self.assertEqual(healthy.calls, [("1d", "1m")])

    def test_poll_failure_does_not_raise_from_tick(self):
        poller = self.poller(poller_fetch(fail=True))
        self.assertEqual(poller.tick(ny(2026, 12, 14, 10)), 120.0)

    def test_post_close_refresh_failure_retries_with_backoff(self):
        poller = self.poller(poller_fetch(fail=True))
        poller.tick(ny(2026, 12, 14, 16, 10))
        self.assertIsNone(poller.last_refresh_at)
        self.assertEqual(poller.decide(ny(2026, 12, 14, 16, 30)), "refresh")

    def test_refresh_all_keeps_other_intervals_when_one_fails(self):
        requested = []

        def fetch(symbols, period, interval):
            requested.append(interval)
            if interval == "5m":
                raise SourceError("network_error", "down")
            return {"AAA": [bar(ny(2026, 12, 14, 10), 1, 1, 1, 1)]}

        counts = prices.refresh_all(FakeStore(), ["AAA"], fetch)
        self.assertEqual(counts, {"1m": 1, "5m": None, "1h": 1, "1d": 1})
        self.assertEqual(requested, ["1m", "5m", "1h", "1d"])

    def test_periods_per_interval(self):
        seen = []

        def fetch(symbols, period, interval):
            seen.append((interval, period))
            return {}

        prices.refresh_all(FakeStore(), ["AAA"], fetch)
        prices.poll_once(FakeStore(), ["AAA"], fetch)
        self.assertEqual(seen, [("1m", "8d"), ("5m", "60d"), ("1h", "2y"), ("1d", "max"), ("1m", "1d")])


class PriceServiceTests(unittest.TestCase):
    """Chart ranges over stored bars. Dates: Fri 11 Dec and Mon 14 Dec 2026 (New York)."""

    def setUp(self):
        self.symbol = "T" + uuid.uuid4().hex[:7].upper()
        self.store = prices.PriceStore(URL)
        self.store.upsert(self.symbol, "1d", [
            bar(datetime(2026, 12, 10, tzinfo=UTC), 9, 10, 8.5, 9.5, 1000),
            bar(datetime(2026, 12, 11, tzinfo=UTC), 10, 12, 9, 10.8, 1500),
            bar(datetime(2026, 12, 14, tzinfo=UTC), 20, 20, 19, 19.9, 9999),
        ])
        self.store.upsert(self.symbol, "1m", [
            bar(ny(2026, 12, 11, 9, 30), 10, 11, 9, 10.5, 100),
            bar(ny(2026, 12, 11, 9, 31), 10.5, 12, 10, 11, 50),
            bar(ny(2026, 12, 11, 9, 35), 11, 11.5, 10.8, 11.2, 10),
            bar(ny(2026, 12, 14, 9, 30), 20, 21, 19, 20.5, 100),
            bar(ny(2026, 12, 14, 9, 34), 20.5, 22, 20, 21, 200),
            bar(ny(2026, 12, 14, 15, 59), 21, 23, 20.5, 22, 300),
        ])
        self.store.upsert(self.symbol, "5m", [
            bar(ny(2026, 12, 11, 9, 30), 10, 11.2, 9.5, 10.9, 500),
            bar(ny(2026, 12, 14, 9, 30), 99, 99, 99, 99, 999),  # latest date uses 1m bars, so this is ignored
        ])
        self.open_now = ny(2026, 12, 14, 10, 0)
        self.closed_now = ny(2026, 12, 14, 17, 0)

    def service(self, now):
        return prices.PriceService(self.store, [self.symbol], now=lambda: now, poll_seconds=60)

    def times(self, payload):
        return [c["time"] for c in payload["candles"]]

    def test_1d_five_minute_candles_and_open_market(self):
        payload = self.service(self.open_now).chart(self.symbol, "1d")
        self.assertEqual(payload["candle"], "5m")
        self.assertEqual(payload["candles"], [
            {"time": int(ny(2026, 12, 14, 9, 30).timestamp()), "open": 20, "high": 22, "low": 19, "close": 21,
             "volume": 300},
            {"time": int(ny(2026, 12, 14, 15, 55).timestamp()), "open": 21, "high": 23, "low": 20.5, "close": 22,
             "volume": 300}])
        self.assertTrue(payload["market_open"])
        self.assertEqual(payload["last_price"], 22)
        self.assertEqual(payload["last_bar_at"], ny(2026, 12, 14, 15, 59).isoformat())
        self.assertEqual((payload["high"], payload["low"]), (23, 19))

    def test_1d_change_is_against_previous_daily_close(self):
        payload = self.service(self.closed_now).chart(self.symbol, "1d")
        self.assertFalse(payload["market_open"])
        self.assertEqual(payload["change_basis"], "previous close")
        # Closed with a stored bar for Monday: the headline is the stored close 19.9, measured from Friday's 10.8.
        self.assertEqual(payload["last_price"], 19.9)
        self.assertEqual(payload["change"], 9.1)
        self.assertEqual(payload["change_pct"], 0.842593)

    def test_1d_falls_back_to_first_open_when_no_previous_close(self):
        with psycopg.connect(URL) as conn:  # no bars before the session, so there is no previous close
            conn.execute("DELETE FROM price_bars WHERE symbol = %s AND ts < %s",
                         (self.symbol, datetime(2026, 12, 14, tzinfo=UTC)))
        payload = self.service(self.closed_now).chart(self.symbol, "1d")
        self.assertEqual(payload["change_basis"], "start of range")
        self.assertEqual(payload["change"], -0.1)  # stored close 19.9 against the first candle's open 20

    def test_1w_thirty_minute_candles_over_latest_sessions(self):
        payload = self.service(self.closed_now).chart(self.symbol, "1w")
        self.assertEqual(payload["candle"], "30m")
        self.assertEqual(self.times(payload), [int(ny(2026, 12, 11, 9, 30).timestamp()),
                                               int(ny(2026, 12, 14, 9, 30).timestamp()),
                                               int(ny(2026, 12, 14, 15, 30).timestamp())])
        friday = payload["candles"][0]
        self.assertEqual((friday["open"], friday["high"], friday["low"], friday["close"], friday["volume"]),
                         (10, 12, 9, 11.2, 160))
        self.assertEqual(payload["change_basis"], "start of range")
        self.assertEqual(payload["change"], 9.9)  # closed: stored close 19.9 against the first open 10

    def test_1m_sixty_minute_candles_use_five_minute_bars_before_latest_date(self):
        payload = self.service(self.closed_now).chart(self.symbol, "1m")
        self.assertEqual(payload["candle"], "1h")
        self.assertEqual(self.times(payload), [int(ny(2026, 12, 11, 9, 30).timestamp()),
                                               int(ny(2026, 12, 14, 9, 30).timestamp()),
                                               int(ny(2026, 12, 14, 15, 30).timestamp())])
        friday = payload["candles"][0]
        self.assertEqual((friday["open"], friday["high"], friday["low"], friday["close"]), (10, 11.2, 9.5, 10.9))
        self.assertEqual(payload["candles"][1]["open"], 20)  # 5m row of 99 on the latest date is not used

    def test_3m_and_1y_are_daily_candles(self):
        for name in ("3m", "1y"):
            payload = self.service(self.open_now).chart(self.symbol, name)
            self.assertEqual(payload["candle"], "1d")
            self.assertEqual(self.times(payload), ["2026-12-10", "2026-12-11", "2026-12-14"])
            today = payload["candles"][2]
            # Market open: today's candle comes from the 1-minute bars, not the stored 19.9 daily row.
            self.assertEqual((today["open"], today["high"], today["low"], today["close"], today["volume"]),
                             (20, 23, 19, 22, 600))

    def test_daily_closed_market_keeps_the_stored_row(self):
        payload = self.service(self.closed_now).chart(self.symbol, "3m")
        self.assertEqual(payload["candles"][2]["close"], 19.9)
        self.assertEqual(payload["candles"][2]["volume"], 9999)

    def test_last_price_is_the_same_for_every_range(self):
        for now, expected in ((self.open_now, 22), (self.closed_now, 19.9)):
            service = self.service(now)
            prices_seen = {name: service.chart(self.symbol, name)["last_price"] for name in prices.CHART_RANGES}
            self.assertEqual(prices_seen, {name: expected for name in prices.CHART_RANGES}, now.isoformat())

    def test_max_is_monthly_and_ascending(self):
        payload = self.service(self.open_now).chart(self.symbol, "max")
        self.assertEqual(payload["candle"], "1mo")
        self.assertEqual(payload["candles"], [{"time": "2026-12-10", "open": 9, "high": 23, "low": 8.5, "close": 22,
                                               "volume": 3100}])

    def test_1m_range_clamps_month_for_candles_older_than_latest(self):
        store_month = prices.PriceStore(URL)
        self.assertEqual(prices._subtract_months(date(2026, 3, 31), 1), date(2026, 2, 28))
        self.assertIsNotNone(store_month)

    def test_unknown_symbol_and_bad_range(self):
        service = self.service(self.open_now)
        with self.assertRaises(ServiceError) as unknown:
            service.chart("NOPE", "1d")
        self.assertEqual((unknown.exception.http_code, unknown.exception.status), (404, "unknown_symbol"))
        with self.assertRaises(ServiceError) as bad:
            service.chart(self.symbol, "2d")
        self.assertEqual((bad.exception.http_code, bad.exception.status), (422, "invalid_range"))

    def test_no_stored_bars_is_no_prices(self):
        empty = "E" + uuid.uuid4().hex[:7].upper()
        service = prices.PriceService(self.store, [empty], now=lambda: self.open_now)
        with self.assertRaises(ServiceError) as raised:
            service.chart(empty, "1d")
        self.assertEqual((raised.exception.http_code, raised.exception.status), (404, "no_prices"))
        self.assertEqual(str(raised.exception), "No prices stored yet for this company")

    def test_upsert_twice_keeps_count_and_corrects_values(self):
        symbol = "U" + uuid.uuid4().hex[:7].upper()
        first = [bar(ny(2026, 12, 14, 9, 30), 1, 2, 0.5, 1.5, 10), bar(ny(2026, 12, 14, 9, 31), 1, 2, 0.5, 1.6, 10)]
        self.store.upsert(symbol, "1m", first)
        self.store.upsert(symbol, "1m", [bar(ny(2026, 12, 14, 9, 30), 1, 3, 0.4, 2.5, 99)] + first[1:])
        rows = self.store.bars(symbol, "1m")
        self.assertEqual(len(rows), 2)
        self.assertEqual((rows[0]["high"], rows[0]["close"], rows[0]["volume"]), (3, 2.5, 99))
        self.assertEqual(rows[0]["ts"].tzinfo, UTC)


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.symbol = "A" + uuid.uuid4().hex[:7].upper()
        self.store = prices.PriceStore(URL)
        self.store.upsert(self.symbol, "1d", [bar(datetime(2026, 12, 14, tzinfo=UTC), 1, 2, 0.5, 1.5, 10)])
        self.store.upsert(self.symbol, "1m", [bar(ny(2026, 12, 14, 9, 30), 1, 2, 0.5, 1.5, 10)])
        self.memory = MemoryStore()
        self.fake = FakeOAuth()
        self.service = RunService(None, self.memory)
        self.priced = prices.PriceService(self.store, [self.symbol], now=lambda: ny(2026, 12, 14, 17))
        self.app = create_app(self.service, AUTH, self.fake, prices=self.priced)
        self.client = TestClient(self.app, base_url=BASE_URL)

    def test_requires_sign_in(self):
        response = self.client.get(f"/api/v2/prices/{self.symbol}?range=1d")
        self.assertEqual(response.status_code, 401)

    def test_unknown_symbol_is_404_and_bad_range_is_422(self):
        sign_in(self.client, self.fake)
        self.assertEqual(self.client.get("/api/v2/prices/NOPE").status_code, 404)
        response = self.client.get(f"/api/v2/prices/{self.symbol}?range=2d")
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["error"]["status"], "invalid_range")

    def test_prices_unavailable_is_503(self):
        app = create_app(self.service, AUTH, self.fake)
        client = TestClient(app, base_url=BASE_URL)
        sign_in(client, self.fake)
        response = client.get(f"/api/v2/prices/{self.symbol}?range=1d")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["error"]["status"], "prices_unavailable")

    def test_default_range_and_payload_shape(self):
        sign_in(self.client, self.fake)
        response = self.client.get(f"/api/v2/prices/{self.symbol}")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["range"], "1d")
        self.assertEqual(payload["candle"], "5m")
        self.assertEqual(len(payload["candles"]), 1)
        for key in ("symbol", "last_price", "last_bar_at", "market_open", "change", "change_pct", "change_basis",
                    "high", "low", "poll_seconds"):
            self.assertIn(key, payload)
        self.assertEqual(payload["poll_seconds"], 60)

    def test_daily_range_returns_candles(self):
        sign_in(self.client, self.fake)
        payload = self.client.get(f"/api/v2/prices/{self.symbol}?range=max").json()
        self.assertEqual(payload["candles"][0]["time"], "2026-12-14")
        self.assertEqual(payload["last_price"], 1.5)


# ---- Scroll-back history (FEAT-0007) -------------------------------------------------------------------------------
# One synthetic company, 2025-09-02 to 2026-03-27. Every session is derived from one deterministic 1-minute series, so
# 5-minute, hourly and daily bars agree exactly with the minute bars they came from.
#   - before 2026-02-27: hourly bars and daily bars only (the 1m range falls back to hourly)
#   - 2026-02-27 to 2026-03-27: 5-minute, hourly and daily bars
#   - 2026-03-20: 1-minute and daily bars only (the 1d and 1w fallback); no hourly bars, because chart() 1m does not
#     fall back to them inside its window (a known limit, see the FEAT-0007 closeout)
#   - 2026-03-20 to 2026-03-27: 1-minute bars too (the chart reads these)
#   - 2026-03-06: early close at 12:59; 2026-03-11 missing; 2026-03-16 a holiday gap
FIVE_MINUTE_FROM = date(2026, 2, 27)
ONE_MINUTE_ONLY = date(2026, 3, 20)
EARLY_CLOSE = date(2026, 3, 6)
HOLIDAY_GAPS = {date(2025, 11, 27), date(2025, 12, 25), date(2026, 1, 1), date(2026, 2, 16), date(2026, 3, 16)}
MISSING_SESSIONS = {date(2026, 3, 11)}
LATEST = date(2026, 3, 27)
LATEST_NOW = ny(2026, 3, 27, 17, 0)


def _weekdays(start, end):
    day = start
    while day <= end:
        if day.weekday() < 5:
            yield day
        day += timedelta(days=1)


SESSIONS = [d for d in _weekdays(date(2025, 9, 2), LATEST) if d not in HOLIDAY_GAPS and d not in MISSING_SESSIONS]


def session_minutes(day):
    rnd = random.Random(day.toordinal())
    count = 210 if day == EARLY_CLOSE else 390
    price = 50 + rnd.random() * 10
    out = []
    for i in range(count):
        start = datetime.combine(day, time(9, 30), tzinfo=NEW_YORK) + timedelta(minutes=i)
        opened, closed = price, price + rnd.uniform(-0.3, 0.3)
        out.append(bar(start.astimezone(UTC), opened, max(opened, closed) + rnd.uniform(0, 0.1),
                       min(opened, closed) - rnd.uniform(0, 0.1), closed, rnd.randint(100, 1000)))
        price = closed
    return out


def history_dataset():
    """{day: {interval: [bar]}} for every session, with the intervals each session really has."""
    data = {}
    for day in SESSIONS:
        minutes = session_minutes(day)
        entry = {"1d": [bar(
            datetime(day.year, day.month, day.day, tzinfo=UTC), minutes[0]["open"],
            max(b["high"] for b in minutes), min(b["low"] for b in minutes), minutes[-1]["close"],
            sum(b["volume"] for b in minutes))]}
        if day != ONE_MINUTE_ONLY:  # chart() 1m reads only 5-minute bars, so a session in its window needs them
            entry["1h"] = prices._intraday(minutes, 60)
        if day >= FIVE_MINUTE_FROM and day != ONE_MINUTE_ONLY:
            entry["5m"] = prices._intraday(minutes, 5)
        if day >= ONE_MINUTE_ONLY:
            entry["1m"] = minutes
        data[day] = entry
    return data


def reference_candles(data, range_name):
    """All candles of an intraday range, built one session at a time from the first source that has bars for it."""
    spec = prices.HISTORY_RANGES[range_name]
    out = []
    for day in sorted(data):
        source = next((interval for interval in spec["sources"] if data[day].get(interval)), None)
        if source is None:
            continue
        out.extend((day, prices._format(c, True)) for c in prices._intraday(data[day][source], spec["minutes"]))
    return out


class HistoryTests(unittest.TestCase):
    """Paging back from chart() must give the same series as building everything at once."""

    @classmethod
    def setUpClass(cls):
        cls.symbol = "H" + uuid.uuid4().hex[:7].upper()
        cls.store = prices.PriceStore(URL)
        cls.data = history_dataset()
        for day, entry in cls.data.items():
            for interval, bars in entry.items():
                cls.store.upsert(cls.symbol, interval, bars)
        cls.service = prices.PriceService(cls.store, [cls.symbol], now=lambda: LATEST_NOW)

    def page_back(self, range_name, first_time):
        """Follow `before` from first_time until has_more is false. Returns (pages, candles oldest first)."""
        pages, before = [], str(first_time)
        for _ in range(200):
            payload = self.service.history(self.symbol, range_name, before)
            pages.append(payload)
            if not payload["has_more"]:
                return pages, [c for page in reversed(pages) for c in page["candles"]]
            self.assertTrue(payload["candles"], "has_more without candles")
            before = str(payload["candles"][0]["time"])
        self.fail("history did not end")

    def expected_page(self, range_name, cutoff):
        """The reference candles before `cutoff` for the newest sessions that have any, with whole sessions."""
        before = [(day, c) for day, c in reference_candles(self.data, range_name) if c["time"] < cutoff]
        days = sorted({day for day, _ in before})[-prices.HISTORY_RANGES[range_name]["sessions"]:]
        return [c for day, c in before if day in days]

    def test_paging_back_from_chart_equals_the_all_at_once_series(self):
        for range_name in ("1d", "1w", "1m"):
            with self.subTest(range=range_name):
                chart_before = self.service.chart(self.symbol, range_name)
                chart = chart_before["candles"]
                _, older = self.page_back(range_name, chart[0]["time"])
                expected = [c for _, c in reference_candles(self.data, range_name)]
                self.assertEqual(older + chart, expected)
                self.assertEqual(self.service.chart(self.symbol, range_name), chart_before)  # chart unchanged
        for range_name in ("3m", "1y"):
            with self.subTest(range=range_name):
                chart = self.service.chart(self.symbol, range_name)["candles"]
                _, older = self.page_back(range_name, chart[0]["time"])
                expected = [prices._format(self.data[d]["1d"][0], False) for d in SESSIONS]
                self.assertEqual(older + chart, expected)

    def test_pages_hold_whole_sessions_of_the_right_size(self):
        for range_name in ("1d", "1w", "1m"):
            with self.subTest(range=range_name):
                chart = self.service.chart(self.symbol, range_name)["candles"]
                pages, _ = self.page_back(range_name, chart[0]["time"])
                size = prices.HISTORY_RANGES[range_name]["sessions"]
                seen = set()
                for page in pages:
                    days = {_session_of(c["time"]) for c in page["candles"]}
                    self.assertLessEqual(len(days), size)
                    self.assertFalse(seen & days, "a session is split across pages")
                    seen |= days
                for page in pages[:-1]:
                    self.assertEqual(len({_session_of(c["time"]) for c in page["candles"]}), size)

    def test_before_inside_a_session_returns_the_rest_of_that_session(self):
        cutoff = int(ny(2026, 3, 26, 10, 0).timestamp())  # 10:00 candle of 26 March: the session's first hour is known
        for range_name in ("1d", "1w"):
            with self.subTest(range=range_name):
                payload = self.service.history(self.symbol, range_name, str(cutoff))
                self.assertEqual([c["time"] for c in payload["candles"]],
                                 [c["time"] for c in self.expected_page(range_name, cutoff)])
                morning = [c["time"] for c in payload["candles"] if _session_of(c["time"]) == date(2026, 3, 26)]
                self.assertTrue(morning and max(morning) < cutoff)
                if range_name == "1d":  # 5-minute candles: 09:30 to 09:55 are the part before 10:00
                    self.assertEqual(morning[-1], int(ny(2026, 3, 26, 9, 55).timestamp()))
                    self.assertEqual(len(morning), 6)

    def test_5m_and_1h_sources_meet_without_duplicates(self):
        chart = self.service.chart(self.symbol, "1m")["candles"]
        _, older = self.page_back("1m", chart[0]["time"])
        times = [c["time"] for c in older + chart]
        self.assertEqual(times, sorted(set(times)))
        self.assertEqual(len(times), len(set(times)))

    def test_minute_fallback_and_early_close_and_holiday_gap(self):
        chart = self.service.chart(self.symbol, "1d")["candles"]
        _, older = self.page_back("1d", chart[0]["time"])
        candles = older + chart
        self.assertEqual(sum(1 for c in candles if _session_of(c["time"]) == ONE_MINUTE_ONLY), 78)
        self.assertEqual(sum(1 for c in candles if _session_of(c["time"]) == EARLY_CLOSE), 42)  # 12:59 close
        self.assertFalse(any(_session_of(c["time"]) in MISSING_SESSIONS | HOLIDAY_GAPS for c in candles))
        month = self.service.history(self.symbol, "1m", str(self.service.chart(self.symbol, "1m")["candles"][0]["time"]))
        self.assertFalse(any(_session_of(c["time"]) == ONE_MINUTE_ONLY for c in month["candles"]))

    def test_end_of_history_and_oldest_available(self):
        oldest_1d = int(ny(2026, 2, 27, 9, 30).timestamp())
        chart = self.service.chart(self.symbol, "1d")["candles"]
        pages, older = self.page_back("1d", chart[0]["time"])
        self.assertFalse(pages[-1]["has_more"])
        self.assertEqual(pages[-1]["oldest_available"], oldest_1d)
        self.assertEqual(older[0]["time"], oldest_1d)
        oldest_1m = int(ny(2025, 9, 2, 9, 30).timestamp())
        chart_1m = self.service.chart(self.symbol, "1m")["candles"]
        pages_1m, _ = self.page_back("1m", chart_1m[0]["time"])
        self.assertEqual(pages_1m[-1]["oldest_available"], oldest_1m)
        self.assertGreater(len(pages_1m), 1)  # 1m: about 120 hourly sessions in 60-session pages

    def test_max_is_empty_and_daily_pages_are_250(self):
        payload = self.service.history(self.symbol, "max", "2026-03-27")
        self.assertEqual((payload["candles"], payload["has_more"]), ([], False))
        self.assertEqual(payload["oldest_available"], SESSIONS[0].isoformat())
        chart = self.service.chart(self.symbol, "3m")["candles"]
        pages, _ = self.page_back("3m", chart[0]["time"])
        for page in pages:
            self.assertLessEqual(len(page["candles"]), 250)
            if page["has_more"]:
                self.assertEqual(len(page["candles"]), 250)

    def test_bad_before_values_and_unknown_symbol_and_range(self):
        cases = [("1d", None), ("1d", "abc"), ("1d", "1.5"), ("1d", "2026-03-27"), ("1w", "-5"),
                 ("1m", "99999999999"), ("3m", "1790000000"), ("3m", "2026-02-30"), ("max", "2026/03/27")]
        for range_name, before in cases:
            with self.subTest(range=range_name, before=before):
                with self.assertRaises(ServiceError) as raised:
                    self.service.history(self.symbol, range_name, before)
                self.assertEqual((raised.exception.http_code, raised.exception.status), (422, "invalid_before"))
        with self.assertRaises(ServiceError) as unknown:
            self.service.history("NOPE", "1d", "1")
        self.assertEqual((unknown.exception.http_code, unknown.exception.status), (404, "unknown_symbol"))
        with self.assertRaises(ServiceError) as bad:
            self.service.history(self.symbol, "2d", "1")
        self.assertEqual((bad.exception.http_code, bad.exception.status), (422, "invalid_range"))


def _session_of(unix_seconds):
    return datetime.fromtimestamp(unix_seconds, NEW_YORK).date()


class HistoryApiTests(unittest.TestCase):
    def setUp(self):
        self.symbol = "Y" + uuid.uuid4().hex[:7].upper()
        store = prices.PriceStore(URL)
        store.upsert(self.symbol, "1d", [bar(datetime(2026, 3, 26, tzinfo=UTC), 1, 2, 0.5, 1.5, 10)])
        store.upsert(self.symbol, "1m", [bar(ny(2026, 3, 27, 9, 30), 1, 2, 0.5, 1.5, 10)])
        self.fake = FakeOAuth()
        self.priced = prices.PriceService(store, [self.symbol], now=lambda: LATEST_NOW)
        self.client = TestClient(create_app(RunService(None, MemoryStore()), AUTH, self.fake, prices=self.priced),
                                 base_url=BASE_URL)

    def test_requires_sign_in(self):
        response = self.client.get(f"/api/v2/prices/{self.symbol}/history?range=3m&before=2026-03-26")
        self.assertEqual(response.status_code, 401)

    def test_history_route_returns_the_page_shape(self):
        sign_in(self.client, self.fake)
        response = self.client.get(f"/api/v2/prices/{self.symbol}/history?range=3m&before=2026-03-27")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(set(payload), {"symbol", "range", "candle", "candles", "has_more", "oldest_available"})
        self.assertEqual((payload["candle"], payload["candles"][0]["time"]), ("1d", "2026-03-26"))
        self.assertFalse(payload["has_more"])

    def test_errors_over_http(self):
        sign_in(self.client, self.fake)
        url = f"/api/v2/prices/{self.symbol}/history"
        self.assertEqual(self.client.get(f"{url}?range=1d").status_code, 422)
        response = self.client.get(f"{url}?range=1d&before=2026-03-27")
        self.assertEqual((response.status_code, response.json()["error"]["status"]), (422, "invalid_before"))
        self.assertEqual(self.client.get(f"{url}?range=2d&before=1").status_code, 422)
        self.assertEqual(self.client.get("/api/v2/prices/NOPE/history?range=1d&before=1").status_code, 404)

    def test_prices_unavailable_is_503(self):
        client = TestClient(create_app(RunService(None, MemoryStore()), AUTH, self.fake), base_url=BASE_URL)
        sign_in(client, self.fake)
        response = client.get(f"/api/v2/prices/{self.symbol}/history?range=1d&before=1")
        self.assertEqual(response.status_code, 503)


class MigrationTests(unittest.TestCase):
    """Migration 0006 on the test database: '1h' is allowed, the downgrade removes it and restores the old check."""

    def insert_interval(self, interval):
        with psycopg.connect(URL, autocommit=True) as conn:
            conn.execute("INSERT INTO price_bars (symbol, interval, ts, open, high, low, close, volume) "
                         "VALUES ('MIG', %s, %s, 1, 1, 1, 1, 1) ON CONFLICT DO NOTHING",
                         (interval, datetime(2026, 1, 2, 14, tzinfo=UTC)))

    def test_hourly_interval_is_allowed_and_others_are_not(self):
        self.assertEqual(db.current_revision(URL), "0007")
        self.insert_interval("1h")
        with self.assertRaises(psycopg.errors.CheckViolation):
            self.insert_interval("2h")

    def test_downgrade_removes_hourly_bars_and_upgrade_restores_them(self):
        from alembic import command
        config = db._config(URL)
        self.insert_interval("1h")
        command.downgrade(config, "0005")
        try:
            self.assertEqual(db.current_revision(URL), "0005")
            with psycopg.connect(URL) as conn:
                self.assertEqual(conn.execute("SELECT count(*) FROM price_bars WHERE interval = '1h'").fetchone()[0], 0)
            with self.assertRaises(psycopg.errors.CheckViolation):
                self.insert_interval("1h")
        finally:
            command.upgrade(config, "head")
        self.assertEqual(db.current_revision(URL), "0007")
        self.insert_interval("1h")


class CountingStore:
    """Bars in memory with the same read methods as PriceStore, and a count of every read. `generation` moves when a
    test writes, as the real store does."""

    def __init__(self, minute, daily):
        self.minute, self.daily = minute, daily
        self.generation = 0
        self.reads = []

    def recent_bars_many(self, symbols, interval, limit):
        self.reads.append(("recent", interval))
        source = self.minute if interval == "1m" else self.daily
        return {symbol: source[symbol][-limit:] for symbol in symbols if source.get(symbol)}

    def daily_closes_on(self, symbols, day):
        self.reads.append(("closes", day))
        return {symbol: row["close"] for symbol in symbols for row in self.daily.get(symbol, [])
                if row["ts"].date() == day}

    def bars(self, symbol, interval, since=None):
        source = self.minute if interval == "1m" else self.daily
        return list(source.get(symbol, []))

    def write(self):
        self.generation += 1


def _session_store(symbols, closes):
    """Two sessions of minute bars for each symbol and one daily bar per session day (closes: {symbol: [close, close]})."""
    minute, daily = {}, {}
    for symbol in symbols:
        rows = []
        for day, base in ((15, closes[symbol][0]), (16, closes[symbol][1])):
            for index in range(0, 390, 5):
                ts = ny(2026, 6, day, 9, 30) + timedelta(minutes=index)
                rows.append(bar(ts, base + index * 0.01, base + index * 0.01 + 0.2, base + index * 0.01 - 0.2,
                                base + index * 0.01 + 0.05))
        minute[symbol] = rows
        daily[symbol] = [bar(datetime(2026, 6, 15, tzinfo=timezone.utc), 1, 1, 1, closes[symbol][0]),
                         bar(datetime(2026, 6, 16, tzinfo=timezone.utc), 1, 1, 1, closes[symbol][1])]
    return CountingStore(minute, daily)


class PriceCacheTests(unittest.TestCase):
    SYMBOLS = ["AAA", "BBB"]
    INSTANTS = [ny(2026, 6, 16, 10, 0), ny(2026, 6, 16, 16, 30), ny(2026, 6, 17, 9, 0), ny(2026, 6, 20, 12, 0)]

    def setUp(self):
        self.store = _session_store(self.SYMBOLS, {"AAA": (100.0, 101.5), "BBB": (50.0, 49.25)})
        self.clock = [0.0]
        self.now = [self.INSTANTS[0]]

    def service(self, cache_seconds=15.0):
        return prices.PriceService(self.store, self.SYMBOLS, now=lambda: self.now[0], cache_seconds=cache_seconds,
                                   cache_clock=lambda: self.clock[0])

    def test_cached_and_uncached_answers_are_identical_at_every_instant(self):
        cached, plain = self.service(), self.service(cache_seconds=0)
        for instant in self.INSTANTS:
            self.now[0] = instant
            self.assertEqual(cached.watchlist(), plain.watchlist(), instant)
            for symbol in self.SYMBOLS:
                self.assertEqual(cached.quote(symbol), plain.quote(symbol), (symbol, instant))
                self.assertEqual(cached.daily_close(symbol, date(2026, 6, 15)),
                                 plain.daily_close(symbol, date(2026, 6, 15)))

    def test_watchlist_headline_and_change_equal_chart_1d(self):
        service = self.service()
        self.now[0] = ny(2026, 6, 17, 9, 0)  # closed: the headline is the stored daily close
        for entry in service.watchlist()["companies"]:
            chart = service.chart(entry["symbol"], "1d")
            self.assertEqual((entry["last_price"], entry["change"], entry["change_pct"]),
                             (chart["last_price"], chart["change"], chart["change_pct"]), entry["symbol"])

    def test_a_cache_period_costs_two_bulk_reads_and_expires(self):
        service = self.service()
        service.watchlist()
        self.assertEqual(self.store.reads, [("recent", "1m"), ("recent", "1d")])
        service.watchlist()
        service.quote("AAA")
        self.assertEqual(len(self.store.reads), 2)  # the same instant and session reuse the quote set
        self.clock[0] = 16.0
        service.watchlist()
        self.assertEqual(len(self.store.reads), 4)  # reloaded after 15 seconds

    def test_a_write_drops_the_cache_at_once(self):
        service = self.service()
        service.watchlist()
        self.store.write()  # what PriceStore.upsert does after storing bars
        service.watchlist()
        self.assertEqual(len(self.store.reads), 4)

    def test_explicit_invalidate_drops_the_cache(self):
        service = self.service()
        service.watchlist()
        service.invalidate()
        service.watchlist()
        self.assertEqual(len(self.store.reads), 4)

    def test_portfolio_values_are_identical_with_and_without_the_cache(self):
        from backend.app.v2.service import build_portfolio
        book = {"run_id": "run-x", "profile": "moderate", "opened_at": "x",
                "plan": {"execution_at": "2026-06-15T15:00:00+00:00",
                         "balances": {"cash": "123.45", "holdings": {
                             "AAA": {"quantity": "10", "cost": "1000.00"},
                             "BBB": {"quantity": "7", "cost": "350.00"}}}}}
        values = {"cards": {}, "allocation": {"volatility": 0.12}}
        for instant in self.INSTANTS:
            self.now[0] = instant
            cached = build_portfolio(book, values, self.service())
            plain = build_portfolio(book, values, self.service(cache_seconds=0))
            self.assertEqual(cached, plain, instant)

    def test_closes_of_a_day_are_read_once_for_the_whole_book(self):
        service = self.service()
        for _ in range(3):
            service.daily_close("AAA", date(2026, 6, 15))
            service.daily_close("BBB", date(2026, 6, 15))
        self.assertEqual([read for read in self.store.reads if read[0] == "closes"], [("closes", date(2026, 6, 15))])
        self.assertEqual(service.daily_close("BBB", date(2026, 6, 15)), Fraction("50.0"))
        self.assertIsNone(service.daily_close("AAA", date(2026, 6, 20)))


def _stored(start, count, close, step=timedelta(days=1)):
    return [bar(datetime(2026, 1, 1, tzinfo=timezone.utc) + step * index, close, close, close, close)
            for index in range(start, start + count)]


class DailyRefreshRuleTests(unittest.TestCase):
    def test_unchanged_history_writes_only_the_newest_thirty_days(self):
        download = _stored(0, 60, 10.0)
        stored = [row for row in download if row["ts"] < download[-1]["ts"]][-5:]  # what the database holds
        written = prices.daily_rows_to_write(stored, download)
        cutoff = download[-1]["ts"] - timedelta(days=30)
        self.assertEqual(written, [row for row in download if row["ts"] >= cutoff])
        self.assertEqual(len(written), 31)

    def test_changed_history_such_as_a_split_writes_every_row(self):
        download = _stored(0, 60, 10.0)
        stored = [dict(row, close=row["close"] * 2) for row in download[-8:-1]]  # old, pre-split closes
        self.assertEqual(prices.daily_rows_to_write(stored, download), download)

    def test_nothing_stored_or_no_overlap_writes_every_row(self):
        download = _stored(0, 60, 10.0)
        self.assertEqual(prices.daily_rows_to_write([], download), download)
        old = _stored(-400, 5, 10.0)  # stored history that the download does not overlap
        self.assertEqual(prices.daily_rows_to_write(old, download), download)

    def test_empty_download_writes_nothing(self):
        self.assertEqual(prices.daily_rows_to_write(_stored(0, 5, 10.0), []), [])


class RefreshRunTests(unittest.TestCase):
    """refresh_all against an in-memory store: intraday first, unchanged daily history skipped, a pause between companies."""

    class Store:
        def __init__(self, stored_daily):
            self.stored_daily = stored_daily
            self.writes = []
            self.generation = 0

        def recent_bars_many(self, symbols, interval, limit):
            return {symbol: rows[-limit:] for symbol, rows in self.stored_daily.items() if symbol in symbols}

        def upsert(self, symbol, interval, rows):
            self.writes.append((interval, symbol, len(rows)))
            return len(rows)

        def mark_changed(self):
            self.generation += 1
            self.writes.append(("changed", None, self.generation))

    def fetch_for(self, daily_rows):
        def fetch(symbols, period, interval):
            if interval == "1d":
                return {symbol: daily_rows[symbol] for symbol in symbols}
            return {symbol: _stored(0, 3, 5.0, timedelta(minutes=1)) for symbol in symbols}
        return fetch

    def test_intraday_first_unchanged_daily_skipped_and_pauses_between_companies(self):
        download = {"AAA": _stored(0, 60, 10.0), "BBB": _stored(0, 60, 20.0)}
        store = self.Store({"AAA": download["AAA"][-5:], "BBB": download["BBB"][-5:]})
        pauses = []
        counts = prices.refresh_all(store, ["AAA", "BBB"], self.fetch_for(download), sleep=pauses.append)
        self.assertEqual([w[0] for w in store.writes if w[0] != "changed"][:4], ["1m", "1m", "5m", "5m"])
        self.assertEqual([w for w in store.writes if w[0] == "1d"], [("1d", "AAA", 31), ("1d", "BBB", 31)])
        self.assertEqual(store.generation, len(prices.REFRESH_INTERVALS))  # one change mark per interval
        self.assertEqual(counts["1d"], 62)
        self.assertEqual(pauses, [prices.REFRESH_PAUSE_SECONDS] * (len(prices.REFRESH_INTERVALS) * 1))

    def test_changed_daily_history_is_rewritten_whole(self):
        download = {"AAA": _stored(0, 60, 10.0)}
        store = self.Store({"AAA": [dict(row, close=row["close"] * 2) for row in download["AAA"][-5:]]})
        prices.refresh_all(store, ["AAA"], self.fetch_for(download), sleep=lambda seconds: None)
        self.assertEqual([w for w in store.writes if w[0] == "1d"], [("1d", "AAA", 60)])

    def test_empty_daily_download_is_a_zero_count_not_an_error(self):
        store = self.Store({})
        counts = prices.refresh_all(store, ["AAA"], self.fetch_for({"AAA": []}), sleep=lambda seconds: None)
        self.assertEqual(counts["1d"], 0)
        self.assertEqual([w for w in store.writes if w[0] == "1d"], [("1d", "AAA", 0)])


class ConfigTests(unittest.TestCase):
    def test_poll_seconds_below_sixty_is_rejected(self):
        original = settings.data_config
        try:
            settings.data_config = lambda: {"price_poll_seconds": 30}
            with self.assertRaises(ValueError):
                settings.price_poll_seconds()
        finally:
            settings.data_config = original

    def test_configured_value_is_read(self):
        self.assertEqual(settings.price_poll_seconds(), 60)


class ResearchIsolationTests(unittest.TestCase):
    def test_research_modules_do_not_import_prices(self):
        root = Path(__file__).resolve().parents[1]
        files = [root / "app/v2/graph.py", root / "app/v2/snapshot_data.py", *sorted((root / "app/agents").glob("*.py"))]
        for path in files:
            for line in path.read_text().splitlines():
                stripped = line.strip()
                if stripped.startswith(("import ", "from ")):
                    self.assertNotIn("prices", stripped, f"{path.name} imports the price code: {stripped}")


if __name__ == "__main__":
    unittest.main()
