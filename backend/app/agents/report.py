"""Final report assembled in Python from the completed run state. No model text is used for numbers."""

from backend.app.domain.paper import display

TITLE = "Agent of Odds research and paper portfolio"


def build_report(state: dict) -> dict:
    """Return the user-facing report for a completed run."""
    cards = state["cards"]
    allocation = state["allocation"]
    rationale = state["rationale"]
    critic = state["critic"]
    reasons = {holding["symbol"]: holding for holding in rationale["holdings"]}

    research = []
    for symbol in state["symbols"]:
        card = cards[symbol]
        research.append({
            "symbol": symbol,
            "stance": card["stance"],
            "confidence": card["confidence"],
            "findings": card["findings"],
            "risks": card["risks"],
        })

    holdings = []
    for symbol, weight in allocation["weights"].items():
        holdings.append({
            "symbol": symbol,
            "weight": weight,
            "amount": allocation["amounts"][symbol],
            "recommendation": reasons[symbol]["recommendation"],
            "reason": reasons[symbol]["reason"],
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
        "critic": {"decision": critic["decision"], "feedback": critic["feedback"]},
        "book": book,
    }
