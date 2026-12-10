// Formatting and label constants for the v2 UI. The browser only formats and orders values from the API;
// it never sums, averages or derives numbers.

export const STORAGE_KEY = "agent-of-odds-v2-run";

export const PROFILES = [
  {
    id: "conservative",
    name: "Conservative",
    blurb: "Lower single-company limit, larger cash buffer.",
    limits: "Up to 30% in one company, 20–40% cash",
  },
  {
    id: "moderate",
    name: "Moderate",
    blurb: "Balanced limits and cash range.",
    limits: "Up to 40% in one company, 10–20% cash",
  },
  {
    id: "aggressive",
    name: "Aggressive",
    blurb: "Higher single-company limit, little required cash.",
    limits: "Up to 50% in one company, 0–10% cash",
  },
];

export const STATUS_TEXT = {
  awaiting_approval: "Awaiting your approval",
  completed: "Completed",
  rejected: "Rejected by critic",
  failed: "Failed",
  not_approved: "Not approved",
};

export const LOGIN_ERRORS = {
  not_allowed: "This Google account is not allowed to use Agent of Odds.",
  failed: "Sign-in did not complete. Please try again.",
};

export const SESSION_ENDED = "Your session has ended. Sign in again.";

export const SKILL_ORDER = [
  "fundamentals",
  "news",
  "technicals",
  "market_context",
];

export const SKILL_LABELS = {
  fundamentals: "Fundamentals",
  news: "News",
  technicals: "Technicals",
  market_context: "Market context",
};

export const CHECK_LABELS = {
  evidence_support: "Evidence support",
  skill_coverage: "Skill coverage",
  stance_consistency: "Stance consistency",
  risk_disclosure: "Risk disclosure",
  portfolio_fit: "Portfolio fit",
  constraints: "Limits and cash",
};

export const CHECK_RESULT_TEXT = {
  pass: "Pass",
  concern: "Concern",
  fail: "Fail",
};

// Stance labels: the research stance from the backend, not a trade instruction. Keys are lowercase.
export const STANCE_TEXT = {
  buy: "Buy",
  hold: "Hold",
  avoid: "Avoid",
};

// Reason codes from eligibility.check (backend/app/agents/eligibility.py) and the price statistics
// (backend/app/v2/graph.py, snapshot_data.py) that can exclude a company before allocation.
export const EXCLUSION_TEXT = {
  stance_avoid: "Avoid stance",
  research_failed: "Research failed",
  research_not_successful: "Research not successful",
  missing_prices: "No price data",
  missing_data: "No price data",
  too_few_returns: "Too few trading days",
  corporate_action_in_window: "Corporate action in the price window",
};

/** Plain-language text for one exclusion reason code. */
export const exclusionText = (code) => EXCLUSION_TEXT[code] ?? readable(code);

/** "HD (Home Depot): Avoid stance" when the name is known, else "HD: Avoid stance". */
export function exclusionLine(symbol, name, reasons) {
  const head = name && name !== symbol ? `${symbol} (${name})` : symbol;
  const text = (Array.isArray(reasons) ? reasons : [])
    .map(exclusionText)
    .join(", ");
  return `${head}: ${text || "no reason given"}`;
}

// Human labels for every metric key that appears in tool sources.
const METRIC_LABELS = {
  revenue_latest: "Revenue",
  revenue_prior: "Revenue, prior year",
  revenue_growth: "Revenue growth",
  net_income_latest: "Net income",
  net_income_prior: "Net income, prior year",
  net_margin: "Net margin",
  operating_cash_flow_latest: "Operating cash flow",
  operating_cash_flow_prior: "Operating cash flow, prior year",
  operating_cash_flow_growth: "Operating cash flow growth",
  equity_latest: "Equity",
  long_term_debt_latest: "Long-term debt",
  debt_to_equity: "Debt to equity",
  latest_period_end: "Latest period end",
  prior_period_end: "Prior period end",
  filed: "Filed",
  unavailable: "Unavailable",
  last_close: "Last close",
  sma_50: "50-day average",
  sma_200: "200-day average",
  above_sma_50: "Above 50-day average",
  above_sma_200: "Above 200-day average",
  return_1m: "1-month return",
  return_3m: "3-month return",
  return_6m: "6-month return",
  return_12m: "12-month return",
  annualised_volatility: "Yearly volatility",
  sample_volatility: "Daily volatility",
  max_drawdown: "Largest fall",
  mean_simple_return: "Average daily return",
  observation_count: "Trading days used",
  availability: "Price data",
  sector: "Sector",
  benchmark: "Benchmark",
  benchmark_return_12m: "SPY 12-month return",
  excess_return_vs_benchmark: "Versus SPY",
  universe_return_12m: "Peer 12-month return",
  excess_return_vs_universe: "Versus the 20 companies",
  beta: "Beta vs SPY",
  correlation: "Correlation with SPY",
};

