"""Real evidence, tool results and prices for runs, read from stored snapshots and passages in Postgres (FEAT-0003, FEAT-0005).

Same interface as fixture_data. Everything is read from the database once and cached in this module.
Runs never call SEC, Yahoo, Finnhub or the embedding provider; `ingest --live` is the only live step.
"""
import json
import threading
from datetime import date, datetime

import numpy as np

from backend.app.contracts.market_data import timestamp
from backend.app.llm.embeddings import index_key
from backend.app.v2 import market_hours, research_tools, settings, universe
from backend.app.v2.passages import IndexMismatch, PassageStore
from backend.app.v2.snapshots import SnapshotStore
from backend.app.v2.sources import SourceError, yahoo

SYMBOLS = list(universe.SYMBOLS)
CUTOFF_DATE = universe.CUTOFF[:10]
CORPUS = f"{universe.PRICE_END}-v1"  # the embedding index is per cutoff, so each cutoff gets its own passages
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


def _fill_price(payload: dict, fetched_at: datetime | None) -> str | None:
    """The as-traded close on the fill date, or None when Yahoo has no row for that day.

    A history stored before the fill session was complete (close plus 15 minutes) holds an intraday price, so it gives
    no fill price: the company is then excluded as missing data rather than bought at a price that was not the close.
    """
    ready = market_hours.complete_at(date.fromisoformat(universe.FILL_DATE))
    if fetched_at is None or ready is None or fetched_at < ready:
        return None
    try:
        return yahoo.as_traded_close(payload, universe.FILL_DATE)
    except SourceError:
        return None


def _evidence(passages: PassageStore, key: str, vectors: dict, symbol: str, filing_id: str | None) -> list[dict]:
    """Search with each stored query vector, keep the best distance per passage and return at most 8.

    Only the company's latest 10-K (filing_id, its accession) is searched; None keeps the unfiltered search.
    """
    best = {}
    for vector in vectors.values():
        for hit in passages.search(key, symbol, CUTOFF_DATE, vector, k=SEARCH_K, filing_id=filing_id):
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


def _statistics(histories: dict, fetched: dict) -> dict:
    """Daily simple returns inside the window, with split-affected and missing companies excluded.

    Covariance is annualised (daily sample covariance times 252) so the allocation volatility is yearly.
    """
    excluded = {}
    closes = {}
    for symbol in SYMBOLS:
        payload = histories[symbol]
        window = yahoo.closes_in_window(payload, universe.PRICE_START, universe.PRICE_END) if payload else {}
        if not window or _fill_price(payload, fetched[symbol]) is None:
            excluded[symbol] = ["missing_data"]
        elif yahoo.splits_between(payload, universe.PRICE_START, universe.FILL_DATE):
            excluded[symbol] = ["corporate_action_in_window"]
        else:
            closes[symbol] = window

    index = [symbol for symbol in SYMBOLS if symbol in closes]
    dates = sorted(set.intersection(*(set(closes[symbol]) for symbol in index))) if index else []
    observations = {symbol: 0 for symbol in SYMBOLS}
    covariance = []
    if len(dates) >= 3:
        prices = np.array([[float(closes[symbol][day]) for symbol in index] for day in dates])
        returns = prices[1:] / prices[:-1] - 1.0
        covariance = (np.atleast_2d(np.cov(returns, rowvar=False, ddof=1)) * TRADING_DAYS).tolist()
        for symbol in index:
            observations[symbol] = returns.shape[0]
    else:
        index = []
    return {"index": index, "covariance": covariance, "observation_counts": observations, "excluded": excluded}


def _tool_closes(payload: dict | None) -> dict[str, str]:
    """Window closes for the tools, or {} when there is no history or a split inside the window makes them unusable."""
    if not payload or yahoo.splits_between(payload, universe.PRICE_START, universe.PRICE_END):
        return {}
    return yahoo.closes_in_window(payload, universe.PRICE_START, universe.PRICE_END)


def _tools(histories: dict, benchmark: dict | None, companyfacts: dict) -> dict[str, list[dict]]:
    """Fundamentals, technicals and market-context items per company, each only where it can be computed.

    Technicals and market context need window closes; the equal-weight universe average uses every company's
    12-month return. A missing SPY history leaves the benchmark fields None.
    """
    closes = {symbol: _tool_closes(histories[symbol]) for symbol in SYMBOLS}
    closes = {symbol: window for symbol, window in closes.items() if window}
    technicals = {symbol: research_tools.technicals(symbol, window, AVAILABILITY) for symbol, window in closes.items()}
    universe_returns = {symbol: item["return_12m"] for symbol, item in technicals.items()}
    benchmark_closes = _tool_closes(benchmark) or None
    tools = {}
    for symbol in SYMBOLS:
        items = []
        if companyfacts.get(symbol):
            items.append(research_tools.fundamentals(symbol, companyfacts[symbol], CUTOFF_DATE))
        if symbol in technicals:
            items.append(technicals[symbol])
            items.append(research_tools.market_context(symbol, universe.SECTORS.get(symbol), closes[symbol],
                                                       benchmark_closes, universe_returns))
        tools[symbol] = items
    return tools


