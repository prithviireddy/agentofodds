"""Risk profiles and the investment policy each one maps to."""
from datetime import datetime
from decimal import Decimal

from backend.app.agents.errors import AgentError
from backend.app.domain.policy import InvestmentPolicy, PolicyError

CAPITAL = "100000"

PROFILES = {
    "conservative": {"max_asset_weight": "0.30", "min_cash_weight": "0.20", "max_cash_weight": "0.40"},
    "moderate": {"max_asset_weight": "0.40", "min_cash_weight": "0.10", "max_cash_weight": "0.20"},
    "aggressive": {"max_asset_weight": "0.50", "min_cash_weight": "0.00", "max_cash_weight": "0.10"},
}


def policy_for(profile: str, symbols: list[str], as_of: datetime) -> InvestmentPolicy:
    """Build and validate the policy for a profile and eligible symbols.

    Raises AgentError("policy_infeasible") when the profile is unknown or cannot be met.
    """
    if profile not in PROFILES:
        raise AgentError("policy_infeasible", f"Unknown risk profile: {profile}")
    if not symbols:
        raise AgentError("policy_infeasible", "No eligible companies were supplied for the policy")
    bounds = PROFILES[profile]
    policy = InvestmentPolicy(
        schema_version=1,
        policy_id=f"profile-{profile}",
        as_of=as_of,
        symbols=tuple(symbols),
        capital=Decimal(CAPITAL),
        currency="USD",
        objective="minimum_variance",
        min_asset_weight=Decimal("0"),
        max_asset_weight=Decimal(bounds["max_asset_weight"]),
        min_cash_weight=Decimal(bounds["min_cash_weight"]),
        max_cash_weight=Decimal(bounds["max_cash_weight"]),
        review_frequency="manual",
    )
    try:
        policy.validate()
    except PolicyError as exc:
        count = len(symbols)
        noun = "company" if count == 1 else "companies"
        raise AgentError(
            "policy_infeasible",
            f"The {profile} profile cannot be met with {count} eligible {noun}: {exc}. "
            "Choose a less strict profile.",
        ) from exc
    return policy


def policy_to_dict(policy: InvestmentPolicy) -> dict:
    """Plain JSON form of a policy: decimals as strings, timestamps as ISO text."""
    return {
        "schema_version": policy.schema_version,
        "policy_id": policy.policy_id,
        "as_of": policy.as_of.isoformat(),
        "symbols": list(policy.symbols),
        "capital": str(policy.capital),
        "currency": policy.currency,
        "objective": policy.objective,
        "min_asset_weight": str(policy.min_asset_weight),
        "max_asset_weight": str(policy.max_asset_weight),
        "min_cash_weight": str(policy.min_cash_weight),
        "max_cash_weight": str(policy.max_cash_weight),
        "review_frequency": policy.review_frequency,
    }


def policy_from_dict(data: dict) -> InvestmentPolicy:
    """Inverse of policy_to_dict. The result is validated."""
    policy = InvestmentPolicy(
        schema_version=data["schema_version"],
        policy_id=data["policy_id"],
        as_of=datetime.fromisoformat(data["as_of"]),
        symbols=tuple(data["symbols"]),
        capital=Decimal(data["capital"]),
        currency=data["currency"],
        objective=data["objective"],
        min_asset_weight=Decimal(data["min_asset_weight"]),
        max_asset_weight=Decimal(data["max_asset_weight"]),
        min_cash_weight=Decimal(data["min_cash_weight"]),
        max_cash_weight=Decimal(data["max_cash_weight"]),
        review_frequency=data["review_frequency"],
    )
    return policy.validate()
