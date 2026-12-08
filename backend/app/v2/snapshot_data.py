"""Real evidence and prices for runs, read from stored snapshots and passages in Postgres (FEAT-0003).

Same interface as fixture_data. Everything is read from the database once and cached in this module.
Runs never call SEC, Yahoo or the embedding provider; `ingest --live` is the only live step.
"""
import json
import math

import numpy as np

from backend.app.contracts.market_data import timestamp
from backend.app.llm.embeddings import index_key
from backend.app.v2 import settings, universe
from backend.app.v2.passages import IndexMismatch, PassageStore
from backend.app.v2.snapshots import SnapshotStore
from backend.app.v2.sources import SourceError, yahoo

SYMBOLS = list(universe.SYMBOLS)
CORPUS = "2025-12-31-v1"
CUTOFF_DATE = universe.CUTOFF[:10]
TRADING_DAYS = 252
AVAILABILITY = "proxy: session close known at 22:00 UTC"
SEARCH_K = 5
MAX_EVIDENCE = 8

_settings = {"url": None, "index_key": None}
_cache = {}


def live_index_key() -> str:
    """The index that `ingest --live` writes with the configured LiteLLM embedding model."""
    identity = {"provider": "litellm", "model": settings.data_config()["embed_model"],
                "dimensions": universe.EMBED_DIMS}
    return index_key(identity, universe.CHUNKER, CORPUS)


def configure(url: str, key: str | None = None) -> None:
    """Read from another database or embedding index (tests). Clears the cache."""
    _settings["url"] = url
    _settings["index_key"] = key
    _cache.clear()


def _connection() -> tuple[str, str]:
    url = _settings["url"] or settings.database_url()
    if url is None:
        raise RuntimeError("AOO_DATABASE_URL is not set")
    return url, _settings["index_key"] or live_index_key()


def _fill_price(payload: dict) -> str | None:
    """The as-traded close on the fill date, or None when Yahoo has no row for that day."""
    try:
        return yahoo.as_traded_close(payload, universe.FILL_DATE)
    except SourceError:
        return None


def _evidence(passages: PassageStore, key: str, vectors: dict, symbol: str) -> list[dict]:
    """Search with each stored query vector, keep the best distance per passage and return at most 8."""
    best = {}
    for vector in vectors.values():
        for hit in passages.search(key, symbol, CUTOFF_DATE, vector, k=SEARCH_K):
            current = best.get(hit["passage_id"])
            if current is None or hit["distance"] < current["distance"]:
                best[hit["passage_id"]] = hit
    ranked = sorted(best.values(), key=lambda hit: (hit["distance"], hit["passage_id"]))[:MAX_EVIDENCE]
    return [{
        "id": hit["passage_id"],
        "text": hit["text"],
        "source": {"symbol": hit["symbol"], "section": hit["section"], "filed": hit["filed"],
                   "filing_id": hit["filing_id"], "url": hit["source_url"]},
    } for hit in ranked]


def _statistics(histories: dict) -> dict:
    """Daily simple returns inside the window, with split-affected and missing companies excluded.

    Covariance is annualised (daily sample covariance times 252) so the allocation volatility is yearly.
    """
    excluded = {}
    closes = {}
    for symbol in SYMBOLS:
        payload = histories[symbol]
        window = yahoo.closes_in_window(payload, universe.PRICE_START, universe.PRICE_END) if payload else {}
        if not window or _fill_price(payload) is None:
            excluded[symbol] = ["missing_data"]
        elif yahoo.splits_between(payload, universe.PRICE_START, universe.FILL_DATE):
            excluded[symbol] = ["corporate_action_in_window"]
        else:
            closes[symbol] = window

    index = [symbol for symbol in SYMBOLS if symbol in closes]
    dates = sorted(set.intersection(*(set(closes[symbol]) for symbol in index))) if index else []
    observations = {symbol: 0 for symbol in SYMBOLS}
    tools = {symbol: [] for symbol in SYMBOLS}
    covariance = []
    if len(dates) >= 3:
        prices = np.array([[float(closes[symbol][day]) for symbol in index] for day in dates])
        returns = prices[1:] / prices[:-1] - 1.0
        mean = returns.mean(axis=0)
        volatility = returns.std(axis=0, ddof=1)
        cumulative = prices[-1] / prices[0] - 1.0
        covariance = (np.atleast_2d(np.cov(returns, rowvar=False, ddof=1)) * TRADING_DAYS).tolist()
        count = returns.shape[0]
        for position, symbol in enumerate(index):
            observations[symbol] = count
            tools[symbol] = [{
                "id": f"tool:prices:{symbol}",
                "observation_count": count,
                "mean_simple_return": round(float(mean[position]), 6),
                "sample_volatility": round(float(volatility[position]), 6),
                "annualised_volatility": round(float(volatility[position]) * math.sqrt(TRADING_DAYS), 6),
                "cumulative_return": round(float(cumulative[position]), 6),
                "availability": AVAILABILITY,
            }]
    else:
        index = []
    return {"index": index, "covariance": covariance, "observation_counts": observations, "tools": tools,
            "excluded": excluded}


def _fill(histories: dict, index: list[str]) -> dict:
    """Paper fill prices for the symbols the optimiser can use, at the fill session close."""
    quotes = {}
    for symbol in index:
        quotes[symbol] = {"price": _fill_price(histories[symbol]), "at": timestamp(universe.FILL_AT).isoformat(),
                          "source_id": f"yahoo:{symbol}:{universe.FILL_DATE}"}
    return {"execution_at": timestamp(universe.FILL_AT).isoformat(), "fee_bps": "0", "corporate_actions": [],
            "quotes": quotes}


def _load() -> dict:
    if _cache:
        return _cache
    url, key = _connection()
    snapshots = SnapshotStore(url)
    passages = PassageStore(url)
    histories = {}
    for symbol in SYMBOLS:
        row = snapshots.latest("yahoo", symbol, "history")
        histories[symbol] = json.loads(row["payload"]) if row else None
    vectors = {}
    for query_id in universe.QUERIES:
        vector = passages.query_vector(key, query_id)
        if vector is None:
            raise IndexMismatch("index_mismatch: query vectors are missing for this embedding index; run ingest --live")
        vectors[query_id] = vector
    stats = _statistics(histories)
    _cache.update({
        "evidence": {symbol: _evidence(passages, key, vectors, symbol) for symbol in SYMBOLS},
        "stats": stats,
        "fill": _fill(histories, stats["index"]),
    })
    return _cache


def as_of():
    """The research cutoff as a timezone-aware datetime."""
    return timestamp(universe.CUTOFF)


def names() -> dict[str, str]:
    return {symbol: universe.NAMES[symbol] for symbol in SYMBOLS}


def evidence() -> dict[str, list[dict]]:
    """Up to 8 stored 10-K passages per company, each with its source fields."""
    return _load()["evidence"]


def price_statistics() -> dict:
    """Index, annualised covariance, per-company tool values and the exclusions with their reasons."""
    return _load()["stats"]


def fill() -> dict:
    """Paper fill prices (as-traded closes on the fill date) in the shape opening_plan expects."""
    return _load()["fill"]


def data_label() -> str:
    return "SEC 10-K filings and Yahoo prices up to 31 Dec 2025"