def _latest_history(snapshots: SnapshotStore, symbol: str) -> tuple[dict | None, datetime | None]:
    """The company's newest Yahoo history payload and when it was fetched (None, None when there is none)."""
    row = snapshots.latest("yahoo", symbol, "history")
    if row is None:
        return None, None
    return json.loads(row["payload"]), datetime.fromisoformat(row["fetched_at"])


def _latest_payload(snapshots: SnapshotStore, source: str, symbol: str, kind: str) -> dict | None:
    row = snapshots.latest(source, symbol, kind)
    return json.loads(row["payload"]) if row else None


def _latest_accession(snapshots: SnapshotStore, symbol: str) -> str | None:
    """The accession of the company's latest stored 10-K, the same filing ingest embeds, or None when there is none."""
    row = snapshots.latest("sec", symbol, "10k")
    return row["params"].get("accession") if row else None


def _info(snapshots: SnapshotStore, benchmark: dict | None, news: dict) -> dict:
    filings = {}
    for symbol in SYMBOLS:
        row = snapshots.latest("sec", symbol, "10k")
        filings[symbol] = row["params"].get("filed") if row else None
    return {
        "cutoff": CUTOFF_DATE,
        "price_window": [universe.PRICE_START, universe.PRICE_END],
        "fill_date": universe.FILL_DATE,
        "benchmark": universe.BENCHMARK if _tool_closes(benchmark) else None,
        "filings": filings,
        "news_counts": {symbol: len(news[symbol]) for symbol in SYMBOLS},
        "availability": AVAILABILITY,
    }


def _fill(histories: dict, fetched: dict, index: list[str]) -> dict:
    """Paper fill prices for the symbols the optimiser can use, at the fill session close."""
    quotes = {}
    for symbol in index:
        quotes[symbol] = {"price": _fill_price(histories[symbol], fetched[symbol]), "at": timestamp(universe.FILL_AT).isoformat(),
                          "source_id": f"yahoo:{symbol}:{universe.FILL_DATE}"}
    return {"execution_at": timestamp(universe.FILL_AT).isoformat(), "fee_bps": "0", "corporate_actions": [],
            "quotes": quotes}


_load_lock = threading.Lock()  # parallel runs may ask for the data at the same moment


def _load() -> dict:
    with _load_lock:
        return _load_unlocked()


def _load_unlocked() -> dict:
    if _cache:
        return _cache
    url, key = _connection()
    snapshots = SnapshotStore(url)
    passages = PassageStore(url)
    loaded = {symbol: _latest_history(snapshots, symbol) for symbol in SYMBOLS}
    histories = {symbol: payload for symbol, (payload, _) in loaded.items()}
    fetched = {symbol: at for symbol, (_, at) in loaded.items()}
    benchmark = _latest_payload(snapshots, "yahoo", universe.BENCHMARK, "history")
    companyfacts = {symbol: _latest_payload(snapshots, "sec", symbol, "companyfacts") for symbol in SYMBOLS}
    news_payloads = {symbol: _latest_payload(snapshots, "finnhub", symbol, "company_news") for symbol in SYMBOLS}
    news = {symbol: research_tools.select_news(symbol, universe.NAMES[symbol], news_payloads[symbol], CUTOFF_DATE)
            for symbol in SYMBOLS}
    vectors = {}
    for query_id in universe.QUERIES:
        vector = passages.query_vector(key, query_id)
        if vector is None:
            raise IndexMismatch("index_mismatch: query vectors are missing for this embedding index; run ingest --live")
        vectors[query_id] = vector
    stats = _statistics(histories, fetched)
    stats["tools"] = _tools(histories, benchmark, companyfacts)
    evidence = {symbol: _evidence(passages, key, vectors, symbol, _latest_accession(snapshots, symbol)) + news[symbol]
                for symbol in SYMBOLS}
    _cache.update({
        "evidence": evidence,
        "stats": stats,
        "fill": _fill(histories, fetched, stats["index"]),
        "info": _info(snapshots, benchmark, news),
    })
    return _cache


def as_of():
    """The research cutoff as a timezone-aware datetime."""
    return timestamp(universe.CUTOFF)


def names() -> dict[str, str]:
    return {symbol: universe.NAMES[symbol] for symbol in SYMBOLS}


def dates() -> dict:
    """Cutoff, price window and fill date from the universe constants. Never reads the database."""
    return {"cutoff": CUTOFF_DATE, "price_window": [universe.PRICE_START, universe.PRICE_END],
            "fill_date": universe.FILL_DATE}


def evidence() -> dict[str, list[dict]]:
    """Up to 8 stored 10-K passages and up to 20 relevant news headlines per company, each with its source fields."""
    return _load()["evidence"]


def price_statistics() -> dict:
    """Index, annualised covariance, per-company tool items and the exclusions with their reasons."""
    return _load()["stats"]


def fill() -> dict:
    """Paper fill prices (as-traded closes on the fill date) in the shape opening_plan expects."""
    return _load()["fill"]


def data_info() -> dict:
    """Cutoff, price window, benchmark, 10-K filing dates, news counts and the availability proxy, for the report."""
    return _load()["info"]


def data_label() -> str:
    return f"SEC filings, Finnhub news and Yahoo prices up to {universe.day_label(CUTOFF_DATE)}"
