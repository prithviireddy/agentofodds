"""Offline tests for the Phase 4 calculators (FEAT-0005): fundamentals, technicals, market context and news."""
import copy
import json
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from backend.app.v2 import research_tools as rt

ROOT = Path(__file__).resolve().parents[2]
CUTOFF = "2025-12-31"


def _sample_facts():
    return json.loads((ROOT / "fixtures/v2/companyfacts_sample.json").read_text())


def _closes(prices, start=date(2025, 1, 1)):
    return {(start + timedelta(days=i)).isoformat(): str(price) for i, price in enumerate(prices)}


class FundamentalsTests(unittest.TestCase):
    def test_sample_uses_latest_fiscal_years_filed_by_cutoff(self):
        result = rt.fundamentals("MSFT", _sample_facts(), CUTOFF)
        self.assertEqual(result["id"], "tool:fundamentals:MSFT")
        self.assertEqual(result["skill"], "fundamentals")
        self.assertEqual(result["latest_period_end"], "2025-06-30")
        self.assertEqual(result["prior_period_end"], "2024-06-30")
        self.assertEqual(result["filed"], "2025-07-30")
        self.assertEqual(result["revenue_latest"], 281724000000.0)
        self.assertEqual(result["revenue_prior"], 245122000000.0)
        self.assertGreater(result["revenue_growth"], 0)
        self.assertAlmostEqual(result["revenue_growth"], 281724 / 245122 - 1, places=6)
        self.assertAlmostEqual(result["net_margin"], 101832 / 281724, places=5)
        self.assertAlmostEqual(result["debt_to_equity"], 43151 / 343479, places=5)
        self.assertEqual(result["unavailable"], [])

    def test_value_filed_after_cutoff_is_ignored(self):
        facts = _sample_facts()
        revenue = facts["facts"]["us-gaap"]["Revenues"]["units"]["USD"]
        revenue.append({"start": "2024-07-01", "end": "2025-06-30", "val": 999, "fy": 2026, "fp": "FY",
                        "form": "10-K", "filed": "2026-02-01"})
        result = rt.fundamentals("MSFT", facts, CUTOFF)
        self.assertEqual(result["revenue_latest"], 281724000000.0)

    def test_quarterly_and_short_period_entries_are_ignored(self):
        facts = _sample_facts()
        net_income = facts["facts"]["us-gaap"]["NetIncomeLoss"]["units"]["USD"]
        net_income.append({"start": "2025-04-01", "end": "2025-06-30", "val": 1, "fy": 2025, "fp": "Q4",
                           "form": "10-K", "filed": "2025-07-30"})
        net_income.append({"start": "2025-01-01", "end": "2025-06-30", "val": 2, "fy": 2025, "fp": "FY",
                           "form": "10-K", "filed": "2025-07-30"})
        result = rt.fundamentals("MSFT", facts, CUTOFF)
        self.assertEqual(result["net_income_latest"], 101832000000.0)

    def test_latest_filing_wins_for_the_same_period(self):
        facts = _sample_facts()
        net_income = facts["facts"]["us-gaap"]["NetIncomeLoss"]["units"]["USD"]
        net_income.append({"start": "2024-07-01", "end": "2025-06-30", "val": 5, "fy": 2025, "fp": "FY",
                           "form": "10-K", "filed": "2025-08-15"})
        result = rt.fundamentals("MSFT", copy.deepcopy(facts), CUTOFF)
        self.assertEqual(result["net_income_latest"], 5.0)

    def test_missing_tag_is_unavailable_not_guessed(self):
        facts = _sample_facts()
        del facts["facts"]["us-gaap"]["StockholdersEquity"]
        result = rt.fundamentals("MSFT", facts, CUTOFF)
        self.assertIsNone(result["equity_latest"])
        self.assertIsNone(result["debt_to_equity"])
        self.assertIn("equity_latest", result["unavailable"])
        self.assertIn("debt_to_equity", result["unavailable"])

    def test_stale_revenue_series_does_not_set_the_period(self):
        facts = {"facts": {"us-gaap": {
            "Revenues": {"units": {"USD": [
                {"start": "2010-07-01", "end": "2011-06-30", "val": 10, "form": "10-K", "fp": "FY",
                 "filed": "2011-07-30"}]}},
            "NetIncomeLoss": {"units": {"USD": [
                {"start": "2024-01-01", "end": "2024-12-31", "val": 4, "form": "10-K", "fp": "FY",
                 "filed": "2025-02-14"},
                {"start": "2023-01-01", "end": "2023-12-31", "val": 3, "form": "10-K", "fp": "FY",
                 "filed": "2024-02-14"}]}},
        }}}
        result = rt.fundamentals("XYZ", facts, CUTOFF)
        self.assertEqual(result["latest_period_end"], "2024-12-31")
        self.assertIsNone(result["revenue_latest"])
        self.assertIn("revenue_latest", result["unavailable"])
        self.assertEqual(result["net_income_latest"], 4.0)

    def test_empty_facts_gives_no_period(self):
        result = rt.fundamentals("XYZ", {"facts": {}}, CUTOFF)
        self.assertIsNone(result["latest_period_end"])
        self.assertEqual(len(result["unavailable"]), len(rt.METRIC_KEYS))


