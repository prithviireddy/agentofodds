"""Price charts (FEAT-0007): stored Yahoo bars, candles aggregated in Python, and the poller that keeps bars fresh.

Display only. Nothing in the research path (graph, snapshot data, agents) imports this module.
Run by hand with: uv run --locked python -m backend.app.v2.prices
"""
import calendar
import re
import sys
import threading
from datetime import date, datetime, time, timedelta, timezone
from fractions import Fraction
from time import monotonic, sleep

import psycopg

from backend.app.v2 import db, settings, universe
from backend.app.v2.market_hours import NEW_YORK, is_open, next_open, session_close
from backend.app.v2.service import ServiceError
from backend.app.v2.sources import yahoo

CHART_RANGES = {"1d": "5m", "1w": "30m", "1m": "1h", "3m": "1d", "1y": "1d", "max": "1mo"}
INTRADAY_RANGES = ("1d", "1w", "1m")
# (interval, Yahoo period) for the full refresh. Yahoo keeps 8 days of 1-minute bars, 60 days of 5-minute bars and 2 years
# of hourly bars.
REFRESH_INTERVALS = (("1m", "8d"), ("5m", "60d"), ("1h", "2y"), ("1d", "max"))
POLL_PERIOD = "1d"
MAX_BACKOFF_SECONDS = 900
POST_CLOSE_POLL = timedelta(minutes=5)
POST_CLOSE_REFRESH = timedelta(minutes=10)
OPEN_MINUTES = 9 * 60 + 30  # 09:30 New York, the anchor for intraday buckets
# Bounded reads for the watchlist and portfolio: about two sessions of 1-minute bars and the latest daily bars.
TAIL_MINUTE_BARS = 1000
TAIL_DAILY_BARS = 10
LINE_POINTS = 26
# Scroll-back history (FEAT-0007). Per range: candle minutes, the interval sources in priority order (one source per
# session, never mixed) and whole sessions per page.
HISTORY_RANGES = {
    "1d": {"minutes": 5, "sources": ("5m", "1m"), "sessions": 5},
    "1w": {"minutes": 30, "sources": ("5m", "1m"), "sessions": 15},
    "1m": {"minutes": 60, "sources": ("5m", "1h"), "sessions": 60},
}
DAILY_HISTORY_RANGES = ("3m", "1y")  # 250 daily candles per page; max has no history pages (already complete)
DAILY_PAGE = 250
# Cached reads for the portfolio and watchlist pages (seconds). A write to the price table drops the cache at once.
CACHE_SECONDS = 15.0
# Start-up refresh: daily history is rewritten only when it changed, and the server gets time between companies.
DAILY_CHECK_CLOSES = 5  # the newest stored closes compared with the download
DAILY_REWRITE_DAYS = 30  # the rewrite when history is unchanged: the newest 30 days
REFRESH_PAUSE_SECONDS = 0.05

UPSERT_SQL = """
    INSERT INTO price_bars (symbol, interval, ts, open, high, low, close, volume)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
    ON CONFLICT (symbol, interval, ts) DO UPDATE SET
        open = EXCLUDED.open, high = EXCLUDED.high, low = EXCLUDED.low,
        close = EXCLUDED.close, volume = EXCLUDED.volume
"""


