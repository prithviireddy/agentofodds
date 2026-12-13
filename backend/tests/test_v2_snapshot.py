"""Snapshot-mode tests (FEAT-0003): stored SEC passages and Yahoo prices in the TEST database, with FakeEmbedder.

Runs use the fixture LLM and MemoryStore. Nothing calls SEC, Yahoo or the embedding provider.
"""
import contextlib
import io
import json
import unittest
import unittest.mock
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import psycopg
from langgraph.checkpoint.memory import InMemorySaver

from backend.app.llm.embeddings import FakeEmbedder, index_key
from backend.app.llm.fixture import FixtureLLM
from backend.app.v2 import db, fixture_data, ingest, settings, snapshot_data, universe
from backend.app.v2.graph import build_graph
from backend.app.v2.passages import PassageStore
from backend.app.v2.service import RunService
from backend.app.v2.snapshots import SnapshotStore
from backend.app.v2.store import MemoryStore

URL = None
KEY = index_key(FakeEmbedder().identity, universe.CHUNKER, snapshot_data.CORPUS)
FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "v2"
FIXTURE_10K = FIXTURES / "sec_10k_sample.html"
FIXTURE_FACTS = FIXTURES / "companyfacts_sample.json"
FIXTURE_NEWS = FIXTURES / "finnhub_news_sample.json"
FILED = "2025-07-30"
# symbol -> (accession, kind of data). MSFT, GOOGL, AMZN and WMT have filings and prices; JNJ has a split in the window.
COMPANIES = {
    "MSFT": "0000789019-25-000044",
    "GOOGL": "0001652044-25-000010",
    "AMZN": "0001018724-25-000008",
    "WMT": "0000104169-25-000012",
    "JNJ": "0000200406-25-000020",
}
SPLIT_IN_WINDOW = {"JNJ": ("2025-01-20", 2.0)}
SPLIT_AFTER_FILL = {"GOOGL": ("2026-01-05", 2.0)}


def window_days(count=30):
    """The first `count` weekdays of 2025, starting 2 January."""
    days, day = [], date(2025, 1, 2)
    while len(days) < count:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    return days


def yahoo_payload(symbol: str, offset: float) -> dict:
    """Synthetic history in the fetch_history shape: 30 sessions in 2025, plus the fill session close."""
    rows = []
    for position, day in enumerate(window_days()):
        close = 100.0 + offset + 0.5 * position + (position % 3) * 1.7
        rows.append({"date": day.isoformat(), "close": f"{close:.2f}", "adj_close": f"{close:.2f}"})
    rows.append({"date": universe.FILL_DATE, "close": "110.50", "adj_close": "110.50"})
    actions = []
    if symbol in SPLIT_IN_WINDOW:
        day, ratio = SPLIT_IN_WINDOW[symbol]
        actions.append({"date": day, "dividend": 0.0, "split": ratio})
    if symbol in SPLIT_AFTER_FILL:
        day, ratio = SPLIT_AFTER_FILL[symbol]
        actions.append({"date": day, "dividend": 0.0, "split": ratio})
    return {"symbol": symbol, "start": universe.PRICE_START, "end": "2026-01-09", "library_version": "test",
            "rows": rows, "actions": actions}


