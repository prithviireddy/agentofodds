"""Offline tests for the v2 agents. Every model call goes through FixtureLLM."""
import json
import unittest
from datetime import datetime, timezone
from decimal import Decimal

from backend.app.agents import analyst, critic, eligibility, portfolio, report
from backend.app.agents.errors import AgentError
from backend.app.agents.profiles import policy_for, policy_from_dict, policy_to_dict
from backend.app.llm.fixture import FixtureLLM
from backend.app.llm.port import LLMResult

AS_OF = datetime(2026, 1, 2, 21, 0, tzinfo=timezone.utc)
INDEX = ["MSFT", "JPM", "JNJ"]
COVARIANCE = [[0.04, 0.0, 0.0], [0.0, 0.09, 0.0], [0.0, 0.0, 0.01]]


def card(symbol, stance="BUY", status="success"):
    return {
        "company": symbol,
        "status": status,
        "stance": stance,
        "confidence": "medium",
        "findings": [{"skill": "fundamentals", "text": "Synthetic passage.", "citations": [f"doc:{symbol}:1"]}],
        "risks": ["Synthetic risk."],
        "limitations": ["Synthetic data."],
    }


def evidence_for(symbol):
    return [{"id": f"doc:{symbol}:1", "text": "Synthetic passage."}]


def tools_for(symbol):
    return [{"id": f"tool:prices:{symbol}", "observation_count": 10}]


def allocation_for(profile="moderate", symbols=None):
    symbols = INDEX if symbols is None else symbols
    return portfolio.allocate(profile, symbols, AS_OF, COVARIANCE, INDEX)


def fake_rationale(weights):
    return {
        "summary": "Allocation follows the optimiser.",
        "holdings": [
            {"symbol": s, "recommendation": "BUY", "reason": "Research supports this holding."} for s in weights
        ],
    }


class ProfilesTest(unittest.TestCase):
    def test_each_profile_is_valid_with_three_symbols(self):
        for profile in ("conservative", "moderate", "aggressive"):
            with self.subTest(profile=profile):
                policy = policy_for(profile, INDEX, AS_OF)
                self.assertEqual(policy.symbols, tuple(INDEX))
                self.assertEqual(policy.currency, "USD")

    def test_moderate_with_one_symbol_is_infeasible(self):
        with self.assertRaises(AgentError) as ctx:
            policy_for("moderate", ["MSFT"], AS_OF)
        self.assertEqual(ctx.exception.status, "policy_infeasible")
        self.assertIn("moderate", str(ctx.exception))

    def test_unknown_profile_and_empty_symbols_are_infeasible(self):
        with self.assertRaises(AgentError) as ctx:
            policy_for("reckless", INDEX, AS_OF)
        self.assertEqual(ctx.exception.status, "policy_infeasible")
        with self.assertRaises(AgentError):
            policy_for("moderate", [], AS_OF)

    def test_policy_dict_round_trips(self):
        policy = policy_for("conservative", INDEX, AS_OF)
        data = policy_to_dict(policy)
        self.assertEqual(data["max_asset_weight"], "0.30")
        self.assertEqual(data["as_of"], AS_OF.isoformat())
        self.assertEqual(policy_from_dict(data), policy)
        self.assertEqual(json.loads(json.dumps(data)), data)


