"""Synthetic fixture data for the offline walking skeleton. All values are invented for testing."""
import hashlib
import json
from datetime import date
from decimal import Decimal

from backend.app.agents import critic
from backend.app.agents.analyst import SKILLS, skill_of
from backend.app.contracts.market_data import DailyClose, timestamp
from backend.app.domain.numerical_inputs import PriceInput
from backend.app.domain.statistics import calculate_price_statistics
from backend.app.v2 import research_tools, universe
from backend.app.v2.settings import ROOT

SYMBOLS = ["MSFT", "JPM", "JNJ"]
WORKFLOW_PATH = ROOT / "fixtures/workflow_demo.json"
FILL_PATH = ROOT / "fixtures/paper_fills.json"
# Fixture rating (FEAT-0010): the stance is derived in Python from these area judgements. technicals and
# market_context have no benchmark or 200-day history in this fixture, so the scripted judgements stand.
AREA_JUDGEMENTS = {
    "MSFT": {"fundamentals": "positive", "news": "positive", "technicals": "positive", "market_context": "positive"},
    "JPM": {"fundamentals": "mixed", "news": "positive", "technicals": "mixed", "market_context": "mixed"},
    "JNJ": {"fundamentals": "mixed", "news": "positive", "technicals": "mixed", "market_context": "mixed"},
}
STANCES = {"MSFT": "BUY", "JPM": "HOLD", "JNJ": "HOLD"}
AVAILABILITY = "synthetic fixture closes"
# Invented annual figures in USD (latest fiscal year, prior fiscal year). None means the metric is unavailable.
FIXTURE_FINANCIALS = {
    "MSFT": {"revenue": (2_100_000_000, 1_900_000_000), "net_income": (800_000_000, 700_000_000),
             "operating_cash_flow": (900_000_000, 820_000_000), "equity": 2_000_000_000,
             "long_term_debt": 400_000_000},
    "JPM": {"revenue": None, "net_income": (600_000_000, 520_000_000),
            "operating_cash_flow": (700_000_000, 650_000_000), "equity": 1_500_000_000,
            "long_term_debt": 900_000_000},
    "JNJ": {"revenue": (1_000_000_000, 950_000_000), "net_income": (200_000_000, 210_000_000),
            "operating_cash_flow": (300_000_000, 280_000_000), "equity": 1_200_000_000,
            "long_term_debt": 300_000_000},
}
SKILL_TEXTS = {
    "fundamentals": "Synthetic company figures show the reported trend for the latest fiscal year.",
    "news": "Synthetic headlines in the window are mostly positive.",
    "technicals": "Synthetic price path is judged against its moving average and recent momentum.",
    "market_context": "Synthetic return is compared with the benchmark and the other companies.",
}


def _workflow_bytes() -> bytes:
    return WORKFLOW_PATH.read_bytes()


def _workflow() -> dict:
    return json.loads(_workflow_bytes())


def _companies() -> dict:
    return {company["symbol"]: company for company in _workflow()["companies"]}


def _closes(symbol: str) -> dict[str, str]:
    """Date -> close for the fixture sessions of one company."""
    data = _workflow()
    return dict(zip(data["sessions"], _companies()[symbol]["closes"]))


def as_of():
    """Decision cutoff from the workflow fixture, as a timezone-aware datetime."""
    return timestamp(_workflow()["as_of"])


def dates() -> dict:
    """Cutoff, price window and fill date of the synthetic workflow (in memory, same values as data_info)."""
    info = data_info()
    return {"cutoff": info["cutoff"], "price_window": info["price_window"], "fill_date": info["fill_date"]}


def data_label() -> str:
    """Shown on every run so nobody mistakes the invented evidence for real data."""
    return "Synthetic test data"


def names() -> dict[str, str]:
    """Company names for the selected symbols."""
    companies = _companies()
    return {symbol: companies[symbol]["name"] for symbol in SYMBOLS}


def _news_item(symbol: str, name: str, published: str) -> dict:
    headline = f"Synthetic headline about {name}"
    return {
        "id": f"news:{symbol}:1",
        "skill": "news",
        "text": f"{headline} — invented coverage for testing.",
        "source": {"kind": "news", "publisher": "Fixture", "published": published, "headline": headline, "url": ""},
    }


def evidence() -> dict[str, list[dict]]:
    """One synthetic evidence document and one synthetic news item per symbol, with stable ids."""
    text = _workflow()["evidence_text"]
    published = as_of().date().isoformat()
    return {symbol: [{"id": f"doc:{symbol}:1", "text": text}, _news_item(symbol, names()[symbol], published)]
            for symbol in SYMBOLS}


def _ratio(numerator, denominator):
    if numerator is None or not denominator:
        return None
    return round(numerator / denominator, 6)


def _change(latest, prior):
    if latest is None or not prior:
        return None
    return round(latest / prior - 1, 6)


