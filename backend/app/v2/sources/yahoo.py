"""Yahoo Finance daily history through yfinance, stored as JSON-plain payloads, plus offline price helpers."""
import math
from datetime import datetime, time, timezone
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from backend.app.v2.sources import SourceError

NEW_YORK = ZoneInfo("America/New_York")
SESSION_START, SESSION_END = time(9, 30), time(16, 0)


def fetch_history(symbol, start, end, *, ticker_factory=None):
    """Download daily history (auto_adjust=False, with actions) and return a JSON-plain payload. Live when no factory is injected."""
    if ticker_factory is None:
        import yfinance

        ticker_factory = yfinance.Ticker
        library_version = yfinance.__version__
    else:
        library_version = "unknown"
    try:
        frame = ticker_factory(symbol).history(start=start, end=end, auto_adjust=False, actions=True)
    except Exception:
        raise SourceError("network_error", f"Yahoo request failed for {symbol}") from None
    if frame is None or frame.empty:
        raise SourceError("no_prices", f"No Yahoo prices for {symbol} from {start} to {end}")
    rows, actions = [], []
    for stamp, row in frame.iterrows():
        day = stamp.strftime("%Y-%m-%d")
        close, adj_close = float(row["Close"]), float(row["Adj Close"])
        if math.isnan(close) or math.isnan(adj_close):
            raise SourceError("failed_validation", f"Missing Yahoo close for {symbol} on {day}")
        rows.append({"date": day, "close": str(round(close, 6)), "adj_close": str(round(adj_close, 6))})
        dividend, split = float(row["Dividends"]), float(row["Stock Splits"])
        if dividend != 0 or split != 0:
            actions.append({"date": day, "dividend": dividend, "split": split})
    return {"symbol": symbol, "start": start, "end": end, "library_version": library_version,
            "rows": rows, "actions": actions}


def closes_in_window(payload, start, end):
    """Raw Close by date for start <= date <= end (ISO dates compare as strings)."""
    return {row["date"]: row["close"] for row in payload["rows"] if start <= row["date"] <= end}


def splits_between(payload, start, end):
    """Split actions dated within start..end inclusive."""
    return [a for a in payload["actions"] if a["split"] > 0 and start <= a["date"] <= end]


def as_traded_close(payload, date):
    """Close on date multiplied by every split ratio dated after it, so the price matches what was traded that day."""
    row = next((r for r in payload["rows"] if r["date"] == date), None)
    if row is None:
        raise SourceError("no_fill_price", f"No Yahoo close for {payload['symbol']} on {date}")
    value = Decimal(row["close"])
    for action in payload["actions"]:
        if action["date"] > date and action["split"] > 0:
            value *= Decimal(str(action["split"]))
    return format(value.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP), "f")


def fetch_bars(symbols, period, interval, *, download=None):
    """Download OHLCV bars for many symbols in one call and return {symbol: [bar]} (FEAT-0007).

    A bar is {"ts": aware UTC datetime, "open", "high", "low", "close": float, "volume": int}. Rows with a NaN
    OHLC value are skipped and a NaN volume counts as 0. Daily bars keep the trading date as Yahoo gives it at
    midnight UTC. Intraday bars are kept only between 09:30 and 16:00 New York time. Symbols with no rows are omitted.
    """
    if download is None:
        import yfinance

        download = yfinance.download
    try:
        frame = download(list(symbols), period=period, interval=interval, auto_adjust=False, progress=False,
                         threads=True, group_by="ticker", timeout=15)
    except Exception:
        raise SourceError("network_error", f"Yahoo {interval} download failed") from None
    result = {}
    if frame is not None and not frame.empty:
        for symbol in symbols:
            bars = _symbol_bars(frame, symbol, interval)
            if bars:
                result[symbol] = bars
    if not result:
        raise SourceError("no_prices", f"Yahoo returned no {interval} bars for any company")
    return result


def _symbol_bars(frame, symbol, interval):
    try:
        part = frame[symbol]
    except KeyError:
        return []
    bars = []
    for stamp, row in part.iterrows():
        values = [float(row[name]) for name in ("Open", "High", "Low", "Close")]
        if any(math.isnan(value) for value in values):
            continue
        volume = float(row["Volume"])
        if interval == "1d":
            day = stamp.date()
            ts = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
        else:
            moment = stamp.to_pydatetime()
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=NEW_YORK)
            local = moment.astimezone(NEW_YORK).time()
            if not SESSION_START <= local < SESSION_END:
                continue
            ts = moment.astimezone(timezone.utc)
        bars.append({"ts": ts, "open": values[0], "high": values[1], "low": values[2], "close": values[3],
                     "volume": 0 if math.isnan(volume) else int(volume)})
    bars.sort(key=lambda bar: bar["ts"])
    return bars
