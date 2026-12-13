"""Offline tests for the v2 run graph: InMemorySaver, MemoryStore and a scripted FixtureLLM."""
import json
import unittest

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from backend.app.agents.analyst import SKILLS
from backend.app.llm.fixture import FixtureLLM
from backend.app.llm.port import LLMError
from backend.app.v2 import fixture_data
from backend.app.v2.graph import TOO_FEW_COMPANIES, build_graph, initial_state
from backend.app.v2.store import MemoryStore, default_portfolio_id


def avoid_responder(role, system, user):
    """Default behaviour, except JPM and JNJ get an AVOID stance from the analyst."""
    result = fixture_data.default_responder(role, system, user)
    payload = json.loads(user)
    if role == "analyst" and payload["company"] in ("JPM", "JNJ"):
        result = dict(result, stance="AVOID")
    return result


def with_checks(decision):
    """A critic output with the five model checks, all passing (the critic schema requires them)."""
    names = ("evidence_support", "skill_coverage", "stance_consistency", "risk_disclosure", "portfolio_fit")
    return dict(decision, checks=[{"name": name, "result": "pass", "note": "Test check."} for name in names])


def scripted_critic(decisions):
    """Serve the given critic decisions in order, then APPROVE. Analyst calls are counted per company."""
    counts = {"analyst": {}}

    def responder(role, system, user):
        if role == "analyst":
            company = json.loads(user)["company"]
            counts["analyst"][company] = counts["analyst"].get(company, 0) + 1
            return fixture_data.default_responder(role, system, user)
        if role == "critic":
            if decisions:
                return with_checks(decisions.pop(0))
            return with_checks({"decision": "APPROVE", "target": None, "feedback": "", "notes": []})
        return fixture_data.default_responder(role, system, user)

    return responder, counts


class GraphTestCase(unittest.TestCase):
    def make(self, responder=fixture_data.default_responder):
        self.store = MemoryStore()
        self.llm = FixtureLLM(responder)
        self.graph = build_graph(self.llm, self.store, InMemorySaver())
        self.run_id = "run-test-" + self.id().rsplit(".", 1)[-1]
        self.store.create_run(self.run_id, "moderate", "user-a", default_portfolio_id("user-a"))
        return self.graph

    def config(self):
        return {"configurable": {"thread_id": self.run_id}}

    def start(self, profile="moderate"):
        self.graph.invoke(initial_state(self.run_id, profile), self.config())
        return self.graph.get_state(self.config()).values

    def approve(self, proposal_id):
        self.graph.invoke(Command(resume={"approved": True, "proposal_id": proposal_id}), self.config())
        return self.graph.get_state(self.config()).values


class FullFlowTests(GraphTestCase):
    def test_run_waits_for_approval_then_completes_with_book(self):
        self.make()
        state = self.start()
        self.assertEqual(state["status"], "awaiting_approval")
        self.assertTrue(state["proposal_id"])
        self.assertIsNotNone(self.graph.get_state(self.config()).next)

        state = self.approve(state["proposal_id"])
        self.assertEqual(state["status"], "completed")

        report = state["report"]
        self.assertEqual({h["symbol"]: h["weight"] for h in report["allocation"]}, state["allocation"]["weights"])
        balances = state["book"]["plan"]["balances"]
        self.assertEqual(report["book"]["cash"], balances["cash"])
        self.assertEqual(set(report["book"]["holdings"]), set(balances["holdings"]))
        for symbol, holding in balances["holdings"].items():
            self.assertEqual(report["book"]["holdings"][symbol]["quantity"], holding["quantity"])
            self.assertEqual(report["book"]["holdings"][symbol]["cost"], holding["cost"])
        self.assertEqual(self.store.get_book(self.run_id)["proposal_id"], state["proposal_id"])

    def test_state_is_json_plain(self):
        self.make()
        state = self.approve(self.start()["proposal_id"])
        json.dumps(state, sort_keys=True)  # raises if any value is not JSON-plain

    def test_wrong_proposal_is_not_approved_and_no_book(self):
        self.make()
        self.start()
        state = self.approve("not-the-proposal")
        self.assertEqual(state["status"], "not_approved")
        self.assertIsNone(self.store.get_book(self.run_id))


