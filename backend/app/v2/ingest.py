"""Snapshot and index real SEC and Yahoo data for v2 runs (FEAT-0003).

Without --live this only reports what is already stored. With --live it calls SEC EDGAR and Yahoo Finance,
stores every raw response as a snapshot, then embeds new 10-K passages and the three query templates.
Live calls are an explicit, owner-authorised action. Re-running creates no duplicate rows.

    uv run --locked python -m backend.app.v2.ingest [--live] [--symbols MSFT ...] [--embedder litellm|fake]
    uv run --locked python -m backend.app.v2.ingest --live --news [--symbols MSFT ...]   (Finnhub news only, FEAT-0005)
    uv run --locked python -m backend.app.v2.ingest --live --benchmark   (SPY Yahoo history only, comparison benchmark)
"""
import argparse
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone

import psycopg

from backend.app.llm.embeddings import FakeEmbedder, LiteLLMEmbedder, index_key
from backend.app.llm import usage
from backend.app.llm.port import LLMError
from backend.app.v2 import db, market_hours, settings, snapshot_data, universe
from backend.app.v2.passages import PassageStore, chunk_words
from backend.app.v2.snapshots import SnapshotStore
from backend.app.v2.sources import SourceError, finnhub, sec, yahoo
from backend.app.v2.usage_store import UsageStore

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
HISTORY_PAD_DAYS = 7  # Yahoo's end date is exclusive; this keeps the fill session inside the download


def fetch_live(symbols: list[str], fetcher, snaps: SnapshotStore) -> dict[str, str]:
    """Fetch and snapshot SEC and Yahoo data per company. Returns {symbol: failure} for companies that failed.

    A failing SEC step does not stop the Yahoo history for the same company.
    """
    tickers_bytes = fetcher.fetch(TICKERS_URL)
    tickers = json.loads(tickers_bytes)
    end = history_end()
    failures = {}
    for symbol in symbols:
        errors = _fetch_one(symbol, tickers, tickers_bytes, fetcher, snaps, end)
        for exc in errors:
            print(f"{symbol}: fetch failed: {exc.status}: {exc}")
        if errors:
            failures[symbol] = "; ".join(f"{exc.status}: {exc}" for exc in errors)
    return failures


def live_refusal(now: datetime) -> str | None:
    """Why a live price download must not run now, or None. The fill session must be complete (close plus 15 minutes):
    an intraday price stored as the fill price would make the paper book wrong."""
    fill = date.fromisoformat(universe.FILL_DATE)
    ready = market_hours.complete_at(fill)
    if ready is None:
        return (f"The fill date {universe.FILL_DATE} is not a trading day, so it has no closing price. "
                "Change fill_date in config/model_v2.toml.")
    if now < ready:
        return (f"The fill date {universe.FILL_DATE} session is not complete until {ready:%Y-%m-%d %H:%M %Z}. "
                "Run the live price download after that time.")
    return None


def history_end() -> str:
    """Yahoo's exclusive end date for every history download: the fill date plus a small pad."""
    return (date.fromisoformat(universe.FILL_DATE) + timedelta(days=HISTORY_PAD_DAYS)).isoformat()


def benchmark_live(snaps: SnapshotStore) -> None:
    """Save SPY daily history over the same window as the companies. SPY is never a company or traded."""
    symbol = universe.BENCHMARK
    end = history_end()
    history = yahoo.fetch_history(symbol, universe.PRICE_START, end)
    snaps.save("yahoo", symbol, "history", {"start": universe.PRICE_START, "end": end},
               json.dumps(history, sort_keys=True).encode(), history["library_version"])
    rows = history.get("rows", [])
    print(f"{symbol}: {len(rows)} history rows, first {rows[0]['date'] if rows else 'none'}, "
          f"last {rows[-1]['date'] if rows else 'none'}")


def _fetch_one(symbol: str, tickers: dict, tickers_bytes: bytes, fetcher, snaps: SnapshotStore, end: str) -> list[SourceError]:
    """Snapshot one company's SEC and Yahoo data. Returns the source errors, one per failed source."""
    errors = []
    try:
        _fetch_sec(symbol, tickers, tickers_bytes, fetcher, snaps)
    except SourceError as exc:
        errors.append(exc)
    try:
        history = yahoo.fetch_history(symbol, universe.PRICE_START, end)
        snaps.save("yahoo", symbol, "history", {"start": universe.PRICE_START, "end": end},
                   json.dumps(history, sort_keys=True).encode(), history["library_version"])
    except SourceError as exc:
        errors.append(exc)
    return errors


