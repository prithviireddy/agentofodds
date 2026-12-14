// Typed reads for the detail screens. Only presentation arithmetic happens here (growth, shares, swing text).
// The rating rules stay in pages/how/rules.ts; recorded values stay in data/exampleRun.json.
import {
  BOARD,
  CALLS,
  CASH_WEIGHT,
  CHECKS,
  RUN,
  VOLATILITY,
  areasOf,
  company,
  type BoardRow,
  type Call,
  type Check,
} from "../data";
import type { Areas, Stance } from "../rules";

/** Equal-split yearly swing, recorded with the app's own covariance (stats.equal_split_volatility). */
export const EQUAL_SPLIT_VOLATILITY: number = RUN.stats.equal_split_volatility;
/** Yearly swing of the portfolio Python chose. */
export const PORTFOLIO_VOLATILITY: number = VOLATILITY;
export const CASH_SHARE: number = CASH_WEIGHT;
export const MAX_ONE_COMPANY: number = Number(RUN.policy.max_asset_weight);
export const MIN_CASH: number = Number(RUN.policy.min_cash_weight);
export const MAX_CASH: number = Number(RUN.policy.max_cash_weight);
export const ANALYST_INSTRUCTIONS: string = RUN.instructions.analyst;
export const RECORDED_CHECKS: Check[] = CHECKS;

export function stanceOf(code: string): Stance {
  if (code === "BUY" || code === "HOLD" || code === "AVOID") return code;
  throw new Error(`Unknown rating ${code}`);
}

export function boardRow(symbol: string): BoardRow {
  const row = BOARD.find((item) => item.symbol === symbol);
  if (!row) throw new Error(`No recorded board row for ${symbol}`);
  return row;
}

/** Every company that is not rated Avoid, largest weight first. */
export const RATED: BoardRow[] = BOARD.filter(
  (row) => row.stance !== "AVOID",
).sort((a, b) => b.weight - a.weight);

/** Companies that hold money, largest weight first. */
export const HOLDINGS: BoardRow[] = BOARD.filter(
  (row) => row.weight > 0.0005,
).sort((a, b) => b.weight - a.weight);

export const COMPANY_COUNT: number = BOARD.length;

/** One featured company, read from the recorded run. */
export interface CompanyView {
  symbol: string;
  name: string;
  stance: Stance;
  ratingReason: string;
  areas: Areas;
  weight: number;
  amount: number | null;
  shares: number | null;
  /** Yearly price swing of the company itself. */
  swing: number;
  correlation: number;
  revenueGrowth: number;
  netIncomeGrowth: number;
  headlines: number;
  close: number;
  sma50: number;
  sma200: number;
  return12m: number;
  benchmark12m: number;
  /** Return of the average of the 20 companies, as recorded: own return less its excess over the universe. */
  universeReturn12m: number;
}

export function companyView(symbol: string): CompanyView {
  const item = company(symbol);
  const row = boardRow(symbol);
  const { fundamentals: f, technicals: t, market: m } = item;
  return {
    symbol,
    name: item.name,
    stance: stanceOf(item.stance),
    ratingReason: item.rating_reason,
    areas: areasOf(item),
    weight: row.weight,
    amount: item.amount === null ? null : Number(item.amount),
    shares: item.shares === null ? null : Number(item.shares),
    swing: row.yearly_volatility,
    correlation: row.correlation_with_spy,
    revenueGrowth: f.revenue_growth,
    netIncomeGrowth: f.net_income_latest / f.net_income_prior - 1,
    headlines: item.news_count,
    close: t.last_close,
    sma50: t.sma_50,
    sma200: t.sma_200,
    return12m: t.return_12m,
    benchmark12m: m.benchmark_return_12m,
    universeReturn12m: t.return_12m - m.excess_return_vs_universe,
  };
}

/** Start and end of the recorded calls for one purpose (and symbol, when given). */
export function callSpan(
  purpose: Call["purpose"],
  symbol?: string,
): { start: number; end: number } | null {
  const calls = CALLS.filter(
    (call) =>
      call.purpose === purpose &&
      (symbol === undefined || call.symbol === symbol),
  );
  if (calls.length === 0) return null;
  return {
    start: Math.min(...calls.map((call) => call.start)),
    end: Math.max(...calls.map((call) => call.end)),
  };
}
