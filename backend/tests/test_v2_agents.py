"""Offline tests for the v2 agents. Every model call goes through FixtureLLM."""
import json
import unittest
from datetime import datetime, timezone
from decimal import Decimal

from backend.app.agents import analyst, critic, eligibility, portfolio, rating, report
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


ALL_POSITIVE = {area: "positive" for area in analyst.AREAS}


def model_card(symbol="MSFT", judgements=None, serious_risk=None):
    """The analyst's model output in the FEAT-0010 shape. Areas default to positive; stance is derived by Python."""
    chosen = {**ALL_POSITIVE, **(judgements or {})}
    return {
        "company": symbol,
        "status": "success",
        "areas": {area: {"judgement": chosen[area], "why": f"Synthetic {area} reason."} for area in analyst.AREAS},
        "serious_risk": serious_risk,
        "findings": [{"skill": "fundamentals", "text": "Synthetic passage.", "citations": [f"doc:{symbol}:1"]}],
        "risks": ["Synthetic risk."],
        "limitations": ["Synthetic data."],
        "would_change": "Synthetic new evidence.",
    }


def full_evidence(symbol="MSFT"):
    return evidence_for(symbol) + [news_item(symbol)]


def full_tools(symbol="MSFT"):
    return [fundamentals_item(symbol), technicals_item(symbol), market_item(symbol)]


def news_item(symbol="MSFT"):
    return {"id": f"news:{symbol}:1", "skill": "news", "text": "Headline. Summary.",
            "source": {"kind": "news", "publisher": "CNBC", "published": "2025-12-30",
                       "headline": "Headline", "url": "https://example.com/1"}}


def fundamentals_item(symbol="MSFT", has_data=True):
    metrics = {"revenue_latest": 281724000000.0, "revenue_prior": 245122000000.0, "revenue_growth": 0.15,
               "net_income_latest": 101832000000.0, "net_income_prior": 88136000000.0} if has_data else {
        "revenue_latest": None, "revenue_prior": None, "revenue_growth": None,
        "net_income_latest": None, "net_income_prior": None}
    return {"id": f"tool:fundamentals:{symbol}", "skill": "fundamentals", "latest_period_end": "2025-06-30",
            "prior_period_end": "2024-06-30", "filed": "2025-07-30", **metrics,
            "unavailable": [] if has_data else ["revenue_latest", "revenue_growth", "net_income_latest"]}


def technicals_item(symbol="MSFT", **values):
    item = {"id": f"tool:technicals:{symbol}", "skill": "technicals", "observation_count": 260, "last_close": 400.0}
    item.update(values)
    return item


def market_item(symbol="MSFT", **values):
    item = {"id": f"tool:market:{symbol}", "skill": "market_context", "sector": "Technology", "beta": 1.1}
    item.update(values)
    return item