class PriceStore:
    """Price bars in Postgres (table price_bars). Each call opens a short connection."""

    def __init__(self, url: str):
        self.url = url
        self.generation = 0  # counts writes that stored bars; the PriceService cache compares it
        self._generation_lock = threading.Lock()

    def upsert(self, symbol: str, interval: str, bars: list[dict]) -> int:
        """Insert or correct the bars; a repeated bar updates its values and never duplicates. Returns the count."""
        rows = [(symbol, interval, bar["ts"], bar["open"], bar["high"], bar["low"], bar["close"], bar["volume"])
                for bar in bars]
        if rows:
            with psycopg.connect(self.url) as conn, conn.cursor() as cursor:
                cursor.executemany(UPSERT_SQL, rows)
        return len(rows)

    def mark_changed(self) -> None:
        """Tell the readers that stored bars changed. The refresh and the poller call this once per interval, not per
        company, so a page does not reload its cache for every write of a refresh."""
        with self._generation_lock:
            self.generation += 1

    def recent_bars_many(self, symbols, interval: str, limit: int) -> dict[str, list[dict]]:
        """The newest `limit` bars of every symbol, oldest first per symbol, in one query on one connection.
        Symbols without bars are absent from the result."""
        symbols = list(dict.fromkeys(symbols))
        if not symbols:
            return {}
        with psycopg.connect(self.url) as conn:
            rows = conn.execute(
                "SELECT s.symbol, b.ts, b.open, b.high, b.low, b.close, b.volume FROM unnest(%s::text[]) AS s(symbol) "
                "CROSS JOIN LATERAL (SELECT ts, open, high, low, close, volume FROM price_bars p "
                "WHERE p.symbol = s.symbol AND p.interval = %s ORDER BY p.ts DESC LIMIT %s) b "
                "ORDER BY s.symbol, b.ts", (symbols, interval, limit)).fetchall()
        out: dict[str, list[dict]] = {}
        for row in rows:
            out.setdefault(row[0], []).append(_stored_bar(row[1:]))
        return out

    def daily_closes_on(self, symbols, day: date) -> dict[str, float]:
        """The stored daily close of each symbol that has one for this trading date, in one query."""
        with psycopg.connect(self.url) as conn:
            rows = conn.execute(
                "SELECT symbol, close FROM price_bars WHERE interval = '1d' AND ts = %s AND symbol = ANY(%s)",
                (_utc_midnight(day), list(dict.fromkeys(symbols)))).fetchall()
        return {symbol: float(close) for symbol, close in rows}

    def recent_bars(self, symbol: str, interval: str, limit: int) -> list[dict]:
        """The newest `limit` bars for one symbol and interval, oldest first."""
        with psycopg.connect(self.url) as conn:
            rows = conn.execute(
                "SELECT ts, open, high, low, close, volume FROM price_bars WHERE symbol = %s AND interval = %s "
                "ORDER BY ts DESC LIMIT %s", (symbol, interval, limit)).fetchall()
        return [_stored_bar(row) for row in reversed(rows)]

    def daily_close(self, symbol: str, day: date) -> float | None:
        """The stored daily close for a trading date (bars are stamped at midnight UTC of that date), or None."""
        with psycopg.connect(self.url) as conn:
            row = conn.execute(
                "SELECT close FROM price_bars WHERE symbol = %s AND interval = '1d' AND ts = %s",
                (symbol, _utc_midnight(day))).fetchone()
        return None if row is None else float(row[0])

    def bars(self, symbol: str, interval: str, since: datetime | None = None) -> list[dict]:
        """Stored bars for one symbol and interval, oldest first, optionally from `since` onward."""
        sql = "SELECT ts, open, high, low, close, volume FROM price_bars WHERE symbol = %s AND interval = %s"
        params: list = [symbol, interval]
        if since is not None:
            sql += " AND ts >= %s"
            params.append(since)
        with psycopg.connect(self.url) as conn:
            rows = conn.execute(sql + " ORDER BY ts", params).fetchall()
        return [_stored_bar(row) for row in rows]

    def edge_ts(self, symbol: str, intervals, before: datetime | None = None, newest: bool = True) -> datetime | None:
        """The newest (or oldest) stored timestamp over the intervals, optionally only before `before`. One index seek per
        interval on (symbol, interval, ts)."""
        with psycopg.connect(self.url) as conn:
            return _edge(conn, symbol, intervals, before, newest)

    def sessions_before(self, symbol: str, intervals, before: datetime, count: int) -> list[date]:
        """Dates of the newest `count` sessions that have bars in `intervals` before `before`, newest first. Each step
        seeks the newest bar before the previous session's midnight, so only the needed sessions are read."""
        days: list[date] = []
        cutoff = before
        with psycopg.connect(self.url) as conn:
            while len(days) < count:
                latest = _edge(conn, symbol, intervals, cutoff, newest=True)
                if latest is None:
                    break
                day = _ny_date(latest)
                days.append(day)
                cutoff = _ny_midnight(day)
        return days

    def window(self, symbol: str, intervals, start: datetime, end: datetime) -> dict:
        """Stored bars per interval with start <= ts < end, oldest first: {interval: [bar]}."""
        out = {}
        with psycopg.connect(self.url) as conn:
            for interval in intervals:
                rows = conn.execute(
                    "SELECT ts, open, high, low, close, volume FROM price_bars "
                    "WHERE symbol = %s AND interval = %s AND ts >= %s AND ts < %s ORDER BY ts",
                    (symbol, interval, start, end)).fetchall()
                out[interval] = [_stored_bar(row) for row in rows]
        return out

    def daily_before(self, symbol: str, before: datetime, limit: int) -> list[dict]:
        """The newest `limit` daily bars stamped before `before`, oldest first."""
        with psycopg.connect(self.url) as conn:
            rows = conn.execute(
                "SELECT ts, open, high, low, close, volume FROM price_bars "
                "WHERE symbol = %s AND interval = '1d' AND ts < %s ORDER BY ts DESC LIMIT %s",
                (symbol, before, limit)).fetchall()
        return [_stored_bar(row) for row in reversed(rows)]

    def exists_before(self, symbol: str, intervals, before: datetime) -> bool:
        """True when any bar in `intervals` is stamped before `before`."""
        with psycopg.connect(self.url) as conn:
            return _edge(conn, symbol, intervals, before, newest=True) is not None


