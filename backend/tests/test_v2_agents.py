"""Offline tests for the v2 agents. Every model call goes through FixtureLLM."""
import json
import unittest
from datetime import datetime, timezone
from decimal import Decimal

from backend.app.agents import analyst, critic, eligibility, portfolio, report
from backend.app.agents.errors import AgentError
from backend.app.agents.text import first, trim
from backend.app.agents.profiles import policy_for, policy_from_dict, policy_to_dict
from backend.app.llm.fixture import FixtureLLM
from backend.app.llm.port import LLMResult
from backend.app.v2 import universe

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


def passing_checks():
    return [{"name": name, "result": "pass", "note": "Synthetic check."} for name in critic.CHECK_NAMES]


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

    def test_nine_findings_are_trimmed_to_the_first_eight(self):
        long = card("MSFT")
        long["findings"] = [dict(long["findings"][0], text=f"Finding {i}.") for i in range(9)]
        result, _ = self.run_with(long)
        self.assertEqual(len(result["findings"]), 8)
        self.assertEqual([f["text"] for f in result["findings"]], [f"Finding {i}." for i in range(8)])

    def test_eight_findings_are_all_kept(self):
        full = card("MSFT")
        full["findings"] = [dict(full["findings"][0], text=f"Finding {i}.") for i in range(8)]
        result, _ = self.run_with(full)
        self.assertEqual(len(result["findings"]), 8)

    def test_over_long_finding_text_is_trimmed_at_a_word_boundary(self):
        long = card("MSFT")
        long["findings"][0]["text"] = "Revenue grew steadily. " * 60
        result, _ = self.run_with(long)
        text = result["findings"][0]["text"]
        self.assertLessEqual(len(text), 600)
        self.assertTrue(text.endswith("…"))
        self.assertTrue(text[:-1].endswith("steadily."))

    def test_over_long_risks_and_limitations_are_trimmed(self):
        long = card("MSFT")
        long["risks"] = ["Margin pressure from competition " * 20] * 7
        long["limitations"] = ["Short history. " * 40] * 6
        result, _ = self.run_with(long)
        self.assertEqual(len(result["risks"]), 5)
        self.assertEqual(len(result["limitations"]), 5)
        for text in result["risks"] + result["limitations"]:
            self.assertLessEqual(len(text), 300)
            self.assertTrue(text.endswith("…"))

    def test_success_with_no_findings_is_still_rejected(self):
        bad = card("MSFT")
        bad["findings"] = []
        with self.assertRaises(AgentError) as ctx:
            self.run_with(bad)
        self.assertEqual(ctx.exception.status, "invalid_research")

    def test_trim_helpers(self):
        self.assertEqual(trim("short", 10), "short")
        self.assertEqual(trim("alpha beta gamma", 12), "alpha beta…")
        self.assertEqual(len(trim("x" * 50, 10)), 10)
        self.assertEqual(first([1, 2, 3, 4], 2), [1, 2])

    def test_system_prompt_states_the_output_limits(self):
        prompt = analyst.SYSTEM_PROMPT
        self.assertIn("1 to 8 findings", prompt)
        self.assertIn("600 characters", prompt)
        self.assertIn("at most 5 risks", prompt)
        self.assertIn("at most 5 limitations", prompt)
        self.assertIn("Write one finding per skill when its data is supplied", prompt)
        self.assertEqual(analyst.ANALYST_SCHEMA["properties"]["findings"]["maxItems"], 8)

    def test_skill_of_maps_citation_prefixes(self):
        self.assertEqual(analyst.skill_of("news:MSFT:136789"), "news")
        self.assertEqual(analyst.skill_of("tool:fundamentals:MSFT"), "fundamentals")
        self.assertEqual(analyst.skill_of("tool:technicals:MSFT"), "technicals")
        self.assertEqual(analyst.skill_of("tool:market:MSFT"), "market_context")
        self.assertIsNone(analyst.skill_of("sec:MSFT:10-K:2025:12"))
        self.assertIsNone(analyst.skill_of("tool:prices:MSFT"))

    def test_invalid_card_then_valid_card_succeeds_with_two_calls(self):
        bad = card("MSFT")
        bad["findings"][0]["citations"] = ["doc:MSFT:99"]
        good = card("MSFT")
        users = []

        def responder(role, system, user):
            users.append(json.loads(user))
            return bad if len(users) == 1 else good

        llm = FixtureLLM(responder)
        result = analyst.run_analyst(llm, "MSFT", "Microsoft", evidence_for("MSFT"), tools_for("MSFT"))
        self.assertEqual(result["stance"], "BUY")
        self.assertEqual(llm.calls, ["analyst", "analyst"])
        self.assertNotIn("previous_error", users[0])
        self.assertIn("doc:MSFT:99", users[1]["previous_error"])

    def test_no_evidence_or_tools_gives_insufficient_card_without_model_call(self):
        llm = FixtureLLM(lambda role, system, user: self.fail("model must not be called"))
        result = analyst.run_analyst(llm, "MSFT", "Microsoft", [], [])
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertEqual(result["stance"], "AVOID")
        self.assertEqual(result["findings"], [])
        self.assertEqual(llm.calls, [])


