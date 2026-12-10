"""Pure calculators for the Phase 4 research tools (FEAT-0005): fundamentals, technicals, market context and news.

No database, network or LLM access. Inputs are snapshot payloads or price windows already chosen by the caller.
Every number is rounded to 6 decimal places and None means "not available" (never guessed).
"""
import math
import re
from datetime import datetime, timezone
from statistics import fmean

from backend.app.v2.universe import BENCHMARK

TRADING_DAYS = 252
RETURN_SESSIONS = {"return_1m": 21, "return_3m": 63, "return_6m": 126}
NEWS_SUMMARY_WORDS = 60
FRESH_DAYS = 400

# Tags are tried in priority order; a series is chosen by its most recent period end, and priority only breaks ties.
# Fallbacks were found in the dev DB: NEE and DUK report total operating revenue under RegulatedAndUnregulated...;
# CAT reports net income attributable to common under NetIncomeLossAvailableToCommonStockholdersBasic (its
# NetIncomeLoss stops in 2010); equity including noncontrolling interest is used only when parent-only equity is
# missing at the period (JNJ, PG, V, CAT); XOM and CVX report long-term debt only under LongTermDebtAndCapitalLeaseObligations.
REVENUE_TAGS = ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet",
                "RegulatedAndUnregulatedOperatingRevenue")
NET_INCOME_TAGS = ("NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic")
OPERATING_CASH_TAG = "NetCashProvidedByUsedInOperatingActivities"
EQUITY_TAGS = ("StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest")
DEBT_TAGS = ("LongTermDebt", "LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations")
METRIC_KEYS = (
    "revenue_latest", "revenue_prior", "revenue_growth",
    "net_income_latest", "net_income_prior", "net_margin",
    "operating_cash_flow_latest", "operating_cash_flow_prior", "operating_cash_flow_growth",
    "equity_latest", "long_term_debt_latest", "debt_to_equity",
)

# Company names used to recognise news about a company (FEAT-0005 news selection). Ticker matching is separate.
NEWS_ALIASES = {
    "MSFT": ["Microsoft"], "GOOGL": ["Alphabet", "Google"], "AMZN": ["Amazon"], "WMT": ["Walmart"],
    "JPM": ["JPMorgan"], "JNJ": ["Johnson & Johnson", "J&J"], "XOM": ["Exxon"], "CAT": ["Caterpillar"],
    "NEE": ["NextEra"], "LIN": ["Linde"], "AAPL": ["Apple"], "META": ["Meta"], "HD": ["Home Depot"],
    "PG": ["Procter"], "V": ["Visa"], "LLY": ["Lilly"], "CVX": ["Chevron"], "UNP": ["Union Pacific"],
    "DUK": ["Duke Energy"], "PLD": ["Prologis"],
}


def _round(value):
    return None if value is None else round(float(value), 6)


def _days_between(earlier: str, later: str) -> int:
    return (datetime.fromisoformat(later) - datetime.fromisoformat(earlier)).days


def _annual_values(facts: dict, tag: str, cutoff: str, flow: bool) -> dict:
    """Map period end -> (value, filed) for 10-K fiscal-year values filed by the cutoff.

    Flow values must cover roughly one year (350-380 days). When one period was filed more than once, the latest
    filing wins.
    """
    entries = facts.get("facts", {}).get("us-gaap", {}).get(tag, {}).get("units", {}).get("USD", [])
    values = {}
    for entry in entries:
        end, filed = entry.get("end"), entry.get("filed")
        if entry.get("form") != "10-K" or entry.get("fp") != "FY" or not end or not filed or filed > cutoff:
            continue
        if flow:
            start = entry.get("start")
            if not start or not 350 <= _days_between(start, end) <= 380:
                continue
        current = values.get(end)
        if current is None or filed > current[1]:
            values[end] = (entry["val"], filed)
    return values


def _best_series(facts: dict, tags, cutoff: str, flow: bool) -> dict:
    """The series of the first tag with the most recent period end."""
    best = {}
    for tag in tags:
        values = _annual_values(facts, tag, cutoff, flow)
        if values and (not best or max(values) > max(best)):
            best = values
    return best


def _series_at(facts: dict, tags, cutoff: str, flow: bool, end) -> dict:
    """The first tag that reports a value at this exact period end."""
    for tag in tags:
        values = _annual_values(facts, tag, cutoff, flow)
        if end is not None and end in values:
            return values
    return {}


def _is_fresh(values: dict, cutoff: str) -> bool:
    return bool(values) and _days_between(max(values), cutoff) <= FRESH_DAYS


def _prior_end(ends, latest: str) -> str | None:
    """The most recent end roughly one year before the latest end, or None."""
    candidates = [end for end in ends if end < latest and 350 <= _days_between(end, latest) <= 380]
    return max(candidates) if candidates else None


def _growth(latest, prior):
    if latest is None or not prior:
        return None
    return _round(latest / prior - 1)


def _ratio(numerator, denominator):
    if numerator is None or not denominator:
        return None
    return _round(numerator / denominator)