def _edge(conn, symbol: str, intervals, before: datetime | None, newest: bool) -> datetime | None:
    """The newest (or oldest) stored timestamp over the intervals on an open connection."""
    order = "DESC" if newest else "ASC"
    found = []
    for interval in intervals:
        sql = "SELECT ts FROM price_bars WHERE symbol = %s AND interval = %s"
        params: list = [symbol, interval]
        if before is not None:
            sql += " AND ts < %s"
            params.append(before)
        row = conn.execute(f"{sql} ORDER BY ts {order} LIMIT 1", params).fetchone()
        if row is not None:
            found.append(row[0])
    if not found:
        return None
    return max(found) if newest else min(found)


def _stored_bar(row) -> dict:
    ts, o, h, lo, c, v = row
    return {"ts": ts.astimezone(timezone.utc), "open": float(o), "high": float(h), "low": float(lo),
            "close": float(c), "volume": int(v)}


def aggregate(bars: list[dict], key) -> list[tuple]:
    """Group oldest-first bars into candles. key(bar) returns (group, label): label is the candle's ts, or None for the
    group's first bar. Returns [(group, candle)] in first-seen order, where the candle holds the first open, the highest
    high, the lowest low, the last close and the summed volume."""
    groups: dict = {}
    for bar in bars:
        group, label = key(bar)
        candle = groups.get(group)
        if candle is None:
            groups[group] = {"ts": label if label is not None else bar["ts"], "open": bar["open"],
                             "high": bar["high"], "low": bar["low"], "close": bar["close"], "volume": bar["volume"]}
            continue
        candle["high"] = max(candle["high"], bar["high"])
        candle["low"] = min(candle["low"], bar["low"])
        candle["close"] = bar["close"]
        candle["volume"] += bar["volume"]
    return list(groups.items())


def _ny_date(ts: datetime) -> date:
    return ts.astimezone(NEW_YORK).date()


def _utc_midnight(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, tzinfo=timezone.utc)


def _intraday_key(minutes: int):
    """Buckets of `minutes` anchored at 09:30 New York; the label is the bucket's start instant."""
    def key(bar):
        local = bar["ts"].astimezone(NEW_YORK)
        index = (local.hour * 60 + local.minute - OPEN_MINUTES) // minutes
        start = datetime.combine(local.date(), time(9, 30), tzinfo=NEW_YORK) + timedelta(minutes=index * minutes)
        return (local.date(), index), start.astimezone(timezone.utc)
    return key


def _ny_day_key(bar):
    return _ny_date(bar["ts"]), None


def _month_key(bar):
    return (bar["ts"].year, bar["ts"].month), None


def _intraday(bars: list[dict], minutes: int) -> list[dict]:
    return [candle for _, candle in aggregate(bars, _intraday_key(minutes))]


def _subtract_months(day: date, months: int) -> date:
    """The same day `months` earlier, with the day clamped to the end of a shorter month (31 Mar - 1 = 28/29 Feb)."""
    index = day.year * 12 + (day.month - 1) - months
    year, month = divmod(index, 12)
    month += 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def _day_candle(day: date, candle: dict) -> dict:
    """A daily bar stamped at midnight UTC of its trading date, the same form as stored daily bars."""
    return {"ts": _utc_midnight(day), "open": candle["open"], "high": candle["high"], "low": candle["low"],
            "close": candle["close"], "volume": candle["volume"]}


