"""Final report assembled in Python from the completed run state. No model text is used for numbers."""

from decimal import Decimal

from backend.app.agents import analyst
from backend.app.domain.paper import display
from backend.app.v2 import universe

TITLE = "Agent of Odds research and paper portfolio"
NOT_HELD_REASON = "Not held (optimiser weight 0)"
LIMITATIONS = [
    "Research uses only data dated on or before 31 Dec 2025, but the AI model may already know later events "
    "from its training.",
    "Price availability uses a proxy (close known at 22:00 UTC).",
    "Paper portfolio only; not investment advice.",
    "News covers about two weeks (15–31 Dec 2025) from the free Finnhub plan.",
]


def build_report(state: dict) -> dict:
    """Return the user-facing report for a completed run.

    Runs saved before Phase 4 lack some fields (names, data_info, critic notes and checks); they render with defaults.
    """
    cards = state["cards"]
    allocation = state["allocation"]
    rationale = state["rationale"]
    critic = state["critic"]
    names = state.get("names", {})
    reasons = {holding["symbol"]: holding for holding in rationale["holdings"]}

    research = []
    for symbol in state["symbols"]:
        card = cards[symbol]
        findings = card["findings"]
        research.append({
            "symbol": symbol,
            "name": names.get(symbol, symbol),
            "sector": universe.SECTORS.get(symbol),
            "status": card.get("status"),
            "stance": card["stance"],
            "confidence": card["confidence"],
            "findings": findings,
            "findings_by_skill": {
                skill: [finding for finding in findings if finding["skill"] == skill]
                for skill in analyst.SKILLS
                if any(finding["skill"] == skill for finding in findings)
            },
            "risks": card["risks"],
            "limitations": card.get("limitations", []),
        })

    holdings = []
    for symbol, weight in allocation["weights"].items():
        held = Decimal(weight) > 0
        holdings.append({
            "symbol": symbol,
            "weight": weight,
            "amount": allocation["amounts"][symbol],
            "held": held,
            "recommendation": reasons[symbol]["recommendation"] if held else None,
            "reason": reasons[symbol]["reason"] if held else NOT_HELD_REASON,
        })

    book = None
    if state.get("book"):
        plan = state["book"]["plan"]
        balances = plan["balances"]
        book = {
            "proposal_id": state["book"]["proposal_id"],
            "execution_at": plan["execution_at"],
            "cash": balances["cash"],
            "cash_display": display(balances["cash"], 2),
            "holdings": {
                symbol: {
                    **holding,
                    "quantity_display": display(holding["quantity"], 6),
                    "cost_display": display(holding["cost"], 2),
                }
                for symbol, holding in balances["holdings"].items()
            },
        }

    return {
        "title": TITLE,
        "profile": state["profile"],
        "as_of": state["as_of"],
        "research": research,
        "excluded": state["eligibility"]["excluded"],
        "allocation": holdings,
        "cash": {"weight": allocation["cash_weight"], "amount": allocation["cash_amount"]},
        "volatility": allocation["volatility"],
        "summary": rationale["summary"],
        "critic": {
            "decision": critic["decision"],
            "feedback": critic.get("feedback", ""),
            "notes": critic.get("notes", []),
            "checks": critic.get("checks"),
        },
        "data_sources": state.get("data_info"),
        "limitations": list(LIMITATIONS),
        "skills": list(analyst.SKILLS),
        "book": book,
    }