def _fundamentals_item(symbol: str) -> dict:
    raw = FIXTURE_FINANCIALS[symbol]
    revenue_latest, revenue_prior = raw["revenue"] or (None, None)
    net_latest, net_prior = raw["net_income"]
    cash_latest, cash_prior = raw["operating_cash_flow"]
    values = {
        "revenue_latest": revenue_latest, "revenue_prior": revenue_prior,
        "revenue_growth": _change(revenue_latest, revenue_prior),
        "net_income_latest": net_latest, "net_income_prior": net_prior,
        "net_margin": _ratio(net_latest, revenue_latest),
        "operating_cash_flow_latest": cash_latest, "operating_cash_flow_prior": cash_prior,
        "operating_cash_flow_growth": _change(cash_latest, cash_prior),
        "equity_latest": raw["equity"], "long_term_debt_latest": raw["long_term_debt"],
        "debt_to_equity": _ratio(raw["long_term_debt"], raw["equity"]),
    }
    values = {key: None if value is None else float(value) for key, value in values.items()}
    return {"id": f"tool:fundamentals:{symbol}", "skill": "fundamentals",
            "latest_period_end": "2024-12-31", "prior_period_end": "2023-12-31", "filed": "2025-01-20",
            **values, "unavailable": [key for key, value in values.items() if value is None]}


def price_statistics() -> dict:
    """Covariance, per-symbol tool items computed from the fixture closes, and the exclusions (none)."""
    data = _workflow()
    companies = _companies()
    cutoff = timestamp(data["as_of"])
    digest = hashlib.sha256(_workflow_bytes()).hexdigest()
    bars = tuple(
        DailyClose(symbol, date.fromisoformat(day), Decimal(close), timestamp(day + "T22:00:00Z"), f"fixture:{symbol}:{day}")
        for symbol in SYMBOLS
        for day, close in zip(data["sessions"], companies[symbol]["closes"])
    )
    prices = PriceInput(1, cutoff, tuple(SYMBOLS), "fixture", "synthetic", "none", "USD", cutoff,
                        digest, "verified", bars, (), "success").validate()
    stats = calculate_price_statistics(prices)
    index = list(stats.symbols)
    observations = {symbol: stats.observation_count for symbol in index}
    technicals = {symbol: research_tools.technicals(symbol, _closes(symbol), AVAILABILITY) for symbol in SYMBOLS}
    universe_returns = {symbol: item["return_12m"] for symbol, item in technicals.items()}
    tools = {
        symbol: [
            _fundamentals_item(symbol),
            technicals[symbol],
            research_tools.market_context(symbol, universe.SECTORS.get(symbol), _closes(symbol), None,
                                          universe_returns),
        ]
        for symbol in SYMBOLS
    }
    return {"index": index, "covariance": [list(row) for row in stats.covariance],
            "observation_counts": observations, "tools": tools, "excluded": {}}


def data_info() -> dict:
    """Synthetic data description in the same shape as the snapshot data (no benchmark, no filings)."""
    sessions = _workflow()["sessions"]
    return {
        "cutoff": as_of().date().isoformat(),
        "price_window": [sessions[0], sessions[-1]],
        "fill_date": fill()["execution_at"][:10],
        "benchmark": None,
        "filings": {symbol: None for symbol in SYMBOLS},
        "news_counts": {symbol: 1 for symbol in SYMBOLS},
        "availability": AVAILABILITY,
    }


def fill() -> dict:
    """Synthetic fill prices and fee settings in the shape opening_plan expects."""
    data = json.loads(FILL_PATH.read_bytes())
    execution_at = timestamp(data["execution_at"]).isoformat()
    return {
        "execution_at": execution_at,
        "fee_bps": data["fee_bps"],
        "corporate_actions": data["corporate_actions"],
        "quotes": {
            symbol: {"price": data["prices"][symbol], "at": execution_at, "source_id": f"fixture-fill:{symbol}"}
            for symbol in SYMBOLS
        },
    }


def _analyst_card(payload: dict) -> dict:
    """The analyst output for the fixture: area judgements, one finding per skill that has data, citing that skill's items.

    10-K passages count as fundamentals. The stance and confidence are not returned; Python derives them.
    """
    groups = {}
    for item in payload["evidence"] + payload["tools"]:
        groups.setdefault(skill_of(item["id"]) or "fundamentals", []).append(item["id"])
    findings = [{"skill": skill, "text": SKILL_TEXTS[skill], "citations": groups[skill]}
                for skill in SKILLS if skill in groups]
    judgements = AREA_JUDGEMENTS.get(payload["company"], {})
    areas = {skill: {"judgement": judgements.get(skill, "mixed"), "why": f"Synthetic {skill} evidence is {judgements.get(skill, 'mixed')}."}
             for skill in SKILLS}
    return {
        "company": payload["company"],
        "status": "success",
        "areas": areas,
        "serious_risk": None,
        "would_change": "Synthetic fixture: real evidence on this company would be needed to change the view.",
        "findings": findings,
        "risks": ["Fixture data is invented for testing."],
        "limitations": ["Synthetic evidence; not real company information."],
    }


def default_responder(role: str, system: str, user: str) -> dict:
    """Scripted stand-in for the model. It only uses ids and numbers that are present in the request."""
    payload = json.loads(user)
    if role == "analyst":
        return _analyst_card(payload)
    if role == "rationale":
        holdings = []
        for symbol in payload["weights"]:
            stance = payload["research"].get(symbol, {}).get("stance")
            holdings.append({
                "symbol": symbol,
                "recommendation": "BUY" if stance == "BUY" else "HOLD",
                "reason": "Research stance and diversification support this holding.",
            })
        return {"summary": "Allocation follows the minimum-variance optimiser within the chosen profile.",
                "holdings": holdings}
    if role == "critic":
        checks = [{"name": name, "result": "pass", "note": "Fixture check."} for name in critic.CHECK_NAMES]
        return {"decision": "APPROVE", "target": None, "feedback": "", "notes": [], "checks": checks}
    raise ValueError(f"Unknown agent role: {role}")