def _daily_series(stored_bars: list[dict], minute: list[dict], now: datetime) -> list[dict]:
    """One bar per trading date, oldest first. Today's 1-minute aggregate replaces the stored daily bar while the
    market is open. Otherwise the stored daily bar wins, and the 1-minute aggregate fills dates that have no daily bar."""
    open_now = is_open(now)
    today = _ny_date(now)
    from_minutes = {day: _day_candle(day, candle) for day, candle in aggregate(minute, _ny_day_key)}
    stored = {bar["ts"].date(): bar for bar in stored_bars}
    merged = {}
    for day in set(from_minutes) | set(stored):
        if day in from_minutes and (day not in stored or (open_now and day == today)):
            merged[day] = from_minutes[day]
        else:
            merged[day] = stored[day]
    return [merged[day] for day in sorted(merged)]


def _headline(minute: list[dict], stored: list[dict], series: list[dict], now: datetime) -> float:
    """The last price: the newest 1-minute close, or, when the market is closed and a stored daily bar exists for that
    session, the stored daily close (the closing auction is in the daily bar)."""
    headline = minute[-1]["close"] if minute else series[-1]["close"]
    if minute and not is_open(now):
        session_bar = next((b for b in stored if b["ts"].date() == _ny_date(minute[-1]["ts"])), None)
        if session_bar is not None:
            headline = session_bar["close"]
    return headline


def _previous_close(series: list[dict], session: date) -> float | None:
    """The close of the last trading date before the session, or None when there is none."""
    earlier = [b for b in series if b["ts"].date() < session]
    return earlier[-1]["close"] if earlier else None


def _line(closes: list[float]) -> list[float]:
    """Up to LINE_POINTS closes evenly spaced across the session, always including the first and the last."""
    if len(closes) <= LINE_POINTS:
        return closes
    last = len(closes) - 1
    return [closes[round(i * last / (LINE_POINTS - 1))] for i in range(LINE_POINTS)]


def _format(candle: dict, intraday: bool) -> dict:
    time_value = int(candle["ts"].timestamp()) if intraday else candle["ts"].date().isoformat()
    return {"time": time_value, "open": round(candle["open"], 4), "high": round(candle["high"], 4),
            "low": round(candle["low"], 4), "close": round(candle["close"], 4), "volume": int(candle["volume"])}


def _reason(exc: Exception) -> str:
    """A short reason for logs. Never the message, which can echo a URL or a provider reply."""
    return getattr(exc, "status", None) or type(exc).__name__


def _ny_midnight(day: date) -> datetime:
    """Midnight New York time of a trading date, as an aware UTC instant (correct on DST days)."""
    return datetime.combine(day, time(0), tzinfo=NEW_YORK).astimezone(timezone.utc)


def _session_candles(bars: dict, sources, minutes: int) -> list[dict]:
    """Candles for every session in `bars` ({interval: [bar]}, oldest first). A session takes the first source in
    `sources` that has bars for it, so one session is never built from two sources."""
    by_day: dict = {}
    for interval in sources:
        for bar in bars.get(interval, []):
            by_day.setdefault(_ny_date(bar["ts"]), {}).setdefault(interval, []).append(bar)
    candles = []
    for day in sorted(by_day):
        per_day = by_day[day]
        source = next(interval for interval in sources if interval in per_day)
        candles.extend(_intraday(per_day[source], minutes))
    return candles


_INTEGER_TIME = re.compile(r"[0-9]{1,10}")
_DAY_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def _parse_before(range_name: str, value: str | None) -> datetime:
    """The cutoff instant for `before`: integer UTC seconds for 1d, 1w and 1m; YYYY-MM-DD for 3m, 1y and max."""
    if range_name in HISTORY_RANGES:
        if value is not None and _INTEGER_TIME.fullmatch(value):
            return datetime.fromtimestamp(int(value), timezone.utc)
    elif value is not None and _DAY_TIME.fullmatch(value):
        try:
            return _utc_midnight(date.fromisoformat(value))
        except ValueError:
            pass
    raise ServiceError(422, "invalid_before", "before must be UTC seconds for 1d, 1w and 1m, and YYYY-MM-DD for 3m, "
                                              "1y and max")


def _time_of(ts: datetime, intraday: bool):
    return int(ts.timestamp()) if intraday else ts.date().isoformat()


