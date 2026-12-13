// Formatting and label constants for the v2 UI. The browser only formats and orders values from the API;
// it never sums, averages or derives numbers.

import type {
  Card,
  CheckName,
  ChartRange,
  Profile,
  RunStatus,
  RunView,
  Skill,
  Source,
  Stance,
  ToolValue,
  UsageRange,
  UsageStatus,
} from "./types";

/** Colour family of a status word: good, warn, neutral or bad. Colour is never the only signal (the word goes with it). */
export type Tone = "good" | "warn" | "neutral" | "bad";

/** A decimal value as the API sends it, or a missing one. */
export type Amount = string | number | null | undefined;

export type Direction = "up" | "down" | "flat";

/** One row of the holdings table: a company with its weight, amount and research recommendation. */
export interface HeldRow {
  symbol: string;
  name: string;
  weight: string | number | null | undefined;
  amount: string | null | undefined;
  held: boolean;
  recommendation: Stance | null | undefined;
  reason: string | null | undefined;
}

export const STORAGE_KEY = "agent-of-odds-v2-run";

export const PROFILES: {
  id: Profile;
  name: string;
  blurb: string;
  limits: string;
}[] = [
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

export const STATUS_TEXT: Partial<Record<RunStatus, string>> = {
  awaiting_approval: "Awaiting your approval",
  completed: "Completed",
  rejected: "Rejected by critic",
  failed: "Failed",
  not_approved: "Not approved",
};

export const LOGIN_ERRORS: Record<string, string> = {
  not_allowed: "This Google account is not allowed to use Agent of Odds.",
  failed: "Sign-in did not complete. Please try again.",
};

export const SESSION_ENDED = "Your session has ended. Sign in again.";

export const SKILL_ORDER: Skill[] = [
  "fundamentals",
  "news",
  "technicals",
  "market_context",
];

export const SKILL_LABELS: Record<string, string> = {
  fundamentals: "Fundamentals",
  news: "News",
  technicals: "Technicals",
  market_context: "Market context",
};

export const CHECK_LABELS: Record<CheckName, string> = {
  evidence_support: "Evidence support",
  skill_coverage: "Skill coverage",
  stance_consistency: "Stance consistency",
  risk_disclosure: "Risk disclosure",
  portfolio_fit: "Portfolio fit",
  constraints: "Limits and cash",
};

export const CHECK_RESULT_TEXT: Record<string, string> = {
  pass: "Pass",
  concern: "Concern",
  fail: "Fail",
};

// Stance labels: the research stance from the backend, not a trade instruction. Keys are lowercase.
export const STANCE_TEXT: Record<string, string> = {
  buy: "Buy",
  hold: "Hold",
  avoid: "Avoid",
};

// Reason codes from eligibility.check (backend/app/agents/eligibility.py) and the price statistics
// (backend/app/v2/graph.py, snapshot_data.py) that can exclude a company before allocation.
export const EXCLUSION_TEXT: Record<string, string> = {
  stance_avoid: "Avoid stance",
  research_failed: "Research failed",
  research_not_successful: "Research not successful",
  missing_prices: "No price data",
  missing_data: "No price data",
  too_few_returns: "Too few trading days",
  corporate_action_in_window: "Corporate action in the price window",
};

/** Plain-language text for one exclusion reason code. */
export const exclusionText = (code: string): string =>
  EXCLUSION_TEXT[code] ?? readable(code);

/** "HD (Home Depot): Avoid stance" when the name is known, else "HD: Avoid stance". */
export function exclusionLine(
  symbol: string,
  name: string | null | undefined,
  reasons: string[] | null | undefined,
): string {
  const head = name && name !== symbol ? `${symbol} (${name})` : symbol;
  const text = (Array.isArray(reasons) ? reasons : [])
    .map(exclusionText)
    .join(", ");
  return `${head}: ${text || "no reason given"}`;
}

// Human labels for every metric key that appears in tool sources.
const METRIC_LABELS: Record<string, string> = {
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
  excess_return_vs_universe: "Versus the companies in the run",
  beta: "Beta vs SPY",
  correlation: "Correlation with SPY",
};

export const metricLabel = (key: string): string =>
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
const USD_COMPACT_KEYS = new Set<string>([
  "revenue_latest",
  "revenue_prior",
  "net_income_latest",
  "net_income_prior",
  "operating_cash_flow_latest",
  "operating_cash_flow_prior",
  "equity_latest",
  "long_term_debt_latest",
]);
const USD_KEYS = new Set<string>(["last_close", "sma_50", "sma_200"]);
const PERCENT_KEYS = new Set<string>([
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
const RATIO_KEYS = new Set<string>(["debt_to_equity", "beta", "correlation"]);

/** Formats a decimal string (or number) as USD; returns a dash when unusable. */
export function money(value: Amount): string {
  const number = Number(value);
  return value === null || value === undefined || !Number.isFinite(number)
    ? "—"
    : usd.format(number);
}

/** Formats USD in compact form, e.g. 281700000000 -> "$281.7B"; a dash when unusable. */
export function compactUsd(value: Amount): string {
  const number = Number(value);
  return Number.isFinite(number) ? usdCompact.format(number) : "—";
}

/** Formats a decimal fraction string (e.g. "0.3") as a percentage. */
export function percent(value: Amount, digits = 1): string {
  const number = Number(value);
  return value === null || value === undefined || !Number.isFinite(number)
    ? "—"
    : `${(number * 100).toFixed(digits)}%`;
}

/** Formats a ratio to two decimal places. */
export function ratio(value: Amount): string {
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
export function dateLabel(value: string | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? String(value) : dayFormat.format(date);
}

/** Turns snake_case codes such as "too_few_returns" into readable text. */
export function readable(code: string | null | undefined): string {
  return String(code ?? "").replaceAll("_", " ");
}

/** Shows one tool metric in plain units. Missing metrics show "unavailable". */
export function formatMetric(
  key: string,
  value: ToolValue | undefined,
): string {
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
export function heldRows(run: RunView | null | undefined): HeldRow[] {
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
  const allocation = run?.allocation;
  if (!allocation?.weights) return [];
  const bySymbol = Object.fromEntries(
    (run?.rationale?.holdings ?? []).map((holding) => [
      holding?.symbol,
      holding,
    ]),
  );
  return Object.entries(allocation.weights)
    .map(([symbol, weight]) => {
      const holding = bySymbol[symbol];
      const held = Number(weight) > 0;
      return {
        symbol,
        name: companyName(run, symbol),
        weight,
        amount: allocation.amounts?.[symbol],
        held,
        recommendation: holding?.recommendation,
        reason: holding?.reason,
      };
    })
    .sort(byWeightThenSymbol);
}

function byWeightThenSymbol(a: HeldRow, b: HeldRow): number {
  const difference = Number(b.weight) - Number(a.weight);
  if (difference !== 0 && Number.isFinite(difference)) return difference;
  return a.symbol.localeCompare(b.symbol);
}

/** Eligible symbols that the optimiser left at weight zero (not held). */
export function notHeld(run: RunView | null | undefined): string[] {
  const eligible = run?.eligibility?.eligible;
  return heldRows(run)
    .filter((row) => !row.held && (!eligible || eligible.includes(row.symbol)))
    .map((row) => row.symbol);
}

/** Company name from the report research list, falling back to the ticker. */
export function companyName(
  run: RunView | null | undefined,
  symbol: string,
): string {
  const entry = (run?.report?.research ?? []).find(
    (item) => item?.symbol === symbol,
  );
  return entry?.name || symbol;
}

/** The values object of one tool source, e.g. toolValues(run, "technicals", "MSFT"); null when absent. */
export function toolValues(
  run: RunView | null | undefined,
  kind: Skill | "market",
  symbol: string,
): Record<string, ToolValue> | null {
  const source = run?.sources?.[`tool:${kind}:${symbol}`];
  return source && "values" in source ? source.values : null;
}

/** Company cards in display order: held by weight (desc), then the rest by symbol. Merges name and sector from the report. */
export function cardsInOrder(
  run: RunView | null | undefined,
): (Card & { symbol: string; name: string; sector: string | null })[] {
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

const TOOL_CITATION_LABELS: Record<string, string> = {
  fundamentals: "Fundamentals data",
  technicals: "Price data",
  market: "Market data",
};

/** Short reader-facing label for a citation id; the raw id stays available for the title attribute. */
export function citationLabel(
  id: string | null | undefined,
  source: Source | null | undefined,
): string {
  const headline = source && "headline" in source ? source.headline : undefined;
  const text = String(id ?? "");
  const tool = /^tool:([^:]+):[^:]+$/.exec(text);
  if (tool) return TOOL_CITATION_LABELS[tool[1] ?? ""] ?? "Tool data";
  const filing = /^sec:[^:]+:[^:]+:([^:]+):([^:]+)$/.exec(text);
  if (filing) {
    const item = /^item(\d+[a-z]?)$/i.exec(filing[1] ?? "");
    const itemText = item ? `Item ${(item[1] ?? "").toUpperCase()}, ` : "";
    return `10-K, ${itemText}passage ${filing[2] ?? ""}`;
  }
  if (/^sec:/.test(text)) return "10-K filing";
  if (/^news:[^:]+:[^:]+$/.test(text)) {
    if (!headline) return "News article";
    return headline.length > 60 ? `${headline.slice(0, 60)}…` : headline;
  }
  return text;
}

// ---------- LLM usage (Usage page) ----------

export const USAGE_RANGES: { id: UsageRange; label: string }[] = [
  { id: "today", label: "Today" },
  { id: "7d", label: "7 days" },
  { id: "30d", label: "30 days" },
  { id: "all", label: "All" },
];

// Agent names for the purposes of recorded model calls (backend purpose codes).
export const PURPOSE_TEXT: Record<string, string> = {
  analyst: "Research Analyst",
  rationale: "Portfolio & Risk Manager",
  critic: "Critic & Reporter",
  embedding: "Filing search (embeddings)",
  other: "Other",
};

export const PROVIDER_TEXT: Record<string, string> = {
  anthropic: "Anthropic",
  litellm: "LiteLLM",
};

// Status words for recorded model calls, with the StatusText tone.
export const USAGE_STATUS: Record<UsageStatus, { text: string; tone: Tone }> = {
  ok: { text: "Done", tone: "good" },
  invalid_output: { text: "Invalid reply, retried", tone: "warn" },
  truncated: { text: "Cut off", tone: "warn" },
  refused: { text: "Declined", tone: "neutral" },
  error: { text: "Failed, not charged", tone: "bad" },
  uncertain: { text: "Connection lost, may be charged", tone: "warn" },
};

const usdFixed = (digits: number): Intl.NumberFormat =>
  new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });

/**
 * Formats a USD amount sent as a decimal string. null or missing shows "Unknown", never $0.
 * Amounts of a cent or more show 2 to 4 decimals; smaller amounts show up to 6 so they are not lost.
 * Digits are taken from the string value; this only decides how many decimals to print.
 */
export function usdText(value: Amount): string {
  if (value === null || value === undefined || value === "") return "Unknown";
  const text = String(value).trim();
  if (!/^-?\d+(\.\d+)?$/.test(text)) return "—";
  const sign = text.startsWith("-") ? "−" : "";
  const amount = Math.abs(Number(text));
  if (amount === 0) return usdFixed(2).format(0);
  if (amount < 0.000001) return `${sign}<$0.000001`;
  if (amount < 0.01) {
    // Up to 6 decimals; trailing zeros dropped, two kept at least: "0.005900" shows as $0.0059.
    const kept = amount.toFixed(6).replace(/0+$/, "");
    const decimals = Math.max(2, kept.split(".")[1]?.length ?? 0);
    return sign + usdFixed(decimals).format(amount);
  }
  if (amount < 1) {
    // Trailing zeros are dropped, but at least two decimals stay: "0.0100" shows as $0.01, "0.0123" as $0.0123.
    const kept = amount.toFixed(4).replace(/0+$/, "");
    const decimals = Math.max(2, kept.split(".")[1]?.length ?? 0);
    return sign + usdFixed(decimals).format(amount);
  }
  return sign + usdFixed(2).format(amount);
}

const countFormat = new Intl.NumberFormat("en-US");

/** Integer count with thousands separators; a dash when missing. */
export function countText(value: Amount): string {
  const number = Number(value);
  return value === null || value === undefined || !Number.isFinite(number)
    ? "—"
    : countFormat.format(number);
}

const istStamp = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Asia/Kolkata",
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});
const istClock = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Asia/Kolkata",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hourCycle: "h23",
});
const istDay = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Asia/Kolkata",
  day: "numeric",
  month: "short",
  year: "numeric",
});

