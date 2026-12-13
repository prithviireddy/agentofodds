"""Offline tests for v2 data sources: SEC fetch guard, SEC parsers, Yahoo payload helpers. No network."""
import contextlib
import io
import json
import re
import unittest
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError

import httpx
import pandas as pd

from backend.app.v2 import ingest
from backend.app.v2.sources import SourceError
from backend.app.v2.sources import finnhub, sec, yahoo

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "v2"


def load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def read(self, size=-1):
        return self.body[:size] if size >= 0 else self.body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeOpener:
    def __init__(self, body=b"{}", error=None):
        self.body = body
        self.error = error
        self.calls = []

    def __call__(self, request, timeout=None):
        self.calls.append((request.full_url, request.headers, timeout))
        if self.error is not None:
            raise self.error
        return FakeResponse(self.body)


class FakeClock:
    def __init__(self, now=0.0):
        self.now = now
        self.sleeps = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


class SecFetcherTests(unittest.TestCase):
    def test_allowlist_rejects_other_urls(self):
        opener = FakeOpener()
        fetcher = sec.SecFetcher("Test App test@example.com", opener=opener)
        for url in [
            "https://example.com/files/company_tickers.json",
            "https://data.sec.gov/submissions/CIK123.json",
            "https://www.sec.gov/Archives/edgar/data/789019/000095017025000044/msft-20250630.htm/../x",
            "http://www.sec.gov/files/company_tickers.json",
        ]:
            with self.assertRaises(SourceError) as ctx:
                fetcher.fetch(url)
            self.assertEqual(ctx.exception.status, "forbidden_url")
        self.assertEqual(opener.calls, [])

    def test_allowed_urls_fetch_with_identity_encoding_and_timeout(self):
        opener = FakeOpener(body=b"[]")
        clock = FakeClock()
        fetcher = sec.SecFetcher("Test App test@example.com", opener=opener, sleep=clock.sleep, clock=clock, timeout=7)
        body = fetcher.fetch("https://data.sec.gov/submissions/CIK0000789019.json")
        self.assertEqual(body, b"[]")
        url, headers, timeout = opener.calls[0]
        self.assertEqual(url, "https://data.sec.gov/submissions/CIK0000789019.json")
        self.assertEqual(headers["User-agent"], "Test App test@example.com")
        self.assertEqual(headers["Accept-encoding"], "identity")
        self.assertEqual(timeout, 7)

    def test_throttle_waits_until_one_second_has_passed(self):
        clock = FakeClock()
        opener = FakeOpener()
        fetcher = sec.SecFetcher("Test App test@example.com", opener=opener, sleep=clock.sleep, clock=clock)
        fetcher.fetch("https://www.sec.gov/files/company_tickers.json")
        self.assertEqual(clock.sleeps, [])
        clock.now = 0.3
        fetcher.fetch("https://www.sec.gov/files/company_tickers.json")
        self.assertEqual(len(clock.sleeps), 1)
        self.assertAlmostEqual(clock.sleeps[0], 0.7)
        clock.now = 5.0
        fetcher.fetch("https://www.sec.gov/files/company_tickers.json")
        self.assertEqual(len(clock.sleeps), 1)
        self.assertEqual(len(opener.calls), 3)

    def test_missing_user_agent_is_config_error(self):
        for value in ["", "   ", None]:
            with self.assertRaises(SourceError) as ctx:
                sec.SecFetcher(value, opener=FakeOpener())
            self.assertEqual(ctx.exception.status, "config_error")

    def test_no_redirect_handler_refuses_to_follow(self):
        handler = sec.NoRedirect()
        self.assertIsNone(handler.redirect_request(None, None, 301, "Moved", {}, "https://evil.example/"))

    def test_http_error_and_network_error_are_mapped(self):
        url = "https://data.sec.gov/submissions/CIK0000789019.json"
        http = sec.SecFetcher("Test App test@example.com", opener=FakeOpener(error=HTTPError(url, 503, "busy", None, None)))
        with self.assertRaises(SourceError) as ctx:
            http.fetch(url)
        self.assertEqual(ctx.exception.status, "http_error")
        self.assertIn("503", str(ctx.exception))
        net = sec.SecFetcher("Test App test@example.com", opener=FakeOpener(error=OSError("refused")))
        with self.assertRaises(SourceError) as ctx:
            net.fetch(url)
        self.assertEqual(ctx.exception.status, "network_error")

    def test_response_size_cap(self):
        url = "https://data.sec.gov/submissions/CIK0000789019.json"
        fetcher = sec.SecFetcher("Test App test@example.com", opener=FakeOpener(body=b"x" * 11))
        with mock.patch.object(sec, "MAX_BYTES", 10):
            with self.assertRaises(SourceError) as ctx:
                fetcher.fetch(url)
        self.assertEqual(ctx.exception.status, "too_large")