def fundamentals(symbol: str, companyfacts: dict, cutoff_date: str) -> dict:
    """Latest and prior fiscal-year figures from SEC company facts, using only 10-K values filed by the cutoff.

    Revenue, net income and operating cash flow must share a period end with the revenue series (or with net income
    when revenue is missing); equity and debt are read at that same period end.
    """
    cutoff = cutoff_date[:10]
    # Companies switch revenue tags over time (MSFT's "Revenues" stops in 2010), so the tag with the most recent
    # period end is used.
    revenue = _best_series(companyfacts, REVENUE_TAGS, cutoff, flow=True)
    net_income = _best_series(companyfacts, NET_INCOME_TAGS, cutoff, flow=True)
    operating_cash = _annual_values(companyfacts, OPERATING_CASH_TAG, cutoff, flow=True)

    # A series whose newest period is more than FRESH_DAYS before the cutoff is stale (NEE's revenue tags stop in
    # 2012) and must not set the reporting period; its metrics are then reported as unavailable.
    anchor_values = revenue if _is_fresh(revenue, cutoff) else net_income
    if not _is_fresh(anchor_values, cutoff):
        anchor_values = {}
    latest = max(anchor_values) if anchor_values else None
    prior = _prior_end(anchor_values, latest) if latest else None
    equity = _series_at(companyfacts, EQUITY_TAGS, cutoff, False, latest)
    debt = _series_at(companyfacts, DEBT_TAGS, cutoff, False, latest)

    def at(values, end):
        return None if end is None or end not in values else values[end][0]

    result = {
        "id": f"tool:fundamentals:{symbol}",
        "skill": "fundamentals",
        "latest_period_end": latest,
        "prior_period_end": prior,
        "filed": anchor_values[latest][1] if latest else None,
        "revenue_latest": at(revenue, latest),
        "revenue_prior": at(revenue, prior),
        "net_income_latest": at(net_income, latest),
        "net_income_prior": at(net_income, prior),
        "operating_cash_flow_latest": at(operating_cash, latest),
        "operating_cash_flow_prior": at(operating_cash, prior),
        "equity_latest": at(equity, latest),
        "long_term_debt_latest": at(debt, latest),
    }
    result["revenue_growth"] = _growth(result["revenue_latest"], result["revenue_prior"])
    result["operating_cash_flow_growth"] = _growth(result["operating_cash_flow_latest"],
                                                   result["operating_cash_flow_prior"])
    result["net_margin"] = _ratio(result["net_income_latest"], result["revenue_latest"])
    result["debt_to_equity"] = _ratio(result["long_term_debt_latest"], result["equity_latest"])
    for key in METRIC_KEYS:
        result[key] = _round(result[key])
    result["unavailable"] = [key for key in METRIC_KEYS if result[key] is None]
    return result


def _sessions_return(closes: list[float], sessions: int):
    if len(closes) <= sessions or closes[-1 - sessions] == 0:
        return None
    return closes[-1] / closes[-1 - sessions] - 1


def _window_return(closes: list[float]):
    """First-to-last close in the window."""
    if len(closes) < 2 or closes[0] == 0:
        return None
    return closes[-1] / closes[0] - 1


def _daily_returns(closes: list[float]) -> list[float]:
    return [later / earlier - 1 for earlier, later in zip(closes, closes[1:]) if earlier != 0]


def _sorted_closes(closes: dict[str, str]) -> list[float]:
    return [float(closes[day]) for day in sorted(closes)]


def technicals(symbol: str, closes: dict[str, str], availability: str) -> dict:
    """Moving averages, momentum, drawdown and volatility from date -> close strings inside the price window."""
    prices = _sorted_closes(closes)
    count = len(prices)
    last = prices[-1] if prices else None
    sma_50 = fmean(prices[-50:]) if count >= 50 else None
    sma_200 = fmean(prices[-200:]) if count >= 200 else None
    returns = _daily_returns(prices)
    peak, worst = None, 0.0
    for price in prices:
        peak = price if peak is None else max(peak, price)
        if peak:
            worst = min(worst, price / peak - 1)
    sample_volatility = None
    if len(returns) >= 2:
        mean = fmean(returns)
        sample_volatility = math.sqrt(sum((r - mean) ** 2 for r in returns) / (len(returns) - 1))
    return {
        "id": f"tool:technicals:{symbol}",
        "skill": "technicals",
        "observation_count": count,
        "last_close": _round(last),
        "sma_50": _round(sma_50),
        "sma_200": _round(sma_200),
        "above_sma_50": None if sma_50 is None else last > sma_50,
        "above_sma_200": None if sma_200 is None else last > sma_200,
        "return_1m": _round(_sessions_return(prices, RETURN_SESSIONS["return_1m"])),
        "return_3m": _round(_sessions_return(prices, RETURN_SESSIONS["return_3m"])),
        "return_6m": _round(_sessions_return(prices, RETURN_SESSIONS["return_6m"])),
        "return_12m": _round(_window_return(prices)),
        "max_drawdown": _round(worst) if prices else None,
        "mean_simple_return": _round(fmean(returns)) if returns else None,
        "sample_volatility": _round(sample_volatility),
        "annualised_volatility": _round(None if sample_volatility is None
                                        else sample_volatility * math.sqrt(TRADING_DAYS)),
        "availability": availability,
    }