class AnalystTest(unittest.TestCase):
    def run_with(self, output, symbol="MSFT", evidence=None, tools=None):
        llm = FixtureLLM(lambda role, system, user: output)
        return analyst.run_analyst(
            llm, symbol, "Microsoft", full_evidence(symbol) if evidence is None else evidence,
            full_tools(symbol) if tools is None else tools), llm

    def test_valid_card_derives_stance_confidence_and_reason(self):
        result, llm = self.run_with(model_card("MSFT"))
        self.assertEqual(result["company"], "MSFT")
        self.assertEqual(result["stance"], "BUY")
        self.assertEqual(result["confidence"], "high")
        self.assertEqual(result["rating_reason"],
                         "Buy: fundamentals, news, price trend and market are positive, with no serious risk.")
        self.assertEqual(set(result), analyst.CARD_KEYS)
        self.assertEqual(result["areas"]["news"], {"judgement": "positive", "why": "Synthetic news reason."})
        self.assertIsNone(result["serious_risk"])
        self.assertEqual(result["would_change"], "Synthetic new evidence.")
        self.assertEqual(llm.calls, ["analyst"])

    def test_model_stance_or_confidence_is_rejected(self):
        bad = model_card("MSFT")
        bad["stance"] = "BUY"
        with self.assertRaises(AgentError) as ctx:
            self.run_with(bad)
        self.assertEqual(ctx.exception.status, "invalid_research")

    def test_citation_outside_supplied_ids_is_rejected(self):
        bad = model_card("MSFT")
        bad["findings"][0]["citations"] = ["doc:MSFT:99"]
        with self.assertRaises(AgentError) as ctx:
            self.run_with(bad)
        self.assertEqual(ctx.exception.status, "invalid_research")

    def test_wrong_company_is_rejected(self):
        with self.assertRaises(AgentError) as ctx:
            self.run_with(model_card("JPM"), symbol="MSFT")
        self.assertEqual(ctx.exception.status, "invalid_research")

    def test_extra_field_is_rejected(self):
        bad = model_card("MSFT")
        bad["target_price"] = "100"
        with self.assertRaises(AgentError):
            self.run_with(bad)

    def test_company_ticker_is_normalised(self):
        output = model_card("JNJ")
        output["company"] = " jnj "
        result, _ = self.run_with(output, symbol="JNJ")
        self.assertEqual(result["company"], "JNJ")

    def test_company_name_instead_of_ticker_is_rejected(self):
        bad = model_card("JNJ")
        bad["company"] = "Johnson & Johnson"
        with self.assertRaises(AgentError) as ctx:
            self.run_with(bad, symbol="JNJ")
        self.assertEqual(ctx.exception.status, "invalid_research")

    def test_schema_sent_to_model_pins_company_to_ticker_and_has_areas_not_stance(self):
        class CapturingLLM:
            def __init__(self, output):
                self.output = output
                self.schemas = []
                self.users = []

            def generate_json(self, *, role, system, user, schema, max_output_tokens):
                self.schemas.append(schema)
                self.users.append(user)
                return LLMResult(data=self.output, provider="fixture", model="fixture", usage={})

        llm = CapturingLLM(model_card("MSFT"))
        analyst.run_analyst(llm, "MSFT", "Microsoft", full_evidence("MSFT"), full_tools("MSFT"))
        self.assertEqual(llm.schemas[0]["properties"]["company"]["const"], "MSFT")
        self.assertEqual(json.loads(llm.users[0])["required_company_value"], "MSFT")
        self.assertIn("areas", llm.schemas[0]["properties"])
        self.assertNotIn("stance", llm.schemas[0]["properties"])
        self.assertNotIn("confidence", llm.schemas[0]["properties"])
        # The module-level schema must not be mutated by the per-call copy.
        self.assertNotIn("const", analyst.ANALYST_SCHEMA["properties"]["company"])

    def test_nine_findings_are_trimmed_to_the_first_eight(self):
        long = model_card("MSFT")
        long["findings"] = [dict(long["findings"][0], text=f"Finding {i}.") for i in range(9)]
        result, _ = self.run_with(long)
        self.assertEqual(len(result["findings"]), 8)
        self.assertEqual([f["text"] for f in result["findings"]], [f"Finding {i}." for i in range(8)])

    def test_eight_findings_are_all_kept(self):
        full = model_card("MSFT")
        full["findings"] = [dict(full["findings"][0], text=f"Finding {i}.") for i in range(8)]
        result, _ = self.run_with(full)
        self.assertEqual(len(result["findings"]), 8)

    def test_over_long_finding_text_is_trimmed_at_a_word_boundary(self):
        long = model_card("MSFT")
        long["findings"][0]["text"] = "Revenue grew steadily. " * 60
        result, _ = self.run_with(long)
        text = result["findings"][0]["text"]
        self.assertLessEqual(len(text), 600)
        self.assertTrue(text.endswith("…"))
        self.assertTrue(text[:-1].endswith("steadily."))

    def test_over_long_risks_and_limitations_are_trimmed(self):
        long = model_card("MSFT")
        long["risks"] = ["Margin pressure from competition " * 20] * 7
        long["limitations"] = ["Short history. " * 40] * 6
        # Passage-only input: no "skill not used" limitations are added in front of the model's own.
        result, _ = self.run_with(long, evidence=evidence_for("MSFT"), tools=[])
        self.assertEqual(len(result["risks"]), 5)
        self.assertEqual(len(result["limitations"]), 5)
        for text in result["risks"] + result["limitations"]:
            self.assertLessEqual(len(text), 300)
            self.assertTrue(text.endswith("…"))

    def test_success_with_no_findings_is_still_rejected(self):
        bad = model_card("MSFT")
        bad["findings"] = []
        with self.assertRaises(AgentError) as ctx:
            self.run_with(bad)
        self.assertEqual(ctx.exception.status, "invalid_research")

    def test_trim_helpers(self):
        self.assertEqual(trim("short", 10), "short")
        self.assertEqual(trim("alpha beta gamma", 12), "alpha beta…")
        self.assertEqual(len(trim("x" * 50, 10)), 10)
        self.assertEqual(first([1, 2, 3, 4], 2), [1, 2])

    def test_system_prompt_states_the_output_limits_and_rating_rules(self):
        prompt = analyst.SYSTEM_PROMPT
        self.assertIn("1 to 8 findings", prompt)
        self.assertIn("600 characters", prompt)
        self.assertIn("at most 5 risks", prompt)
        self.assertIn("at most 5 limitations", prompt)
        self.assertIn("Write one finding per skill when its data is supplied", prompt)
        self.assertIn("Python derives the rating", prompt)
        self.assertIn("at most 200 characters", prompt)
        self.assertIn("at most 300 characters", prompt)
        self.assertIn("at most 250 characters", prompt)
        self.assertIn("mixed is for evidence that really points both ways", prompt)
        self.assertEqual(analyst.ANALYST_SCHEMA["properties"]["findings"]["maxItems"], 8)

    def test_skill_of_maps_citation_prefixes(self):
        self.assertEqual(analyst.skill_of("news:MSFT:136789"), "news")
        self.assertEqual(analyst.skill_of("tool:fundamentals:MSFT"), "fundamentals")
        self.assertEqual(analyst.skill_of("tool:technicals:MSFT"), "technicals")
        self.assertEqual(analyst.skill_of("tool:market:MSFT"), "market_context")
        self.assertIsNone(analyst.skill_of("sec:MSFT:10-K:2025:12"))
        self.assertIsNone(analyst.skill_of("tool:prices:MSFT"))

    def test_invalid_card_then_valid_card_succeeds_with_two_calls(self):
        bad = model_card("MSFT")
        bad["findings"][0]["citations"] = ["doc:MSFT:99"]
        good = model_card("MSFT", judgements={"news": "negative", "market_context": "negative"})
        users = []

        def responder(role, system, user):
            users.append(json.loads(user))
            return bad if len(users) == 1 else good

        llm = FixtureLLM(responder)
        result = analyst.run_analyst(llm, "MSFT", "Microsoft", full_evidence("MSFT"), full_tools("MSFT"))
        self.assertEqual(result["stance"], "HOLD")
        self.assertEqual(llm.calls, ["analyst", "analyst"])
        self.assertNotIn("previous_error", users[0])
        self.assertIn("doc:MSFT:99", users[1]["previous_error"])

    def test_no_evidence_or_tools_gives_insufficient_card_without_model_call(self):
        llm = FixtureLLM(lambda role, system, user: self.fail("model must not be called"))
        result = analyst.run_analyst(llm, "MSFT", "Microsoft", [], [])
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertEqual(result["stance"], "AVOID")
        self.assertEqual(result["confidence"], "low")
        self.assertEqual(result["findings"], [])
        self.assertEqual({a["judgement"] for a in result["areas"].values()}, {"no_data"})
        self.assertEqual(result["rating_reason"], "Avoid: no evidence was supplied.")
        self.assertEqual(llm.calls, [])