def news_item(symbol="MSFT"):
    return {"id": f"news:{symbol}:1", "skill": "news", "text": "Headline. Summary.",
            "source": {"kind": "news", "publisher": "CNBC", "published": "2025-12-30",
                       "headline": "Headline", "url": "https://example.com/1"}}


def fundamentals_item(symbol="MSFT", has_data=True):
    metrics = {"revenue_latest": 281724000000.0, "revenue_growth": 0.15} if has_data else {
        "revenue_latest": None, "revenue_growth": None}
    return {"id": f"tool:fundamentals:{symbol}", "skill": "fundamentals", "latest_period_end": "2025-06-30",
            "prior_period_end": "2024-06-30", "filed": "2025-07-30", **metrics,
            "unavailable": [] if has_data else ["revenue_latest", "revenue_growth"]}


def technicals_item(symbol="MSFT"):
    return {"id": f"tool:technicals:{symbol}", "skill": "technicals", "observation_count": 260, "last_close": 400.0}


def market_item(symbol="MSFT"):
    return {"id": f"tool:market:{symbol}", "skill": "market_context", "sector": "Technology", "beta": 1.1}


class CoverageRuleTest(unittest.TestCase):
    """A skill that had data but no finding is a limitation, never a failed card."""

    def run_card(self, output, evidence, tools):
        llm = FixtureLLM(lambda role, system, user: output)
        return analyst.run_analyst(llm, "MSFT", "Microsoft", evidence, tools)

    def card_with_skills(self, skills, limitations=None):
        citation = {"fundamentals": "doc:MSFT:1", "news": "news:MSFT:1",
                    "technicals": "tool:technicals:MSFT", "market_context": "tool:market:MSFT"}
        output = card("MSFT")
        output["findings"] = [
            {"skill": skill, "text": "Synthetic finding.", "citations": [citation[skill]]} for skill in skills
        ]
        if limitations is not None:
            output["limitations"] = limitations
        return output

    def test_unused_skills_with_data_are_listed_and_card_still_succeeds(self):
        output = self.card_with_skills(["fundamentals"])
        result = self.run_card(output, evidence_for("MSFT") + [news_item()],
                               [fundamentals_item(), technicals_item()])
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["limitations"], ["news skill not used", "technicals skill not used", "Synthetic data."])

    def test_skill_without_data_is_not_listed(self):
        output = self.card_with_skills(["technicals"])
        result = self.run_card(output, evidence_for("MSFT"), [fundamentals_item(has_data=False), technicals_item()])
        self.assertEqual(result["limitations"], ["Synthetic data."])

    def test_coverage_limitations_come_first_and_total_is_capped_at_five(self):
        output = self.card_with_skills(["fundamentals"], limitations=[f"Model limitation {i}." for i in range(5)])
        result = self.run_card(output, evidence_for("MSFT") + [news_item()],
                               [fundamentals_item(), technicals_item(), market_item()])
        self.assertEqual(result["limitations"], [
            "news skill not used", "technicals skill not used", "market_context skill not used",
            "Model limitation 0.", "Model limitation 1.",
        ])

    def test_no_coverage_limitation_when_every_available_skill_is_used(self):
        output = self.card_with_skills(["fundamentals", "news", "technicals", "market_context"])
        result = self.run_card(output, evidence_for("MSFT") + [news_item()],
                               [fundamentals_item(), technicals_item(), market_item()])
        self.assertEqual(result["limitations"], ["Synthetic data."])

    def test_fundamentals_tool_with_only_none_metrics_is_not_available(self):
        output = self.card_with_skills(["technicals"])
        result = self.run_card(output, evidence_for("MSFT"), [fundamentals_item(has_data=False), technicals_item()])
        self.assertNotIn("fundamentals skill not used", result["limitations"])