def _fetch_sec(symbol: str, tickers: dict, tickers_bytes: bytes, fetcher, snaps: SnapshotStore) -> None:
    if symbol in universe.CIK_OVERRIDES:
        cik = universe.CIK_OVERRIDES[symbol]
    else:
        cik = sec.cik_for(tickers, symbol)
    snaps.save("sec", symbol, "tickers", {"url": TICKERS_URL}, tickers_bytes)

    submissions_url = f"https://data.sec.gov/submissions/CIK{cik}.json"
    submissions_bytes = fetcher.fetch(submissions_url)
    snaps.save("sec", symbol, "submissions", {"url": submissions_url, "cik": cik}, submissions_bytes)
    submissions = json.loads(submissions_bytes)
    cutoff = universe.CUTOFF[:10]
    try:
        filing = sec.latest_10k(submissions, cik, cutoff)
    except SourceError as exc:
        if exc.status != "no_filing":
            raise
        # The recent filings are newer than the cutoff; search older pages, stopping at the first hit.
        filing = None
        for page_url in sec.older_pages(submissions, cutoff, max_pages=sec.MAX_SUBMISSION_PAGES):
            page_bytes = fetcher.fetch(page_url)
            snaps.save("sec", symbol, "submissions_page", {"url": page_url, "cik": cik}, page_bytes)
            filing = sec.latest_10k_from_arrays(json.loads(page_bytes), cik, cutoff)
            if filing is not None:
                break
        if filing is None:
            raise
    document = fetcher.fetch(filing["url"])
    snaps.save("sec", symbol, "10k", {"url": filing["url"], "accession": filing["accession"],
                                      "filed": filing["filed"], "report_date": filing["report_date"],
                                      "document": filing["document"]}, document)

    facts_url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
    snaps.save("sec", symbol, "companyfacts", {"url": facts_url, "cik": cik}, fetcher.fetch(facts_url))


def news_live(symbols: list[str], key: str, snaps: SnapshotStore) -> dict[str, str]:
    """Save raw Finnhub company news for universe.NEWS_FROM..research cutoff date. Returns {symbol: failure}.

    The stored payload leaves out fetched_at, so re-running with the same articles hashes to the same snapshot.
    """
    end = universe.CUTOFF[:10]
    failures = {}
    for symbol in symbols:
        try:
            payload = finnhub.fetch_company_news(symbol, universe.NEWS_FROM, end, key=key)
        except SourceError as exc:
            print(f"{symbol}: fetch failed: {exc.status}: {exc}")
            failures[symbol] = f"{exc.status}: {exc}"
            continue
        stored = {name: value for name, value in payload.items() if name != "fetched_at"}
        snaps.save("finnhub", symbol, "company_news", {"from": universe.NEWS_FROM, "to": end},
                   json.dumps(stored, sort_keys=True).encode())
        days = sorted(datetime.fromtimestamp(a["datetime"], tz=timezone.utc).date().isoformat()
                      for a in payload["articles"])
        oldest, newest = (days[0], days[-1]) if days else ("none", "none")
        print(f"{symbol}: {len(days)} news articles, oldest {oldest}, newest {newest}")
    return failures


def passage_rows(symbol: str, filing: dict, sections: list[dict]) -> list[dict]:
    """Chunk each kept section. Passage ids are sec:<SYMBOL>:<accession>:<section>:<chunk number>."""
    rows = []
    for section in sections:
        for number, text in enumerate(chunk_words(section["text"], 180, 30)):
            rows.append({
                "passage_id": f"sec:{symbol}:{filing['accession']}:{section['section']}:{number}",
                "symbol": symbol,
                "filing_id": filing["accession"],
                "section": section["section"],
                "filed": filing["filed"],
                "source_url": filing["url"],
                "text": text,
            })
    return rows


def store_passages(passages: PassageStore, embedder, key: str, rows: list[dict]) -> dict[str, int]:
    """Embed and store only the passages whose id is not yet in this index. Returns the number added per symbol."""
    existing = passages.existing_ids(key)
    fresh, seen = [], set()
    for row in rows:
        if row["passage_id"] in existing or row["passage_id"] in seen:
            continue
        seen.add(row["passage_id"])
        fresh.append(row)
    if not fresh:
        return {}
    vectors = embedder.embed([row["text"] for row in fresh])
    for row, vector in zip(fresh, vectors):
        row["embedding"] = vector
    passages.add(key, fresh)
    added: dict[str, int] = {}
    for row in fresh:
        added[row["symbol"]] = added.get(row["symbol"], 0) + 1
    return added


def store_query_vectors(passages: PassageStore, embedder, key: str) -> None:
    """Embed the fixed query templates once per index. Existing query vectors are kept."""
    missing = [query_id for query_id in universe.QUERIES if passages.query_vector(key, query_id) is None]
    if not missing:
        return
    vectors = embedder.embed([universe.QUERIES[query_id] for query_id in missing])
    for query_id, vector in zip(missing, vectors):
        passages.save_query(key, query_id, universe.QUERIES[query_id], vector)


