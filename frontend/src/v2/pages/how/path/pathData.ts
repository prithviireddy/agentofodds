// Typed reads for the eight stages of scene 6. Every value comes from the recorded run (exampleRun.json) through
// data.ts, or from the fields of the same JSON that data.ts does not type (closes, headlines, passages, board
// volatility and correlation). Those are read through guards, not casts. Arithmetic is limited to formatting and to
// the widths of drawn bars.
import {
  BOARD,
  CAPITAL,
  CASH_WEIGHT,
  CHECKS,
  PURCHASE_DATE,
  RUN,
  areasOf,
  dayLabel,
  judgementOf,
  type Company,
  type Source,
} from "../data";
import {
  deriveStance,
  positiveCount,
  ratingReason,
  type Judgement,
  type Stance,
} from "../rules";

export const LIMITS = {
  capital: CAPITAL,
  maxAsset: Number(RUN.policy.max_asset_weight),
  minCash: Number(RUN.policy.min_cash_weight),
  maxCash: Number(RUN.policy.max_cash_weight),
};

export const PURCHASE = PURCHASE_DATE;
export const DECISION: string = RUN.decision;
export const PORTFOLIO_SWING: number = RUN.volatility;

/** The 20 companies in board order, as tickers. */
export const WALL = BOARD.map((row) => ({
  symbol: row.symbol,
  name: row.name,
}));

export interface PricePoint {
  date: string;
  close: number;
}

export interface Headline {
  headline: string;
  publisher: string;
  published: string;
}

interface Extras {
  closes: PricePoint[];
  headlines: Headline[];
  passages: number;
}

function parseCloses(raw: unknown): PricePoint[] {
  if (!Array.isArray(raw)) return [];
  const points: PricePoint[] = [];
  for (const row of raw) {
    if (!Array.isArray(row)) continue;
    const date: unknown = row[0];
    const close: unknown = row[1];
    if (typeof date === "string" && typeof close === "number") {
      points.push({ date, close });
    }
  }
  return points;
}

function parseHeadlines(raw: unknown): Headline[] {
  if (!Array.isArray(raw)) return [];
  const items: Headline[] = [];
  for (const row of raw) {
    if (typeof row !== "object" || row === null) continue;
    const headline: unknown = "headline" in row ? row.headline : undefined;
    const publisher: unknown = "publisher" in row ? row.publisher : undefined;
    const published: unknown = "published" in row ? row.published : undefined;
    if (
      typeof headline === "string" &&
      typeof publisher === "string" &&
      typeof published === "string"
    ) {
      items.push({ headline, publisher, published });
    }
  }
  return items;
}

function extrasOf(symbol: string): Extras {
  const raw: unknown = Object.entries(RUN.companies).find(
    ([key]) => key === symbol,
  )?.[1];
  if (typeof raw !== "object" || raw === null) {
    return { closes: [], headlines: [], passages: 0 };
  }
  const closes: unknown = "closes" in raw ? raw.closes : undefined;
  const headlines: unknown =
    "all_headlines" in raw ? raw.all_headlines : undefined;
  const passages: unknown =
    "passages_retrieved" in raw ? raw.passages_retrieved : undefined;
  return {
    closes: parseCloses(closes),
    headlines: parseHeadlines(headlines),
    passages: typeof passages === "number" ? passages : 0,
  };
}

export interface SecFigures {
  priorYear: string;
  latestYear: string;
  revenue: { prior: number; latest: number; growth: number };
  netIncome: { prior: number; latest: number };
}

/** Last year and this year, labelled by the fiscal year of the latest period end. */
export function secOf(item: Company): SecFigures {
  const end = Number(item.fundamentals.latest_period_end.slice(0, 4));
  const f = item.fundamentals;
  return {
    priorYear: `FY${end - 1}`,
    latestYear: `FY${end}`,
    revenue: {
      prior: f.revenue_prior,
      latest: f.revenue_latest,
      growth: f.revenue_growth,
    },
    netIncome: { prior: f.net_income_prior, latest: f.net_income_latest },
  };
}

export interface PriceView {
  points: PricePoint[];
  min: number;
  max: number;
  first: string;
  last: string;
  lastClose: number;
  sma50: number;
  sma200: number;
}

