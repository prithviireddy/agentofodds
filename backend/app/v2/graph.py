"""LangGraph workflow for one research run: research, eligibility, allocation, critic, approval and book opening."""
import functools
import hashlib
import json
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from backend.app.agents import critic, eligibility, portfolio
from backend.app.agents.analyst import run_analyst
from backend.app.agents.errors import AgentError
from backend.app.agents.profiles import policy_from_dict
from backend.app.agents.report import build_report
from backend.app.contracts.market_data import timestamp
from backend.app.domain.paper import PaperError, opening_plan
from backend.app.llm.port import LLMError
from backend.app.v2 import fixture_data
from backend.app.v2.store import BookConflict


class RunState(TypedDict, total=False):
    """Graph state. Every field is JSON-plain so checkpoints can be stored in Postgres."""

    run_id: str
    profile: str
    symbols: list
    as_of: str
    cards: dict
    eligibility: dict
    allocation: dict
    rationale: dict
    critic: dict
    revision_used: bool
    revise_target: str | None
    revise_feedback: str | None
    proposal_id: str | None
    status: str
    error: dict | None
    book: dict | None
    report: dict | None
    sources: dict
    data_label: str
    data_info: dict
    names: dict


def initial_state(run_id: str, profile: str, data=fixture_data) -> dict:
    """The state a new run starts from."""
    return {
        "run_id": run_id,
        "profile": profile,
        "symbols": list(data.SYMBOLS),
        "as_of": data.as_of().isoformat(),
        "cards": {},
        "sources": {},
        "data_label": data.data_label(),
        "data_info": data.data_info(),
        "names": data.names(),
        "revision_used": False,
        "revise_target": None,
        "revise_feedback": None,
        "proposal_id": None,
        "status": "running",
        "error": None,
        "book": None,
        "report": None,
    }


def _source_entries(symbol: str, evidence: list[dict], tools: list[dict]) -> dict:
    """Every item shown to the analyst, keyed by its citation id, so a citation can be opened later."""
    entries = {}
    for item in evidence:
        entries[item["id"]] = {"symbol": symbol, **item.get("source", {}), "text": item["text"]}
    for tool in tools:
        entries[tool["id"]] = {"symbol": symbol, "values": {key: value for key, value in tool.items() if key != "id"}}
    return entries


def _failed_card(symbol: str, exc: Exception) -> dict:
    """The card stored for a company whose research call or output failed."""
    return {
        "company": symbol,
        "status": "failed",
        "stance": "AVOID",
        "confidence": "low",
        "findings": [],
        "risks": [],
        "limitations": [f"Research failed: {exc.status}"],
        "error": {"status": exc.status, "message": str(exc)},
    }


def _failure(status: str, message: str) -> dict:
    return {"status": "failed", "error": {"status": status, "message": message}}


def _guard(node):
    """Turn expected domain and provider failures into a failed run instead of an exception."""

    @functools.wraps(node)
    def guarded(state):
        try:
            return node(state)
        except (AgentError, LLMError, PaperError) as exc:
            return _failure(exc.status, str(exc))
        except BookConflict as exc:
            return _failure("book_conflict", str(exc))

    return guarded


def _is_failed(state: dict) -> bool:
    return state.get("status") == "failed"