class TechnicalsTests(unittest.TestCase):
    def test_linear_series_has_known_averages_and_returns(self):
        prices = [100 + i for i in range(260)]
        result = rt.technicals("MSFT", _closes(prices), "proxy")
        self.assertEqual(result["id"], "tool:technicals:MSFT")
        self.assertEqual(result["skill"], "technicals")
        self.assertEqual(result["observation_count"], 260)
        self.assertEqual(result["last_close"], 359.0)
        self.assertAlmostEqual(result["sma_50"], 334.5, places=6)
        self.assertAlmostEqual(result["sma_200"], 259.5, places=6)
        self.assertTrue(result["above_sma_50"])
        self.assertTrue(result["above_sma_200"])
        self.assertAlmostEqual(result["return_1m"], 359 / 338 - 1, places=6)
        self.assertAlmostEqual(result["return_3m"], 359 / 296 - 1, places=6)
        self.assertAlmostEqual(result["return_6m"], 359 / 233 - 1, places=6)
        self.assertAlmostEqual(result["return_12m"], 359 / 100 - 1, places=6)
        self.assertEqual(result["max_drawdown"], 0.0)
        self.assertEqual(result["availability"], "proxy")

    def test_drawdown_and_short_history(self):
        result = rt.technicals("MSFT", _closes([100, 200, 150]), "proxy")
        self.assertAlmostEqual(result["max_drawdown"], -0.25, places=6)
        self.assertIsNone(result["sma_50"])
        self.assertIsNone(result["above_sma_50"])
        self.assertIsNone(result["return_1m"])
        self.assertAlmostEqual(result["return_12m"], 0.5, places=6)

    def test_empty_window(self):
        result = rt.technicals("MSFT", {}, "proxy")
        self.assertEqual(result["observation_count"], 0)
        self.assertIsNone(result["last_close"])
        self.assertIsNone(result["max_drawdown"])


class MarketContextTests(unittest.TestCase):
    def setUp(self):
        self.bench = [100.0, 102.0, 99.0, 104.0, 103.0, 108.0, 107.0, 111.0]
        self.bench_closes = _closes(self.bench)

    def test_same_series_as_benchmark_has_beta_and_correlation_one(self):
        result = rt.market_context("MSFT", "Information Technology", self.bench_closes, self.bench_closes,
                                   {"MSFT": 0.1, "AAPL": 0.3})
        self.assertEqual(result["id"], "tool:market:MSFT")
        self.assertEqual(result["benchmark"], "SPY")
        self.assertEqual(result["beta"], 1.0)
        self.assertEqual(result["correlation"], 1.0)
        self.assertAlmostEqual(result["excess_return_vs_benchmark"], 0.0, places=6)
        self.assertAlmostEqual(result["universe_return_12m"], 0.2, places=6)

    def test_doubled_daily_returns_give_beta_two(self):
        stock = [100.0]
        for earlier, later in zip(self.bench, self.bench[1:]):
            stock.append(stock[-1] * (1 + 2 * (later / earlier - 1)))
        result = rt.market_context("MSFT", None, _closes(stock), self.bench_closes, {})
        self.assertAlmostEqual(result["beta"], 2.0, places=4)
        self.assertAlmostEqual(result["correlation"], 1.0, places=4)
        self.assertAlmostEqual(result["return_12m"], stock[-1] / stock[0] - 1, places=6)
        self.assertAlmostEqual(result["excess_return_vs_benchmark"],
                               (stock[-1] / stock[0] - 1) - (111 / 100 - 1), places=6)
        self.assertIsNone(result["universe_return_12m"])

    def test_without_benchmark_benchmark_fields_are_none(self):
        result = rt.market_context("MSFT", "Information Technology", self.bench_closes, None, {"AAPL": 0.2})
        self.assertIsNone(result["benchmark"])
        self.assertIsNone(result["benchmark_return_12m"])
        self.assertIsNone(result["excess_return_vs_benchmark"])
        self.assertIsNone(result["beta"])
        self.assertIsNone(result["correlation"])
        self.assertAlmostEqual(result["excess_return_vs_universe"], result["return_12m"] - 0.2, places=6)