class EligibilityTest(unittest.TestCase):
    def test_avoid_is_excluded_with_reason(self):
        cards = {"MSFT": card("MSFT"), "JPM": card("JPM", stance="AVOID"), "JNJ": card("JNJ")}
        counts = {"MSFT": 10, "JPM": 10, "JNJ": 10}
        result = eligibility.check(cards, counts, INDEX)
        self.assertEqual(result["eligible"], ["MSFT", "JNJ"])
        self.assertEqual(result["excluded"], {"JPM": ["stance_avoid"]})

    def test_failed_research_is_excluded_as_research_failed(self):
        failed = {"company": "JPM", "status": "failed", "stance": "AVOID", "confidence": "low", "findings": [],
                  "risks": [], "limitations": ["Research failed: invalid_research"],
                  "error": {"status": "invalid_research", "message": "too many findings for JPM"}}
        cards = {"MSFT": card("MSFT"), "JPM": failed, "JNJ": card("JNJ")}
        result = eligibility.check(cards, {"MSFT": 10, "JPM": 10, "JNJ": 10}, INDEX)
        self.assertEqual(result["eligible"], ["MSFT", "JNJ"])
        self.assertEqual(result["excluded"], {"JPM": ["research_failed"]})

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

    def test_over_long_rationale_text_is_trimmed(self):
        allocation = allocation_for()
        cards = {s: card(s) for s in INDEX}
        output = fake_rationale(allocation["weights"])
        output["summary"] = "The optimiser balanced risk across holdings. " * 30
        output["holdings"][0]["reason"] = "Research supports this holding well. " * 20
        llm = FixtureLLM(lambda role, system, user: output)
        result = portfolio.write_rationale(llm, allocation, cards)
        self.assertLessEqual(len(result["summary"]), 800)
        self.assertTrue(result["summary"].endswith("…"))
        reason = result["holdings"][0]["reason"]
        self.assertLessEqual(len(reason), 300)
        self.assertTrue(reason.endswith("…"))
        self.assertEqual(llm.calls, ["rationale"])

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


class ZeroWeightRationaleTest(unittest.TestCase):
    """Eligible symbols the optimiser gives weight 0 are not held and need no rationale entry."""

    def zero_weight_allocation(self):
        allocation = allocation_for("moderate")
        allocation["weights"]["JNJ"] = "0"
        allocation["amounts"]["JNJ"] = "0"
        return allocation

    def test_zero_weight_symbol_omitted_by_model_is_accepted(self):
        allocation = self.zero_weight_allocation()
        cards = {s: card(s) for s in INDEX}
        output = fake_rationale(["MSFT", "JPM"])
        llm = FixtureLLM(lambda role, system, user: output)
        result = portfolio.write_rationale(llm, allocation, cards)
        self.assertEqual([h["symbol"] for h in result["holdings"]], ["MSFT", "JPM"])
        self.assertEqual(llm.calls, ["rationale"])

    def test_model_payload_contains_only_held_symbols(self):
        allocation = self.zero_weight_allocation()
        cards = {s: card(s) for s in INDEX}
        users = []

        def responder(role, system, user):
            users.append(json.loads(user))
            return fake_rationale(["MSFT", "JPM"])

        portfolio.write_rationale(FixtureLLM(responder), allocation, cards)
        payload = users[0]
        self.assertEqual(set(payload["weights"]), {"MSFT", "JPM"})
        self.assertEqual(set(payload["research"]), {"MSFT", "JPM"})
        self.assertEqual(payload["cash_weight"], allocation["cash_weight"])
        self.assertNotIn("previous_error", payload)

    def test_listing_zero_weight_symbol_is_rejected(self):
        allocation = self.zero_weight_allocation()
        cards = {s: card(s) for s in INDEX}
        llm = FixtureLLM(lambda role, system, user: fake_rationale(INDEX))
        with self.assertRaises(AgentError) as ctx:
            portfolio.write_rationale(llm, allocation, cards)
        self.assertEqual(ctx.exception.status, "invalid_rationale")
        self.assertEqual(llm.calls, ["rationale", "rationale"])