/** A timestamp in India time, e.g. "13 Dec, 15:04 IST". */
export function istStampText(value: string | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? String(value)
    : `${istStamp.format(date)} IST`;
}

/** A Date as India time, e.g. "15:04:09 IST". */
export function istClockText(date: Date): string {
  return `${istClock.format(date)} IST`;
}

/** A timestamp's calendar day in India time, e.g. "13 Dec 2026". */
export function istDayText(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? String(value) : istDay.format(date);
}

// Friendly names for the model IDs the backend records and estimates. Prefixes such as "anthropic/" are ignored.
const MODEL_NAMES: Record<string, string> = {
  "claude-sonnet-5-5": "Claude Sonnet 5.5",
  "claude-haiku-5-5": "Claude Haiku 5.5",
  "text-embedding-3-small": "OpenAI embedding (small)",
};

/** Reader-facing name for a model ID; an unknown ID is shown as it is. */
export function modelName(id: string | null | undefined): string {
  if (id === null || id === undefined || id === "") return "—";
  const text = String(id);
  const bare = text.replace(/^[a-z0-9_-]+\//i, "");
  return MODEL_NAMES[bare] ?? text;
}

// ---------- Desktop dashboard wording (FEAT-0009 / DESIGN.md) ----------

export const THEME_KEY = "agent-of-odds-theme";

// The four research areas, in display order. Labels follow the owner-approved mockup.
export const AREAS: { key: Skill; label: string }[] = [
  { key: "fundamentals", label: "Fundamentals" },
  { key: "news", label: "News" },
  { key: "technicals", label: "Price trend" },
  { key: "market_context", label: "Market" },
];

// Area judgements from FEAT-0010, in words. Colour is never the only signal.
export const JUDGEMENT_TEXT: Record<string, string> = {
  positive: "Positive",
  mixed: "Mixed",
  negative: "Negative",
  no_data: "No data",
};

// Critic check names from the backend, in the words the mockup uses.
export const CHECK_TEXT: Record<string, string> = {
  evidence_support: "Claims match the sources",
  skill_coverage: "All four areas covered",
  stance_consistency: "Rating fits the findings",
  risk_disclosure: "Risks are stated",
  portfolio_fit: "Portfolio fits the research",
  constraints: "Within risk limits",
};

/** Plain-language name for a check, falling back to its readable code. */
export const checkText = (name: string): string =>
  CHECK_TEXT[name] ?? readable(name);

/** Lower-case stance key ("buy", "hold", "avoid") or "" when there is none. */
export const stanceKey = (stance: string | null | undefined): string =>
  String(stance ?? "").toLowerCase();

/** "Buy", "Hold" or "Avoid"; the raw value when unknown; a dash when missing. */
export function ratingWord(stance: string | null | undefined): string {
  const key = stanceKey(stance);
  if (!key) return "—";
  return STANCE_TEXT[key] ?? String(stance);
}

/** Signed percent for a decimal fraction, e.g. 0.0199 -> "+1.99%". Sign is the minus sign U+2212 when negative. */
export function signedPercent(value: Amount, digits = 2): string {
  const number = Number(value);
  if (value === null || value === undefined || !Number.isFinite(number))
    return "—";
  const sign = number > 0 ? "+" : number < 0 ? "−" : "";
  return `${sign}${Math.abs(number * 100).toFixed(digits)}%`;
}

/** Signed money, e.g. 1987.71 -> "+$1,987.71"; the minus sign is U+2212. */
export function signedMoney(value: Amount): string {
  const number = Number(value);
  if (value === null || value === undefined || !Number.isFinite(number))
    return "—";
  const sign = number > 0 ? "+" : number < 0 ? "−" : "";
  return `${sign}${usd.format(Math.abs(number))}`;
}

/** Direction of a number for the arrow and colour class: "up", "down" or "flat". */
export function direction(value: Amount): Direction {
  const number = Number(value);
  if (!Number.isFinite(number) || number === 0) return "flat";
  return number > 0 ? "up" : "down";
}

/** Arrow glyph that goes with a direction; empty when flat. */
export const ARROW: Record<Direction, string> = {
  up: "▲",
  down: "▼",
  flat: "",
};

/** Elapsed time as m:ss (or h:mm:ss after an hour) between two ISO timestamps; a dash when unusable. */
export function elapsedText(
  startIso: string,
  endIso: string | null | undefined,
): string {
  const start = new Date(startIso).getTime();
  const end = endIso ? new Date(endIso).getTime() : Date.now();
  if (!Number.isFinite(start) || !Number.isFinite(end) || end < start)
    return "—";
  const total = Math.floor((end - start) / 1000);
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const seconds = total % 60;
  const pad = (n: number): string => String(n).padStart(2, "0");
  return hours > 0
    ? `${hours}:${pad(minutes)}:${pad(seconds)}`
    : `${minutes}:${pad(seconds)}`;
}

const marketFormat = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Asia/Kolkata",
  weekday: "long",
  hour: "numeric",
  minute: "2-digit",
  hour12: true,
});