def _article(article_id, when, headline, summary="", source="CNBC"):
    return {"id": article_id, "datetime": int(when.timestamp()), "headline": headline, "summary": summary,
            "source": source, "url": f"https://example.com/{article_id}"}


class SelectNewsTests(unittest.TestCase):
    def setUp(self):
        self.day = lambda d: datetime(2025, 12, d, 12, tzinfo=timezone.utc)

    def test_fixture_items_are_unrelated_and_dropped(self):
        articles = json.loads((ROOT / "fixtures/v2/finnhub_news_sample.json").read_text())
        self.assertEqual(rt.select_news("MSFT", "Microsoft", {"articles": articles}, CUTOFF), [])

    def test_cutoff_relevance_dedupe_and_order(self):
        payload = {"articles": [
            _article(1, self.day(20), "Microsoft expands AI cloud", "Azure growth."),
            _article(2, self.day(22), "Shares of Microsoft rise", "Nothing else."),
            _article(3, self.day(22), "Shares of Microsoft rise", "Duplicate headline."),
            _article(4, self.day(23), "Stock market update", "MSFT led the gains."),
            _article(5, self.day(24), "Oil prices fall", "Energy stocks drop."),
            _article(6, datetime(2026, 1, 1, 0, 30, tzinfo=timezone.utc), "Microsoft after cutoff", ""),
        ]}
        items = rt.select_news("MSFT", "Microsoft", payload, CUTOFF)
        self.assertEqual([item["id"] for item in items],
                         ["news:MSFT:4", "news:MSFT:2", "news:MSFT:1"])
        self.assertEqual(items[0]["skill"], "news")
        self.assertEqual(items[1]["source"]["published"], "2025-12-22")
        self.assertEqual(items[1]["source"]["publisher"], "CNBC")
        self.assertEqual(items[1]["text"], "Shares of Microsoft rise — Nothing else.")

    def test_ticker_must_be_a_whole_word_and_case_sensitive(self):
        payload = {"articles": [
            _article(1, self.day(20), "msft rallies", "lowercase ticker"),
            _article(2, self.day(21), "Mount AMZNX rises", "not a match"),
        ]}
        self.assertEqual(rt.select_news("MSFT", "Microsoft", payload, CUTOFF), [])

    def test_short_ticker_matches_only_aliases(self):
        payload = {"articles": [
            _article(1, self.day(20), "V-shaped recovery for stocks", "HD shares rose."),
            _article(2, self.day(21), "Visa beats estimates", "Card volumes grew."),
        ]}
        items = rt.select_news("V", "Visa", payload, CUTOFF)
        self.assertEqual([item["id"] for item in items], ["news:V:2"])
        self.assertEqual(rt.select_news("HD", "Home Depot", payload, CUTOFF), [])

    def test_alias_and_name_fallback(self):
        payload = {"articles": [_article(1, self.day(20), "Alphabet unit news", "")]}
        self.assertEqual(len(rt.select_news("GOOGL", "Alphabet", payload, CUTOFF)), 1)
        # Symbol without an alias uses the first name word when it has at least four letters.
        payload = {"articles": [_article(2, self.day(20), "Acme Corp results", "")]}
        self.assertEqual(len(rt.select_news("ZZZZ", "Acme Corp", payload, CUTOFF)), 1)
        payload = {"articles": [_article(3, self.day(20), "Ibm results", "")]}
        self.assertEqual(rt.select_news("ZZZZ", "IBM Corp", payload, CUTOFF), [])

    def test_limit_and_summary_trim(self):
        long_summary = " ".join(f"w{i}" for i in range(100))
        payload = {"articles": [
            _article(i, self.day(1) + timedelta(hours=i), f"Microsoft story {i}", long_summary)
            for i in range(25)
        ]}
        items = rt.select_news("MSFT", "Microsoft", payload, CUTOFF)
        self.assertEqual(len(items), 20)
        self.assertEqual(items[0]["id"], "news:MSFT:24")
        self.assertTrue(items[0]["text"].startswith("Microsoft story 24 — w0 w1"))
        self.assertEqual(len(items[0]["text"].split(" — ", 1)[1].split()), 60)

    def test_no_payload_gives_no_items(self):
        self.assertEqual(rt.select_news("MSFT", "Microsoft", None, CUTOFF), [])


if __name__ == "__main__":
    unittest.main()
