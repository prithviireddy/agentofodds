"""Yahoo Finance daily history through yfinance, stored as JSON-plain payloads, plus offline price helpers."""
import math
from decimal import ROUND_HALF_UP, Decimal

from backend.app.v2.sources import SourceError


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
