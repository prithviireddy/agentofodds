// Typed view of the recorded run (frontend/src/v2/data/exampleRun.json). Values are read as recorded; the only
// arithmetic is formatting. Nothing here calls the server.
import run from "../../data/exampleRun.json";
import type { Areas, Judgement } from "./rules";

export interface AreaJudgement {
  judgement: string;
  why: string;
}

export interface Source {
  id: string;
  kind: string;
  title: string;
  detail: string;
}

export interface Finding {
  skill: string;
  text: string;
  sources: Source[];
}

export interface Company {
  /** One year of recorded daily closes, oldest first: [ISO date, close]. */
  closes: (string | number)[][];
  symbol: string;
  name: string;
  sector: string;
  news_count: number;
  fundamentals: {
    revenue_latest: number;
    revenue_prior: number;
    revenue_growth: number;
    net_income_latest: number;
    net_income_prior: number;
    debt_to_equity: number;
    latest_period_end: string;
  };
  technicals: {
    last_close: number;
    sma_50: number;
    sma_200: number;
    return_6m: number;
    return_12m: number;
  };
  market: {
    benchmark_return_12m: number;
    excess_return_vs_benchmark: number;
    excess_return_vs_universe: number;
    beta: number;
  };
  areas: Record<
    "fundamentals" | "news" | "technicals" | "market_context",
    AreaJudgement
  >;
  serious_risk: unknown;
  stance: string;
  confidence: string;
  rating_reason: string;
  risks: string[];
  would_change: string;
  findings: Finding[];
  excluded: string[] | null;
  weight: number;
  amount: string | null;
  shares: string | null;
  cost: string | null;
  reason: string | null;
}

export interface BoardRow {
  symbol: string;
  name: string;
  stance: string;
  rating_reason: string;
  weight: number;
  excluded: string[] | null;
  revenue_growth: number;
  news_count: number;
  return_12m: number;
  excess_return_vs_benchmark: number;
  yearly_volatility: number;
  correlation_with_spy: number;
}

export interface Call {
  purpose: string;
  symbol: string | null;
  start: number;
  end: number;
  cost_usd: number;
}

export interface Check {
  name: string;
  result: string;
  note: string;
}

export const RUN = run;
export const RECORDED_DATE = dayLabel(run.recorded);
export const SECONDS: number = run.seconds;
export const CAPITAL: number = Number(run.policy.capital);
export const VOLATILITY: number = run.volatility;
export const CASH_WEIGHT: number = run.cash_weight;
export const BOARD: BoardRow[] = run.board;
export const CALLS: Call[] = run.calls;
export const CHECKS: Check[] = run.checks;
export const AUTOMATED_TESTS: number = run.stats.automated_tests;
export const PURCHASE_DATE: string = dayLabel(run.purchase_date);

/** The three companies the presentation follows, in picker order. */
export const FEATURED = ["AAPL", "MSFT", "XOM"] as const;
export type Featured = (typeof FEATURED)[number];

const COMPANIES: Record<string, Company> = run.companies;

export function company(symbol: string): Company {
  const found = COMPANIES[symbol];
  if (!found) throw new Error(`No recorded company ${symbol}`);
  return found;
}

/** Narrows a recorded judgement code; anything unknown counts as no data. */
function judgementOf(code: string): Judgement {
  if (code === "positive" || code === "mixed" || code === "negative")
    return code;
  return "no_data";
}

/** The four area judgements of a company, in rule order. */
export function areasOf(item: Company): Areas {
  return {
    fundamentals: judgementOf(item.areas.fundamentals.judgement),
    news: judgementOf(item.areas.news.judgement),
    technicals: judgementOf(item.areas.technicals.judgement),
    market_context: judgementOf(item.areas.market_context.judgement),
  };
}

/** 8.7% from a fraction of 0.087. */
export const pct = (fraction: number, digits = 1): string =>
  `${(fraction * 100).toFixed(digits)}%`;

/** "10 Dec 2026" from an ISO date. */
function dayLabel(iso: string): string {
  const [year, month, day] = iso.split("-").map(Number);
  const date = new Date(Date.UTC(year ?? 1970, (month ?? 1) - 1, day ?? 1));
  return new Intl.DateTimeFormat("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  }).format(date);
}