class AnalystTest(unittest.TestCase):
    def run_with(self, output, symbol="MSFT", evidence=None, tools=None):
        llm = FixtureLLM(lambda role, system, user: output)
        return analyst.run_analyst(
            llm, symbol, "Microsoft", evidence or evidence_for(symbol), tools or tools_for(symbol)
        ), llm

    def test_valid_card_passes_and_is_normalised(self):
        result, llm = self.run_with(card("MSFT"))
        self.assertEqual(result["company"], "MSFT")
        self.assertEqual(result["stance"], "BUY")
        self.assertEqual(llm.calls, ["analyst"])

    def test_citation_outside_supplied_ids_is_rejected(self):
        bad = card("MSFT")
        bad["findings"][0]["citations"] = ["doc:MSFT:99"]
        with self.assertRaises(AgentError) as ctx:
            self.run_with(bad)
        self.assertEqual(ctx.exception.status, "invalid_research")

    def test_wrong_company_is_rejected(self):
        with self.assertRaises(AgentError) as ctx:
            self.run_with(card("JPM"), symbol="MSFT")
        self.assertEqual(ctx.exception.status, "invalid_research")

    def test_extra_field_is_rejected(self):
        bad = card("MSFT")
        bad["target_price"] = "100"
        with self.assertRaises(AgentError):
            self.run_with(bad)

    def test_company_ticker_is_normalised(self):
        output = card("JNJ")
        output["company"] = " jnj "
        result, _ = self.run_with(output, symbol="JNJ", evidence=evidence_for("JNJ"), tools=tools_for("JNJ"))
        self.assertEqual(result["company"], "JNJ")

    def test_company_name_instead_of_ticker_is_rejected(self):
        bad = card("JNJ")
        bad["company"] = "Johnson & Johnson"
        with self.assertRaises(AgentError) as ctx:
            self.run_with(bad, symbol="JNJ", evidence=evidence_for("JNJ"), tools=tools_for("JNJ"))
        self.assertEqual(ctx.exception.status, "invalid_research")

    def test_schema_sent_to_model_pins_company_to_ticker(self):
        class CapturingLLM:
            def __init__(self, output):
                self.output = output
                self.schemas = []
                self.users = []

            def generate_json(self, *, role, system, user, schema, max_output_tokens):
                self.schemas.append(schema)
                self.users.append(user)
                return LLMResult(data=self.output, provider="fixture", model="fixture", usage={})

        llm = CapturingLLM(card("MSFT"))
        analyst.run_analyst(llm, "MSFT", "Microsoft", evidence_for("MSFT"), tools_for("MSFT"))
        self.assertEqual(llm.schemas[0]["properties"]["company"]["const"], "MSFT")
        self.assertEqual(json.loads(llm.users[0])["required_company_value"], "MSFT")
        # The module-level schema must not be mutated by the per-call copy.
        self.assertNotIn("const", analyst.ANALYST_SCHEMA["properties"]["company"])

    def test_no_evidence_or_tools_gives_insufficient_card_without_model_call(self):
        llm = FixtureLLM(lambda role, system, user: self.fail("model must not be called"))
        result = analyst.run_analyst(llm, "MSFT", "Microsoft", [], [])
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertEqual(result["stance"], "AVOID")
        self.assertEqual(result["findings"], [])
        self.assertEqual(llm.calls, [])


class EligibilityTest(unittest.TestCase):
    def test_avoid_is_excluded_with_reason(self):
        cards = {"MSFT": card("MSFT"), "JPM": card("JPM", stance="AVOID"), "JNJ": card("JNJ")}
        counts = {"MSFT": 10, "JPM": 10, "JNJ": 10}
        result = eligibility.check(cards, counts, INDEX)
        self.assertEqual(result["eligible"], ["MSFT", "JNJ"])
        self.assertEqual(result["excluded"], {"JPM": ["stance_avoid"]})

    def test_too_few_returns_and_missing_card_are_excluded(self):
        cards = {"MSFT": card("MSFT"), "JPM": card("JPM", status="insufficient_evidence")}
        counts = {"MSFT": 1, "JPM": 10}
        result = eligibility.check(cards, counts, INDEX)
        self.assertEqual(result["eligible"], [])
        self.assertEqual(result["excluded"]["MSFT"], ["too_few_returns"])
        self.assertEqual(result["excluded"]["JPM"], ["research_not_successful"])
        self.assertEqual(result["excluded"]["JNJ"], ["research_not_successful", "too_few_returns"])


