// Types for every v2 API response. Written from the backend (backend/app/v2/api.py, service.py, prices.py,
// usage_store.py, progress.py, backend/app/agents/analyst.py, critic.py, rating.py, report.py) and checked against
// recorded server responses. Money and exact amounts are decimal strings; fields that older runs lack are optional.

// ---- Literal unions -----------------------------------------------------------------------------------------------

export type Profile = "conservative" | "moderate" | "aggressive";
/** Run status as the service renders it (service.py _render). */
export type RunStatus =
  | "running"
  | "awaiting_approval"
  | "approved"
  | "not_approved"
  | "rejected"
  | "completed"
  | "failed";
/** Progress phase (progress.py). */
export type Phase = "research" | "allocation" | "critic" | "done";
/** Per-company state in the progress record (progress.py). */
export type CompanyState = "waiting" | "working" | "done" | "failed";
/** Status of one company's research card. Older runs may have no status. */
export type CardStatus = "success" | "insufficient_evidence" | "failed";
export type Stance = "BUY" | "HOLD" | "AVOID";
export type Confidence = "low" | "medium" | "high";
export type Judgement = "positive" | "mixed" | "negative" | "no_data";
export type Skill = "fundamentals" | "news" | "technicals" | "market_context";
export type CriticDecision = "APPROVE" | "REVISE" | "REJECT";
export type CheckResult = "pass" | "concern";
export type CheckName =
  | "evidence_support"
  | "skill_coverage"
  | "stance_consistency"
  | "risk_disclosure"
  | "portfolio_fit"
  | "constraints";
/** Progress event kinds (progress.py _event callers). */
export type EventKind =
  | "run_started"
  | "company_started"
  | "company_done"
  | "company_failed"
  | "allocation_started"
  | "allocation_done"
  | "critic_started"
  | "critic_done"
  | "revision_requested"
  | "run_finished"
  | "run_failed";
/** Chart ranges (prices.py CHART_RANGES). */
export type ChartRange = "1d" | "1w" | "1m" | "3m" | "1y" | "max";
/** Usage ranges (usage_store.py RANGES). */
export type UsageRange = "today" | "7d" | "30d" | "all";
export type Provider = "anthropic" | "litellm" | "fixture";
/** Status of one recorded AI call (llm/usage.py STATUSES). */
export type UsageStatus =
  "ok" | "invalid_output" | "truncated" | "refused" | "error" | "uncertain";
/** Purpose of a recorded AI call: the agent that made it, or embeddings for filing search (llm/embeddings.py). */
export type UsagePurpose = "analyst" | "rationale" | "critic" | "embedding";

// ---- Errors -------------------------------------------------------------------------------------------------------

/** The error body every non-2xx response carries (api.py _error). `status` is a code word such as "not_signed_in". */
export interface ApiErrorBody {
  error: { status: string; message: string };
}

// ---- Health, session, universe ------------------------------------------------------------------------------------

export interface HealthResponse {
  status: "ok";
  service: "agent-of-odds-v2";
  login_configured: boolean;
}

export interface MeResponse {
  user_id: string;
  email: string;
  name: string | null;
}

export interface LogoutResponse {
  status: "signed_out";
}

export interface Company {
  symbol: string;
  name: string;
  sector: string | null;
}

export interface UniverseResponse {
  cutoff: string;
  price_window: [string, string];
  fill_date: string;
  data_label: string;
  companies: Company[];
}

// ---- Runs ---------------------------------------------------------------------------------------------------------

export interface RunListItem {
  run_id: string;
  portfolio_id: string;
  profile: Profile;
  status: RunStatus;
  created_at: string;
}

export interface RunListResponse {
  runs: RunListItem[];
}

export interface RunError {
  status: string;
  message: string;
}

export interface Finding {
  skill: Skill;
  text: string;
  citations: string[];
}

export interface AreaJudgement {
  judgement: Judgement;
  why: string;
}

export interface SeriousRisk {
  text: string;
  citations: string[];
}

/** One company's research card (analyst.py validate_card). Older runs lack `status`, `limitations`, `areas`,
 * `rating_reason` and some others, so they are optional. */
export interface Card {
  company: string;
  status?: CardStatus;
  stance: Stance;
  confidence: Confidence;
  findings: Finding[];
  risks: string[];
  limitations?: string[];
  areas?: Record<Skill, AreaJudgement>;
  serious_risk?: SeriousRisk | null;
  would_change?: string;
  rating_reason?: string;
}

/** Per-company numbers the research used (graph.py figures_from_state). Null when the data was missing. */
export interface Figures {
  revenue_growth: number | null;
  news_count: number | null;
  return_12m: number | null;
  excess_return_vs_benchmark: number | null;
}

/** A 10-K passage the cards cite (sec:...). */
export interface SecSource {
  symbol: string;
  section: string;
  filed: string;
  filing_id: string;
  url: string;
  text: string;
}