class SecParserTests(unittest.TestCase):
    def test_cik_for_pads_and_rejects_unknown(self):
        tickers = load("sec_tickers_sample.json")
        self.assertEqual(sec.cik_for(tickers, "MSFT"), "0000789019")
        self.assertEqual(sec.cik_for(tickers, "JNJ"), "0000001800")
        with self.assertRaises(SourceError) as ctx:
            sec.cik_for(tickers, "XOM")
        self.assertEqual(ctx.exception.status, "unknown_symbol")

    def test_latest_10k_on_or_before_cutoff(self):
        submissions = load("sec_submissions_sample.json")
        filing = sec.latest_10k(submissions, "0000789019", "2025-12-31")
        self.assertEqual(filing["accession"], "0000789019-25-000044")
        self.assertEqual(filing["filed"], "2025-07-30")
        self.assertEqual(filing["report_date"], "2025-06-30")
        self.assertEqual(filing["document"], "msft-20250630.htm")
        self.assertEqual(
            filing["url"],
            "https://www.sec.gov/Archives/edgar/data/789019/000078901925000044/msft-20250630.htm",
        )
        self.assertTrue(any(re.fullmatch(pattern, filing["url"]) for pattern in sec.ALLOWED))
        with self.assertRaises(SourceError) as ctx:
            sec.latest_10k(submissions, "0000789019", "2025-01-01")
        self.assertEqual(ctx.exception.status, "no_filing")

    def test_extract_sections_uses_real_sections_not_the_table_of_contents(self):
        html = (FIXTURES / "sec_10k_sample.html").read_bytes()
        sections = {item["section"]: item["text"] for item in sec.extract_sections(html)}
        self.assertEqual(set(sections), {"item1", "item1a", "item7"})
        for name, text in sections.items():
            self.assertGreater(len(text.split()), 200, name)
        self.assertIn("Products and services", sections["item1"])
        self.assertNotIn("Item 1A.", sections["item1"])
        self.assertNotIn("Competitive pressure", sections["item1"])
        self.assertIn("Competitive pressure", sections["item1a"])
        self.assertNotIn("Item 7A.", sections["item7"])
        self.assertIn("Revenue increased", sections["item7"])

    def test_extract_sections_falls_back_to_full_text(self):
        html = b"<html><body><script>x=1</script><p>Plain filing text with no item headings.</p></body></html>"
        result = sec.extract_sections(html)
        self.assertEqual([item["section"] for item in result], ["full"])
        self.assertIn("Plain filing text", result[0]["text"])
        self.assertNotIn("x=1", result[0]["text"])


PAGE_URL = "https://data.sec.gov/submissions/CIK0000034088-submissions-001.json"


def page_arrays():
    """A submissions page: the same parallel arrays as filings.recent, at the top level."""
    return {
        "accessionNumber": ["0000034088-25-000010", "0000034088-24-000008"],
        "filingDate": ["2025-02-21", "2024-02-22"],
        "reportDate": ["2024-12-31", "2023-12-31"],
        "form": ["10-K", "10-K"],
        "primaryDocument": ["xom-20241231.htm", "xom-20231231.htm"],
    }


