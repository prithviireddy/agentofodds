"""The fixed v2 company universe (20 companies: the original 10 from FEAT-0003, then 10 more) and date conventions.

SPY is the market benchmark only (see BENCHMARK); it is not a company in the universe.
"""

from datetime import date, timedelta

from backend.app.v2 import settings

SYMBOLS = ["MSFT", "GOOGL", "AMZN", "WMT", "JPM", "JNJ", "XOM", "CAT", "NEE", "LIN",
           "AAPL", "META", "HD", "PG", "V", "LLY", "CVX", "UNP", "DUK", "PLD"]
NAMES = {
    "MSFT": "Microsoft",
    "GOOGL": "Alphabet",
    "AMZN": "Amazon",
    "WMT": "Walmart",
    "JPM": "JPMorgan Chase",
    "JNJ": "Johnson & Johnson",
    "XOM": "Exxon Mobil",
    "CAT": "Caterpillar",
    "NEE": "NextEra Energy",
    "LIN": "Linde",
    "AAPL": "Apple",
    "META": "Meta Platforms",
    "HD": "Home Depot",
    "PG": "Procter & Gamble",
    "V": "Visa",
    "LLY": "Eli Lilly",
    "CVX": "Chevron",
    "UNP": "Union Pacific",
    "DUK": "Duke Energy",
    "PLD": "Prologis",
}
SECTORS = {
    "MSFT": "Information Technology",
    "GOOGL": "Communication Services",
    "AMZN": "Consumer Discretionary",
    "WMT": "Consumer Staples",
    "JPM": "Financials",
    "JNJ": "Health Care",
    "XOM": "Energy",
    "CAT": "Industrials",
    "NEE": "Utilities",
    "LIN": "Materials",
    "AAPL": "Information Technology",
    "META": "Communication Services",
    "HD": "Consumer Discretionary",
    "PG": "Consumer Staples",
    "V": "Financials",
    "LLY": "Health Care",
    "CVX": "Energy",
    "UNP": "Industrials",
    "DUK": "Utilities",
    "PLD": "Real Estate",
}
# Market benchmark for comparisons only, never traded or researched. Stored as Yahoo history, not as a company.
BENCHMARK = "SPY"
# The SEC ticker file maps a ticker to whichever entity holds it today. XOM now maps to "ExxonMobil Holdings Corp"
# (CIK 0002115436), which has no 10-K before the cutoff, so the historical issuer is pinned here.
CIK_OVERRIDES = {"XOM": "0000034088"}


def dates_for(cutoff: str, fill_date: str) -> dict:
    """Every date the run uses, derived from the research cutoff and the paper fill date (both YYYY-MM-DD).

    The price window is 364 days up to the cutoff, news is the 14 days up to it, and the fill is at 21:00 UTC on
    the fill date. The fill must come after the cutoff so the ledger never fills on a research day (FEAT-0006).
    """
    cutoff_day = date.fromisoformat(cutoff)
    fill = date.fromisoformat(fill_date)
    if fill <= cutoff_day:
        raise ValueError(f"fill_date {fill_date} must be after cutoff {cutoff} in config/model_v2.toml")
    return {
        "CUTOFF": f"{cutoff_day.isoformat()}T23:59:59+00:00",
        "PRICE_START": (cutoff_day - timedelta(days=364)).isoformat(),
        "PRICE_END": cutoff_day.isoformat(),
        "FILL_DATE": fill.isoformat(),
        "FILL_AT": f"{fill.isoformat()}T21:00:00+00:00",
        "NEWS_FROM": (cutoff_day - timedelta(days=14)).isoformat(),
    }


def day_label(day: str) -> str:
    """A date for people to read, without a leading zero: 2026-12-09 -> '9 Dec 2026'."""
    value = date.fromisoformat(day)
    return f"{value.day} {value:%b %Y}"


_config = settings.data_config()
_DATES = dates_for(str(_config["cutoff"]), str(_config["fill_date"]))
CUTOFF = _DATES["CUTOFF"]
PRICE_START = _DATES["PRICE_START"]
PRICE_END = _DATES["PRICE_END"]
FILL_DATE = _DATES["FILL_DATE"]
FILL_AT = _DATES["FILL_AT"]
NEWS_FROM = _DATES["NEWS_FROM"]
QUERIES = {
    "overview": "business overview, main products, services and segments",
    "risks": "most important risk factors",
    "performance": "revenue, operating income and profit trends and their drivers",
}
EMBED_MODEL = "openai/text-embedding-3-small"
EMBED_DIMS = 1536
CHUNKER = "words-180-30-v1"