def seed() -> None:
    snaps = SnapshotStore(URL)
    html = FIXTURE_10K.read_bytes()
    for offset, (symbol, accession) in enumerate(COMPANIES.items()):
        url = f"https://www.sec.gov/Archives/edgar/data/1/{accession.replace('-', '')}/doc.htm"
        snaps.save("sec", symbol, "10k", {"url": url, "accession": accession, "filed": FILED,
                                          "report_date": "2025-06-30", "document": "doc.htm"}, html)
        payload = yahoo_payload(symbol, offset * 3.0)
        snaps.save("yahoo", symbol, "history", {"start": universe.PRICE_START, "end": "2026-01-09"},
                   json.dumps(payload, sort_keys=True).encode(), "test")
    snaps.save("yahoo", "SPY", "history", {"start": universe.PRICE_START, "end": "2026-01-09"},
               json.dumps(yahoo_payload("SPY", 0.0), sort_keys=True).encode(), "test")
    snaps.save("sec", "MSFT", "companyfacts", {"url": "https://data.sec.gov/test", "cik": "789019"},
               FIXTURE_FACTS.read_bytes())
    # The stored Finnhub snapshot is {"articles": [...]}; the saved fixture is the bare list of (synthetic) articles.
    # One inline article names Microsoft so MSFT has relevant news inside the cutoff.
    relevant = {"id": 2001, "datetime": 1767052800, "headline": "Microsoft expands its AI cloud offer",
                "summary": "Microsoft said demand for its cloud services stayed strong.", "source": "CNBC",
                "url": "https://example.test/msft"}
    news = {"articles": json.loads(FIXTURE_NEWS.read_text()) + [relevant]}
    snaps.save("finnhub", "MSFT", "company_news", {"from": "2025-12-01", "to": "2025-12-31"},
               json.dumps(news, sort_keys=True).encode())
    ingest.embed_stored_filings(list(COMPANIES), snaps, PassageStore(URL), FakeEmbedder(), KEY)


def passage_count() -> int:
    with psycopg.connect(URL) as conn:
        return conn.execute("SELECT count(*) FROM passages WHERE index_key = %s", (KEY,)).fetchone()[0]


# The stored fixture data is dated 2025, so these tests pin the 2025 dates whatever config/model_v2.toml says.
FIXTURE_DATES = {
    "CUTOFF": "2025-12-31T23:59:59+00:00", "PRICE_START": "2025-01-02", "PRICE_END": "2025-12-31",
    "FILL_DATE": "2026-01-02", "FILL_AT": "2026-01-02T21:00:00+00:00", "NEWS_FROM": "2025-12-01",
}
_patches = []


def setUpModule():
    global URL
    settings.load_env()
    URL = settings.database_url(test=True)
    if not URL:
        raise unittest.SkipTest("AOO_TEST_DATABASE_URL is not set")
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS paper_books, price_bars, llm_calls, runs, portfolios, users, passages, query_vectors, source_snapshots, alembic_version")
    db.upgrade(URL)
    for patcher in (unittest.mock.patch.multiple(universe, **FIXTURE_DATES),
                    unittest.mock.patch.object(snapshot_data, "CUTOFF_DATE", "2025-12-31")):
        patcher.start()
        _patches.append(patcher)
    seed()
    snapshot_data.configure(URL, KEY)


def tearDownModule():
    for patcher in reversed(_patches):
        patcher.stop()
    snapshot_data.configure(URL, KEY)


def tool_for(symbol: str, skill: str) -> dict:
    return next(tool for tool in snapshot_data.price_statistics()["tools"][symbol] if tool["skill"] == skill)