/** One year of closes from the recorded run, with the two averages and the last close. */
export function priceOf(item: Company, symbol: string): PriceView {
  const points = extrasOf(symbol).closes;
  const closes = points.map((point) => point.close);
  const levels = [item.technicals.sma_50, item.technicals.sma_200];
  return {
    points,
    min: Math.min(...closes, ...levels),
    max: Math.max(...closes, ...levels),
    first: points[0]?.date ?? "",
    last: points[points.length - 1]?.date ?? "",
    lastClose: item.technicals.last_close,
    sma50: item.technicals.sma_50,
    sma200: item.technicals.sma_200,
  };
}

export function headlinesOf(symbol: string): Headline[] {
  return extrasOf(symbol).headlines;
}

export function passagesRetrieved(symbol: string): number {
  return extrasOf(symbol).passages;
}

export interface PassageView {
  /** Filing passages cited by the findings. */
  cited: number;
  /** The first cited passage, or null when the findings cite none. */
  source: Source | null;
}

export function passageOf(item: Company): PassageView {
  const filings = item.findings
    .flatMap((finding) => finding.sources)
    .filter((source) => source.kind === "filing");
  return { cited: filings.length, source: filings[0] ?? null };
}

/** Share of words that are plain lower-case words, as a rough test of prose over a table or a list. */
function proseScore(text: string): number {
  const words = text
    .slice(0, 400)
    .split(/\s+/)
    .filter((word) => word.length > 0);
  if (words.length === 0) return 0;
  const plain = words.filter((word) => /^[a-z][a-z,.;:'’-]*$/.test(word));
  return plain.length / words.length;
}

/**
 * The passage that reads as prose: the filing source with the highest share of plain words. The excerpt starts at the
 * first full sentence (a full stop, then a capital letter), so it never opens in the middle of a table.
 */
export function readablePassage(
  sources: Source[],
): { origin: string; text: string } | null {
  const filings = sources.filter((source) => source.kind === "filing");
  const best = filings.reduce<Source | null>(
    (chosen, source) =>
      chosen === null || proseScore(source.detail) > proseScore(chosen.detail)
        ? source
        : chosen,
    null,
  );
  if (best === null) return null;
  const sentence = /[.!?]\s+(?=[A-Z][a-z])/.exec(best.detail);
  const from = sentence ? sentence.index + sentence[0].indexOf(" ") + 1 : 0;
  const body = best.detail.slice(from);
  return { origin: originLabel(best.title), text: excerpt(body, 230) };
}

/** "10-K filed 2026-02-25, item7, passage 6" becomes "10-K filed 25 Feb 2026, Item 7". */
export function originLabel(title: string): string {
  const match = /filed (\d{4}-\d{2}-\d{2}), item(\d+)/.exec(title);
  if (!match) return title;
  return `10-K filed ${dayLabel(match[1] ?? "")}, Item ${match[2] ?? ""}`;
}

/** A passage cut at a word boundary, for the box on the slide. */
export function excerpt(text: string, max = 300): string {
  if (text.length <= max) return text;
  const cut = text.slice(0, max);
  const space = cut.lastIndexOf(" ");
  return `${(space > 0 ? cut.slice(0, space) : cut).trimEnd()}…`;
}

/** The words for the followed company's correlation with SPY, as the value's range allows. */
export function correlationWords(correlation: number): string {
  if (correlation < -0.1) return "tends to move the other way";
  if (correlation > 0.2) return "tends to move with the market";
  return "moves largely on its own";
}

export interface Lane {
  name: string;
  judgement: Judgement;
  why: string;
}

/** The four areas in rule order, with the names the rules use on screen. */
export function lanesOf(item: Company): Lane[] {
  return [
    { name: "Fundamentals", ...judgementAndWhy(item.areas.fundamentals) },
    { name: "News", ...judgementAndWhy(item.areas.news) },
    { name: "Price trend", ...judgementAndWhy(item.areas.technicals) },
    { name: "Market", ...judgementAndWhy(item.areas.market_context) },
  ];
}

function judgementAndWhy(area: { judgement: string; why: string }) {
  return { judgement: judgementOf(area.judgement), why: area.why };
}

export interface Gate {
  question: string;
  answer: boolean;
  note: string;
}

export interface Walk {
  gates: Gate[];
  /** Indexes of the gates the token passes through. */
  visited: number[];
  stance: Stance;
  reason: string;
}

/** The three gates of the rating rules, answered from the company's judgements with rules.ts. */
export function walkOf(item: Company): Walk {
  const areas = areasOf(item);
  const seriousRisk =
    item.serious_risk !== null && item.serious_risk !== undefined;
  const positives = positiveCount(areas);
  const avoid = areas.fundamentals === "negative" || seriousRisk;
  const fundamentalsPositive = areas.fundamentals === "positive";
  const gates: Gate[] = [
    {
      question: "Fundamentals negative, or a serious risk?",
      answer: avoid,
      note: seriousRisk
        ? "A serious risk is reported"
        : `Fundamentals: ${areas.fundamentals}`,
    },
    {
      question: "Fundamentals positive?",
      answer: fundamentalsPositive,
      note: `Fundamentals: ${areas.fundamentals}`,
    },
    {
      question: "At least 3 of 4 areas positive?",
      answer: positives >= 3,
      note: `${positives} of 4 positive`,
    },
  ];
  const stance = deriveStance(areas, seriousRisk);
  const visited = avoid ? [0] : fundamentalsPositive ? [0, 1, 2] : [0, 1];
  return {
    gates,
    visited,
    stance,
    reason: ratingReason(areas, seriousRisk, stance),
  };
}

export interface Slice {
  symbol: string;
  name: string;
  weight: number;
}

/** Holdings with a weight, in board order. Cash is separate. */
export const SLICES: Slice[] = BOARD.filter((row) => row.weight > 0).map(
  (row) => ({ symbol: row.symbol, name: row.name, weight: row.weight }),
);
export const CASH = CASH_WEIGHT;

export interface Sizing {
  swing: number;
  correlation: number;
  group: { symbol: string; correlation: number }[];
}

interface BoardExtra {
  symbol: string;
  yearlyVolatility: number;
  correlation: number;
}

function boardExtras(): BoardExtra[] {
  return RUN.board.map((row) => ({
    symbol: row.symbol,
    yearlyVolatility: row.yearly_volatility,
    correlation: row.correlation_with_spy,
  }));
}

/** The followed company's yearly swing and its correlation with SPY, against the other 19 companies. */
export function sizingOf(symbol: string): Sizing {
  const rows = boardExtras();
  const mine = rows.find((row) => row.symbol === symbol);
  return {
    swing: mine?.yearlyVolatility ?? 0,
    correlation: mine?.correlation ?? 0,
    group: rows.map((row) => ({
      symbol: row.symbol,
      correlation: row.correlation,
    })),
  };
}

export interface CheckView {
  name: string;
  /** Who runs the check: Python for the limits, the AI for the rest. */
  by: "ai" | "python";
  label: string;
  pass: boolean;
  /** The recorded note in plain words; for a concern it says what the concern means. */
  meaning: string;
}

const CHECK_LABELS: Record<string, string> = {
  evidence_support: "Claims match the sources",
  skill_coverage: "All four areas covered",
  stance_consistency: "Ratings fit the findings",
  risk_disclosure: "Risks are stated",
  portfolio_fit: "Portfolio fits the research",
  constraints: "Within risk limits",
};

const CONCERN_MEANING: Record<string, string> = {
  portfolio_fit:
    "Some Buy-rated companies got no money, and the run does not explain why.",
};

export const CHECK_VIEWS: CheckView[] = CHECKS.map((check) => ({
  name: check.name,
  by: check.name === "constraints" ? "python" : "ai",
  label: CHECK_LABELS[check.name] ?? check.name,
  pass: check.result === "pass",
  meaning:
    check.result === "pass"
      ? "Checked against the sources and the limits."
      : (CONCERN_MEANING[check.name] ?? check.note),
}));

export interface Purchase {
  shares: string;
  cost: string;
}

export function purchaseOf(item: Company): Purchase | null {
  if (item.shares === null || item.cost === null) return null;
  return { shares: Number(item.shares).toFixed(2), cost: item.cost };
}
