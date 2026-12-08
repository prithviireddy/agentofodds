"""Deterministic eligibility gate between research and allocation."""

MIN_OBSERVATIONS = 2


def check(cards: dict[str, dict], observation_counts: dict[str, int], symbols: list[str]) -> dict:
    """Return the eligible symbols (in the given order) and the reasons each other symbol was excluded."""
    eligible = []
    excluded = {}
    for symbol in symbols:
        card = cards.get(symbol)
        reasons = []
        if card is None or card.get("status") != "success":
            reasons.append("research_not_successful")
        if card is not None and card.get("stance") == "AVOID":
            reasons.append("stance_avoid")
        if observation_counts.get(symbol, 0) < MIN_OBSERVATIONS:
            reasons.append("too_few_returns")
        if reasons:
            excluded[symbol] = reasons
        else:
            eligible.append(symbol)
    return {"eligible": eligible, "excluded": excluded}
