"""Finnhub company news (FEAT-0005): raw articles in small date windows, plus an offline cutoff helper.

Free plan: 60 calls a minute and about one year of history. One call returns at most about 250 items, so the
window is split into 3-day slices and the results are merged and deduped by article id. Articles are saved raw;
relevance filtering happens later.
"""
import re
import time
from datetime import date, datetime, timedelta, timezone

import httpx

from backend.app.v2.sources import SourceError

URL = "https://finnhub.io/api/v1/company-news"  # fixed: the symbol travels as a query parameter only
SYMBOL_RE = re.compile(r"[A-Z.]{1,10}")
SLICE_DAYS = 3
ITEM_CAP = 250  # a full response may be truncated by Finnhub; never keep a silently partial slice
MIN_INTERVAL = 1.1  # seconds between calls; free plan allows 60 per minute
TIMEOUT = 30


def _slices(start: str, end: str):
    """Inclusive (from, to) date pairs of at most SLICE_DAYS days covering start..end."""
    day, last = date.fromisoformat(start), date.fromisoformat(end)
    while day <= last:
        stop = min(day + timedelta(days=SLICE_DAYS - 1), last)
        yield day.isoformat(), stop.isoformat()
        day = stop + timedelta(days=1)


def fetch_company_news(symbol, start, end, *, key, client=None, sleep=time.sleep, clock=time.monotonic):
    """Return {"symbol", "from", "to", "fetched_at", "articles"} for start..end (YYYY-MM-DD, inclusive).

    Articles are raw Finnhub items, sorted by datetime ascending and deduped by id. Raises SourceError.
    """
    if not SYMBOL_RE.fullmatch(symbol or ""):
        raise SourceError("failed_validation", "Invalid symbol for Finnhub news")
    if not key or not key.strip():
        raise SourceError("config_error", "FINNHUB_API_KEY is not set")
    headers = {"X-Finnhub-Token": key.strip()}
    own_client = client is None
    if own_client:
        client = httpx.Client(timeout=TIMEOUT, follow_redirects=False)
    articles, seen = [], set()
    last_call = None
    try:
        for slice_from, slice_to in _slices(start, end):
            if last_call is not None:
                wait = MIN_INTERVAL - (clock() - last_call)
                if wait > 0:
                    sleep(wait)
            last_call = clock()
            items = _get(client, symbol, slice_from, slice_to, headers)
            if len(items) >= ITEM_CAP:
                raise SourceError("truncated", f"Finnhub returned {ITEM_CAP} items for {symbol} {slice_from}..{slice_to}")
            for item in items:
                if item.get("id") not in seen:
                    seen.add(item.get("id"))
                    articles.append(item)
    finally:
        if own_client:
            client.close()
    articles.sort(key=lambda item: (item.get("datetime", 0), item.get("id", 0)))
    return {"symbol": symbol, "from": start, "to": end,
            "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "articles": articles}


def _get(client, symbol, slice_from, slice_to, headers):
    try:
        response = client.get(URL, params={"symbol": symbol, "from": slice_from, "to": slice_to},
                              headers=headers)
    except httpx.HTTPError:
        raise SourceError("network_error", f"Finnhub request failed for {symbol}") from None
    if response.status_code != 200:
        raise SourceError("http_error", f"Finnhub returned HTTP {response.status_code} for {symbol}")
    try:
        items = response.json()
    except ValueError:
        raise SourceError("failed_validation", f"Finnhub returned invalid JSON for {symbol}") from None
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        raise SourceError("failed_validation", f"Unexpected Finnhub news shape for {symbol}")
    return items


def articles_until(payload, cutoff_date):
    """Copy of the payload keeping only articles whose UTC date is on or before cutoff_date (YYYY-MM-DD)."""
    cutoff = date.fromisoformat(cutoff_date)
    kept = [article for article in payload["articles"]
            if datetime.fromtimestamp(article["datetime"], tz=timezone.utc).date() <= cutoff]
    return {**payload, "articles": kept}
