import { Fragment, useEffect, useState, type ReactNode } from "react";
import {
  ApiError,
  getHealth,
  getMe,
  getPortfolios,
  getRuns,
  getUniverse,
  getUsage,
  getWatchlist,
  logout,
} from "./api";
import { LOGIN_ERRORS, SESSION_ENDED, THEME_KEY } from "./format";
import { Button, EmptyState, Notice, type Theme } from "./ui";
import { Sidebar, SiteHead, TopBar } from "./components/Shell";
import Home from "./pages/Home";
import Company from "./pages/Company";
import NewRun from "./pages/NewRun";
import Agents from "./pages/Agents";
import Portfolio from "./pages/Portfolio";
import Report from "./pages/Report";
import Usage from "./pages/Usage";
import HowItWorks from "./pages/HowItWorks";
import Landing from "./pages/Landing";
import NewPortfolio from "./pages/NewPortfolio";
import Portfolios from "./pages/Portfolios";
import {
  readSavedPortfolio,
  resolveChoice,
  saveSavedPortfolio,
} from "./portfolioState";
import type { PageCommonProps, Route } from "./appTypes";
import { isAppPath, legacyHashTarget, parseRoute } from "./router";
import type {
  HealthResponse,
  MeResponse,
  PortfolioSummary,
  RunListItem,
  UniverseResponse,
  UsageResponse,
  WatchlistResponse,
} from "./types";

const WATCH_EVERY_MS = 60 * 1000;
const RUNS_WHILE_RUNNING_MS = 2 * 1000;

/** Moves an old hash link (#/company/SYM and the like) to its path, so the address bar shows the new address. */
function applyLegacyHash(): void {
  const target = legacyHashTarget(window.location.hash, window.location.search);
  if (target !== null) window.history.replaceState(null, "", target);
}

/** The route at start. */
function startRoute(): Route {
  applyLegacyHash();
  return parseRoute(window.location.pathname, window.location.search);
}

function NotFound() {
  return (
    <section className="not-found">
      <h1 tabIndex={-1}>Page not found</h1>
      <p>This address is not a page in Agent of Odds.</p>
      <Button kind="primary" href="/">
        Go to Home
      </Button>
    </section>
  );
}

function readTheme(): Theme {
  try {
    return localStorage.getItem(THEME_KEY) === "light" ? "light" : "dark";
  } catch {
    return "dark";
  }
}

function errorMessage(failure: unknown): string {
  return (
    (failure instanceof Error && failure.message) || "Something went wrong."
  );
}