class PortfolioTest(unittest.TestCase):
    def test_allocation_reconciles_and_respects_bounds(self):
        allocation = allocation_for("moderate")
        weights = {s: Decimal(w) for s, w in allocation["weights"].items()}
        cash = Decimal(allocation["cash_weight"])
        self.assertLessEqual(abs(sum(weights.values()) + cash - 1), Decimal("0.000000001"))
        for weight in weights.values():
            self.assertTrue(Decimal("0") <= weight <= Decimal("0.40"))
        self.assertTrue(Decimal("0.10") <= cash <= Decimal("0.20"))
        self.assertEqual(set(allocation["amounts"]), set(INDEX))
        self.assertGreater(allocation["volatility"], 0)

    def test_allocation_uses_only_eligible_subset(self):
        allocation = allocation_for("aggressive", ["JPM", "JNJ"])
        self.assertEqual(list(allocation["weights"]), ["JPM", "JNJ"])

    def test_no_eligible_symbols_is_no_candidates(self):
        with self.assertRaises(AgentError) as ctx:
            allocation_for("moderate", [])
        self.assertEqual(ctx.exception.status, "no_candidates")

    def test_portfolio_result_rebuilds_decimal_weights(self):
        result = portfolio.portfolio_result(allocation_for())
        self.assertEqual(result.status, "success")
        self.assertIsInstance(result.weights["MSFT"], Decimal)
        self.assertIsInstance(result.cash_weight, Decimal)

    def test_rationale_with_digit_is_rejected(self):
        allocation = allocation_for()
        cards = {s: card(s) for s in INDEX}
        output = fake_rationale(allocation["weights"])
        output["holdings"][0]["reason"] = "Holds 40 percent."
        llm = FixtureLLM(lambda role, system, user: output)
        with self.assertRaises(AgentError) as ctx:
            portfolio.write_rationale(llm, allocation, cards)
        self.assertEqual(ctx.exception.status, "invalid_rationale")

    def test_rationale_with_wrong_symbol_set_is_rejected(self):
        allocation = allocation_for()
        cards = {s: card(s) for s in INDEX}
        output = fake_rationale(allocation["weights"])
        output["holdings"][0]["symbol"] = "IBM"
        llm = FixtureLLM(lambda role, system, user: output)
        with self.assertRaises(AgentError) as ctx:
            portfolio.write_rationale(llm, allocation, cards)
        self.assertEqual(ctx.exception.status, "invalid_rationale")

    def test_lowercase_holding_symbol_is_normalised(self):
        allocation = allocation_for()
        cards = {s: card(s) for s in INDEX}
        output = fake_rationale(allocation["weights"])
        output["holdings"][0]["symbol"] = output["holdings"][0]["symbol"].lower()
        llm = FixtureLLM(lambda role, system, user: output)
        result = portfolio.write_rationale(llm, allocation, cards)
        self.assertEqual([h["symbol"] for h in result["holdings"]], INDEX)

    def test_valid_rationale_is_returned_in_weight_order(self):
        allocation = allocation_for()
        cards = {s: card(s) for s in INDEX}
        output = fake_rationale(allocation["weights"])
        output["holdings"].reverse()
        llm = FixtureLLM(lambda role, system, user: output)
        result = portfolio.write_rationale(llm, allocation, cards)
        self.assertEqual([h["symbol"] for h in result["holdings"]], INDEX)
        self.assertEqual(llm.calls, ["rationale"])