def _aligned_returns(closes: dict[str, str], other: dict[str, str]):
    """Daily simple returns of both series, computed on the dates they share."""
    common = sorted(set(closes) & set(other))
    return (_daily_returns([float(closes[day]) for day in common]),
            _daily_returns([float(other[day]) for day in common]))


def market_context(symbol: str, sector: str | None, closes: dict[str, str], benchmark_closes: dict[str, str] | None,
                   universe_returns: dict[str, float]) -> dict:
    """Twelve-month return against SPY and the equal-weight universe, with beta and correlation to SPY.

    Without benchmark prices the benchmark fields are None.
    """
    own_return = _window_return(_sorted_closes(closes))
    values = [value for value in universe_returns.values() if value is not None]
    universe_return = fmean(values) if values else None
    result = {
        "id": f"tool:market:{symbol}",
        "skill": "market_context",
        "sector": sector,
        "return_12m": _round(own_return),
        "benchmark": None,
        "benchmark_return_12m": None,
        "excess_return_vs_benchmark": None,
        "universe_return_12m": _round(universe_return),
        "excess_return_vs_universe": None if own_return is None or universe_return is None
        else _round(own_return - universe_return),
        "beta": None,
        "correlation": None,
    }
    if benchmark_closes:
        bench_return = _window_return(_sorted_closes(benchmark_closes))
        result["benchmark"] = BENCHMARK
        result["benchmark_return_12m"] = _round(bench_return)
        result["excess_return_vs_benchmark"] = None if own_return is None or bench_return is None \
            else _round(own_return - bench_return)
        stock_returns, bench_returns = _aligned_returns(closes, benchmark_closes)
        if len(stock_returns) >= 3:
            stock_mean, bench_mean = fmean(stock_returns), fmean(bench_returns)
            covariance = sum((s - stock_mean) * (b - bench_mean) for s, b in zip(stock_returns, bench_returns))
            bench_var = sum((b - bench_mean) ** 2 for b in bench_returns)
            stock_var = sum((s - stock_mean) ** 2 for s in stock_returns)
            if bench_var > 0 and stock_var > 0:
                result["beta"] = _round(covariance / bench_var)
                result["correlation"] = _round(covariance / math.sqrt(bench_var * stock_var))
    return result


def _news_terms(symbol: str, name: str | None):
    if symbol in NEWS_ALIASES:
        return NEWS_ALIASES[symbol]
    words = (name or "").split()
    return [words[0]] if words and len(words[0]) >= 4 else []


def _trim_words(text: str, limit: int) -> str:
    return " ".join(text.split()[:limit])


def select_news(symbol: str, name: str | None, payload: dict | None, cutoff_date: str, limit: int = 20) -> list[dict]:
    """Relevant, pre-cutoff Finnhub headlines for one company, newest first, de-duplicated by headline.

    The payload is a stored Finnhub company-news snapshot: {"articles": [...]}. An article is kept when its
    headline or summary names the ticker (whole word, case-sensitive; not for tickers of one or two letters) or a
    company name term (case-insensitive).
    """
    if not payload:
        return []
    cutoff = cutoff_date[:10]
    # One- and two-letter tickers (V, HD) are ordinary words too often, so only company names count for them.
    ticker_pattern = re.compile(rf"\b{re.escape(symbol)}\b") if len(symbol) > 2 else None
    name_patterns = [re.compile(rf"\b{re.escape(term)}\b", re.IGNORECASE) for term in _news_terms(symbol, name)]
    articles = sorted(payload.get("articles", []), key=lambda article: article.get("datetime", 0), reverse=True)
    seen, items = set(), []
    for article in articles:
        published = datetime.fromtimestamp(article.get("datetime", 0), tz=timezone.utc).date().isoformat()
        if published > cutoff:
            continue
        headline = " ".join((article.get("headline") or "").split())
        summary = (article.get("summary") or "").strip()
        text = f"{headline} {summary}"
        mentioned = (ticker_pattern is not None and ticker_pattern.search(text)) or any(
            p.search(text) for p in name_patterns)
        if not headline or not mentioned:
            continue
        key = headline.lower()
        if key in seen:
            continue
        seen.add(key)
        trimmed = _trim_words(summary, NEWS_SUMMARY_WORDS)
        items.append({
            "id": f"news:{symbol}:{article.get('id')}",
            "skill": "news",
            "text": f"{headline} — {trimmed}" if trimmed else headline,
            "source": {"kind": "news", "publisher": article.get("source") or "", "published": published,
                       "headline": headline, "url": article.get("url") or ""},
        })
        if len(items) >= limit:
            break
    return items