def _proposal_id(state: dict) -> str:
    """Stable identity of the allocation the user is asked to approve."""
    allocation = state["allocation"]
    body = {
        "run_id": state["run_id"],
        "policy": allocation["policy"],
        "weights": allocation["weights"],
        "cash_weight": allocation["cash_weight"],
    }
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def build_graph(llm, store, checkpointer, data=fixture_data):
    """Compile the run workflow. Model calls go through `llm`; book writes go through `store`."""
    stats = data.price_statistics()
    exclusions = stats.get("excluded", {})
    evidence = data.evidence()
    names = data.names()
    fill = data.fill()

    @_guard
    def research(state):
        target = state.get("revise_target") or ""
        only = target.split(":", 1)[1] if target.startswith("research:") else None
        symbols = [only] if only else state["symbols"]
        feedback = state.get("revise_feedback") if only else None
        cards = dict(state.get("cards") or {})
        sources = dict(state.get("sources") or {})
        for symbol in symbols:
            try:
                cards[symbol] = run_analyst(
                    llm, symbol, names[symbol], evidence[symbol], stats["tools"][symbol], feedback)
            except (AgentError, LLMError) as exc:
                # One company's failure becomes a failed card so the other companies still run.
                cards[symbol] = _failed_card(symbol, exc)
            sources.update(_source_entries(symbol, evidence[symbol], stats["tools"][symbol]))
        if only is None and all(cards[symbol]["status"] == "failed" for symbol in symbols):
            return {"cards": cards, "sources": sources, **_failure("no_candidates", "Research failed for every company")}
        return {"cards": cards, "sources": sources, "revise_target": None, "revise_feedback": None}

    def check_eligibility(state):
        result = eligibility.check(state["cards"], stats["observation_counts"], state["symbols"], exclusions)
        return {"eligibility": result}

    @_guard
    def allocate(state):
        allocation = portfolio.allocate(
            state["profile"], state["eligibility"]["eligible"], timestamp(state["as_of"]),
            stats["covariance"], stats["index"],
        )
        feedback = state.get("revise_feedback") if state.get("revise_target") == "portfolio" else None
        rationale = portfolio.write_rationale(llm, allocation, state["cards"], feedback)
        return {"allocation": allocation, "rationale": rationale, "revise_target": None, "revise_feedback": None}

    @_guard
    def review(state):
        decision = critic.review(
            llm, state["cards"], evidence, stats["tools"], state["allocation"], state["rationale"],
            state.get("revision_used", False),
        )
        update = {"critic": decision}
        if decision["decision"] == "APPROVE":
            update.update(status="awaiting_approval", proposal_id=_proposal_id(state))
        elif decision["decision"] == "REVISE":
            update.update(revision_used=True, revise_target=decision["target"], revise_feedback=decision["feedback"])
        else:
            update["status"] = "rejected"
        return update

    def await_approval(state):
        # No side effects here: LangGraph re-runs this node from its start when it is resumed.
        decision = interrupt({"proposal_id": state["proposal_id"]})
        approved = decision == {"approved": True, "proposal_id": state["proposal_id"]}
        return {"status": "approved" if approved else "not_approved"}

    @_guard
    def open_book(state):
        allocation = state["allocation"]
        eligible = state["eligibility"]["eligible"]
        plan = opening_plan(
            policy_from_dict(allocation["policy"]),
            portfolio.portfolio_result(allocation),
            execution_at=timestamp(fill["execution_at"]),
            quotes={symbol: fill["quotes"][symbol] for symbol in eligible},
            fee_bps=fill["fee_bps"],
            corporate_actions=fill["corporate_actions"],
        )
        return {"book": store.open_book(state["run_id"], state["proposal_id"], plan)}

    def make_report(state):
        return {"report": build_report(state), "status": "completed"}

    def route_critic(state):
        if state.get("status") in ("failed", "rejected"):
            return END
        target = state.get("revise_target")
        if target and target.startswith("research:"):
            return "research"
        if target == "portfolio":
            return "allocate"
        if state.get("status") == "awaiting_approval":
            return "await_approval"
        return END

    builder = StateGraph(RunState)
    builder.add_node("research", research)
    builder.add_node("eligibility", check_eligibility)
    builder.add_node("allocate", allocate)
    builder.add_node("critic", review)
    builder.add_node("await_approval", await_approval)
    builder.add_node("open_book", open_book)
    builder.add_node("report", make_report)

    builder.add_edge(START, "research")
    builder.add_conditional_edges("research", lambda s: END if _is_failed(s) else "eligibility", ["eligibility", END])
    builder.add_edge("eligibility", "allocate")
    builder.add_conditional_edges("allocate", lambda s: END if _is_failed(s) else "critic", ["critic", END])
    builder.add_conditional_edges("critic", route_critic, ["research", "allocate", "await_approval", END])
    builder.add_conditional_edges(
        "await_approval", lambda s: "open_book" if s["status"] == "approved" else END, ["open_book", END])
    builder.add_conditional_edges("open_book", lambda s: END if _is_failed(s) else "report", ["report", END])
    builder.add_edge("report", END)
    return builder.compile(checkpointer=checkpointer)