class RatingRuleTest(unittest.TestCase):
    """Pure rules in rating.py: every boundary of the stance, confidence and reason rules."""

    @staticmethod
    def areas(fundamentals="mixed", news="mixed", technicals="mixed", market_context="mixed"):
        return {"fundamentals": fundamentals, "news": news, "technicals": technicals,
                "market_context": market_context}

    def test_two_positive_areas_is_hold(self):
        areas = self.areas(fundamentals="positive", news="positive")
        self.assertEqual(rating.derive_stance(areas, None), "HOLD")
        self.assertEqual(rating.rating_reason(areas, None, "HOLD"), "Hold: only 2 of 4 areas are positive.")

    def test_three_positive_areas_with_fundamentals_is_buy(self):
        areas = self.areas(fundamentals="positive", news="positive", technicals="positive")
        self.assertEqual(rating.derive_stance(areas, None), "BUY")

    def test_three_positive_areas_without_fundamentals_positive_is_hold(self):
        areas = self.areas(fundamentals="mixed", news="positive", technicals="positive", market_context="positive")
        self.assertEqual(rating.derive_stance(areas, None), "HOLD")
        self.assertEqual(rating.rating_reason(areas, None, "HOLD"),
                         "Hold: 3 of 4 areas are positive, but fundamentals are mixed.")

    def test_three_positive_with_fundamentals_no_data_is_hold_and_says_no_data(self):
        areas = self.areas(fundamentals="no_data", news="positive", technicals="positive", market_context="positive")
        self.assertEqual(rating.derive_stance(areas, None), "HOLD")
        self.assertEqual(rating.rating_reason(areas, None, "HOLD"),
                         "Hold: 3 of 4 areas are positive, but fundamentals have no data.")

    def test_serious_risk_overrides_buy(self):
        areas = self.areas(fundamentals="positive", news="positive", technicals="positive", market_context="positive")
        risk = {"text": "Going-concern doubt.", "citations": ["doc:MSFT:1"]}
        self.assertEqual(rating.derive_stance(areas, risk), "AVOID")
        self.assertEqual(rating.rating_reason(areas, risk, "AVOID"), "Avoid: a serious risk is reported.")

    def test_negative_fundamentals_is_avoid_even_with_other_positives(self):
        areas = self.areas(fundamentals="negative", news="positive", technicals="positive", market_context="positive")
        self.assertEqual(rating.derive_stance(areas, None), "AVOID")
        self.assertEqual(rating.rating_reason(areas, None, "AVOID"), "Avoid: fundamentals are negative.")

    def test_negative_fundamentals_and_serious_risk_name_both(self):
        areas = self.areas(fundamentals="negative")
        risk = {"text": "Fraud inquiry.", "citations": ["doc:MSFT:1"]}
        self.assertEqual(rating.rating_reason(areas, risk, "AVOID"),
                         "Avoid: fundamentals are negative and a serious risk is reported.")

    def test_negative_non_fundamental_areas_do_not_avoid(self):
        areas = self.areas(fundamentals="positive", news="negative", technicals="negative", market_context="negative")
        self.assertEqual(rating.derive_stance(areas, None), "HOLD")

    def test_no_area_positive_is_hold_with_plain_reason(self):
        areas = self.areas(fundamentals="mixed")
        self.assertEqual(rating.rating_reason(areas, None, "HOLD"), "Hold: no area is positive.")

    def test_one_positive_area_uses_singular_verb(self):
        areas = self.areas(news="positive")
        self.assertEqual(rating.rating_reason(areas, None, "HOLD"), "Hold: only 1 of 4 areas is positive.")

    def test_buy_reason_names_the_positive_areas(self):
        areas = self.areas(fundamentals="positive", news="positive", technicals="positive", market_context="positive")
        self.assertEqual(rating.rating_reason(areas, None, "BUY"),
                         "Buy: fundamentals, news, price trend and market are positive, with no serious risk.")

    def test_confidence_two_or_more_no_data_is_low(self):
        self.assertEqual(rating.derive_confidence(self.areas(news="no_data", technicals="no_data")), "low")
        self.assertEqual(rating.derive_confidence(self.areas(
            fundamentals="no_data", news="no_data", technicals="no_data", market_context="no_data")), "low")

    def test_confidence_one_no_data_is_never_high_even_with_three_same(self):
        areas = self.areas(fundamentals="positive", news="positive", technicals="positive", market_context="no_data")
        self.assertEqual(rating.derive_confidence(areas), "medium")

    def test_confidence_all_have_data_and_three_share_a_judgement_is_high(self):
        self.assertEqual(rating.derive_confidence(self.areas(
            fundamentals="positive", news="positive", technicals="positive", market_context="positive")), "high")
        self.assertEqual(rating.derive_confidence(self.areas(
            fundamentals="positive", news="mixed", technicals="mixed", market_context="mixed")), "high")

    def test_confidence_two_two_split_or_all_different_is_medium(self):
        self.assertEqual(rating.derive_confidence(self.areas(
            fundamentals="positive", news="positive", technicals="negative", market_context="negative")), "medium")
        self.assertEqual(rating.derive_confidence(self.areas(
            fundamentals="positive", news="mixed", technicals="negative", market_context="positive")), "medium")