export default function App() {
  const [ready, setReady] = useState(false);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [me, setMe] = useState<MeResponse | null>(null);
  // Company list from the backend; null when unavailable (the app still runs).
  const [universe, setUniverse] = useState<UniverseResponse | null>(null);
  const [watch, setWatch] = useState<WatchlistResponse | null>(null);
  // Every run of the user, any portfolio. Pages get only the current portfolio's runs (see portfolioRuns).
  const [allRuns, setAllRuns] = useState<RunListItem[] | null>(null);
  const [portfolios, setPortfolios] = useState<PortfolioSummary[] | null>(null);
  const [portfoliosFailed, setPortfoliosFailed] = useState(false);
  // The portfolio this tab chose (or the last one chosen, for a new tab). Run links override it for the page shown.
  const [savedId, setSavedId] = useState<string | null>(readSavedPortfolio);
  const [spend, setSpend] = useState<UsageResponse["budget"] | null>(null);
  const [notice, setNotice] = useState("");
  const [route, setRoute] = useState<Route>(startRoute);
  const [routeVersion, setRouteVersion] = useState(0);
  const [theme, setTheme] = useState<Theme>(readTheme);
  const [lastSymbol, setLastSymbol] = useState<string | null>(null);

  const signedIn = Boolean(me);
  const companies = universe?.companies ?? null;
  const defaultSymbol =
    companies?.[0]?.symbol ?? watch?.companies?.[0]?.symbol ?? null;
  // The company the route names, or the last one viewed, or the first company, for the sidebar and the page.
  const pageSymbol = route.symbol ?? lastSymbol ?? defaultSymbol ?? null;
  const companyHref = pageSymbol ? `/company/${pageSymbol}` : "/company";
  // The sidebar's running mark counts runs of every portfolio.
  const runningNow = Boolean(allRuns?.some((run) => run.status === "running"));

  // The current portfolio: a run link names its portfolio; otherwise the saved choice (or the first one).
  // A run link is resolved from the run list, so the page never shows a run under the wrong portfolio.
  const linkedRun =
    route.runId && allRuns
      ? (allRuns.find((run) => run.run_id === route.runId) ?? null)
      : null;
  const linkedPortfolio =
    linkedRun && portfolios
      ? (portfolios.find(
          (item) => item.portfolio_id === linkedRun.portfolio_id,
        ) ?? null)
      : null;
  const portfolio = linkedPortfolio ?? resolveChoice(portfolios, savedId);
  const portfolioId = portfolio?.portfolio_id ?? null;
  const portfolioRuns =
    allRuns && portfolioId
      ? allRuns.filter((run) => run.portfolio_id === portfolioId)
      : null;
  // A run link waits for the run list, so the page does not briefly show the previous portfolio.
  const runPending = Boolean(route.runId) && allRuns === null;

  /** Drops the signed-in state and everything shown for it. */
  const endSession = (message = ""): void => {
    setMe(null);
    setAllRuns(null);
    setPortfolios(null);
    setPortfoliosFailed(false);
    setWatch(null);
    setSpend(null);
    setNotice(message);
  };

  const onFailure = (failure: unknown): boolean => {
    if (failure instanceof ApiError && failure.status === 401) {
      endSession(SESSION_ENDED);
      return true;
    }
    return false;
  };

  const refreshPortfolios = (): Promise<void> =>
    getPortfolios()
      .then((value) => {
        setPortfolios(value.portfolios ?? []);
        setPortfoliosFailed(false);
      })
      .catch((failure: unknown) => {
        if (!onFailure(failure)) setPortfoliosFailed(true);
      });

  /** Refreshes the run list and the portfolio list (their values and states come from the same server state). */
  const refreshRuns = (): Promise<void> =>
    Promise.all([
      getRuns()
        .then((value) => setAllRuns(value.runs ?? []))
        .catch((failure: unknown) => {
          if (!onFailure(failure)) setAllRuns((prev) => prev ?? []);
        }),
      refreshPortfolios(),
    ]).then(() => undefined);

  const refreshWatch = (): Promise<void> =>
    getWatchlist()
      .then(setWatch)
      .catch((failure: unknown) => {
        onFailure(failure);
      });

  const refreshSpend = (): Promise<void> =>
    getUsage("30d")
      .then((value) => setSpend(value.budget ?? null))
      .catch((failure: unknown) => {
        onFailure(failure);
      });

  /** Reads the address bar into the route (after a push, a replace, or back and forward). */
  function syncRoute(): void {
    applyLegacyHash();
    setRoute(parseRoute(window.location.pathname, window.location.search));
    setRouteVersion((version) => version + 1);
  }

  // Start-up: login notice, company list, sign-in state, and the signed-in data.
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const loginCode = params.get("login_error");
    if (loginCode !== null) {
      params.delete("login_error");
      const query = params.toString();
      window.history.replaceState(
        null,
        "",
        `${window.location.pathname}${query ? `?${query}` : ""}`,
      );
      setNotice(LOGIN_ERRORS[loginCode] ?? "");
    }

    getUniverse()
      .then(setUniverse)
      .catch(() => setUniverse(null));

    const start = async () => {
      try {
        const healthValue = await getHealth();
        setHealth(healthValue);
        let current: MeResponse | null = null;
        try {
          current = await getMe();
        } catch (failure) {
          if (!(failure instanceof ApiError) || failure.status !== 401)
            throw failure;
        }
        if (current) {
          setMe(current);
          refreshRuns();
          refreshWatch();
          refreshSpend();
        }
      } catch (failure) {
        setNotice(errorMessage(failure));
      }
      setReady(true);
    };
    start();

    window.addEventListener("popstate", syncRoute);
    return () => window.removeEventListener("popstate", syncRoute);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // On each route change: refresh the run list and spend, scroll to the top and focus the page heading.
  useEffect(() => {
    if (routeVersion === 0) return;
    if (signedIn) {
      refreshRuns();
      refreshSpend();
      refreshWatch();
    }
    window.scrollTo(0, 0);
    // A page that has focused its own field in the content (the new portfolio name) keeps the focus.
    const active = document.activeElement;
    const ownField =
      active instanceof HTMLInputElement && active.closest("main") !== null;
    if (!ownField) {
      document
        .querySelector<HTMLHeadingElement>("main h1")
        ?.focus({ preventScroll: true });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [routeVersion]);

  // Keep the watchlist (market state) fresh while signed in and the tab is visible.
  useEffect(() => {
    if (!signedIn) return undefined;
    const timer = setInterval(() => {
      if (document.visibilityState === "visible") refreshWatch();
    }, WATCH_EVERY_MS);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [signedIn]);

  // While a run is going, the run list is polled so the Agents mark clears when it finishes.
  // Any portfolio's run counts: the switcher and the journey follow the same list.
  useEffect(() => {
    if (!signedIn || !runningNow) return undefined;
    const timer = setInterval(() => {
      if (document.visibilityState === "visible") refreshRuns();
    }, RUNS_WHILE_RUNNING_MS);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [signedIn, runningNow]);

  // Remember the company being viewed, and redirect old or bare company links to a full company route.
  useEffect(() => {
    if (route.name === "company" && route.symbol) setLastSymbol(route.symbol);
    if (route.name !== "company" || !signedIn) return;
    const target = pageSymbol ? `/company/${pageSymbol}` : null;
    if (target && !route.symbol && window.location.pathname !== target) {
      window.history.replaceState(
        null,
        "",
        `${target}${window.location.search}`,
      );
      syncRoute();
    }
  }, [route, pageSymbol, signedIn]);

  // The theme applies to the page and is saved for the next visit.
  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    document.documentElement.style.colorScheme = theme;
    document.documentElement.style.background =
      theme === "light" ? "#EDF1F6" : "#000000";
    try {
      localStorage.setItem(THEME_KEY, theme);
    } catch {
      // Storage can be blocked; the theme still applies for this visit.
    }
  }, [theme]);

  // The saved choice follows the current portfolio (a run link changes it).
  useEffect(() => {
    if (!portfolioId || portfolioId === savedId) return;
    setSavedId(portfolioId);
    saveSavedPortfolio(portfolioId);
  }, [portfolioId, savedId]);

  /** Moves to an app path with a new history entry. The same address does nothing. */
  const navigate = (path: string): void => {
    const next = new URL(path, window.location.origin);
    const there = `${next.pathname}${next.search}`;
    if (there === `${window.location.pathname}${window.location.search}`)
      return;
    window.history.pushState(null, "", there);
    syncRoute();
  };

  // Plain left clicks on app links go through the router. New tabs, modifier keys, downloads, other sites and
  // server paths (such as /auth/...) are left to the browser.
  useEffect(() => {
    const onClick = (event: MouseEvent) => {
      if (event.defaultPrevented || event.button !== 0) return;
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey)
        return;
      if (!(event.target instanceof Element)) return;
      const link = event.target.closest("a");
      if (!(link instanceof HTMLAnchorElement)) return;
      if (link.target && link.target !== "_self") return;
      if (link.hasAttribute("download")) return;
      const url = new URL(link.href);
      if (url.origin !== window.location.origin || !isAppPath(url.pathname))
        return;
      // In-page anchors such as "#content" keep the browser's behaviour.
      if (
        url.pathname === window.location.pathname &&
        url.search === window.location.search &&
        url.hash
      )
        return;
      event.preventDefault();
      navigate(`${url.pathname}${url.search}`);
    };
    document.addEventListener("click", onClick);
    return () => document.removeEventListener("click", onClick);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  /**
   * Chooses another portfolio for this tab. The pages are remounted for it (see the keyed page below), so nothing
   * from the previous portfolio stays on screen. From a run page the switch goes Home, since that run is another
   * portfolio's.
   */
  const switchPortfolio = (id: string): void => {
    setSavedId(id);
    saveSavedPortfolio(id);
    if (route.runId) navigate("/");
  };

  /** After a create: the new portfolio is added to the list, chosen, and the page goes Home. */
  const onPortfolioCreated = (created: PortfolioSummary): void => {
    setPortfolios((prev) => [
      ...(prev ?? []).filter(
        (item) => item.portfolio_id !== created.portfolio_id,
      ),
      created,
    ]);
    setSavedId(created.portfolio_id);
    saveSavedPortfolio(created.portfolio_id);
    navigate("/");
    refreshPortfolios();
  };

  const toggleTheme = () =>
    setTheme((current) => (current === "dark" ? "light" : "dark"));

  const signOut = async () => {
    try {
      await logout();
      endSession();
    } catch (failure) {
      setNotice(errorMessage(failure));
    }
  };

  const common: PageCommonProps = {
    me,
    health,
    universe,
    companies,
    watch,
    runs: portfolioRuns,
    portfolio,
    portfolioId,
    portfolios,
    refreshPortfolios,
    onPortfolioCreated,
    route,
    navigate,
    theme,
    refreshRuns,
    refreshWatch,
    onSignedOut: () => endSession(SESSION_ENDED),
  };

  /** The page for a signed-in route that depends on the current portfolio. */
  const portfolioPage = (): ReactNode => {
    switch (route.name) {
      case "company":
        return <Company {...common} symbol={pageSymbol} />;
      case "new":
        return <NewRun {...common} presetSymbol={route.query.symbol} />;
      case "agents":
        return <Agents {...common} runId={route.runId ?? null} />;
      case "portfolio":
        return <Portfolio {...common} />;
      case "report":
        return <Report {...common} runId={route.runId ?? null} />;
      default:
        return <Home {...common} />;
    }
  };

  let page: ReactNode = null;
  if (!ready) {
    page = (
      <p className="status" role="status">
        Checking sign-in…
      </p>
    );
  } else if (!signedIn) {
    page =
      route.name === "notfound" ? (
        <NotFound />
      ) : route.name === "how" ? (
        <HowItWorks {...common} />
      ) : (
        <Landing {...common} />
      );
  } else if (route.name === "notfound") {
    page = <NotFound />;
  } else if (route.name === "how") {
    page = <HowItWorks {...common} />;
  } else if (route.name === "usage") {
    page = <Usage {...common} />;
  } else if (portfolios === null) {
    page = portfoliosFailed ? (
      <Notice tone="error">
        Your portfolios could not be loaded. Reload the page to try again.
      </Notice>
    ) : (
      <p className="status" role="status">
        Loading your portfolios…
      </p>
    );
  } else if (route.name === "portfolios") {
    page = (
      <Portfolios
        portfolios={portfolios}
        portfolioId={portfolioId}
        refreshPortfolios={refreshPortfolios}
        onSignedOut={() => endSession(SESSION_ENDED)}
      />
    );
  } else if (route.name === "newPortfolio") {
    page = (
      <NewPortfolio
        portfolios={portfolios}
        onCreated={onPortfolioCreated}
        onSignedOut={() => endSession(SESSION_ENDED)}
      />
    );
  } else if (portfolio === null) {
    page = (
      <EmptyState
        title="No portfolio yet"
        body="Create a portfolio to start research. Each portfolio keeps its own companies, runs, approvals and value."
        action={
          <Button kind="primary" href="/portfolios/new">
            New portfolio
          </Button>
        }
      />
    );
  } else if (runPending) {
    page = (
      <p className="status" role="status">
        Opening the run…
      </p>
    );
  } else {
    // Keyed by the portfolio: a switch remounts the page, so no view keeps the previous portfolio's data.
    page = <Fragment key={portfolioId ?? ""}>{portfolioPage()}</Fragment>;
  }

  const noticeBox =
    ready && notice ? (
      <div className="page-notice">
        <Notice tone={notice === SESSION_ENDED ? "info" : "error"}>
          {notice}
        </Notice>
      </div>
    ) : null;

  const footer = (
    <footer className="foot">
      <span>Paper portfolio for a college project. Not investment advice.</span>
      <span>
        {universe?.data_label || "SEC filings, Finnhub news and Yahoo prices"}
      </span>
      <span>
        Major project, CSE (AI &amp; ML), CMR College of Engineering &amp;
        Technology, batch 91.
      </span>
    </footer>
  );

  if (!signedIn) {
    return (
      <div className="site-wrap">
        <a className="skip-link" href="#content">
          Skip to content
        </a>
        <SiteHead
          route={route}
          health={health}
          theme={theme}
          onToggleTheme={toggleTheme}
        />
        <main id="content" tabIndex={-1} className="page">
          {noticeBox}
          {page}
        </main>
        {footer}
      </div>
    );
  }

  return (
    <div className="app">
      <a className="skip-link" href="#content">
        Skip to content
      </a>
      <Sidebar
        route={route}
        companyHref={companyHref}
        runningNow={runningNow}
        spend={spend}
        me={me}
        portfolios={portfolios}
        current={portfolio}
        onPickPortfolio={switchPortfolio}
        onSignOut={signOut}
      />
      <div className="main">
        <TopBar
          companies={companies}
          watch={watch}
          theme={theme}
          onToggleTheme={toggleTheme}
          navigate={navigate}
        />
        <main id="content" tabIndex={-1} className="page">
          {noticeBox}
          {page}
        </main>
        {footer}
      </div>
    </div>
  );
}
