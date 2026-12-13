"""Rating rules (FEAT-0010): Python derives the stance and confidence from the analyst's area judgements.

Pure functions only. Areas map to judgements, e.g. {"fundamentals": "positive", "news": "mixed", ...}.
"""
import math
from collections import Counter

AREAS = ("fundamentals", "news", "technicals", "market_context")
JUDGEMENTS = ("positive", "mixed", "negative", "no_data")
STANCES = ("BUY", "HOLD", "AVOID")
CONFIDENCES = ("low", "medium", "high")

# Plain-language names used in rating_reason.
AREA_NAMES = {"fundamentals": "fundamentals", "news": "news", "technicals": "price trend", "market_context": "market"}


def derive_stance(areas: dict, serious_risk) -> str:
    """AVOID on negative fundamentals or any serious risk; BUY on positive fundamentals, at least 3 positive areas
    and no serious risk; otherwise HOLD."""
    if areas["fundamentals"] == "negative" or serious_risk is not None:
        return "AVOID"
    positives = sum(1 for area in AREAS if areas[area] == "positive")
    if areas["fundamentals"] == "positive" and positives >= 3:
        return "BUY"
    return "HOLD"


def derive_confidence(areas: dict) -> str:
    """low when two or more areas have no data; high when none is missing and at least 3 share a judgement;
    otherwise medium."""
    judgements = [areas[area] for area in AREAS]
    no_data = judgements.count("no_data")
    if no_data >= 2:
        return "low"
    if no_data == 0 and Counter(judgements).most_common(1)[0][1] >= 3:
        return "high"
    return "medium"


def _join(names: list[str]) -> str:
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def rating_reason(areas: dict, serious_risk, stance: str) -> str:
    """One plain sentence explaining the stance, built in Python from the same inputs as derive_stance."""
    positive = [AREA_NAMES[area] for area in AREAS if areas[area] == "positive"]
    if stance == "BUY":
        return f"Buy: {_join(positive)} are positive, with no serious risk."
    if stance == "AVOID":
        reasons = []
        if areas["fundamentals"] == "negative":
            reasons.append("fundamentals are negative")
        if serious_risk is not None:
            reasons.append("a serious risk is reported")
        return f"Avoid: {' and '.join(reasons)}."
    count = len(positive)
    if count == 0:
        return "Hold: no area is positive."
    if count >= 3:
        state = "have no data" if areas["fundamentals"] == "no_data" else "are mixed"
        return f"Hold: {count} of 4 areas are positive, but fundamentals {state}."
    verb = "is" if count == 1 else "are"
    return f"Hold: only {count} of 4 areas {verb} positive."


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _relation(value: float, reference: float) -> str:
    if value > reference:
        return "above"
    if value < reference:
        return "below"
    return "equal to"


def fixed_judgement(area: str, tools: list[dict]) -> tuple[str, str] | None:
    """Judgement and one-sentence reason for technicals or market_context from the tool values, or None.

    None means a needed value is missing, so the model's judgement stands. Equality is never "above" or "below".
    """
    if area not in ("technicals", "market_context"):
        return None
    item = next((tool for tool in tools if tool.get("skill") == area), None)
    if item is None:
        return None
    if area == "technicals":
        return _technicals(item)
    return _market(item)


def _technicals(item: dict) -> tuple[str, str] | None:
    last, sma50, sma200, ret6 = item.get("last_close"), item.get("sma_50"), item.get("sma_200"), item.get("return_6m")
    if not all(_number(value) for value in (last, sma50, sma200, ret6)):
        return None
    above_both = last > sma50 and last > sma200
    below_both = last < sma50 and last < sma200
    if above_both and ret6 > 0:
        judgement = "positive"
    elif below_both and ret6 < 0:
        judgement = "negative"
    else:
        judgement = "mixed"
    sentence = (f"Last close {last:.2f} is {_relation(last, sma50)} the 50-day average {sma50:.2f} and "
                f"{_relation(last, sma200)} the 200-day average {sma200:.2f}; 6-month return is {ret6:+.1%}.")
    return judgement, sentence


def _market(item: dict) -> tuple[str, str] | None:
    vs_spy, vs_universe = item.get("excess_return_vs_benchmark"), item.get("excess_return_vs_universe")
    if not (_number(vs_spy) and _number(vs_universe)):
        return None
    if vs_spy > 0 and vs_universe > 0:
        judgement = "positive"
    elif vs_spy < 0 and vs_universe < 0:
        judgement = "negative"
    else:
        judgement = "mixed"
    sentence = (f"12-month return differs from SPY by {vs_spy:+.1%} and from the other companies "
                f"by {vs_universe:+.1%}.")
    return judgement, sentence


FUNDAMENTAL_KEYS = ("revenue_latest", "revenue_prior", "net_income_latest", "net_income_prior")


def _change_phrase(latest: float, prior: float) -> str:
    if latest == prior:
        return "was unchanged"
    change = abs(latest / prior - 1)
    return f"rose {change:.1%}" if latest > prior else f"fell {change:.1%}"


def fixed_fundamentals(model_judgement: str, tools: list[dict]) -> tuple[str, str] | None:
    """Python's fundamentals judgement from revenue and net income, or None to keep the model's judgement and why.

    - Net income below zero is always negative.
    - Growth can be shown only when all four values are present and both prior values are above zero.
      Then: revenue and net income both lower -> negative; both higher -> positive is kept from the model
      (a model negative becomes mixed); anything else -> mixed.
    - Without growth, a model positive becomes mixed because growth cannot be shown; other judgements stay.
    """
    item = next((tool for tool in tools if tool.get("skill") == "fundamentals"), None)
    if item is None:
        return None
    rev_latest, rev_prior, ni_latest, ni_prior = (item.get(key) for key in FUNDAMENTAL_KEYS)
    growth_shown = all(_number(value) for value in (rev_latest, rev_prior, ni_latest, ni_prior)) \
        and rev_prior > 0 and ni_prior > 0
    if _number(ni_latest) and ni_latest < 0:
        if not growth_shown:
            return "negative", "Net income is negative in the latest year."
        sentence = (f"Revenue {_change_phrase(rev_latest, rev_prior)} and net income "
                    f"{_change_phrase(ni_latest, ni_prior)} from the year before. Net income is negative in the "
                    "latest year.")
        return "negative", sentence
    if not growth_shown:
        if model_judgement == "positive":
            return "mixed", "Revenue or net income growth cannot be shown from the supplied figures."
        return None
    sentence = (f"Revenue {_change_phrase(rev_latest, rev_prior)} and net income "
                f"{_change_phrase(ni_latest, ni_prior)} from the year before.")
    if rev_latest < rev_prior and ni_latest < ni_prior:
        return "negative", sentence
    if rev_latest > rev_prior and ni_latest > ni_prior:
        return ("mixed", sentence) if model_judgement == "negative" else None
    return "mixed", sentence