/** A news item the cards cite (news:...). */
export interface NewsSource {
  symbol: string;
  kind: "news";
  publisher: string | null;
  published: string;
  headline: string;
  url: string;
  text: string;
}

/** One value in a tool source: a number, text, flag, list or a missing value. */
export type ToolValue = string | number | boolean | null | string[];

/** Figures a tool computed for one company (tool:...). The values depend on the skill. */
export interface ToolSource {
  symbol: string;
  values: Record<string, ToolValue>;
}

export type Source = SecSource | NewsSource | ToolSource;

export interface EligibilityResponse {
  eligible: string[];
  excluded: Record<string, string[]>;
}

export interface AllocationPolicy {
  schema_version: number;
  policy_id: string;
  as_of: string;
  symbols: string[];
  capital: string;
  currency: string;
  objective: string;
  min_asset_weight: string;
  max_asset_weight: string;
  min_cash_weight: string;
  max_cash_weight: string;
  review_frequency: string;
}

export interface Allocation {
  profile: Profile;
  policy: AllocationPolicy;
  weights: Record<string, string>;
  amounts: Record<string, string>;
  cash_weight: string;
  cash_amount: string;
  capital: string;
  estimated_variance: number;
  volatility: number;
}

export interface RationaleHolding {
  symbol: string;
  recommendation: Stance;
  reason: string;
  recommendation_source: string;
}

export interface Rationale {
  summary: string;
  holdings: RationaleHolding[];
}

export interface CriticCheck {
  name: CheckName;
  result: CheckResult;
  note: string;
}

export interface Critic {
  decision: CriticDecision;
  target: string | null;
  feedback: string;
  notes: string[];
  checks: CriticCheck[];
  source: "model" | "code";
}

/** The paper book's plan: exact fractions as strings, e.g. "47291026837/1250000". */
export interface BookHolding {
  quantity: string;
  cost: string;
}

/** One ledger entry of the paper book (domain/paper.py). Funding has no symbol; buys have symbol, quantity and price. */
export interface JournalEntry {
  entry_id: string;
  kind: "funding" | "buy";
  cash_delta: string;
  symbol?: string;
  quantity?: string;
  price?: string;
  fee?: string;
  execution_at?: string;
  source_id?: string;
}

export interface BookPlan {
  journal: JournalEntry[];
  execution_at: string;
  fee_bps: string;
  conventions: Record<string, string>;
  balances: {
    cash: string;
    capital: string;
    fees: string;
    position_cost: string;
    equity_at_fill: string;
    difference: string;
    holdings: Record<string, BookHolding>;
  };
}

export interface Book {
  run_id: string;
  proposal_id: string;
  plan: BookPlan;
  opened_at?: string;
  profile?: Profile;
}

export interface ReportResearch {
  symbol: string;
  name: string;
  sector: string | null;
  status?: CardStatus;
  stance: Stance;
  confidence: Confidence;
  findings: Finding[];
  findings_by_skill: Partial<Record<Skill, Finding[]>>;
  risks: string[];
  limitations: string[];
  areas?: Record<Skill, AreaJudgement> | null;
  serious_risk?: SeriousRisk | null;
  would_change?: string | null;
  rating_reason?: string | null;
}

export interface ReportAllocation {
  symbol: string;
  weight: string;
  amount: string;
  held: boolean;
  recommendation: Stance | null;
  reason: string;
}

export interface ReportBook {
  proposal_id: string;
  execution_at: string;
  cash: string;
  cash_display: string;
  holdings: Record<
    string,
    BookHolding & { quantity_display: string; cost_display: string }
  >;
}

export interface DataSources {
  cutoff: string;
  price_window: [string, string];
  fill_date: string;
  benchmark: string;
  filings: Record<string, string>;
  news_counts: Record<string, number>;
  availability: string;
}

/** The user-facing report for a completed run (report.py build_report). */
export interface Report {
  title: string;
  profile: Profile;
  as_of: string;
  research: ReportResearch[];
  excluded: Record<string, string[]>;
  allocation: ReportAllocation[];
  cash: { weight: string; amount: string };
  volatility: number;
  summary: string;
  critic: {
    decision: CriticDecision;
    feedback: string;
    notes: string[];
    checks: CriticCheck[] | null;
  };
  data_sources: DataSources | null;
  limitations: string[];
  skills: Skill[];
  book: ReportBook | null;
}

export interface ProgressRecord {
  phase: Phase;
  started_at: string;
  finished_at: string | null;
  companies: Record<string, CompanyState>;
  calls_done: number;
  events: { at: string; kind: EventKind; symbol: string | null }[];
}

/** The full run view (service.py _render). */
export interface RunView {
  run_id: string;
  portfolio_id: string;
  profile: Profile;
  status: RunStatus;
  symbols: string[] | null;
  cards: Record<string, Card>;
  sources: Record<string, Source>;
  figures: Record<string, Figures> | null;
  progress: ProgressRecord | null;
  data_label: string | null;
  eligibility: EligibilityResponse | null;
  allocation: Allocation | null;
  rationale: Rationale | null;
  critic: Critic | null;
  proposal_id: string | null;
  book: Book | null;
  report: Report | null;
  error: RunError | null;
}