class CriticRevisionTests(GraphTestCase):
    def test_revise_research_once_then_approve(self):
        revise = {"decision": "REVISE", "target": "research:MSFT", "feedback": "Check the MSFT finding.", "notes": []}
        responder, counts = scripted_critic([revise])
        self.make(responder)
        state = self.start()
        self.assertEqual(state["status"], "awaiting_approval")
        self.assertEqual(counts["analyst"]["MSFT"], 2)
        self.assertEqual(self.approve(state["proposal_id"])["status"], "completed")

    def test_revise_twice_is_rejected(self):
        revise = {"decision": "REVISE", "target": "research:MSFT", "feedback": "Again.", "notes": []}
        responder, _ = scripted_critic([revise, revise])
        self.make(responder)
        state = self.start()
        self.assertEqual(state["status"], "rejected")
        self.assertIsNone(self.store.get_book(self.run_id))


def bad_citation_responder(bad_symbol):
    """Default behaviour, except the analyst cites an id that was never supplied for one company."""

    def responder(role, system, user):
        result = fixture_data.default_responder(role, system, user)
        if role == "analyst" and json.loads(user)["company"] == bad_symbol:
            finding = dict(result["findings"][0], citations=["doc:unsupplied:99"])
            result = dict(result, findings=[finding] + result["findings"][1:])
        return result

    return responder


def provider_down_responder(role, system, user):
    if role == "analyst":
        raise LLMError("provider_error", "Provider unavailable.")
    return fixture_data.default_responder(role, system, user)


class ResearchFailureTests(GraphTestCase):
    def test_one_company_failing_is_excluded_and_run_still_awaits_approval(self):
        self.make(bad_citation_responder("MSFT"))
        state = self.start("moderate")
        self.assertEqual(state["status"], "awaiting_approval")
        failed = state["cards"]["MSFT"]
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(failed["findings"], [])
        self.assertEqual(failed["error"]["status"], "invalid_research")
        self.assertEqual(failed["limitations"], ["Research failed: invalid_research"])
        self.assertEqual(state["cards"]["JPM"]["status"], "success")
        self.assertNotIn("MSFT", state["eligibility"]["eligible"])
        self.assertEqual(state["eligibility"]["excluded"]["MSFT"], ["research_failed"])
        self.assertEqual(self.approve(state["proposal_id"])["status"], "completed")

    def test_every_company_failing_fails_run_with_no_candidates(self):
        self.make(provider_down_responder)
        state = self.start("moderate")
        self.assertEqual(state["status"], "failed")
        self.assertEqual(state["error"], {"status": "no_candidates", "message": "Research failed for every company"})
        self.assertEqual({card["status"] for card in state["cards"].values()}, {"failed"})
        self.assertEqual(state["cards"]["JPM"]["error"]["status"], "provider_error")
        self.assertIsNone(self.store.get_book(self.run_id))


class FailureTests(GraphTestCase):
    def test_two_avoid_stances_under_moderate_profile_fail_policy(self):
        self.make(avoid_responder)
        state = self.start("moderate")
        self.assertEqual(state["status"], "failed")
        self.assertEqual(state["error"]["status"], "policy_infeasible")
        self.assertEqual(state["error"]["message"], TOO_FEW_COMPANIES)
        self.assertIsNone(self.store.get_book(self.run_id))


class FourSkillTests(GraphTestCase):
    def test_fixture_run_covers_four_skills_with_checklist_and_report(self):
        self.make()
        state = self.start()
        self.assertEqual(state["status"], "awaiting_approval")
        self.assertTrue(state["eligibility"]["eligible"])
        for symbol in state["eligibility"]["eligible"]:
            skills = {finding["skill"] for finding in state["cards"][symbol]["findings"]}
            self.assertEqual(skills, set(SKILLS), symbol)
        self.assertEqual(len(state["critic"]["checks"]), 6)
        report = self.approve(state["proposal_id"])["report"]
        self.assertEqual(report["data_sources"]["benchmark"], None)
        self.assertEqual(report["critic"]["checks"][-1]["name"], "constraints")
        self.assertEqual(report["research"][0]["name"], "Microsoft")
        self.assertEqual(set(report["research"][0]["findings_by_skill"]), set(SKILLS))


if __name__ == "__main__":
    unittest.main()