/** Market line for the top bar, in India time: "US market open" or "US market closed. Opens Monday 8:00 pm IST". */
export function marketText(
  watch: { market_open: boolean; next_open: string | null } | null | undefined,
): string {
  if (!watch) return "";
  if (watch.market_open) return "US market open";
  const opens = watch.next_open ? new Date(watch.next_open) : null;
  if (!opens || Number.isNaN(opens.getTime())) return "US market closed";
  return `US market closed. Opens ${marketFormat.format(opens).replace(/\s?(am|pm)$/i, (m) => ` ${m.trim().toLowerCase()}`)} IST`;
}

/** Share of a range word for the chart and the portfolio strip, e.g. "1M" -> "1 month". */
export const RANGE_WORDS: Record<ChartRange, string> = {
  "1d": "1 day",
  "1w": "1 week",
  "1m": "1 month",
  "3m": "3 months",
  "1y": "1 year",
  max: "all history",
};

/** "Expected yearly swing" from a decimal fraction, e.g. 0.094 -> "9.4%". */
export const swingText = (value: Amount): string => percent(value, 1);

/** Short calendar date for the dashboard, e.g. "10 Dec". */
const shortDay = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  timeZone: "UTC",
});
export function shortDate(value: string | null | undefined): string {
  if (value === null || value === undefined || value === "") return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? String(value) : shortDay.format(date);
}

/** A company name with its symbol fallback: "Microsoft" or "MSFT" when unknown. */
export const nameOr = (
  name: string | null | undefined,
  symbol: string,
): string => (name && name !== symbol ? name : symbol);
