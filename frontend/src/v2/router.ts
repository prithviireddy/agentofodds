// Small typed router for the History API: paths such as /company/MSFT, /agents/RUN_ID and /how-it-works.
// Old hash links (#/company/MSFT) are converted once, on start, by legacyHashTarget.

import type { Route } from "./appTypes";

/** First path segments that belong to the app. Anything else is not an app path. */
const APP_HEADS = new Set([
  "company",
  "agents",
  "report",
  "new",
  "portfolio",
  "usage",
  "how-it-works",
  "portfolios",
]);

/** Pages that take no id: the path must be exactly /new, /portfolio, /usage or /how-it-works. /portfolios and /portfolios/new are handled in parseRoute. */
const SINGLE = new Set(["new", "portfolio", "usage", "how-it-works"]);

function notFound(query: Record<string, string>): Route {
  return { name: "notfound", query };
}

/** Decodes one path segment; null when it is not valid percent-encoding. */
function decodeSegment(part: string): string | null {
  try {
    return decodeURIComponent(part);
  } catch {
    return null;
  }
}

/** Reads a path and query into a route. Company symbols are upper-cased; run ids are kept as typed. */
export function parseRoute(pathname: string, search = ""): Route {
  const query: Record<string, string> = Object.fromEntries(
    new URLSearchParams(search),
  );
  const parts: string[] = [];
  for (const raw of pathname.split("/")) {
    if (!raw) continue;
    const part = decodeSegment(raw);
    if (part === null) return notFound(query);
    parts.push(part);
  }
  const [head, id] = parts;
  if (head === undefined) return { name: "home", query };
  if (!APP_HEADS.has(head)) return notFound(query);
  if (head === "portfolios") {
    if (parts.length === 1) return { name: "portfolios", query };
    if (parts.length === 2 && id === "new")
      return { name: "newPortfolio", query };
    return notFound(query);
  }
  if (SINGLE.has(head)) {
    if (parts.length !== 1) return notFound(query);
    if (head === "how-it-works") return { name: "how", query };
    return {
      name: head === "new" ? "new" : (head as "portfolio" | "usage"),
      query,
    };
  }
  if (parts.length > 2) return notFound(query);
  switch (head) {
    case "company":
      return { name: "company", symbol: id?.toUpperCase(), query };
    case "agents":
      return { name: "agents", runId: id, query };
    case "report":
      return { name: "report", runId: id, query };
    default:
      return notFound(query);
  }
}

/** True for the first path segment of an app page (or for the home page). */
export function isAppPath(pathname: string): boolean {
  const head = pathname.split("/").filter(Boolean)[0];
  return head === undefined || APP_HEADS.has(head);
}

/**
 * The path an old hash link means, or null when the address has no old-style hash. #/prices/SYM and #/research/SYM
 * mean the company page; #/how means how-it-works. Query parameters in the hash are kept.
 */
export function legacyHashTarget(hash: string, search: string): string | null {
  if (!hash.startsWith("#/")) return null;
  const [pathPart = "", hashQuery = ""] = hash.slice(1).split("?");
  const [head = "", ...rest] = pathPart.split("/").filter(Boolean);
  const mapped =
    head === "prices" || head === "research"
      ? "company"
      : head === "how"
        ? "how-it-works"
        : head;
  const params = new URLSearchParams(search);
  for (const [key, value] of new URLSearchParams(hashQuery)) {
    params.set(key, value);
  }
  const query = params.toString();
  return (
    "/" +
    [mapped, ...rest].filter(Boolean).join("/") +
    (query ? `?${query}` : "")
  );
}