export const metricLabel = (key) =>
  METRIC_LABELS[key] ?? readable(key).replace(/^./, (c) => c.toUpperCase());

const usd = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
});

const usdCompact = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  notation: "compact",
  maximumFractionDigits: 1,
});

// Metric names in tool items that hold money, prices or fractions shown as percentages.
const USD_COMPACT_KEYS = new Set([
  "revenue_latest",
  "revenue_prior",
  "net_income_latest",
  "net_income_prior",
  "operating_cash_flow_latest",
  "operating_cash_flow_prior",
  "equity_latest",
  "long_term_debt_latest",
]);
const USD_KEYS = new Set(["last_close", "sma_50", "sma_200"]);
const PERCENT_KEYS = new Set([
  "revenue_growth",
  "net_margin",
  "operating_cash_flow_growth",
  "return_1m",
  "return_3m",
  "return_6m",
  "return_12m",
  "max_drawdown",
  "mean_simple_return",
  "sample_volatility",
  "annualised_volatility",
  "benchmark_return_12m",
  "excess_return_vs_benchmark",
  "universe_return_12m",
  "excess_return_vs_universe",
]);
const RATIO_KEYS = new Set(["debt_to_equity", "beta", "correlation"]);

/** Formats a decimal string (or number) as USD; returns a dash when unusable. */
export function money(value) {
  const number = Number(value);
  return value === null || value === undefined || !Number.isFinite(number)
    ? "—"
    : usd.format(number);
}

/** Formats USD in compact form, e.g. 281700000000 -> "$281.7B"; a dash when unusable. */
export function compactUsd(value) {
  const number = Number(value);
  return Number.isFinite(number) ? usdCompact.format(number) : "—";
}

/** Formats a decimal fraction string (e.g. "0.3") as a percentage. */
export function percent(value, digits = 1) {
  const number = Number(value);
  return value === null || value === undefined || !Number.isFinite(number)
    ? "—"
    : `${(number * 100).toFixed(digits)}%`;
}

/** Formats a ratio to two decimal places. */
export function ratio(value) {
  const number = Number(value);
  return Number.isFinite(number) ? number.toFixed(2) : String(value);
}

const dayFormat = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});

/** Formats an ISO date or timestamp as "2 Jan 2026" (UTC); unparseable text is shown as it is. */
export function dateLabel(value) {
  if (value === null || value === undefined || value === "") return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? String(value) : dayFormat.format(date);
}

/** Turns snake_case codes such as "too_few_returns" into readable text. */
export function readable(code) {
  return String(code ?? "").replaceAll("_", " ");
}

/** Shows one tool metric in plain units. Missing metrics show "unavailable". */
export function formatMetric(key, value) {
  if (value === null || value === undefined) return "unavailable";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (Array.isArray(value)) {
    return value.length > 0 ? value.map(readable).join(", ") : "none";
  }
  if (USD_COMPACT_KEYS.has(key)) return compactUsd(value);
  if (USD_KEYS.has(key)) return money(value);
  if (PERCENT_KEYS.has(key)) return percent(value);
  if (RATIO_KEYS.has(key)) return ratio(value);
  return String(value);
}