class FixedJudgementTest(unittest.TestCase):
    """technicals and market_context follow fixed number rules; equality is never above or below."""

    def technicals(self, **values):
        fixed = rating.fixed_judgement("technicals", [technicals_item(**values)])
        return None if fixed is None else fixed[0]

    def test_above_both_averages_with_positive_six_month_return_is_positive(self):
        self.assertEqual(self.technicals(last_close=110.0, sma_50=100.0, sma_200=90.0, return_6m=0.05), "positive")

    def test_below_both_averages_with_negative_six_month_return_is_negative(self):
        self.assertEqual(self.technicals(last_close=80.0, sma_50=100.0, sma_200=90.0, return_6m=-0.1), "negative")

    def test_last_close_equal_to_an_average_is_not_above(self):
        self.assertEqual(self.technicals(last_close=100.0, sma_50=100.0, sma_200=90.0, return_6m=0.1), "mixed")
        self.assertEqual(self.technicals(last_close=80.0, sma_50=100.0, sma_200=80.0, return_6m=-0.1), "mixed")

    def test_zero_six_month_return_is_neither_positive_nor_negative(self):
        self.assertEqual(self.technicals(last_close=110.0, sma_50=100.0, sma_200=90.0, return_6m=0.0), "mixed")
        self.assertEqual(self.technicals(last_close=80.0, sma_50=100.0, sma_200=90.0, return_6m=0.0), "mixed")

    def test_above_both_but_negative_return_is_mixed(self):
        self.assertEqual(self.technicals(last_close=110.0, sma_50=100.0, sma_200=90.0, return_6m=-0.01), "mixed")

    def test_between_the_averages_is_mixed(self):
        self.assertEqual(self.technicals(last_close=95.0, sma_50=100.0, sma_200=90.0, return_6m=0.2), "mixed")

    def test_missing_value_returns_none_so_model_judgement_stands(self):
        self.assertIsNone(self.technicals(last_close=110.0, sma_50=100.0, sma_200=None, return_6m=0.05))
        self.assertIsNone(self.technicals(last_close=110.0, sma_50=100.0, sma_200=90.0, return_6m=None))
        self.assertIsNone(rating.fixed_judgement("technicals", [{"skill": "technicals", "last_close": 1.0}]))
        self.assertIsNone(rating.fixed_judgement("technicals", []))

    def test_sentence_carries_the_numbers(self):
        judgement, sentence = rating.fixed_judgement("technicals", [technicals_item(
            last_close=110.0, sma_50=100.0, sma_200=90.0, return_6m=0.05)])
        self.assertEqual(judgement, "positive")
        self.assertIn("110.00 is above the 50-day average 100.00", sentence)
        self.assertIn("+5.0%", sentence)

    def market(self, vs_spy, vs_universe):
        return rating.fixed_judgement("market_context", [market_item(
            excess_return_vs_benchmark=vs_spy, excess_return_vs_universe=vs_universe)])

    def test_market_ahead_of_both_is_positive_and_behind_both_is_negative(self):
        self.assertEqual(self.market(0.1, 0.05)[0], "positive")
        self.assertEqual(self.market(-0.1, -0.05)[0], "negative")

    def test_market_ahead_of_one_only_is_mixed(self):
        self.assertEqual(self.market(0.1, -0.02)[0], "mixed")
        self.assertEqual(self.market(-0.02, 0.1)[0], "mixed")

    def test_market_exact_zero_is_not_ahead_or_behind(self):
        self.assertEqual(self.market(0.0, 0.05)[0], "mixed")
        self.assertEqual(self.market(-0.05, 0.0)[0], "mixed")

    def test_market_missing_benchmark_returns_none(self):
        self.assertIsNone(self.market(None, 0.05))
        self.assertIsNone(rating.fixed_judgement("market_context", [market_item()]))

    def test_other_areas_have_no_fixed_rule(self):
        self.assertIsNone(rating.fixed_judgement("news", [news_item()]))
        self.assertIsNone(rating.fixed_judgement("fundamentals", [fundamentals_item()]))