class PriceService:
    """Builds the chart payload for one company and range from stored bars. Reads the database only."""

    def __init__(self, store: PriceStore, symbols, now=None, poll_seconds: int = 60, *,
                 cache_seconds: float = CACHE_SECONDS, cache_clock=monotonic):
        """`cache_seconds` 0 turns the cache off. `cache_clock` only measures the cache's age (tests inject a clock)."""
        self.store = store
        self.symbols = list(symbols)
        self.now = now or (lambda: datetime.now(timezone.utc))
        self.poll_seconds = poll_seconds
        self.cache_seconds = cache_seconds
        self.cache_clock = cache_clock
        self._cache_lock = threading.Lock()
        self._cache = None  # {"generation", "at", "tails", "closes", "quotes"}, see _fresh()

    def invalidate(self) -> None:
        """Drop the cached quotes and closes. The poller and refresh do this implicitly through the store's generation."""
        with self._cache_lock:
            self._cache = None

    def _fresh(self) -> dict:
        """The cache entry for the current bars. Reads the newest bars of every company in two queries, once per
        cache period, and reloads early when the store has written bars since the entry was made."""
        with self._cache_lock:
            generation = getattr(self.store, "generation", None)
            age = None if self._cache is None else self.cache_clock() - self._cache["at"]
            usable = (self._cache is not None and self.cache_seconds > 0 and generation is not None
                      and self._cache["generation"] == generation and age < self.cache_seconds)
            if not usable:
                self._cache = {
                    "generation": generation, "at": self.cache_clock(), "closes": {}, "quotes": {},
                    "tails": {symbol: (minute, stored) for symbol, minute, stored in _tails(self.store, self.symbols)},
                }
            return self._cache

    def quote(self, symbol: str, now: datetime | None = None) -> dict | None:
        """Last price, change since the previous close and the session line (bounded reads). None without
        minute bars."""
        now = self.now() if now is None else now
        return self._quote_set(now).get(symbol)

    def _quote_set(self, now: datetime) -> dict:
        """Every company's quote for this instant. A quote depends on the bars and on two facts about `now`: whether the
        market is open and which New York date it is. So the set is cached per (open, date) and reused."""
        cache = self._fresh()
        key = (is_open(now), _ny_date(now))
        with self._cache_lock:
            quotes = cache["quotes"].get(key)
        if quotes is None:
            quotes = {symbol: _quote_from_bars(minute, stored, now)
                      for symbol, (minute, stored) in cache["tails"].items()}
            quotes = {symbol: quote for symbol, quote in quotes.items() if quote is not None}
            with self._cache_lock:
                cache["quotes"][key] = quotes
        return quotes

    def watchlist(self) -> dict:
        """Every company's last price, change and session line, in universe order. Same rules as chart("1d")."""
        now = self.now()
        quotes = self._quote_set(now)
        companies, stamps = [], []
        for symbol in self.symbols:
            quote = quotes.get(symbol)
            entry = {"symbol": symbol, "name": universe.NAMES.get(symbol), "sector": universe.SECTORS.get(symbol),
                     "last_price": None, "change": None, "change_pct": None, "line": []}
            if quote is not None:
                stamps.append(quote["last_bar_at"])
                entry.update(last_price=quote["last_price"], change=quote["change"], change_pct=quote["change_pct"],
                             line=quote["line"])
            companies.append(entry)
        opening = None if is_open(now) else next_open(now)
        return {"market_open": is_open(now), "as_of": max(stamps).isoformat() if stamps else None,
                "next_open": None if opening is None else opening.isoformat(), "companies": companies}

    def daily_close(self, symbol: str, day: date) -> Fraction | None:
        """The stored daily close for a New York trading date, exact (stored prices are split-adjusted)."""
        if symbol not in self.symbols:
            value = self.store.daily_close(symbol, day)
        else:
            cache = self._fresh()
            with self._cache_lock:
                closes = cache["closes"].get(day)
            if closes is None:
                closes = self.store.daily_closes_on(self.symbols, day)
                with self._cache_lock:
                    cache["closes"][day] = closes
            value = closes.get(symbol)
        return None if value is None else Fraction(repr(value))

    def chart(self, symbol: str, range_name: str) -> dict:
        if symbol not in self.symbols:
            raise ServiceError(404, "unknown_symbol", f"Unknown company: {symbol}")
        if range_name not in CHART_RANGES:
            raise ServiceError(422, "invalid_range", "Range must be one of 1d, 1w, 1m, 3m, 1y, max")
        now = self.now()
        minute = self.store.bars(symbol, "1m")
        stored = self.store.bars(symbol, "1d")
        series = _daily_series(stored, minute, now)
        if not series or (range_name in INTRADAY_RANGES and not minute):
            raise ServiceError(404, "no_prices", "No prices stored yet for this company")

        session = None
        if range_name == "1d":
            session = _ny_date(minute[-1]["ts"])
            candles = _intraday([b for b in minute if _ny_date(b["ts"]) == session], 5)
        elif range_name == "1w":
            sessions = sorted({_ny_date(b["ts"]) for b in minute})[-5:]
            candles = _intraday([b for b in minute if _ny_date(b["ts"]) in sessions], 30)
        elif range_name == "1m":
            latest = _ny_date(minute[-1]["ts"])
            start = _subtract_months(latest, 1)
            older = [b for b in self.store.bars(symbol, "5m", since=_utc_midnight(start) - timedelta(days=1))
                     if start <= _ny_date(b["ts"]) < latest]
            recent = [b for b in minute if _ny_date(b["ts"]) == latest]
            candles = _intraday(older + recent, 60)
        elif range_name == "max":
            candles = [candle for _, candle in aggregate(series, _month_key)]
        else:
            start = _subtract_months(series[-1]["ts"].date(), 3 if range_name == "3m" else 12)
            candles = [c for c in series if c["ts"].date() >= start]

        # One headline price for every range (see _headline).
        open_now = is_open(now)
        headline = _headline(minute, stored, series, now)

        base, basis = None, "start of range"
        if range_name == "1d":
            previous = _previous_close(series, session)
            if previous is not None:
                base, basis = previous, "previous close"
        if base is None and candles:
            base = candles[0]["open"]
        intraday = range_name in INTRADAY_RANGES
        last_bar = minute[-1]["ts"] if minute else series[-1]["ts"]
        return {
            "symbol": symbol,
            "range": range_name,
            "candle": CHART_RANGES[range_name],
            "candles": [_format(c, intraday) for c in candles],
            "last_price": round(headline, 4),
            "last_bar_at": last_bar.isoformat(),
            "market_open": open_now,
            "change": None if base is None else round(headline - base, 4),
            "change_pct": None if not base else round((headline - base) / base, 6),
            "change_basis": basis,
            "high": round(max(c["high"] for c in candles), 4) if candles else None,
            "low": round(min(c["low"] for c in candles), 4) if candles else None,
            "poll_seconds": self.poll_seconds,
        }


    def history(self, symbol: str, range_name: str, before: str | None) -> dict:
        """One page of candles strictly before `before` (the time of the oldest candle the client has), built like
        chart() from the same stored bars. Intraday pages hold whole New York sessions; if `before` falls inside a session,
        the rest of that session before `before` is included."""
        if symbol not in self.symbols:
            raise ServiceError(404, "unknown_symbol", f"Unknown company: {symbol}")
        if range_name not in CHART_RANGES:
            raise ServiceError(422, "invalid_range", "Range must be one of 1d, 1w, 1m, 3m, 1y, max")
        cutoff = _parse_before(range_name, before)
        if range_name in HISTORY_RANGES:
            candles, has_more = self._intraday_page(symbol, range_name, cutoff)
            oldest = self._oldest_intraday(symbol, range_name)
            intraday = True
        else:
            candles, has_more = [], False
            if range_name in DAILY_HISTORY_RANGES:
                candles = self.store.daily_before(symbol, cutoff, DAILY_PAGE)
                has_more = bool(candles) and self.store.exists_before(symbol, ("1d",), candles[0]["ts"])
            oldest = self.store.edge_ts(symbol, ("1d",), newest=False)
            intraday = False
        return {
            "symbol": symbol,
            "range": range_name,
            "candle": CHART_RANGES[range_name],
            "candles": [_format(c, intraday) for c in candles],
            "has_more": has_more,
            "oldest_available": None if oldest is None else _time_of(oldest, intraday),
        }

    def _intraday_page(self, symbol: str, range_name: str, cutoff: datetime) -> tuple:
        """Candles before `cutoff` for the newest sessions that have bars before it, and whether older bars exist."""
        spec = HISTORY_RANGES[range_name]
        days = self.store.sessions_before(symbol, spec["sources"], cutoff, spec["sessions"])
        if not days:
            return [], False
        lower = _ny_midnight(days[-1])
        # The session that holds `cutoff` is read to its end so its source is chosen from the whole session.
        upper = _ny_midnight(_ny_date(cutoff) + timedelta(days=1))
        bars = self.store.window(symbol, spec["sources"], lower, upper)
        wanted = set(days)
        candles = [c for c in _session_candles(bars, spec["sources"], spec["minutes"])
                   if c["ts"] < cutoff and _ny_date(c["ts"]) in wanted]
        has_more = self.store.exists_before(symbol, spec["sources"], lower)
        return candles, has_more

    def _oldest_intraday(self, symbol: str, range_name: str):
        """The first candle's time of the oldest session with bars for this range, or None."""
        spec = HISTORY_RANGES[range_name]
        first = self.store.edge_ts(symbol, spec["sources"], newest=False)
        if first is None:
            return None
        day = _ny_date(first)
        bars = self.store.window(symbol, spec["sources"], _ny_midnight(day), _ny_midnight(day + timedelta(days=1)))
        candles = _session_candles(bars, spec["sources"], spec["minutes"])
        return candles[0]["ts"] if candles else None