class SnapshotDataTests(unittest.TestCase):
    def setUp(self):
        snapshot_data.configure(URL, KEY)

    def test_evidence_ids_are_sec_passages_for_the_company(self):
        evidence = snapshot_data.evidence()
        self.assertTrue(evidence["MSFT"])
        passages = [item for item in evidence["MSFT"] if item["id"].startswith("sec:")]
        self.assertTrue(passages)
        self.assertLessEqual(len(passages), 8)
        for item in passages:
            self.assertTrue(item["id"].startswith(f"sec:MSFT:{COMPANIES['MSFT']}:"), item["id"])
            self.assertEqual(item["source"]["symbol"], "MSFT")
            self.assertEqual(item["source"]["filed"], FILED)
            self.assertIn(item["source"]["section"], ("item1", "item1a", "item7", "full"))
        self.assertEqual(len({item["id"] for item in evidence["MSFT"]}), len(evidence["MSFT"]))

    def test_company_without_snapshots_has_no_evidence(self):
        self.assertEqual(snapshot_data.evidence()["LIN"], [])

    def test_split_inside_window_excludes_company(self):
        stats = snapshot_data.price_statistics()
        self.assertEqual(stats["excluded"]["JNJ"], ["corporate_action_in_window"])
        self.assertNotIn("JNJ", stats["index"])
        self.assertEqual(stats["tools"]["JNJ"], [])
        self.assertEqual(stats["observation_counts"]["JNJ"], 0)

    def test_missing_company_is_missing_data(self):
        stats = snapshot_data.price_statistics()
        self.assertEqual(stats["excluded"]["NEE"], ["missing_data"])
        self.assertEqual(stats["tools"]["NEE"], [])

    def test_volatility_is_positive_and_labelled_as_proxy(self):
        stats = snapshot_data.price_statistics()
        self.assertEqual(stats["index"], ["MSFT", "GOOGL", "AMZN", "WMT"])
        tool = tool_for("MSFT", "technicals")
        self.assertEqual(tool["id"], "tool:technicals:MSFT")
        self.assertGreater(tool["sample_volatility"], 0)
        self.assertAlmostEqual(tool["annualised_volatility"], tool["sample_volatility"] * 252 ** 0.5, places=4)
        self.assertTrue(tool["availability"].startswith("proxy:"))
        self.assertEqual(tool["observation_count"], 30)
        self.assertEqual(stats["observation_counts"]["MSFT"], 29)

    def test_msft_has_fundamentals_technicals_and_market_tools(self):
        tools = {tool["skill"]: tool for tool in snapshot_data.price_statistics()["tools"]["MSFT"]}
        self.assertEqual(set(tools), {"fundamentals", "technicals", "market_context"})
        self.assertEqual(tools["fundamentals"]["id"], "tool:fundamentals:MSFT")
        self.assertTrue(tools["fundamentals"]["latest_period_end"].startswith("2025"))
        self.assertEqual(tools["market_context"]["id"], "tool:market:MSFT")
        self.assertEqual(tools["market_context"]["benchmark"], "SPY")
        self.assertEqual(tools["market_context"]["sector"], "Information Technology")
        self.assertIsNotNone(tools["market_context"]["beta"])

    def test_company_without_prices_or_facts_has_no_tools(self):
        self.assertEqual(snapshot_data.price_statistics()["tools"]["LIN"], [])

    def test_news_is_in_evidence_and_data_info_describes_sources(self):
        news = [item for item in snapshot_data.evidence()["MSFT"] if item["id"].startswith("news:MSFT:")]
        self.assertTrue(news)
        self.assertEqual(news[0]["skill"], "news")
        self.assertEqual(news[0]["source"]["kind"], "news")
        self.assertTrue(all(item["source"]["published"] <= "2025-12-31" for item in news))
        info = snapshot_data.data_info()
        self.assertEqual(info["benchmark"], "SPY")
        self.assertEqual(info["filings"]["MSFT"], FILED)
        self.assertIsNone(info["filings"]["LIN"])
        self.assertEqual(info["news_counts"]["MSFT"], len(news))
        self.assertEqual(info["price_window"], [universe.PRICE_START, universe.PRICE_END])

    def test_covariance_is_square_annual_and_matches_volatility(self):
        stats = snapshot_data.price_statistics()
        size = len(stats["index"])
        self.assertEqual(len(stats["covariance"]), size)
        self.assertTrue(all(len(row) == size for row in stats["covariance"]))
        for position, symbol in enumerate(stats["index"]):
            annual_variance = stats["covariance"][position][position]
            self.assertAlmostEqual(annual_variance, tool_for(symbol, "technicals")["annualised_volatility"] ** 2,
                                   places=4)

    def test_history_fetched_before_the_fill_session_completes_gives_no_fill_price(self):
        """An intraday history (fetched before the fill session closed and settled) must not price a purchase."""
        early = datetime(2026, 1, 2, 17, 0, tzinfo=timezone.utc)  # 12:00 New York on the fill date
        with psycopg.connect(URL, autocommit=True) as conn:
            row_id, fetched = conn.execute(
                "SELECT id, fetched_at FROM source_snapshots WHERE source = 'yahoo' AND symbol = 'MSFT' "
                "AND kind = 'history' ORDER BY fetched_at DESC, id DESC LIMIT 1").fetchone()
            conn.execute("UPDATE source_snapshots SET fetched_at = %s WHERE id = %s", (early, row_id))
        try:
            snapshot_data.configure(URL, KEY)  # clears the cache
            stats = snapshot_data.price_statistics()
            self.assertEqual(stats["excluded"]["MSFT"], ["missing_data"])
            self.assertNotIn("MSFT", stats["index"])
            self.assertNotIn("MSFT", snapshot_data.fill()["quotes"])
        finally:
            with psycopg.connect(URL, autocommit=True) as conn:
                conn.execute("UPDATE source_snapshots SET fetched_at = %s WHERE id = %s", (fetched, row_id))
            snapshot_data.configure(URL, KEY)
        self.assertNotIn("MSFT", snapshot_data.price_statistics()["excluded"])

    def test_fill_uses_as_traded_close_with_later_split(self):
        quotes = snapshot_data.fill()["quotes"]
        self.assertEqual(quotes["MSFT"]["price"], "110.500000")
        self.assertEqual(quotes["GOOGL"]["price"], "221.000000")  # 2:1 split dated after the fill date
        self.assertEqual(quotes["MSFT"]["source_id"], f"yahoo:MSFT:{universe.FILL_DATE}")
        self.assertNotIn("JNJ", quotes)

    def test_labels_and_names(self):
        self.assertEqual(snapshot_data.names()["MSFT"], "Microsoft")
        self.assertIn("31 Dec 2025", snapshot_data.data_label())
        self.assertEqual(snapshot_data.as_of().isoformat(), "2025-12-31T23:59:59+00:00")

    def test_rerunning_embedding_step_creates_no_duplicates(self):
        before = passage_count()
        added = ingest.embed_stored_filings(list(COMPANIES), SnapshotStore(URL), PassageStore(URL), FakeEmbedder(), KEY)
        self.assertEqual(added, {})
        self.assertEqual(passage_count(), before)

    def test_passage_ids_follow_chunk_pattern(self):
        rows = ingest.passage_rows("MSFT", {"accession": "A-1", "filed": FILED, "url": "https://x"},
                                   [{"section": "item1a", "text": " ".join(["word"] * 400)}])
        self.assertEqual([row["passage_id"] for row in rows],
                         ["sec:MSFT:A-1:item1a:0", "sec:MSFT:A-1:item1a:1", "sec:MSFT:A-1:item1a:2"])

    def test_report_counts_snapshots_and_passages(self):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            ingest.report(URL, KEY, ["MSFT", "NEE"])
        self.assertIn("MSFT: snapshots", buffer.getvalue())
        self.assertIn("NEE: snapshots {}, passages 0", buffer.getvalue())