class AreaRuleTest(unittest.TestCase):
    """validate_card: forced and rejected no_data, Python overrides, serious_risk citations, field limits."""

    def run_card(self, output, evidence, tools, llm=None):
        llm = llm or FixtureLLM(lambda role, system, user: output)
        return analyst.run_analyst(llm, "MSFT", "Microsoft", evidence, tools), llm

    def test_supplied_area_judged_no_data_is_rejected_then_retried(self):
        bad = model_card("MSFT", judgements={"news": "no_data"})
        good = model_card("MSFT")
        users = []

        def responder(role, system, user):
            users.append(json.loads(user))
            return bad if len(users) == 1 else good

        llm = FixtureLLM(responder)
        result, _ = self.run_card(None, full_evidence(), full_tools(), llm=llm)
        self.assertEqual(llm.calls, ["analyst", "analyst"])
        self.assertIn("news was supplied but judged no_data", users[1]["previous_error"])
        self.assertEqual(result["areas"]["news"]["judgement"], "positive")

    def test_supplied_no_data_twice_fails_with_invalid_research(self):
        bad = model_card("MSFT", judgements={"news": "no_data"})
        llm = FixtureLLM(lambda role, system, user: bad)
        with self.assertRaises(AgentError) as ctx:
            analyst.run_analyst(llm, "MSFT", "Microsoft", full_evidence(), full_tools())
        self.assertEqual(ctx.exception.status, "invalid_research")
        self.assertEqual(llm.calls, ["analyst", "analyst"])

    def test_unsupplied_area_is_forced_to_no_data_and_counts_only_supplied(self):
        # Only the 10-K passage (fundamentals) is supplied: news, technicals and market_context are forced.
        result, _ = self.run_card(model_card("MSFT"), evidence_for("MSFT"), [])
        self.assertEqual(result["areas"]["fundamentals"]["judgement"], "positive")
        for area in ("news", "technicals", "market_context"):
            self.assertEqual(result["areas"][area], {"judgement": "no_data", "why": analyst.NO_DATA_WHY})
        self.assertEqual(result["confidence"], "low")
        self.assertEqual(result["stance"], "HOLD")
        self.assertEqual(result["rating_reason"], "Hold: only 1 of 4 areas is positive.")

    def test_fundamentals_tool_with_no_metrics_and_no_passages_is_forced_no_data(self):
        output = model_card("MSFT")
        output["findings"] = [{"skill": "news", "text": "Synthetic.", "citations": ["news:MSFT:1"]}]
        result, _ = self.run_card(output, [news_item()], [fundamentals_item(has_data=False), technicals_item()])
        self.assertEqual(result["areas"]["fundamentals"]["judgement"], "no_data")
        self.assertEqual(result["areas"]["news"]["judgement"], "positive")

    def test_fixed_rule_overrides_model_and_writes_python_sentence(self):
        output = model_card("MSFT", judgements={"technicals": "negative"})
        tools = [technicals_item(last_close=110.0, sma_50=100.0, sma_200=90.0, return_6m=0.05)]
        result, _ = self.run_card(output, full_evidence(), tools + [fundamentals_item(), market_item()])
        technicals = result["areas"]["technicals"]
        self.assertEqual(technicals["judgement"], "positive")
        self.assertIn("110.00 is above the 50-day average 100.00", technicals["why"])
        self.assertNotIn("Synthetic technicals reason.", technicals["why"])

    def test_fixed_rule_agreeing_with_model_keeps_model_why(self):
        output = model_card("MSFT", judgements={"technicals": "positive"})
        tools = [technicals_item(last_close=110.0, sma_50=100.0, sma_200=90.0, return_6m=0.05)]
        result, _ = self.run_card(output, full_evidence(), tools + [fundamentals_item(), market_item()])
        self.assertEqual(result["areas"]["technicals"], {"judgement": "positive",
                                                          "why": "Synthetic technicals reason."})

    def test_equal_to_average_overrides_model_positive_to_mixed(self):
        output = model_card("MSFT", judgements={"technicals": "positive"})
        tools = [technicals_item(last_close=100.0, sma_50=100.0, sma_200=90.0, return_6m=0.1)]
        result, _ = self.run_card(output, full_evidence(), tools + [fundamentals_item(), market_item()])
        self.assertEqual(result["areas"]["technicals"]["judgement"], "mixed")

    def test_missing_technical_value_keeps_model_judgement(self):
        output = model_card("MSFT", judgements={"technicals": "negative"})
        tools = [technicals_item(last_close=110.0, sma_50=100.0, return_6m=0.05)]
        result, _ = self.run_card(output, full_evidence(), tools + [fundamentals_item(), market_item()])
        self.assertEqual(result["areas"]["technicals"], {"judgement": "negative",
                                                          "why": "Synthetic technicals reason."})

    def test_market_fixed_rule_overrides_model(self):
        output = model_card("MSFT", judgements={"market_context": "positive"})
        tools = [technicals_item(), fundamentals_item(),
                 market_item(excess_return_vs_benchmark=-0.1, excess_return_vs_universe=-0.2)]
        result, _ = self.run_card(output, full_evidence(), tools)
        self.assertEqual(result["areas"]["market_context"]["judgement"], "negative")
        self.assertIn("-10.0%", result["areas"]["market_context"]["why"])

    def test_missing_market_benchmark_keeps_model_judgement(self):
        output = model_card("MSFT", judgements={"market_context": "mixed"})
        result, _ = self.run_card(output, full_evidence(), full_tools())
        self.assertEqual(result["areas"]["market_context"]["judgement"], "mixed")
        self.assertEqual(result["areas"]["market_context"]["why"], "Synthetic market_context reason.")

    def test_serious_risk_with_supplied_citation_forces_avoid(self):
        risk = {"text": "Credible going-concern doubt in the latest 10-K.", "citations": ["doc:MSFT:1"]}
        result, _ = self.run_card(model_card("MSFT", serious_risk=risk), full_evidence(), full_tools())
        self.assertEqual(result["serious_risk"], risk)
        self.assertEqual(result["stance"], "AVOID")
        self.assertEqual(result["rating_reason"], "Avoid: a serious risk is reported.")

    def test_serious_risk_citing_unsupplied_id_is_rejected_then_retried(self):
        risk = {"text": "Fraud inquiry.", "citations": ["doc:MSFT:99"]}
        llm = FixtureLLM(lambda role, system, user: model_card("MSFT", serious_risk=risk))
        with self.assertRaises(AgentError) as ctx:
            analyst.run_analyst(llm, "MSFT", "Microsoft", full_evidence(), full_tools())
        self.assertEqual(ctx.exception.status, "invalid_research")
        self.assertEqual(llm.calls, ["analyst", "analyst"])

    def test_serious_risk_without_citations_is_rejected(self):
        bad = model_card("MSFT", serious_risk={"text": "Fraud inquiry.", "citations": []})
        with self.assertRaises(AgentError):
            self.run_card(bad, full_evidence(), full_tools())

    def test_serious_risk_with_extra_field_is_rejected(self):
        bad = model_card("MSFT", serious_risk={"text": "Fraud.", "citations": ["doc:MSFT:1"], "severity": "high"})
        with self.assertRaises(AgentError):
            self.run_card(bad, full_evidence(), full_tools())

    def test_serious_risk_text_is_trimmed_to_300(self):
        risk = {"text": "Litigation risk. " * 40, "citations": ["doc:MSFT:1"]}
        result, _ = self.run_card(model_card("MSFT", serious_risk=risk), full_evidence(), full_tools())
        self.assertLessEqual(len(result["serious_risk"]["text"]), 300)

    def test_would_change_is_required_and_trimmed_to_250(self):
        empty = model_card("MSFT")
        empty["would_change"] = "   "
        with self.assertRaises(AgentError):
            self.run_card(empty, full_evidence(), full_tools())
        long = model_card("MSFT")
        long["would_change"] = "A new filing. " * 40
        result, _ = self.run_card(long, full_evidence(), full_tools())
        self.assertLessEqual(len(result["would_change"]), 250)

    def test_area_why_is_trimmed_to_200(self):
        output = model_card("MSFT")
        output["areas"]["news"]["why"] = "Headlines are favourable. " * 20
        result, _ = self.run_card(output, full_evidence(), full_tools())
        self.assertLessEqual(len(result["areas"]["news"]["why"]), 200)

    def test_missing_area_or_unknown_judgement_is_rejected(self):
        missing = model_card("MSFT")
        del missing["areas"]["market_context"]
        with self.assertRaises(AgentError):
            self.run_card(missing, full_evidence(), full_tools())
        unknown = model_card("MSFT", judgements={"news": "good"})
        with self.assertRaises(AgentError):
            self.run_card(unknown, full_evidence(), full_tools())

    def test_fixed_rule_sentence_is_not_used_for_unsupplied_areas(self):
        # market_context is unsupplied here, so the tool values are not read at all.
        output = model_card("MSFT", judgements={"market_context": "positive"})
        result, _ = self.run_card(output, evidence_for("MSFT"), [fundamentals_item(), technicals_item()])
        self.assertEqual(result["areas"]["market_context"], {"judgement": "no_data", "why": analyst.NO_DATA_WHY})