class OlderPagesTests(unittest.TestCase):
    def submissions(self, files):
        return {"filings": {"recent": {"form": [], "filingDate": [], "accessionNumber": [],
                                       "primaryDocument": [], "reportDate": []}, "files": files}}

    def test_pages_starting_on_or_before_cutoff_newest_filing_to_first(self):
        files = [
            {"name": "CIK0000034088-submissions-001.json", "filingFrom": "2019-01-01", "filingTo": "2025-06-30"},
            {"name": "CIK0000034088-submissions-002.json", "filingFrom": "2010-01-01", "filingTo": "2018-12-31"},
            {"name": "CIK0000034088-submissions-003.json", "filingFrom": "2026-01-05", "filingTo": "2026-06-30"},
            {"name": "CIK0000034088-submissions-004.json", "filingFrom": "2002-01-01", "filingTo": "2009-12-31"},
        ]
        self.assertEqual(sec.older_pages(self.submissions(files), "2025-12-31"), [
            "https://data.sec.gov/submissions/CIK0000034088-submissions-001.json",
            "https://data.sec.gov/submissions/CIK0000034088-submissions-002.json",
            "https://data.sec.gov/submissions/CIK0000034088-submissions-004.json",
        ])

    def test_at_most_max_pages_and_malformed_entries_skipped(self):
        files = [
            {"name": f"CIK0000034088-submissions-00{n}.json", "filingFrom": "2000-01-01", "filingTo": f"20{10 + n}-01-01"}
            for n in range(1, 5)
        ]
        files.append({"name": "CIK0000034088-submissions-009.json", "filingFrom": "bad", "filingTo": "2025-01-01"})
        files.append({"name": "../evil.json", "filingFrom": "2000-01-01", "filingTo": "2025-01-01"})
        files.append({"name": "CIK0000034088-submissions-010.json", "filingFrom": "2000-01-01"})
        pages = sec.older_pages(self.submissions(files), "2025-12-31")
        self.assertEqual(len(pages), 4)
        self.assertEqual(pages[0], "https://data.sec.gov/submissions/CIK0000034088-submissions-004.json")
        self.assertEqual(sec.older_pages(self.submissions(files), "2025-12-31", max_pages=1), pages[:1])

    def test_no_files_key_means_no_pages(self):
        self.assertEqual(sec.older_pages({"filings": {"recent": {}}}, "2025-12-31"), [])

    def test_page_url_is_on_the_allowlist(self):
        self.assertTrue(any(re.fullmatch(pattern, PAGE_URL) for pattern in sec.ALLOWED))
        self.assertFalse(any(re.fullmatch(pattern, "https://data.sec.gov/submissions/CIK0000034088-submissions-1.json")
                             for pattern in sec.ALLOWED))
        fetcher = sec.SecFetcher("Test App test@example.com", opener=FakeOpener(body=b"{}"), sleep=lambda s: None)
        self.assertEqual(fetcher.fetch(PAGE_URL), b"{}")


class LatestFromArraysTests(unittest.TestCase):
    def test_finds_latest_10k_on_a_page(self):
        filing = sec.latest_10k_from_arrays(page_arrays(), "34088", "2025-12-31")
        self.assertEqual(filing["accession"], "0000034088-25-000010")
        self.assertEqual(filing["filed"], "2025-02-21")
        self.assertEqual(filing["report_date"], "2024-12-31")
        self.assertEqual(filing["url"],
                         "https://www.sec.gov/Archives/edgar/data/34088/000003408825000010/xom-20241231.htm")

    def test_returns_none_when_nothing_on_or_before_cutoff(self):
        self.assertIsNone(sec.latest_10k_from_arrays(page_arrays(), "34088", "2024-01-01"))

    def test_ignores_non_10k_forms(self):
        arrays = page_arrays()
        arrays["form"] = ["10-Q", "10-K"]
        self.assertEqual(sec.latest_10k_from_arrays(arrays, "34088", "2025-12-31")["accession"],
                         "0000034088-24-000008")


class FakeSnapshots:
    def __init__(self):
        self.saved = []

    def save(self, source, symbol, kind, params, payload, library_version=None):
        self.saved.append((source, symbol, kind, params, payload))


class FakeSecFetcher:
    """Serves canned bytes by URL and records every URL asked for. Unknown URLs fail like an HTTP 404."""

    def __init__(self, responses):
        self.responses = responses
        self.urls = []

    def fetch(self, url):
        self.urls.append(url)
        if url not in self.responses:
            raise SourceError("http_error", "SEC returned HTTP 404")
        return self.responses[url]


def xom_tickers():
    # The ticker file now maps XOM to the new entity, which must never be used for the historical 10-K.
    return {"0": {"cik_str": 2115436, "ticker": "XOM", "title": "ExxonMobil Holdings Corp"},
            "1": {"cik_str": 789019, "ticker": "MSFT", "title": "Microsoft"}}


YAHOO_PAYLOAD = {"symbol": "X", "library_version": "test", "rows": [], "actions": []}


