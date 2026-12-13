// Shared app-level types: the route the address names, and the props every page receives from App.

import type { Theme } from "./ui";
import type {
  Company,
  HealthResponse,
  MeResponse,
  PortfolioSummary,
  RunListItem,
  UniverseResponse,
  WatchlistResponse,
} from "./types";

export type RouteName =
  | "company"
  | "agents"
  | "report"
  | "new"
  | "portfolio"
  | "usage"
  | "how"
  | "portfolios"
  | "newPortfolio"
  | "home"
  | "notfound";

/** The route the address names. Only the fields a route names are set (symbol for company, runId for agents and report). */
export interface Route {
  name: RouteName;
  symbol?: string;
  runId?: string;
  query: Record<string, string>;
}

/** Props that App passes to every page (the signed-out pages get the same object). */
export interface PageCommonProps {
  me: MeResponse | null;
  health: HealthResponse | null;
  universe: UniverseResponse | null;
  companies: Company[] | null;
  watch: WatchlistResponse | null;
  /** Runs of the current portfolio only, newest first; null until the list is loaded. */
  runs: RunListItem[] | null;
  /** The current portfolio (the one the tab chose, or the one a run link names). */
  portfolio: PortfolioSummary | null;
  portfolioId: string | null;
  /** All the user's portfolios, oldest first; null until loaded. */
  portfolios: PortfolioSummary[] | null;
  refreshPortfolios: () => Promise<void>;
  /** Called after a new portfolio is created: App selects it. */
  onPortfolioCreated: (portfolio: PortfolioSummary) => void;
  route: Route;
  navigate: (path: string) => void;
  theme: Theme;
  refreshRuns: () => Promise<void>;
  refreshWatch: () => Promise<void>;
  onSignedOut: () => void;
}

/** Load state of one page section: idle before the first request, then loading, ready, none (no data yet) or error. */
export type LoadStatus = "idle" | "loading" | "ready" | "none" | "error";
