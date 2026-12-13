import type {
  ChartHistoryResponse,
  ChartRange,
  ChartResponse,
  EstimateResponse,
  HealthResponse,
  LogoutResponse,
  MeResponse,
  PortfolioResponse,
  Profile,
  RunListResponse,
  RunUsageResponse,
  RunView,
  UniverseResponse,
  UsageRange,
  UsageResponse,
  WatchlistResponse,
} from "./types";

/** A failed API call. `status` is the HTTP status; `code` is the server's error status word, when given. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string | null;

  constructor(message: string, status: number, code: string | null = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

/** The `error` object of a failed response body, when the body has one (api.py _error). */
function errorFields(value: unknown): { message?: string; status?: string } {
  if (typeof value !== "object" || value === null || !("error" in value))
    return {};
  const error = value.error;
  if (typeof error !== "object" || error === null) return {};
  const fields: { message?: string; status?: string } = {};
  if ("message" in error && typeof error.message === "string")
    fields.message = error.message;
  if ("status" in error && typeof error.status === "string")
    fields.status = error.status;
  return fields;
}

/**
 * Calls the v2 API. Non-2xx responses throw an ApiError with the server's message.
 * This is the only place where a response body is trusted as a typed value: the server's contract is typed in
 * types.ts, and the body is cast to the caller's type here and nowhere else.
 */
async function api<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(
    path,
    body === undefined
      ? {}
      : {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        },
  );
  let value: unknown = null;
  try {
    value = await response.json();
  } catch {
    value = null;
  }
  if (!response.ok) {
    const error = errorFields(value);
    throw new ApiError(
      error.message || `Request failed (HTTP ${response.status})`,
      response.status,
      error.status ?? null,
    );
  }
  return value as T;
}

export const getHealth = () => api<HealthResponse>("/api/v2/health");
export const getMe = () => api<MeResponse>("/api/v2/me");
export const getUniverse = () => api<UniverseResponse>("/api/v2/universe");
/** Starts a run. `symbols` is omitted (all companies) when undefined. */
export const startRun = (profile: Profile, symbols?: string[]) =>
  api<RunView>("/api/v2/runs", { profile, symbols });
export const getRun = (id: string) =>
  api<RunView>(`/api/v2/runs/${encodeURIComponent(id)}`);
/** The user's runs, newest first: { runs: [{ run_id, profile, status, created_at }] }. */
export const getRuns = () => api<RunListResponse>("/api/v2/runs");
/** Watchlist: market state and last price, change and price line for every company. */
export const getWatchlist = () => api<WatchlistResponse>("/api/v2/watchlist");
/** The latest approved portfolio. Rejects with ApiError status 404 (code no_portfolio) when there is none. */
export const getPortfolio = () => api<PortfolioResponse>("/api/v2/portfolio");
export const decideRun = (id: string, proposal_id: string, approved: boolean) =>
  api<RunView>(`/api/v2/runs/${encodeURIComponent(id)}/approve`, {
    proposal_id,
    approved,
  });
export const logout = () => api<LogoutResponse>("/auth/logout", {});
/** Stored price candles for one company. range is 1d, 1w, 1m, 3m, 1y or max. Sign-in required. */
export const getPrices = (symbol: string, range: ChartRange) =>
  api<ChartResponse>(
    `/api/v2/prices/${encodeURIComponent(symbol)}?range=${encodeURIComponent(range)}`,
  );
/**
 * One page of candles older than `before` (the time of the oldest candle already shown). Sign-in required.
 * Rejects with 401, 404, 422 or 503 like the other price calls.
 */
export const getPriceHistory = (
  symbol: string,
  range: ChartRange,
  before: number | string,
) =>
  api<ChartHistoryResponse>(
    `/api/v2/prices/${encodeURIComponent(symbol)}/history?range=${encodeURIComponent(range)}&before=${encodeURIComponent(String(before))}`,
  );
/** LLM usage for a range: today, 7d, 30d or all. Sign-in required. */
export const getUsage = (range: UsageRange) =>
  api<UsageResponse>(`/api/v2/usage?range=${encodeURIComponent(range)}`);
/** Estimated cost of a run with this many companies, before it starts. Sign-in required. */
export const getEstimate = (companies: number) =>
  api<EstimateResponse>(
    `/api/v2/estimate?companies=${encodeURIComponent(companies)}`,
  );
/** Recorded AI-call totals for one of the user's runs. */
export const getRunUsage = (runId: string) =>
  api<RunUsageResponse>(`/api/v2/usage/runs/${encodeURIComponent(runId)}`);

/** Starts a research run. Resolves to the run at once with status "running"; 409 run_in_progress when one is already going. */
export const postRun = (profile: Profile, symbols?: string[]) =>
  startRun(profile, symbols);