class CoverageRuleTest(unittest.TestCase):
    """A skill that had data but no finding is a limitation, never a failed card."""

    def run_card(self, output, evidence, tools):
        llm = FixtureLLM(lambda role, system, user: output)
        return analyst.run_analyst(llm, "MSFT", "Microsoft", evidence, tools)

    def card_with_skills(self, skills, limitations=None):
        citation = {"fundamentals": "doc:MSFT:1", "news": "news:MSFT:1",
                    "technicals": "tool:technicals:MSFT", "market_context": "tool:market:MSFT"}
        output = model_card("MSFT")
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


def fundamentals_values(rev_latest, rev_prior, ni_latest, ni_prior):
    return [{"id": "tool:fundamentals:MSFT", "skill": "fundamentals", "revenue_latest": rev_latest,
             "revenue_prior": rev_prior, "net_income_latest": ni_latest, "net_income_prior": ni_prior}]


class FundamentalsRuleTest(unittest.TestCase):
    """Python's fundamentals judgement from hand-made revenue and net income values."""

    def fixed(self, model, rev_latest, rev_prior, ni_latest, ni_prior):
        return rating.fixed_fundamentals(model, fundamentals_values(rev_latest, rev_prior, ni_latest, ni_prior))

    def test_xom_like_both_falling_is_negative_even_with_model_mixed(self):
        # Revenue -5.0%, net income -14.4%: the model said mixed because debt is low.
        judgement, why = self.fixed("mixed", 95.0, 100.0, 85.6, 100.0)
        self.assertEqual(judgement, "negative")
        self.assertEqual(why, "Revenue fell 5.0% and net income fell 14.4% from the year before.")

    def test_cvx_like_both_falling_is_negative_and_overrides_positive(self):
        judgement, why = self.fixed("positive", 93.2, 100.0, 69.6, 100.0)
        self.assertEqual(judgement, "negative")
        self.assertEqual(why, "Revenue fell 6.8% and net income fell 30.4% from the year before.")

    def test_loss_is_always_negative_even_when_revenue_grows(self):
        judgement, why = self.fixed("positive", 110.0, 100.0, -50.0, 20.0)
        self.assertEqual(judgement, "negative")
        self.assertIn("Revenue rose 10.0%", why)
        self.assertTrue(why.endswith("Net income is negative in the latest year."))

    def test_loss_with_missing_prior_is_negative_with_short_reason(self):
        judgement, why = rating.fixed_fundamentals("positive", fundamentals_values(110.0, None, -50.0, None))
        self.assertEqual(judgement, "negative")
        self.assertEqual(why, "Net income is negative in the latest year.")

    def test_both_higher_and_no_loss_keeps_model_positive_with_its_own_why(self):
        self.assertIsNone(self.fixed("positive", 110.0, 100.0, 15.0, 10.0))

    def test_both_higher_and_no_loss_keeps_model_mixed_when_debt_is_a_concern(self):
        self.assertIsNone(self.fixed("mixed", 110.0, 100.0, 15.0, 10.0))

    def test_both_higher_but_model_negative_becomes_mixed_with_python_reason(self):
        judgement, why = self.fixed("negative", 110.0, 100.0, 15.0, 10.0)
        self.assertEqual(judgement, "mixed")
        self.assertEqual(why, "Revenue rose 10.0% and net income rose 50.0% from the year before.")

    def test_revenue_up_net_income_down_is_mixed(self):
        judgement, why = self.fixed("positive", 110.0, 100.0, 8.0, 10.0)
        self.assertEqual(judgement, "mixed")
        self.assertEqual(why, "Revenue rose 10.0% and net income fell 20.0% from the year before.")

    def test_unchanged_revenue_with_rising_net_income_is_mixed(self):
        judgement, why = self.fixed("positive", 100.0, 100.0, 12.0, 10.0)
        self.assertEqual(judgement, "mixed")
        self.assertEqual(why, "Revenue was unchanged and net income rose 20.0% from the year before.")

    def test_equal_values_are_mixed_not_negative(self):
        judgement, why = self.fixed("negative", 100.0, 100.0, 10.0, 10.0)
        self.assertEqual(judgement, "mixed")
        self.assertEqual(why, "Revenue was unchanged and net income was unchanged from the year before.")

    def test_missing_value_with_model_positive_becomes_mixed(self):
        judgement, why = self.fixed("positive", 110.0, None, 15.0, 10.0)
        self.assertEqual(judgement, "mixed")
        self.assertEqual(why, "Revenue or net income growth cannot be shown from the supplied figures.")

    def test_missing_value_keeps_model_mixed_and_negative(self):
        self.assertIsNone(self.fixed("mixed", 110.0, None, 15.0, 10.0))
        self.assertIsNone(self.fixed("negative", None, 100.0, 15.0, 10.0))

    def test_zero_prior_means_growth_cannot_be_shown(self):
        self.assertEqual(self.fixed("positive", 110.0, 0.0, 15.0, 10.0)[0], "mixed")

    def test_no_fundamentals_tool_keeps_model(self):
        self.assertIsNone(rating.fixed_fundamentals("positive", []))

    def test_analyst_end_to_end_xom_like_card_is_avoid(self):
        output = model_card("MSFT", judgements={"fundamentals": "positive"})
        tools = fundamentals_values(95.0, 100.0, 85.6, 100.0) + [technicals_item(), market_item()]
        result = analyst.run_analyst(FixtureLLM(lambda role, system, user: output), "MSFT", "Microsoft",
                                     full_evidence(), tools)
        self.assertEqual(result["areas"]["fundamentals"]["judgement"], "negative")
        self.assertEqual(result["stance"], "AVOID")
        self.assertEqual(result["rating_reason"], "Avoid: fundamentals are negative.")