class IngestFallbackTests(unittest.TestCase):
    def run_ingest(self, symbols, responses):
        tickers = xom_tickers()
        tickers_bytes = json.dumps(tickers).encode()
        fetcher = FakeSecFetcher({ingest.TICKERS_URL: tickers_bytes, **responses})
        snaps = FakeSnapshots()
        # The fixture filings are 2025 filings; pin the 2025 cutoff so the 2026 filing is not picked up.
        with mock.patch.object(ingest.universe, "CUTOFF", "2025-12-31T23:59:59+00:00"), \
                mock.patch.object(ingest.yahoo, "fetch_history", return_value=YAHOO_PAYLOAD) as history, \
                contextlib.redirect_stdout(io.StringIO()) as out:
            failures = ingest.fetch_live(symbols, fetcher, snaps)
        return failures, fetcher, snaps, history, out.getvalue()

    def test_older_page_fallback_finds_the_10k_and_override_cik_is_used(self):
        recent = {"accessionNumber": ["0000034088-26-000005"], "filingDate": ["2026-02-13"],
                  "reportDate": ["2025-12-31"], "form": ["10-K"], "primaryDocument": ["xom-20251231.htm"]}
        other_page = {"accessionNumber": ["0000034088-08-000001"], "filingDate": ["2008-02-29"],
                      "reportDate": ["2007-12-31"], "form": ["10-K"], "primaryDocument": ["xom-20071231.htm"]}
        submissions = {"cik": "34088", "filings": {"recent": recent, "files": [
            {"name": "CIK0000034088-submissions-001.json", "filingFrom": "2024-02-01", "filingTo": "2025-12-31"},
            {"name": "CIK0000034088-submissions-002.json", "filingFrom": "2007-01-01", "filingTo": "2008-12-31"},
        ]}}
        page = page_arrays()
        page_url = "https://data.sec.gov/submissions/CIK0000034088-submissions-001.json"
        doc_url = "https://www.sec.gov/Archives/edgar/data/34088/000003408825000010/xom-20241231.htm"
        responses = {
            "https://data.sec.gov/submissions/CIK0000034088.json": json.dumps(submissions).encode(),
            page_url: json.dumps(page).encode(),
            doc_url: b"<html><body>10-K</body></html>",
            "https://data.sec.gov/api/xbrl/companyfacts/CIK0000034088.json": b"{}",
        }
        failures, fetcher, snaps, history, _ = self.run_ingest(["XOM"], responses)

        self.assertEqual(failures, {})
        self.assertNotIn("CIK0002115436", " ".join(fetcher.urls) + " 2115436")
        self.assertIn("https://data.sec.gov/submissions/CIK0000034088.json", fetcher.urls)
        self.assertIn(page_url, fetcher.urls)
        self.assertNotIn("https://data.sec.gov/submissions/CIK0000034088-submissions-002.json", fetcher.urls)
        kinds = [(kind, params.get("url", "")) for _, _, kind, params, _ in snaps.saved]
        self.assertIn(("submissions_page", page_url), kinds)
        tenk = next(params for _, _, kind, params, _ in snaps.saved if kind == "10k")
        self.assertEqual(tenk["accession"], "0000034088-25-000010")
        self.assertEqual(tenk["url"], doc_url)
        history.assert_called_once()

    def test_failed_sec_steps_still_snapshot_yahoo_history(self):
        failures, fetcher, snaps, history, output = self.run_ingest(["XOM"], {})
        self.assertIn("XOM", failures)
        self.assertTrue(failures["XOM"].startswith("http_error"))
        self.assertIn("XOM: fetch failed", output)
        history.assert_called_once()
        self.assertIn(("yahoo", "XOM", "history"), [(src, sym, kind) for src, sym, kind, _, _ in snaps.saved])