def _change(headline: float, base: float | None) -> tuple:
    """Change and change fraction from the previous close (same rounding as chart())."""
    if base is None:
        return None, None
    return round(headline - base, 4), (None if not base else round((headline - base) / base, 6))


def _tails(store, symbols) -> list[tuple]:
    """(symbol, minute tail, daily tail) for every company, from two bulk reads."""
    minute = store.recent_bars_many(symbols, "1m", TAIL_MINUTE_BARS)
    stored = store.recent_bars_many(symbols, "1d", TAIL_DAILY_BARS)
    return [(symbol, minute.get(symbol, []), stored.get(symbol, [])) for symbol in dict.fromkeys(symbols)]


def _quote_from_bars(minute: list[dict], stored: list[dict], now: datetime) -> dict | None:
    """The 1d headline, change and session line for one company from its bounded bars. None when it has no minute bars."""
    if not minute:
        return None
    series = _daily_series(stored, minute, now)
    session = _ny_date(minute[-1]["ts"])
    candles = _intraday([b for b in minute if _ny_date(b["ts"]) == session], 5)
    headline = _headline(minute, stored, series, now)
    previous = _previous_close(series, session)
    base = previous if previous is not None else (candles[0]["open"] if candles else None)
    change, change_pct = _change(headline, base)
    return {"last_price": round(headline, 4), "change": change, "change_pct": change_pct,
            "last_bar_at": minute[-1]["ts"], "line": _line([round(c["close"], 4) for c in candles])}


