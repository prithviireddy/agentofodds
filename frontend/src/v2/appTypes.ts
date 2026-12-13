// Shared app-level types: the route the address names, and the props every page receives from App.

import type { Theme } from "./ui";
import type {
  Company,
  HealthResponse,
  MeResponse,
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
  runs: RunListItem[] | null;
  route: Route;
  navigate: (path: string) => void;
  theme: Theme;
  refreshRuns: () => Promise<void>;
  refreshWatch: () => Promise<void>;
  onSignedOut: () => void;
}

/** Load state of one page section: idle before the first request, then loading, ready, none (no data yet) or error. */
export type LoadStatus = "idle" | "loading" | "ready" | "none" | "error";
