"""Offline tests for v2 fixture data, settings and the in-memory store."""
import json
import unittest
from datetime import datetime, timezone
from decimal import Decimal

from backend.app.agents.analyst import validate_card
from backend.app.contracts.market_data import timestamp
from backend.app.domain.optimizer import PortfolioResult
from backend.app.domain.paper import opening_plan
from backend.app.domain.policy import InvestmentPolicy
from backend.app.llm.fixture import FixtureLLM
from backend.app.v2 import fixture_data, settings
from backend.app.v2.store import BookConflict, MemoryStore


class FixtureDataTests(unittest.TestCase):
    def test_evidence_ids_are_stable_per_symbol(self):
        evidence = fixture_data.evidence()
        self.assertEqual(sorted(evidence), sorted(fixture_data.SYMBOLS))
        for symbol in fixture_data.SYMBOLS:
            self.assertEqual(evidence[symbol][0]["id"], f"doc:{symbol}:1")
            self.assertTrue(evidence[symbol][0]["text"])

    def test_price_statistics_shape_and_observations(self):
        stats = fixture_data.price_statistics()
        size = len(fixture_data.SYMBOLS)
        self.assertEqual(stats["index"], fixture_data.SYMBOLS)
        self.assertEqual(len(stats["covariance"]), size)
        self.assertTrue(all(len(row) == size for row in stats["covariance"]))
        self.assertTrue(all(count >= 2 for count in stats["observation_counts"].values()))
        for symbol in fixture_data.SYMBOLS:
            tools = {tool["skill"]: tool for tool in stats["tools"][symbol]}
            self.assertEqual(set(tools), {"fundamentals", "technicals", "market_context"})
            self.assertEqual(tools["technicals"]["id"], f"tool:technicals:{symbol}")
            self.assertEqual(tools["technicals"]["observation_count"], 3)
            self.assertEqual(tools["market_context"]["id"], f"tool:market:{symbol}")
            self.assertIsNone(tools["market_context"]["benchmark"])

    def test_fundamentals_marks_missing_revenue_as_unavailable(self):
        tools = {tool["skill"]: tool for tool in fixture_data.price_statistics()["tools"]["JPM"]}
        self.assertIsNone(tools["fundamentals"]["revenue_growth"])
        self.assertIn("revenue_latest", tools["fundamentals"]["unavailable"])

    def test_news_and_data_info_are_present(self):
        evidence = fixture_data.evidence()
        self.assertEqual([item["skill"] for item in evidence["MSFT"] if item["id"].startswith("news:")], ["news"])
        info = fixture_data.data_info()
        self.assertIsNone(info["benchmark"])
        self.assertEqual(info["news_counts"], {symbol: 1 for symbol in fixture_data.SYMBOLS})
        self.assertEqual(set(info), {"cutoff", "price_window", "fill_date", "benchmark", "filings", "news_counts",
                                     "availability"})

    def test_fill_matches_opening_plan_format(self):
        fill = fixture_data.fill()
        execution_at = timestamp(fill["execution_at"])
        self.assertGreater(execution_at.date(), fixture_data.as_of().date())
        self.assertEqual(set(fill["quotes"]), set(fixture_data.SYMBOLS))
        for symbol, quote in fill["quotes"].items():
            self.assertEqual(quote["at"], execution_at.isoformat())
            self.assertTrue(quote["source_id"])
        policy = InvestmentPolicy(1, "fixture-check-policy", fixture_data.as_of(), tuple(fixture_data.SYMBOLS),
                                  Decimal("100000"), "USD", "minimum_variance", Decimal("0"), Decimal("0.5"),
                                  Decimal("0"), Decimal("0.1"), "manual")
        portfolio = PortfolioResult("success", {s: Decimal("0.3") for s in fixture_data.SYMBOLS}, Decimal("0.1"), 0.0, {})
        plan = opening_plan(policy, portfolio, execution_at=execution_at, quotes=fill["quotes"],
                            fee_bps=fill["fee_bps"], corporate_actions=fill["corporate_actions"])
        self.assertIn("balances", plan)

    def test_default_responder_analyst_output_passes_card_validation(self):
        evidence = fixture_data.evidence()
        stats = fixture_data.price_statistics()
        for symbol in fixture_data.SYMBOLS:
            llm = FixtureLLM(fixture_data.default_responder)
            tools = stats["tools"][symbol]
            payload = {"company": symbol, "name": symbol, "evidence": evidence[symbol], "tools": tools}
            result = llm.generate_json(role="analyst", system="", user=json.dumps(payload, sort_keys=True),
                                       schema={}, max_output_tokens=1200)
            allowed = {item["id"] for item in evidence[symbol] + tools}
            card = validate_card(result.data, symbol, allowed)
            self.assertEqual(card["company"], symbol)

    def test_default_responder_rationale_has_no_digits(self):
        payload = {"weights": {s: "0.3" for s in fixture_data.SYMBOLS},
                   "research": {s: {"stance": fixture_data.STANCES[s]} for s in fixture_data.SYMBOLS}}
        output = fixture_data.default_responder("rationale", "", json.dumps(payload))
        self.assertEqual({h["symbol"] for h in output["holdings"]}, set(fixture_data.SYMBOLS))
        text = output["summary"] + " ".join(h["reason"] for h in output["holdings"])
        self.assertFalse(any(ch.isdigit() for ch in text))

    def test_default_responder_rejects_unknown_role(self):
        with self.assertRaises(ValueError):
            fixture_data.default_responder("unknown", "", "{}")


class SettingsTests(unittest.TestCase):
    def test_model_config_reads_v2_table(self):
        config = settings.model_config()
        self.assertEqual(set(config), {"provider", "model"})
        self.assertIn(config["provider"], ("fixture", "litellm"))

    def test_make_llm_fixture_provider_is_offline(self):
        llm = settings.make_llm() if settings.model_config()["provider"] == "fixture" else None
        if llm is not None:
            self.assertEqual(llm.provider, "fixture")


class MemoryStoreTests(unittest.TestCase):
    def setUp(self):
        self.store = MemoryStore()
        self.store.create_run("run-a", "moderate", "user-a")
        self.plan = {"balances": {"cash": "1000"}, "fractions": "100000/3"}

    def test_same_proposal_is_idempotent(self):
        first = self.store.open_book("run-a", "prop-1", self.plan)
        second = self.store.open_book("run-a", "prop-1", {"balances": {"cash": "999"}})
        self.assertEqual(first, second)
        self.assertEqual(self.store.get_book("run-a")["plan"], self.plan)

    def test_different_proposal_for_same_run_conflicts(self):
        self.store.open_book("run-a", "prop-1", self.plan)
        with self.assertRaises(BookConflict):
            self.store.open_book("run-a", "prop-2", self.plan)

    def test_proposal_reused_by_another_run_conflicts(self):
        self.store.create_run("run-b", "moderate", "user-a")
        self.store.open_book("run-a", "prop-1", self.plan)
        with self.assertRaises(BookConflict):
            self.store.open_book("run-b", "prop-1", self.plan)

    def test_run_status_round_trip(self):
        self.store.set_status("run-a", "completed")
        run = self.store.get_run("run-a")
        self.assertEqual((run["run_id"], run["profile"], run["status"]), ("run-a", "moderate", "completed"))
        self.assertIsNone(self.store.get_run("missing"))


if __name__ == "__main__":
    unittest.main()