/** Holdings rows of a run: from the report allocation when present, else from the run allocation and rationale. */
export function heldRows(run) {
  if (Array.isArray(run?.report?.allocation)) {
    return run.report.allocation
      .map((holding) => ({
        symbol: holding?.symbol ?? "",
        name: companyName(run, holding?.symbol ?? ""),
        weight: holding?.weight,
        amount: holding?.amount,
        held: Boolean(holding?.held),
        recommendation: holding?.recommendation,
        reason: holding?.reason,
      }))
      .sort(byWeightThenSymbol);
  }
  if (!run?.allocation?.weights) return [];
  const bySymbol = Object.fromEntries(
    (run.rationale?.holdings ?? []).map((holding) => [
      holding?.symbol,
      holding,
    ]),
  );
  return Object.entries(run.allocation.weights)
    .map(([symbol, weight]) => {
      const holding = bySymbol[symbol];
      const held = Number(weight) > 0;
      return {
        symbol,
        name: companyName(run, symbol),
        weight,
        amount: run.allocation.amounts?.[symbol],
        held,
        recommendation: holding?.recommendation,
        reason: holding?.reason,
      };
    })
    .sort(byWeightThenSymbol);
}

function byWeightThenSymbol(a, b) {
  const difference = Number(b.weight) - Number(a.weight);
  if (difference !== 0 && Number.isFinite(difference)) return difference;
  return a.symbol.localeCompare(b.symbol);
}

/** Eligible symbols that the optimiser left at weight zero (not held). */
export function notHeld(run) {
  const eligible = run?.eligibility?.eligible;
  return heldRows(run)
    .filter((row) => !row.held && (!eligible || eligible.includes(row.symbol)))
    .map((row) => row.symbol);
}

/** Company name from the report research list, falling back to the ticker. */
export function companyName(run, symbol) {
  const entry = (run?.report?.research ?? []).find(
    (item) => item?.symbol === symbol,
  );
  return entry?.name || symbol;
}

/** The values object of one tool source, e.g. toolValues(run, "technicals", "MSFT"); null when absent. */
export function toolValues(run, kind, symbol) {
  return run?.sources?.[`tool:${kind}:${symbol}`]?.values ?? null;
}

/** Company cards in display order: held by weight (desc), then the rest by symbol. Merges name and sector from the report. */
export function cardsInOrder(run) {
  const weights = Object.fromEntries(
    heldRows(run).map((row) => [row.symbol, Number(row.weight) || 0]),
  );
  const info = Object.fromEntries(
    (run?.report?.research ?? []).map((entry) => [entry?.symbol, entry]),
  );
  return Object.entries(run?.cards ?? {})
    .map(([symbol, card]) => ({
      symbol,
      name: info[symbol]?.name || card?.company || symbol,
      sector: info[symbol]?.sector ?? null,
      ...card,
    }))
    .sort((a, b) => {
      const difference = (weights[b.symbol] ?? 0) - (weights[a.symbol] ?? 0);
      if (difference !== 0) return difference;
      return a.symbol.localeCompare(b.symbol);
    });
}

const TOOL_CITATION_LABELS = {
  fundamentals: "Fundamentals data",
  technicals: "Price data",
  market: "Market data",
};

/** Short reader-facing label for a citation id; the raw id stays available for the title attribute. */
export function citationLabel(id, source) {
  const text = String(id ?? "");
  const tool = /^tool:([^:]+):[^:]+$/.exec(text);
  if (tool) return TOOL_CITATION_LABELS[tool[1]] ?? "Tool data";
  const filing = /^sec:[^:]+:[^:]+:([^:]+):([^:]+)$/.exec(text);
  if (filing) {
    const item = /^item(\d+[a-z]?)$/i.exec(filing[1]);
    const itemText = item ? `Item ${item[1].toUpperCase()}, ` : "";
    return `10-K, ${itemText}passage ${filing[2]}`;
  }
  if (/^sec:/.test(text)) return "10-K filing";
  if (/^news:[^:]+:[^:]+$/.test(text)) {
    const headline = source?.headline;
    if (!headline) return "News article";
    return headline.length > 60 ? `${headline.slice(0, 60)}…` : headline;
  }
  return text;
}