class ResearchRecommendationTest(unittest.TestCase):
    """The holding recommendation is fixed by the research stance, not by the model."""

    def setUp(self):
        self.allocation = allocation_for()
        self.cards = {"MSFT": card("MSFT"), "JPM": card("JPM", stance="HOLD"), "JNJ": card("JNJ")}

    def test_model_buy_for_hold_card_becomes_hold_without_exception(self):
        output = fake_rationale(self.allocation["weights"])  # model says BUY for every holding
        llm = FixtureLLM(lambda role, system, user: output)
        result = portfolio.write_rationale(llm, self.allocation, self.cards)
        by_symbol = {h["symbol"]: h for h in result["holdings"]}
        self.assertEqual(by_symbol["JPM"]["recommendation"], "HOLD")
        self.assertEqual(by_symbol["MSFT"]["recommendation"], "BUY")
        self.assertEqual(by_symbol["JNJ"]["recommendation"], "BUY")
        for holding in result["holdings"]:
            self.assertEqual(holding["recommendation_source"], "research_card")
        self.assertEqual(by_symbol["JPM"]["reason"], "Research supports this holding.")
        self.assertEqual(llm.calls, ["rationale"])

    def test_payload_contains_required_recommendation_per_held_symbol(self):
        users = []

        def responder(role, system, user):
            users.append(json.loads(user))
            return fake_rationale(self.allocation["weights"])

        portfolio.write_rationale(FixtureLLM(responder), self.allocation, self.cards)
        research = users[0]["research"]
        self.assertEqual(research["JPM"]["required_recommendation"], "HOLD")
        self.assertEqual(research["MSFT"]["required_recommendation"], "BUY")
        self.assertEqual(research["JNJ"]["required_recommendation"], "BUY")

    def test_system_prompt_fixes_recommendation_to_research_stance(self):
        self.assertIn("recommendation must equal its research card stance", portfolio.RATIONALE_SYSTEM)


class RationaleRetryTest(unittest.TestCase):
    def test_invalid_first_reply_then_valid_second_reply_succeeds_with_two_calls(self):
        allocation = allocation_for()
        cards = {s: card(s) for s in INDEX}
        bad = fake_rationale(allocation["weights"])
        bad["holdings"][0]["reason"] = "Holds 40 percent."
        good = fake_rationale(allocation["weights"])
        users = []

        def responder(role, system, user):
            users.append(json.loads(user))
            return bad if len(users) == 1 else good

        llm = FixtureLLM(responder)
        result = portfolio.write_rationale(llm, allocation, cards)
        self.assertEqual([h["symbol"] for h in result["holdings"]], INDEX)
        self.assertEqual(llm.calls, ["rationale", "rationale"])
        self.assertNotIn("previous_error", users[0])
        self.assertIn("must not contain digits", users[1]["previous_error"])

    def test_both_replies_invalid_raises_invalid_rationale(self):
        allocation = allocation_for()
        cards = {s: card(s) for s in INDEX}
        bad = fake_rationale(allocation["weights"])
        bad["holdings"][0]["reason"] = "Holds 40 percent."
        llm = FixtureLLM(lambda role, system, user: bad)
        with self.assertRaises(AgentError) as ctx:
            portfolio.write_rationale(llm, allocation, cards)
        self.assertEqual(ctx.exception.status, "invalid_rationale")
        self.assertEqual(llm.calls, ["rationale", "rationale"])


