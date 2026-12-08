"""Deterministic eligibility gate between research and allocation."""

MIN_OBSERVATIONS = 2


def check(cards: dict[str, dict], observation_counts: dict[str, int], symbols: list[str],
          data_exclusions: dict[str, list[str]] | None = None) -> dict:
    """Return the eligible symbols (in the given order) and the reasons each other symbol was excluded.

    data_exclusions holds data-coverage reasons from the data source (e.g. missing_data), merged into the reasons.
    """
    data_exclusions = data_exclusions or {}
    eligible = []
    excluded = {}
    for symbol in symbols:
        card = cards.get(symbol)
        reasons = []
        status = card.get("status") if card is not None else None
        if status == "failed":
            reasons.append("research_failed")  # the analyst call or its output failed; the card carries no stance
        elif status != "success":
            reasons.append("research_not_successful")
        if card is not None and status != "failed" and card.get("stance") == "AVOID":
            reasons.append("stance_avoid")
        if symbol in data_exclusions:
            reasons.extend(data_exclusions[symbol])  # a data-coverage reason explains the missing returns
        elif observation_counts.get(symbol, 0) < MIN_OBSERVATIONS:
            reasons.append("too_few_returns")
        if reasons:
            excluded[symbol] = reasons
        else:
            eligible.append(symbol)
    return {"eligible": eligible, "excluded": excluded}