class FixtureRatingTest(unittest.TestCase):
    """The offline default responder yields a valid card per company, with a BUY and a HOLD among the three."""

    def test_fixture_cards_validate_and_match_the_fixture_stances(self):
        from backend.app.v2 import fixture_data
        evidence = fixture_data.evidence()
        tools = fixture_data.price_statistics()["tools"]
        stances = {}
        for symbol in fixture_data.SYMBOLS:
            llm = FixtureLLM(fixture_data.default_responder)
            result = analyst.run_analyst(llm, symbol, symbol, evidence[symbol], tools[symbol])
            stances[symbol] = result["stance"]
            self.assertEqual(result["status"], "success")
            self.assertEqual(result["stance"], fixture_data.STANCES[symbol])
        self.assertIn("BUY", stances.values())
        self.assertIn("HOLD", stances.values())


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
        self.assertIsNone(data["research"][0]["areas"])
        self.assertIsNone(data["research"][0]["serious_risk"])
        self.assertIsNone(data["research"][0]["would_change"])
        self.assertIsNone(data["research"][0]["rating_reason"])

    def test_report_carries_rating_fields_from_a_new_card(self):
        risk = {"text": "Credible going-concern doubt.", "citations": ["doc:MSFT:1"]}
        new_card = analyst.run_analyst(
            FixtureLLM(lambda role, system, user: model_card("MSFT", serious_risk=risk)),
            "MSFT", "Microsoft", full_evidence("MSFT"), full_tools("MSFT"))
        allocation = allocation_for()
        cards = {s: card(s) for s in INDEX}
        cards["MSFT"] = new_card
        state = {
            "profile": "moderate", "as_of": AS_OF.isoformat(), "symbols": INDEX, "cards": cards,
            "eligibility": {"eligible": INDEX, "excluded": {}}, "allocation": allocation,
            "rationale": fake_rationale(allocation["weights"]),
            "critic": {"decision": "APPROVE", "target": None, "feedback": ""}, "book": None,
        }
        row = report.build_report(state)["research"][0]
        self.assertEqual(row["stance"], "AVOID")
        self.assertEqual(row["rating_reason"], "Avoid: a serious risk is reported.")
        self.assertEqual(row["serious_risk"], risk)
        self.assertEqual(row["would_change"], "Synthetic new evidence.")
        self.assertEqual(row["areas"]["news"]["judgement"], "positive")