class CriticTest(unittest.TestCase):
    def setUp(self):
        self.allocation = allocation_for()
        self.cards = {s: card(s) for s in INDEX}
        self.evidence = {s: evidence_for(s) for s in INDEX}
        self.tools = {s: tools_for(s) for s in INDEX}
        self.rationale = fake_rationale(self.allocation["weights"])

    def review_with(self, output, revision_used=False):
        # Fake outputs get a passing checklist unless the test supplies its own.
        output = {"checks": passing_checks(), **output}
        llm = FixtureLLM(lambda role, system, user: output)
        result = critic.review(llm, self.cards, self.evidence, self.tools, self.allocation, self.rationale,
                               revision_used)
        return result, llm

    def review_raw(self, output):
        llm = FixtureLLM(lambda role, system, user: output)
        return critic.review(llm, self.cards, self.evidence, self.tools, self.allocation, self.rationale, False), llm

    def test_approve_returns_five_checks_in_order_plus_python_constraints_check(self):
        result, _ = self.review_with({"decision": "APPROVE", "target": None, "feedback": "", "notes": []})
        names = [check["name"] for check in result["checks"]]
        self.assertEqual(names, list(critic.CHECK_NAMES) + ["constraints"])
        self.assertEqual(result["checks"][-1]["result"], "pass")
        self.assertEqual(result["checks"][-1]["note"], "Weights, cash and limits checked in Python.")

    def test_concern_check_does_not_force_revise(self):
        checks = passing_checks()
        checks[3] = {"name": "risk_disclosure", "result": "concern", "note": "Risk wording is vague."}
        result, _ = self.review_with({"decision": "APPROVE", "target": None, "feedback": "", "notes": [],
                                      "checks": checks})
        self.assertEqual(result["decision"], "APPROVE")
        self.assertEqual(result["checks"][3]["result"], "concern")

    def test_missing_check_name_is_invalid_then_retry_then_error(self):
        checks = passing_checks()[:4]  # portfolio_fit missing
        output = {"decision": "APPROVE", "target": None, "feedback": "", "notes": [], "checks": checks}
        llm = FixtureLLM(lambda role, system, user: output)
        with self.assertRaises(AgentError) as ctx:
            critic.review(llm, self.cards, self.evidence, self.tools, self.allocation, self.rationale, False)
        self.assertEqual(ctx.exception.status, "invalid_review")
        self.assertEqual(llm.calls, ["critic", "critic"])

    def test_duplicate_check_name_is_invalid(self):
        checks = passing_checks()
        checks[4] = {"name": "evidence_support", "result": "pass", "note": "Repeated."}  # portfolio_fit missing
        with self.assertRaises(AgentError) as ctx:
            self.review_raw({"decision": "APPROVE", "target": None, "feedback": "", "notes": [], "checks": checks})
        self.assertEqual(ctx.exception.status, "invalid_review")

    def test_extra_or_unknown_check_name_is_invalid(self):
        extra = passing_checks() + [{"name": "constraints", "result": "pass", "note": "Model tried to set it."}]
        unknown = passing_checks()
        unknown[0] = {"name": "vibes", "result": "pass", "note": "Unknown."}
        for checks in (extra, unknown):
            with self.subTest(checks=[c["name"] for c in checks]):
                with self.assertRaises(AgentError) as ctx:
                    self.review_raw({"decision": "APPROVE", "target": None, "feedback": "", "notes": [],
                                     "checks": checks})
                self.assertEqual(ctx.exception.status, "invalid_review")

    def test_check_result_other_than_pass_or_concern_is_invalid(self):
        checks = passing_checks()
        checks[0] = {"name": "evidence_support", "result": "fail", "note": "Not allowed for the model."}
        with self.assertRaises(AgentError) as ctx:
            self.review_raw({"decision": "APPROVE", "target": None, "feedback": "", "notes": [], "checks": checks})
        self.assertEqual(ctx.exception.status, "invalid_review")

    def test_over_long_check_note_is_trimmed(self):
        checks = passing_checks()
        checks[1] = {"name": "skill_coverage", "result": "concern", "note": "Coverage note text. " * 40}
        result, _ = self.review_with({"decision": "APPROVE", "target": None, "feedback": "", "notes": [],
                                      "checks": checks})
        note = result["checks"][1]["note"]
        self.assertLessEqual(len(note), 300)
        self.assertTrue(note.endswith("…"))

    def test_constraint_reject_records_failed_constraints_check(self):
        self.allocation["weights"]["MSFT"] = "0.9"
        result, llm = self.review_raw({"decision": "APPROVE", "target": None, "feedback": "", "notes": []})
        self.assertEqual(llm.calls, [])
        self.assertEqual(result["checks"], [{"name": "constraints", "result": "fail",
                                             "note": result["feedback"]}])


    def test_constraint_violation_rejects_without_model_call(self):
        self.allocation["weights"]["MSFT"] = "0.9"
        llm = FixtureLLM(lambda role, system, user: self.fail("model must not be called"))
        result = critic.review(llm, self.cards, self.evidence, self.tools, self.allocation, self.rationale, False)
        self.assertEqual(result["decision"], "REJECT")
        self.assertEqual(result["source"], "code")
        self.assertEqual(result["notes"], [])
        self.assertIn("Constraint check failed", result["feedback"])
        self.assertEqual(llm.calls, [])

    def test_approve_from_model(self):
        result, llm = self.review_with({"decision": "APPROVE", "target": None, "feedback": "", "notes": []})
        self.assertEqual(result["decision"], "APPROVE")
        self.assertEqual(result["source"], "model")
        self.assertEqual(llm.calls, ["critic"])

    def test_approve_with_notes_is_accepted(self):
        notes = ["Wording: 'has not yet shown synergies' is stronger than the cited passage."]
        result, _ = self.review_with({"decision": "APPROVE", "target": None, "feedback": "", "notes": notes})
        self.assertEqual(result["decision"], "APPROVE")
        self.assertEqual(result["notes"], notes)
        self.assertEqual(result["source"], "model")

    def test_missing_notes_is_invalid_review(self):
        with self.assertRaises(AgentError) as ctx:
            self.review_with({"decision": "APPROVE", "target": None, "feedback": ""})
        self.assertEqual(ctx.exception.status, "invalid_review")

    def test_too_many_and_too_long_notes_are_trimmed(self):
        output = {"decision": "APPROVE", "target": None, "feedback": "", "notes": ["Wording issue here. " * 30] * 6}
        result, _ = self.review_with(output)
        self.assertEqual(result["decision"], "APPROVE")
        self.assertEqual(len(result["notes"]), 5)
        for note in result["notes"]:
            self.assertLessEqual(len(note), 300)
            self.assertTrue(note.endswith("…"))

    def test_over_long_revise_feedback_is_trimmed(self):
        output = {"decision": "REVISE", "target": "portfolio", "feedback": "Fix the rationale wording. " * 40,
                  "notes": []}
        result, _ = self.review_with(output)
        self.assertEqual(result["decision"], "REVISE")
        self.assertLessEqual(len(result["feedback"]), 400)
        self.assertTrue(result["feedback"].endswith("…"))

    def test_unknown_symbol_research_target_stays_strict_when_feedback_is_long(self):
        output = {"decision": "REVISE", "target": "research:IBM", "feedback": "Fix. " * 100, "notes": []}
        with self.assertRaises(AgentError) as ctx:
            self.review_with(output)
        self.assertEqual(ctx.exception.status, "invalid_review")

    def test_revise_on_second_round_becomes_reject(self):
        output = {"decision": "REVISE", "target": "portfolio", "feedback": "Tighten the rationale.", "notes": []}
        result, _ = self.review_with(output, revision_used=True)
        self.assertEqual(result["decision"], "REJECT")
        self.assertTrue(result["feedback"].startswith("A second revision is not allowed"))
        self.assertLessEqual(len(result["feedback"]), 400)

    def test_revise_on_first_round_is_kept(self):
        output = {"decision": "REVISE", "target": "research:JPM", "feedback": "Check the JPM citation.", "notes": []}
        result, _ = self.review_with(output)
        self.assertEqual(result["decision"], "REVISE")
        self.assertEqual(result["target"], "research:JPM")

    def test_invalid_targets_are_rejected(self):
        bad_outputs = [
            {"decision": "REVISE", "target": "research:IBM", "feedback": "x", "notes": []},
            {"decision": "REVISE", "target": "everything", "feedback": "x", "notes": []},
            {"decision": "APPROVE", "target": "portfolio", "feedback": "", "notes": []},
            {"decision": "REVISE", "target": None, "feedback": "x", "notes": []},
        ]
        for output in bad_outputs:
            with self.subTest(output=output):
                with self.assertRaises(AgentError) as ctx:
                    self.review_with(output)
                self.assertEqual(ctx.exception.status, "invalid_review")

    def test_lowercase_research_target_is_normalised(self):
        output = {"decision": "REVISE", "target": "research:msft", "feedback": "Check the MSFT citation.", "notes": []}
        result, _ = self.review_with(output)
        self.assertEqual(result["decision"], "REVISE")
        self.assertEqual(result["target"], "research:MSFT")

    def test_unknown_field_is_rejected(self):
        with self.assertRaises(AgentError):
            self.review_with({"decision": "APPROVE", "target": None, "feedback": "", "notes": [], "score": 1})

    def test_invalid_critic_reply_then_valid_reply_succeeds_with_two_calls(self):
        bad = {"decision": "APPROVE", "target": None, "feedback": ""}  # notes and checks missing
        good = {"decision": "APPROVE", "target": None, "feedback": "", "notes": [], "checks": passing_checks()}
        users = []

        def responder(role, system, user):
            users.append(json.loads(user))
            return bad if len(users) == 1 else good

        llm = FixtureLLM(responder)
        result = critic.review(llm, self.cards, self.evidence, self.tools, self.allocation, self.rationale, False)
        self.assertEqual(result["decision"], "APPROVE")
        self.assertEqual(result["source"], "model")
        self.assertEqual(llm.calls, ["critic", "critic"])
        self.assertNotIn("previous_error", users[0])
        self.assertIn("missing or unexpected fields", users[1]["previous_error"])

    def test_both_critic_replies_invalid_raises_invalid_review(self):
        bad = {"decision": "APPROVE", "target": None, "feedback": ""}
        llm = FixtureLLM(lambda role, system, user: bad)
        with self.assertRaises(AgentError) as ctx:
            critic.review(llm, self.cards, self.evidence, self.tools, self.allocation, self.rationale, False)
        self.assertEqual(ctx.exception.status, "invalid_review")
        self.assertEqual(llm.calls, ["critic", "critic"])

    def test_constraint_reject_never_retries(self):
        self.allocation["weights"]["MSFT"] = "0.9"
        llm = FixtureLLM(lambda role, system, user: self.fail("model must not be called"))
        result = critic.review(llm, self.cards, self.evidence, self.tools, self.allocation, self.rationale, False)
        self.assertEqual(result["source"], "code")
        self.assertEqual(llm.calls, [])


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
            "critic": {"decision": "APPROVE", "target": None, "feedback": "",
                       "notes": ["Wording: prefer the cited passage's phrasing."], "source": "model"},
            "proposal_id": "abc",
            "book": {
                "proposal_id": "abc",
                "plan": {"execution_at": "2026-01-05T21:00:00+00:00",
                         "balances": {"cash": "20000", "holdings": {"MSFT": {"quantity": "10", "cost": "5000"}}}},
            },
        }
        report_data = report.build_report(state)
        self.assertEqual(report_data["title"], report.TITLE)
        self.assertEqual(report_data["critic"]["notes"], ["Wording: prefer the cited passage's phrasing."])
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
            "critic": {"decision": "APPROVE", "target": None, "feedback": "", "notes": []},
            "book": None,
        }
        self.assertIsNone(report.build_report(state)["book"])

    def test_report_marks_zero_weight_symbols_not_held(self):
        allocation = allocation_for()
        allocation["weights"]["JNJ"] = "0"
        allocation["amounts"]["JNJ"] = "0"
        state = {
            "profile": "moderate", "as_of": AS_OF.isoformat(), "symbols": INDEX,
            "cards": {s: card(s) for s in INDEX},
            "eligibility": {"eligible": INDEX, "excluded": {}},
            "allocation": allocation,
            "rationale": fake_rationale(["MSFT", "JPM"]),
            "critic": {"decision": "APPROVE", "target": None, "feedback": "", "notes": []},
            "book": None,
        }
        rows = {row["symbol"]: row for row in report.build_report(state)["allocation"]}
        self.assertEqual(set(rows), set(INDEX))
        self.assertFalse(rows["JNJ"]["held"])
        self.assertIsNone(rows["JNJ"]["recommendation"])
        self.assertEqual(rows["JNJ"]["reason"], "Not held (optimiser weight 0)")
        self.assertTrue(rows["MSFT"]["held"])
        self.assertEqual(rows["MSFT"]["recommendation"], "BUY")
        self.assertEqual(rows["MSFT"]["reason"], "Research supports this holding.")
        self.assertEqual(rows["JNJ"]["weight"], "0")

    def phase4_state(self):
        allocation = allocation_for()
        cards = {}
        for symbol in INDEX:
            cards[symbol] = dict(card(symbol), status="success", findings=[
                {"skill": "news", "text": "Mixed coverage.", "citations": [f"news:{symbol}:1"]},
                {"skill": "fundamentals", "text": "Growth.", "citations": [f"tool:fundamentals:{symbol}"]},
            ], limitations=["technicals skill not used"])
        return {
            "profile": "moderate", "as_of": AS_OF.isoformat(), "symbols": INDEX,
            "names": {"MSFT": "Microsoft"},
            "data_info": {"cutoff": "2025-12-31", "price_window": ["2024-12-31", "2025-12-31"],
                          "fill_date": "2025-12-31", "benchmark": "SPY", "filings": {}, "news_counts": {},
                          "availability": "close known at 22:00 UTC"},
            "cards": cards,
            "eligibility": {"eligible": INDEX, "excluded": {}},
            "allocation": allocation,
            "rationale": fake_rationale(allocation["weights"]),
            "critic": {"decision": "APPROVE", "target": None, "feedback": "", "notes": [], "checks": passing_checks()},
            "book": None,
        }

    def test_report_groups_findings_by_skill_in_skill_order(self):
        state = self.phase4_state()
        row = report.build_report(state)["research"][0]
        self.assertEqual(list(row["findings_by_skill"]), ["fundamentals", "news"])
        self.assertEqual([f["skill"] for f in row["findings_by_skill"]["news"]], ["news"])
        self.assertEqual(row["findings_by_skill"]["fundamentals"][0]["citations"], ["tool:fundamentals:MSFT"])
        self.assertEqual(row["limitations"], ["technicals skill not used"])
        self.assertEqual(row["status"], "success")

    def test_report_uses_names_sector_data_sources_and_checks(self):
        data = report.build_report(self.phase4_state())
        msft = data["research"][0]
        self.assertEqual(msft["name"], "Microsoft")
        self.assertEqual(msft["sector"], universe.SECTORS.get("MSFT"))
        self.assertEqual(data["research"][1]["name"], "JPM")
        self.assertEqual(data["data_sources"]["benchmark"], "SPY")
        self.assertEqual(len(data["critic"]["checks"]), 5)
        self.assertEqual(data["skills"], list(analyst.SKILLS))
        self.assertEqual(len(data["limitations"]), 4)
        self.assertIn("Paper portfolio only; not investment advice.", data["limitations"])

    def test_report_for_pre_phase4_state_renders_with_defaults(self):
        allocation = allocation_for()
        state = {
            "profile": "moderate", "as_of": AS_OF.isoformat(), "symbols": INDEX,
            "cards": {s: {"company": s, "stance": "BUY", "confidence": "medium",
                          "findings": [{"skill": "fundamentals", "text": "Old.", "citations": [f"doc:{s}:1"]}],
                          "risks": []} for s in INDEX},
            "eligibility": {"eligible": INDEX, "excluded": {}},
            "allocation": allocation,
            "rationale": fake_rationale(allocation["weights"]),
            "critic": {"decision": "APPROVE", "target": None, "feedback": ""},
            "book": None,
        }
        data = report.build_report(state)
        self.assertEqual(data["research"][0]["name"], "MSFT")
        self.assertEqual(data["research"][0]["limitations"], [])
        self.assertIsNone(data["research"][0]["status"])
        self.assertEqual(data["critic"]["notes"], [])
        self.assertIsNone(data["critic"]["checks"])
        self.assertIsNone(data["data_sources"])
        self.assertEqual(list(data["research"][0]["findings_by_skill"]), ["fundamentals"])


if __name__ == "__main__":
    unittest.main()
