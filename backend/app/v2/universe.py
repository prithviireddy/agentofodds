"""The fixed Phase 2 company universe and date conventions (FEAT-0003)."""

SYMBOLS = ["MSFT", "GOOGL", "AMZN", "WMT", "JPM", "JNJ", "XOM", "CAT", "NEE", "LIN"]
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
}
# The SEC ticker file maps a ticker to whichever entity holds it today. XOM now maps to "ExxonMobil Holdings Corp"
# (CIK 0002115436), which has no 10-K before the cutoff, so the historical issuer is pinned here.
CIK_OVERRIDES = {"XOM": "0000034088"}
CUTOFF = "2025-12-31T23:59:59+00:00"
PRICE_START = "2025-01-02"
PRICE_END = "2025-12-31"
FILL_DATE = "2026-01-02"
FILL_AT = "2026-01-02T21:00:00+00:00"
QUERIES = {
    "overview": "business overview, main products, services and segments",
    "risks": "most important risk factors",
    "performance": "revenue, operating income and profit trends and their drivers",
}
EMBED_MODEL = "openai/text-embedding-3-small"
EMBED_DIMS = 1536
CHUNKER = "words-180-30-v1"