class YahooTests(unittest.TestCase):
    def fake_factory(self, frame, calls=None):
        class FakeTicker:
            def __init__(self, symbol):
                self.symbol = symbol

            def history(self, **kwargs):
                if calls is not None:
                    calls.append((self.symbol, kwargs))
                return frame

        return FakeTicker

    def test_fetch_history_builds_json_plain_payload(self):
        index = pd.DatetimeIndex(
            pd.to_datetime(["2025-08-20", "2025-12-31", "2026-01-02", "2026-03-02"]).tz_localize("America/New_York")
        )
        frame = pd.DataFrame(
            {
                "Close": [480.0, 478.95, 484.3, 233.1],
                "Adj Close": [479.5, 478.95, 484.3, 233.1],
                "Dividends": [0.83, 0.0, 0.0, 0.0],
                "Stock Splits": [0.0, 0.0, 0.0, 2.0],
            },
            index=index,
        )
        calls = []
        payload = yahoo.fetch_history("MSFT", "2025-08-01", "2026-03-03", ticker_factory=self.fake_factory(frame, calls))
        self.assertEqual(calls, [("MSFT", {"start": "2025-08-01", "end": "2026-03-03", "auto_adjust": False, "actions": True})])
        self.assertEqual(payload["symbol"], "MSFT")
        self.assertEqual(payload["library_version"], "unknown")
        self.assertEqual(payload["rows"][1], {"date": "2025-12-31", "close": "478.95", "adj_close": "478.95"})
        self.assertEqual(payload["rows"][0]["adj_close"], "479.5")
        self.assertEqual(
            payload["actions"],
            [
                {"date": "2025-08-20", "dividend": 0.83, "split": 0.0},
                {"date": "2026-03-02", "dividend": 0.0, "split": 2.0},
            ],
        )
        self.assertEqual(json.loads(json.dumps(payload)), payload)

    def test_empty_history_is_no_prices(self):
        with self.assertRaises(SourceError) as ctx:
            yahoo.fetch_history("MSFT", "2025-01-02", "2025-12-31", ticker_factory=self.fake_factory(pd.DataFrame()))
        self.assertEqual(ctx.exception.status, "no_prices")

    def test_window_and_split_helpers(self):
        payload = load("yahoo_history_sample.json")
        closes = yahoo.closes_in_window(payload, "2025-12-30", "2025-12-31")
        self.assertEqual(closes, {"2025-12-30": "481.10", "2025-12-31": "478.95"})
        self.assertEqual(yahoo.splits_between(payload, "2025-01-02", "2025-12-31"), [])
        self.assertEqual(yahoo.splits_between(payload, "2026-03-02", "2026-03-02")[0]["split"], 2.0)
        self.assertEqual(len(yahoo.splits_between(payload, "2026-01-01", "2026-03-02")), 1)

    def test_as_traded_close_multiplies_later_splits(self):
        payload = load("yahoo_history_sample.json")
        self.assertEqual(yahoo.as_traded_close(payload, "2026-01-02"), "968.600000")
        self.assertEqual(yahoo.as_traded_close(payload, "2026-03-02"), "233.100000")
        with self.assertRaises(SourceError) as ctx:
            yahoo.as_traded_close(payload, "2026-01-03")
        self.assertEqual(ctx.exception.status, "no_fill_price")


class FakeHttpResponse:
    def __init__(self, status_code=200, body=None, json_error=False):
        self.status_code = status_code
        self.body = body
        self.json_error = json_error

    def json(self):
        if self.json_error:
            raise ValueError("not json")
        return self.body


class FakeFinnhubClient:
    """Returns the same response for every call and records the parameters and headers of each call."""

    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.calls = []
        self.closed = False

    def get(self, url, params=None, headers=None):
        self.calls.append((url, params, headers))
        if self.error is not None:
            raise self.error
        return self.response

    def close(self):
        self.closed = True


def finnhub_items():
    return load("finnhub_news_sample.json")


