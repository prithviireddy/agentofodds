"""LangGraph workflow for one research run: research, eligibility, allocation, critic, approval and book opening."""
import contextvars
import functools
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from backend.app.agents import critic, eligibility, portfolio
from backend.app.agents.analyst import run_analyst, skill_of
from backend.app.agents.errors import AgentError
from backend.app.agents.profiles import policy_from_dict
from backend.app.agents.report import build_report
from backend.app.contracts.market_data import timestamp
from backend.app.domain.paper import PaperError, opening_plan
from backend.app.llm.port import LLMError
from backend.app.llm.usage import usage_context
from backend.app.v2 import fixture_data
from backend.app.v2.progress import NullProgress
from backend.app.v2.store import BookConflict

RESEARCH_WORKERS = 4  # analyst calls that run at the same time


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
    figures: dict


TOO_FEW_COMPANIES = "Too few companies passed research to build this portfolio. Select more companies."


def _figures(symbol: str, tool_values: dict, news_count) -> dict:
    """The headline numbers for one company. tool_values maps a tool id to its values; a missing value is None."""
    def value(tool_id: str, key: str):
        return (tool_values.get(tool_id) or {}).get(key)

    return {
        "revenue_growth": value(f"tool:fundamentals:{symbol}", "revenue_growth"),
        "news_count": news_count,
        "return_12m": value(f"tool:technicals:{symbol}", "return_12m"),
        "excess_return_vs_benchmark": value(f"tool:market:{symbol}", "excess_return_vs_benchmark"),
    }


def figures_from_data(data, symbols) -> dict:
    """Figures for a new run, taken from the data module's tool values and evidence at the start of the run."""
    stats = data.price_statistics()
    evidence = data.evidence()
    figures = {}
    for symbol in symbols:
        tool_values = {item["id"]: item for item in stats["tools"].get(symbol, [])}
        news_count = sum(1 for item in evidence.get(symbol, []) if skill_of(item["id"]) == "news")
        figures[symbol] = _figures(symbol, tool_values, news_count)
    return figures


def figures_from_state(values: dict) -> dict:
    """Figures for a run saved before figures were stored: read from its sources and its report's news counts."""
    tool_values = {key: entry.get("values") or {} for key, entry in (values.get("sources") or {}).items()
                   if key.startswith("tool:")}
    counts = ((values.get("report") or {}).get("data_sources") or {}).get("news_counts") or {}
    return {symbol: _figures(symbol, tool_values, counts.get(symbol)) for symbol in values.get("symbols") or []}


def initial_state(run_id: str, profile: str, data=fixture_data, symbols=None) -> dict:
    """The state a new run starts from. `symbols` limits research to the chosen companies (default: all of data.SYMBOLS)."""
    chosen = list(symbols) if symbols else list(data.SYMBOLS)
    return {
        "run_id": run_id,
        "profile": profile,
        "symbols": chosen,
        "figures": figures_from_data(data, chosen),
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


def build_graph(llm, store, checkpointer, data=fixture_data, progress=None):
    """Compile the run workflow. Model calls go through `llm`; book writes go through `store`.

    `progress` (a progress.ProgressStore) receives phase, company and call events. None means no reporting.
    """
    tracker = progress if progress is not None else NullProgress()
    stats = data.price_statistics()
    exclusions = stats.get("excluded", {})
    evidence = data.evidence()
    names = data.names()
    fill = data.fill()

    @_guard
    def research(state):
        run_id = state["run_id"]
        target = state.get("revise_target") or ""
        only = target.split(":", 1)[1] if target.startswith("research:") else None
        symbols = [only] if only else state["symbols"]
        feedback = state.get("revise_feedback") if only else None
        cards = dict(state.get("cards") or {})
        sources = dict(state.get("sources") or {})
        tracker.research_started(run_id, symbols)

        def work(symbol):
            tracker.company_started(run_id, symbol)
            try:
                with usage_context(run_id=run_id, symbol=symbol):
                    card = run_analyst(llm, symbol, names[symbol], evidence[symbol], stats["tools"][symbol], feedback)
            except (AgentError, LLMError) as exc:
                # One company's failure becomes a failed card so the other companies still run.
                card = _failed_card(symbol, exc)
            entries = _source_entries(symbol, evidence[symbol], stats["tools"][symbol])
            tracker.company_finished(run_id, symbol, card, entries)
            return card, entries

        # Each task gets its own copy of the context, so usage events keep this run's id and their company.
        with ThreadPoolExecutor(max_workers=RESEARCH_WORKERS) as pool:
            futures = [pool.submit(contextvars.copy_context().run, work, symbol) for symbol in symbols]
            results = [future.result() for future in futures]
        for symbol, (card, entries) in zip(symbols, results):
            cards[symbol] = card  # the chosen order is kept: symbols are walked in order
            sources.update(entries)
        if only is None and all(cards[symbol]["status"] == "failed" for symbol in symbols):
            return {"cards": cards, "sources": sources, **_failure("no_candidates", "Research failed for every company")}
        return {"cards": cards, "sources": sources, "revise_target": None, "revise_feedback": None}

    def check_eligibility(state):
        result = eligibility.check(state["cards"], stats["observation_counts"], state["symbols"], exclusions)
        return {"eligibility": result}

    @_guard
    def allocate(state):
        tracker.allocation_started(state["run_id"])
        try:
            allocation = portfolio.allocate(
                state["profile"], state["eligibility"]["eligible"], timestamp(state["as_of"]),
                stats["covariance"], stats["index"],
            )
        except AgentError as exc:
            if exc.status == "policy_infeasible":
                raise AgentError("policy_infeasible", TOO_FEW_COMPANIES) from exc
            raise
        feedback = state.get("revise_feedback") if state.get("revise_target") == "portfolio" else None
        with usage_context(run_id=state["run_id"]):
            rationale = portfolio.write_rationale(llm, allocation, state["cards"], feedback)
        tracker.allocation_finished(state["run_id"])
        return {"allocation": allocation, "rationale": rationale, "revise_target": None, "revise_feedback": None}

    @_guard
    def review(state):
        run_id = state["run_id"]
        tracker.critic_started(run_id)
        with usage_context(run_id=run_id):
            decision = critic.review(
                llm, state["cards"], evidence, stats["tools"], state["allocation"], state["rationale"],
                state.get("revision_used", False),
            )
        tracker.critic_finished(run_id)
        update = {"critic": decision}
        if decision["decision"] == "APPROVE":
            update.update(status="awaiting_approval", proposal_id=_proposal_id(state))
        elif decision["decision"] == "REVISE":
            tracker.revision_requested(run_id, decision["target"])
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