class SnapshotRunTests(unittest.TestCase):
    def test_full_run_with_snapshot_data_cites_sec_passages_and_completes(self):
        store = MemoryStore()
        graph = build_graph(FixtureLLM(fixture_data.default_responder), store, InMemorySaver(), snapshot_data)
        service = RunService(graph, store, snapshot_data, background=False)
        view = service.start("moderate", user_id="user-a")
        self.assertEqual(view["status"], "awaiting_approval")
        self.assertTrue(view["data_label"].startswith("SEC filings"))

        self.assertEqual(view["eligibility"]["excluded"]["JNJ"], ["corporate_action_in_window"])
        self.assertIn("missing_data", view["eligibility"]["excluded"]["NEE"])
        self.assertIn("MSFT", view["eligibility"]["eligible"])
        self.assertGreater(float(view["allocation"]["volatility"]), 0)

        citations = [cid for card in view["cards"].values() for finding in card["findings"]
                     for cid in finding["citations"]]
        self.assertTrue(any(cid.startswith("sec:") for cid in citations))
        for cid in citations:
            self.assertIn(cid, view["sources"])
        self.assertTrue(view["sources"][next(c for c in citations if c.startswith("sec:"))]["text"])

        approved = service.approve(view["run_id"], view["proposal_id"], user_id="user-a")
        self.assertEqual(approved["status"], "completed")
        self.assertIsNotNone(approved["book"])
        self.assertEqual(approved["report"]["data_sources"]["benchmark"], "SPY")
        self.assertEqual(approved["report"]["critic"]["checks"][-1]["name"], "constraints")


if __name__ == "__main__":
    unittest.main()
