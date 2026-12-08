"""Synthetic fixture data for the offline walking skeleton. All values are invented for testing."""
import hashlib
import json
from datetime import date
from decimal import Decimal

from backend.app.contracts.market_data import DailyClose, timestamp
from backend.app.domain.numerical_inputs import PriceInput
from backend.app.domain.statistics import calculate_price_statistics
from backend.app.v2.settings import ROOT

SYMBOLS = ["MSFT", "JPM", "JNJ"]
WORKFLOW_PATH = ROOT / "fixtures/workflow_demo.json"
FILL_PATH = ROOT / "fixtures/paper_fills.json"
STANCES = {"MSFT": "BUY", "JPM": "HOLD", "JNJ": "BUY"}


def _workflow_bytes() -> bytes:
    return WORKFLOW_PATH.read_bytes()


def _workflow() -> dict:
    return json.loads(_workflow_bytes())


def _companies() -> dict:
    return {company["symbol"]: company for company in _workflow()["companies"]}


def as_of():
    """Decision cutoff from the workflow fixture, as a timezone-aware datetime."""
    return timestamp(_workflow()["as_of"])


def data_label() -> str:
    """Shown on every run so nobody mistakes the invented evidence for real data."""
    return "Synthetic test data"


def names() -> dict[str, str]:
    """Company names for the selected symbols."""
    companies = _companies()
    return {symbol: companies[symbol]["name"] for symbol in SYMBOLS}


def evidence() -> dict[str, list[dict]]:
    """One synthetic evidence document per symbol, with a stable id."""
    text = _workflow()["evidence_text"]
    return {symbol: [{"id": f"doc:{symbol}:1", "text": text}] for symbol in SYMBOLS}


def price_statistics() -> dict:
    """Covariance and per-symbol tool results computed by the v1 statistics code from the fixture closes."""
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
    tools = {}
    for position, symbol in enumerate(index):
        tools[symbol] = [{
            "id": f"tool:prices:{symbol}",
            "observation_count": stats.observation_count,
            "mean_simple_return": round(stats.mean_simple_return[position], 6),
            "sample_volatility": round(stats.sample_volatility[position], 6),
            "cumulative_return": round(stats.cumulative_return[position], 6),
        }]
    return {"index": index, "covariance": [list(row) for row in stats.covariance],
            "observation_counts": observations, "tools": tools}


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


def default_responder(role: str, system: str, user: str) -> dict:
    """Scripted stand-in for the model. It only uses ids and numbers that are present in the request."""
    payload = json.loads(user)
    if role == "analyst":
        ids = [item["id"] for item in payload["evidence"][:1] + payload["tools"][:1]]
        return {
            "company": payload["company"],
            "status": "success",
            "stance": STANCES.get(payload["company"], "HOLD"),
            "confidence": "medium",
            "findings": [{
                "skill": "fundamentals",
                "text": "Synthetic filing passage reports a revenue change during the quarter.",
                "citations": ids,
            }],
            "risks": ["Fixture data is invented for testing."],
            "limitations": ["Synthetic evidence; not real company information."],
        }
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
        return {"decision": "APPROVE", "target": None, "feedback": "", "notes": []}
    raise ValueError(f"Unknown agent role: {role}")