// ---- Portfolio ----------------------------------------------------------------------------------------------------

export interface PortfolioHolding {
  symbol: string;
  name: string;
  weight: number | null;
  shares: number | null;
  bought_at: string | null;
  cost: string | null;
  last_price: string | null;
  value: string | null;
  gain: string | null;
  gain_pct: number | null;
  stance: Stance | null;
  confidence: Confidence | null;
}

/** The newest paper book valued at the last stored price (service.py build_portfolio). */
export interface PortfolioResponse {
  run_id: string;
  profile: Profile;
  opened_at: string;
  as_of: string | null;
  start_value: string;
  value: string | null;
  gain: string | null;
  gain_pct: number | null;
  cash: string;
  expected_volatility: number | null;
  holdings: PortfolioHolding[];
}

// ---- Portfolios ---------------------------------------------------------------------------------------------------

/** The newest run of a portfolio, as listed in GET /api/v2/portfolios. */
export interface PortfolioLatestRun {
  run_id: string;
  status: RunStatus;
  created_at: string;
}

/** One portfolio in the list (GET /api/v2/portfolios, oldest first). value and gain_pct come from its approved book. */
export interface PortfolioSummary {
  portfolio_id: string;
  name: string;
  created_at: string;
  run_count: number;
  latest_run: PortfolioLatestRun | null;
  has_book: boolean;
  value: string | null;
  gain_pct: number | null;
}

export interface PortfoliosResponse {
  portfolios: PortfolioSummary[];
}

// ---- Prices -------------------------------------------------------------------------------------------------------

export interface WatchlistCompany {
  symbol: string;
  name: string | null;
  sector: string | null;
  last_price: number | null;
  change: number | null;
  change_pct: number | null;
  line: number[];
}

export interface WatchlistResponse {
  market_open: boolean;
  as_of: string | null;
  next_open: string | null;
  companies: WatchlistCompany[];
}

export interface Candle {
  /** Intraday ranges: Unix seconds. Daily and monthly ranges: "YYYY-MM-DD". */
  time: number | string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

export interface ChartResponse {
  symbol: string;
  range: ChartRange;
  candle: string;
  candles: Candle[];
  last_price: number;
  last_bar_at: string;
  market_open: boolean;
  change: number | null;
  change_pct: number | null;
  change_basis: "previous close" | "start of range" | null;
  high: number | null;
  low: number | null;
  poll_seconds: number;
}

/**
 * One page of older candles (GET /api/v2/prices/{symbol}/history). Candles are ascending and all older than `before`.
 * `oldest_available` is the time of the oldest candle we hold for this range, or null.
 */
export interface ChartHistoryResponse {
  symbol: string;
  range: ChartRange;
  candle: string;
  candles: Candle[];
  has_more: boolean;
  oldest_available: number | string | null;
}

// ---- Usage --------------------------------------------------------------------------------------------------------

export interface UsageAggregate {
  calls: number;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  cache_write_tokens: number;
  cost_usd: string;
  unknown_cost_calls: number;
}

export interface UsageDay extends UsageAggregate {
  day: string;
}

export interface UsageModel extends UsageAggregate {
  provider: Provider;
  model: string;
}

export interface UsagePurposeRow extends UsageAggregate {
  purpose: UsagePurpose;
}

export interface UsageRun extends UsageAggregate {
  run_id: string;
  started_at: string | null;
  mine: boolean;
}

export interface UsageCall {
  created_at: string;
  provider: Provider;
  model: string;
  purpose: UsagePurpose;
  run_id: string | null;
  mine: boolean;
  symbol: string | null;
  status: UsageStatus;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  cache_write_tokens: number;
  cost_usd: string | null;
  duration_ms: number | null;
}

export interface UsageResponse {
  range: UsageRange;
  timezone: string;
  tracking_since: string | null;
  budget: {
    limit_usd: string;
    spent_usd: string;
    left_usd: string;
    unknown_cost_calls: number;
    period_start: string;
    resets_on: string;
  };
  totals: UsageAggregate;
  by_day: UsageDay[];
  by_model: UsageModel[];
  by_purpose: UsagePurposeRow[];
  by_run: UsageRun[];
  recent: UsageCall[];
}

export type RunUsageResponse = UsageAggregate;

export interface EstimateResponse {
  companies: number;
  model: string;
  provider: Provider;
  calls: number;
  expected_usd: string | null;
  upper_usd: string | null;
  basis: "recorded runs" | "defaults";
  runs_used: number;
}

/** True for a news source (its citations start news:). */
export function isNewsSource(source: Source): source is NewsSource {
  return "kind" in source && source.kind === "news";
}

/** True for a tool source: the metrics a tool computed (its citations start tool:). */
export function isToolSource(source: Source): source is ToolSource {
  return "values" in source;
}