class CriticTest(unittest.TestCase):
    def setUp(self):
        self.allocation = allocation_for()
        self.cards = {s: card(s) for s in INDEX}
        self.evidence = {s: evidence_for(s) for s in INDEX}
        self.tools = {s: tools_for(s) for s in INDEX}
        self.rationale = fake_rationale(self.allocation["weights"])

    def review_with(self, output, revision_used=False):
        llm = FixtureLLM(lambda role, system, user: output)
        result = critic.review(llm, self.cards, self.evidence, self.tools, self.allocation, self.rationale,
                               revision_used)
        return result, llm

    def test_constraint_violation_rejects_without_model_call(self):
        self.allocation["weights"]["MSFT"] = "0.9"
        llm = FixtureLLM(lambda role, system, user: self.fail("model must not be called"))
        result = critic.review(llm, self.cards, self.evidence, self.tools, self.allocation, self.rationale, False)
        self.assertEqual(result["decision"], "REJECT")
        self.assertEqual(result["source"], "code")
        self.assertIn("Constraint check failed", result["feedback"])
        self.assertEqual(llm.calls, [])

    def test_approve_from_model(self):
        result, llm = self.review_with({"decision": "APPROVE", "target": None, "feedback": ""})
        self.assertEqual(result["decision"], "APPROVE")
        self.assertEqual(result["source"], "model")
        self.assertEqual(llm.calls, ["critic"])

    def test_revise_on_second_round_becomes_reject(self):
        output = {"decision": "REVISE", "target": "portfolio", "feedback": "Tighten the rationale."}
        result, _ = self.review_with(output, revision_used=True)
        self.assertEqual(result["decision"], "REJECT")
        self.assertTrue(result["feedback"].startswith("A second revision is not allowed"))
        self.assertLessEqual(len(result["feedback"]), 400)

    def test_revise_on_first_round_is_kept(self):
        output = {"decision": "REVISE", "target": "research:JPM", "feedback": "Check the JPM citation."}
        result, _ = self.review_with(output)
        self.assertEqual(result["decision"], "REVISE")
        self.assertEqual(result["target"], "research:JPM")

    def test_invalid_targets_are_rejected(self):
        bad_outputs = [
            {"decision": "REVISE", "target": "research:IBM", "feedback": "x"},
            {"decision": "REVISE", "target": "everything", "feedback": "x"},
            {"decision": "APPROVE", "target": "portfolio", "feedback": ""},
            {"decision": "REVISE", "target": None, "feedback": "x"},
        ]
        for output in bad_outputs:
            with self.subTest(output=output):
                with self.assertRaises(AgentError) as ctx:
                    self.review_with(output)
                self.assertEqual(ctx.exception.status, "invalid_review")

    def test_lowercase_research_target_is_normalised(self):
        output = {"decision": "REVISE", "target": "research:msft", "feedback": "Check the MSFT citation."}
        result, _ = self.review_with(output)
        self.assertEqual(result["decision"], "REVISE")
        self.assertEqual(result["target"], "research:MSFT")

    def test_unknown_field_is_rejected(self):
        with self.assertRaises(AgentError):
            self.review_with({"decision": "APPROVE", "target": None, "feedback": "", "score": 1})


class ReportTest(unittest.TestCase):
    def test_report_is_built_from_state(self):
        allocation = allocation_for()
        rationale = fake_rationale(allocation["weights"])
        state = {
            "profile": "moderate",
            "as_of": AS_OF.isoformat(),
            "symbols": INDEX,
            "cards": {s: card(s) for s in INDEX},
            "eligibility": {"eligible": INDEX, "excluded": {}},
            "allocation": allocation,
            "rationale": rationale,
            "critic": {"decision": "APPROVE", "target": None, "feedback": "", "source": "model"},
            "proposal_id": "abc",
            "book": {
                "proposal_id": "abc",
                "plan": {"execution_at": "2026-01-05T21:00:00+00:00",
                         "balances": {"cash": "20000", "holdings": {"MSFT": {"quantity": "10", "cost": "5000"}}}},
            },
        }
        report_data = report.build_report(state)
        self.assertEqual(report_data["title"], report.TITLE)
        self.assertEqual([row["symbol"] for row in report_data["research"]], INDEX)
        self.assertEqual(report_data["allocation"][0]["amount"], allocation["amounts"]["MSFT"])
        self.assertEqual(report_data["cash"]["amount"], allocation["cash_amount"])
        self.assertEqual(report_data["critic"]["decision"], "APPROVE")
        self.assertEqual(report_data["book"]["cash"], "20000")
        self.assertEqual(report_data["book"]["holdings"]["MSFT"]["quantity"], "10")
        for value in (report_data["book"]["cash_display"],
                      report_data["book"]["holdings"]["MSFT"]["quantity_display"],
                      report_data["book"]["holdings"]["MSFT"]["cost_display"]):
            self.assertRegex(value, r"^-?\d+\.\d+$")

    def test_report_without_book_is_none(self):
        allocation = allocation_for()
        state = {
            "profile": "moderate", "as_of": AS_OF.isoformat(), "symbols": INDEX,
            "cards": {s: card(s) for s in INDEX},
            "eligibility": {"eligible": INDEX, "excluded": {}},
            "allocation": allocation,
            "rationale": fake_rationale(allocation["weights"]),
            "critic": {"decision": "APPROVE", "target": None, "feedback": ""},
            "book": None,
        }
        self.assertIsNone(report.build_report(state)["book"])


if __name__ == "__main__":
    unittest.main()