class CriticRatingPayloadTest(unittest.TestCase):
    """The critic is told the rating is derived, and receives the areas, serious_risk and rating_reason."""

    def captured_user_payload(self, cards):
        allocation = allocation_for()
        captured = {}

        def responder(role, system, user):
            captured["system"] = system
            captured["payload"] = json.loads(user)
            return {"decision": "APPROVE", "target": None, "feedback": "", "notes": [], "checks": passing_checks()}

        critic.review(FixtureLLM(responder), cards, {s: evidence_for(s) for s in INDEX},
                      {s: tools_for(s) for s in INDEX}, allocation, fake_rationale(allocation["weights"]), False)
        return captured

    def test_payload_carries_areas_serious_risk_and_reason(self):
        cards = {s: analyst.run_analyst(
            FixtureLLM(lambda role, system, user: model_card(s)), s, s, full_evidence(s), full_tools(s))
            for s in INDEX}
        captured = self.captured_user_payload(cards)
        rating_view = captured["payload"]["research"]["MSFT"]["rating"]
        self.assertEqual(rating_view["stance"], "BUY")
        self.assertEqual(rating_view["confidence"], "high")
        self.assertEqual(rating_view["rating_reason"],
                         "Buy: fundamentals, news, price trend and market are positive, with no serious risk.")
        self.assertEqual(rating_view["areas"]["news"]["judgement"], "positive")
        self.assertIsNone(rating_view["serious_risk"])

    def test_old_card_without_rating_fields_still_reviews(self):
        cards = {s: card(s) for s in INDEX}
        captured = self.captured_user_payload(cards)
        rating_view = captured["payload"]["research"]["MSFT"]["rating"]
        self.assertEqual(rating_view["stance"], "BUY")
        self.assertIsNone(rating_view["areas"])
        self.assertIsNone(rating_view["rating_reason"])

    def test_system_prompt_says_stance_is_derived_and_checks_each_area(self):
        captured = self.captured_user_payload({s: card(s) for s in INDEX})
        self.assertIn("derived by fixed rules in Python", captured["system"])
        self.assertIn("stance_consistency (each area judgement fits its findings", captured["system"])


if __name__ == "__main__":
    unittest.main()