class FinnhubTests(unittest.TestCase):
    def fetch(self, client, sleep=None, start="2025-12-01", end="2025-12-31"):
        sleeps = [] if sleep is None else sleep
        return finnhub.fetch_company_news("MSFT", start, end, key="test-key", client=client,
                                          sleep=sleeps.append, clock=lambda: 0.0)

    def test_december_is_split_into_three_day_slices_and_sleeps_between_calls(self):
        client = FakeFinnhubClient(FakeHttpResponse(200, []))
        sleeps = []
        self.fetch(client, sleep=sleeps)
        windows = [(params["from"], params["to"]) for _, params, _ in client.calls]
        self.assertEqual(len(windows), 11)
        self.assertEqual(windows[0], ("2025-12-01", "2025-12-03"))
        self.assertEqual(windows[-1], ("2025-12-31", "2025-12-31"))
        self.assertEqual(len(sleeps), 10)  # no wait before the first call; clock is frozen at 0.0 so each later call waits
        for url, params, headers in client.calls:
            self.assertEqual(url, "https://finnhub.io/api/v1/company-news")
            self.assertEqual(headers, {"X-Finnhub-Token": "test-key"})
            self.assertEqual(params["symbol"], "MSFT")

    def test_repeated_items_are_deduped_by_id_and_sorted_oldest_first(self):
        items = finnhub_items()
        client = FakeFinnhubClient(FakeHttpResponse(200, list(reversed(items))))
        payload = self.fetch(client)
        self.assertEqual([a["id"] for a in payload["articles"]], [1001, 1002, 1003])
        self.assertEqual(payload["symbol"], "MSFT")
        self.assertEqual((payload["from"], payload["to"]), ("2025-12-01", "2025-12-31"))
        self.assertIn("fetched_at", payload)
        self.assertEqual(json.loads(json.dumps(payload)), payload)

    def test_truncated_slice_is_an_error_not_a_partial_result(self):
        items = [{"id": n, "datetime": 1765411200 + n} for n in range(finnhub.ITEM_CAP)]
        with self.assertRaises(SourceError) as ctx:
            self.fetch(FakeFinnhubClient(FakeHttpResponse(200, items)))
        self.assertEqual(ctx.exception.status, "truncated")

    def test_http_network_and_json_errors_are_mapped(self):
        with self.assertRaises(SourceError) as ctx:
            self.fetch(FakeFinnhubClient(FakeHttpResponse(429, [])))
        self.assertEqual(ctx.exception.status, "http_error")
        self.assertIn("429", str(ctx.exception))
        with self.assertRaises(SourceError) as ctx:
            self.fetch(FakeFinnhubClient(error=httpx.ConnectError("refused")))
        self.assertEqual(ctx.exception.status, "network_error")
        with self.assertRaises(SourceError) as ctx:
            self.fetch(FakeFinnhubClient(FakeHttpResponse(200, json_error=True)))
        self.assertEqual(ctx.exception.status, "failed_validation")
        with self.assertRaises(SourceError) as ctx:
            self.fetch(FakeFinnhubClient(FakeHttpResponse(200, {"error": "bad"})))
        self.assertEqual(ctx.exception.status, "failed_validation")

    def test_missing_key_and_bad_symbol_are_rejected_before_any_call(self):
        client = FakeFinnhubClient(FakeHttpResponse(200, []))
        with self.assertRaises(SourceError) as ctx:
            finnhub.fetch_company_news("MSFT", "2025-12-01", "2025-12-31", key=" ", client=client)
        self.assertEqual(ctx.exception.status, "config_error")
        with self.assertRaises(SourceError) as ctx:
            finnhub.fetch_company_news("../x", "2025-12-01", "2025-12-31", key="k", client=client)
        self.assertEqual(ctx.exception.status, "failed_validation")
        self.assertEqual(client.calls, [])

    def test_articles_until_keeps_utc_dates_on_or_before_cutoff(self):
        payload = self.fetch(FakeFinnhubClient(FakeHttpResponse(200, finnhub_items())))  # fixture has one duplicate
        kept = finnhub.articles_until(payload, "2025-12-21")
        self.assertEqual([a["id"] for a in kept["articles"]], [1001, 1002])
        self.assertEqual(kept["symbol"], "MSFT")
        self.assertEqual(len(payload["articles"]), 3)  # the input is not modified
        self.assertEqual(len(finnhub.articles_until(payload, "2025-12-31")["articles"]), 3)
        self.assertEqual(finnhub.articles_until(payload, "2025-12-10")["articles"], [])

    def test_news_snapshot_payload_is_stable_across_runs(self):
        items = finnhub_items()
        snaps = FakeSnapshots()
        clients = [FakeFinnhubClient(FakeHttpResponse(200, items)) for _ in range(2)]
        for client in clients:
            payload = finnhub.fetch_company_news("MSFT", "2025-12-01", "2025-12-31", key="k", client=client,
                                                 sleep=lambda s: None, clock=lambda: 0.0)
            stored = {name: value for name, value in payload.items() if name != "fetched_at"}
            snaps.save("finnhub", "MSFT", "company_news", {}, json.dumps(stored, sort_keys=True).encode())
        self.assertEqual(snaps.saved[0][4], snaps.saved[1][4])


if __name__ == "__main__":
    unittest.main()