def daily_rows_to_write(stored: list[dict], rows: list[dict]) -> list[dict]:
    """The downloaded daily bars that need writing. Stored history is unchanged when the newest stored closes that the
    download also has are equal (up to DAILY_CHECK_CLOSES): then only the newest DAILY_REWRITE_DAYS are written. Anything
    else (nothing stored yet, no overlap, or a changed close such as a split) writes every row. An empty download writes
    nothing. `stored` and `rows` are oldest first."""
    if not rows:
        return []
    fresh = {bar["ts"]: bar for bar in rows}
    overlap = [bar for bar in stored if bar["ts"] in fresh][-DAILY_CHECK_CLOSES:]
    if not overlap or any(bar["close"] != fresh[bar["ts"]]["close"] for bar in overlap):
        return rows
    cutoff = max(fresh) - timedelta(days=DAILY_REWRITE_DAYS)
    return [bar for bar in rows if bar["ts"] >= cutoff]


def refresh_all(store: PriceStore, symbols, fetch, *, pause: float = REFRESH_PAUSE_SECONDS,
                sleep=sleep) -> dict:
    """Fetch each interval's history for every symbol and store it, intraday intervals first. Daily history is only
    rewritten where it changed (daily_rows_to_write). The thread sleeps `pause` seconds between companies so that
    requests keep being served. One failing interval does not stop the rest.
    Returns {interval: stored count, or None when that interval failed} and prints one line."""
    counts = {}
    for interval, period in REFRESH_INTERVALS:
        try:
            bars = fetch(list(symbols), period=period, interval=interval)
            stored = store.recent_bars_many(list(bars), "1d", DAILY_CHECK_CLOSES) if interval == "1d" else {}
            total = 0
            for index, (symbol, rows) in enumerate(bars.items()):
                if index:
                    sleep(pause)
                to_write = daily_rows_to_write(stored.get(symbol, []), rows) if interval == "1d" else rows
                total += store.upsert(symbol, interval, to_write)
            store.mark_changed()
            counts[interval] = total
        except Exception as exc:
            counts[interval] = None
            print(f"price refresh {interval} failed: {_reason(exc)}", flush=True)
    summary = ", ".join(f"{interval} {'failed' if count is None else count}" for interval, count in counts.items())
    print(f"price refresh stored bars: {summary}", flush=True)
    return counts