def embed_stored_filings(symbols: list[str], snaps: SnapshotStore, passages: PassageStore, embedder, key: str) -> dict[str, int]:
    """Chunk the newest stored 10-K of each company, embed what is new, and store the query vectors."""
    rows = []
    for symbol in symbols:
        stored = snaps.latest("sec", symbol, "10k")
        if stored is None:
            continue
        filing = {"accession": stored["params"]["accession"], "filed": stored["params"]["filed"],
                  "url": stored["params"]["url"]}
        rows.extend(passage_rows(symbol, filing, sec.extract_sections(stored["payload"])))
    added = store_passages(passages, embedder, key, rows)
    store_query_vectors(passages, embedder, key)
    return added


def index_for(embedder_name: str) -> str:
    """The index key for an embedder choice, computed without creating a network client."""
    if embedder_name == "fake":
        return index_key(FakeEmbedder().identity, universe.CHUNKER, snapshot_data.CORPUS)
    return snapshot_data.live_index_key()


def make_embedder(embedder_name: str):
    if embedder_name == "fake":
        return FakeEmbedder()
    return LiteLLMEmbedder(os.environ.get("LITELLM_BASE_URL", ""), os.environ.get("LITELLM_API_KEY", ""),
                           settings.data_config()["embed_model"], universe.EMBED_DIMS)


def report(url: str, key: str, symbols: list[str]) -> None:
    """Print stored snapshot counts and passage counts per company."""
    counts = SnapshotStore(url).counts()
    with psycopg.connect(url) as conn:
        rows = conn.execute("SELECT symbol, count(*) FROM passages WHERE index_key = %s GROUP BY symbol",
                            (key,)).fetchall()
    passage_counts = dict(rows)
    for symbol in symbols:
        print(f"{symbol}: snapshots {counts.get(symbol, {})}, passages {passage_counts.get(symbol, 0)}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Report or ingest real SEC and Yahoo data for v2 runs.")
    parser.add_argument("--live", action="store_true", help="call SEC and Yahoo, then embed (explicit live action)")
    parser.add_argument("--symbols", nargs="+", default=universe.SYMBOLS, choices=universe.SYMBOLS)
    parser.add_argument("--embedder", choices=["litellm", "fake"], default="litellm")
    parser.add_argument("--news", action="store_true", help="with --live: save Finnhub company news only (FEAT-0005)")
    parser.add_argument("--benchmark", action="store_true",
                        help="with --live: save SPY Yahoo history only (comparison benchmark, not a company)")
    args = parser.parse_args(argv)
    if args.news and not args.live:
        parser.error("--news requires --live")
    if args.benchmark and not args.live:
        parser.error("--benchmark requires --live")

    if args.benchmark or (args.live and not args.news):  # both download prices
        refusal = live_refusal(datetime.now(timezone.utc))
        if refusal is not None:
            print(refusal, file=sys.stderr)
            return 2

    settings.load_env()
    url = settings.database_url()
    if url is None:
        print("AOO_DATABASE_URL is not set. Add it to .env (see .env.example).", file=sys.stderr)
        return 2
    if db.current_revision(url) != "0007":
        print("The v2 database is not migrated. Run: uv run --locked alembic upgrade head", file=sys.stderr)
        return 2

    key = index_for(args.embedder)
    snaps = SnapshotStore(url)
    if args.benchmark:
        try:
            benchmark_live(snaps)
        except SourceError as exc:
            print(f"{universe.BENCHMARK}: fetch failed: {exc.status}: {exc}", file=sys.stderr)
            return 1
        return 0
    if args.news:
        finnhub_key = os.environ.get("FINNHUB_API_KEY", "").strip()
        if not finnhub_key:
            print("FINNHUB_API_KEY is not set. Add it to .env (see .env.example).", file=sys.stderr)
            return 2
        failures = news_live(args.symbols, finnhub_key, snaps)
        if failures:
            print(f"Companies with news failures (not retried): {', '.join(sorted(failures))}")
            return 1
        return 0
    if not args.live:
        report(url, key, args.symbols)
        return 0

    usage.set_recorder(UsageStore(url, usage.load_prices()).record)
    try:
        embedder = make_embedder(args.embedder)
        fetcher = sec.SecFetcher(os.environ.get("SEC_USER_AGENT", ""))
    except (LLMError, SourceError) as exc:
        print(f"Live ingest is not configured: {exc}", file=sys.stderr)
        return 2

    try:
        failures = fetch_live(args.symbols, fetcher, snaps)
    except SourceError as exc:
        print(f"Ingest stopped before any company was stored: {exc.status}: {exc}", file=sys.stderr)
        return 1
    try:
        embed_stored_filings(args.symbols, snaps, PassageStore(url), embedder, key)
    except LLMError as exc:
        print(f"Embedding failed: {exc.status}: {exc}", file=sys.stderr)
        return 1

    report(url, key, args.symbols)
    print(f"Embedding tokens used this run: {embedder.usage_tokens}")
    if failures:
        print(f"Companies with failures (not retried): {', '.join(sorted(failures))}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