def poll_once(store: PriceStore, symbols, fetch) -> int:
    """Fetch the last day of 1-minute bars and store them. Raises on failure; the poller decides what to do."""
    bars = fetch(list(symbols), period=POLL_PERIOD, interval="1m")
    stored = sum(store.upsert(symbol, "1m", rows) for symbol, rows in bars.items())
    store.mark_changed()
    return stored


class PricePoller:
    """One daemon thread. While the market is open (or 5 minutes after the close) it polls 1-minute bars every
    poll_seconds; once per trading day, 10 minutes after the close, it runs a full refresh. Failures double the wait
    up to 15 minutes; a success resets it. The decision logic lives in decide() and tick() so tests need no thread."""

    def __init__(self, store: PriceStore, symbols, poll_seconds: int, fetch, now=None):
        self.store = store
        self.symbols = list(symbols)
        self.poll_seconds = poll_seconds
        self.fetch = fetch
        self.now = now or (lambda: datetime.now(timezone.utc))
        self.wait = float(poll_seconds)
        self.last_refresh_at = None
        self._stop = threading.Event()
        self._thread = None

    def decide(self, now: datetime) -> str:
        """'refresh', 'poll' or 'idle' for this instant. Idle means no network call."""
        today = _ny_date(now)
        close = session_close(today)
        if close is not None:
            close_at = datetime.combine(today, close, tzinfo=NEW_YORK)
            if is_open(now) or close_at <= now < close_at + POST_CLOSE_POLL:
                return "poll"  # polling keeps priority inside its window
        if self.last_refresh_at is None:
            return "refresh"  # no refresh has succeeded yet: retry it with backoff, weekends and holidays included
        if close is not None:
            refresh_due = close_at + POST_CLOSE_REFRESH
            if now >= refresh_due and self.last_refresh_at < refresh_due:
                return "refresh"
        return "idle"

    def tick(self, now: datetime | None = None) -> float:
        """Run one decision and return the seconds to wait before the next one."""
        now = self.now() if now is None else now
        action = self.decide(now)
        if action == "idle":
            self.wait = float(self.poll_seconds)
            return self.wait
        ok = self._perform(action, now)
        self.wait = float(self.poll_seconds) if ok else min(self.wait * 2, MAX_BACKOFF_SECONDS)
        return self.wait

    def _perform(self, action: str, now: datetime) -> bool:
        try:
            if action == "refresh":
                counts = refresh_all(self.store, self.symbols, self.fetch)
                ok = all(count is not None for count in counts.values())
                if ok:
                    self.last_refresh_at = now
                return ok
            poll_once(self.store, self.symbols, self.fetch)
            return True
        except Exception as exc:
            print(f"price {action} failed: {_reason(exc)}", flush=True)
            return False

    def _run(self) -> None:
        try:
            ok = self._perform("refresh", self.now())
            self.wait = float(self.poll_seconds) if ok else min(self.wait * 2, MAX_BACKOFF_SECONDS)
        except Exception as exc:
            print(f"price poller error: {_reason(exc)}", flush=True)
        while not self._stop.is_set():
            try:
                wait = self.tick()
            except Exception as exc:
                print(f"price poller error: {_reason(exc)}", flush=True)
                self.wait = min(self.wait * 2, MAX_BACKOFF_SECONDS)
                wait = self.wait
            self._stop.wait(wait)

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="price-poller", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)


def main(argv=None) -> int:
    """Refresh the full price history once and print the counts. Exit 0 only when every interval succeeded."""
    settings.load_env()
    url = settings.database_url()
    if url is None:
        print("AOO_DATABASE_URL is not set. Add it to .env (see .env.example).", file=sys.stderr)
        return 2
    if db.current_revision(url) != "0007":
        print("The v2 database is not migrated. Run: uv run --locked alembic upgrade head", file=sys.stderr)
        return 2
    counts = refresh_all(PriceStore(url), universe.SYMBOLS, yahoo.fetch_bars)
    return 0 if all(count is not None for count in counts.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
