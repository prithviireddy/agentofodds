import { useEffect, useRef, useState } from "react";
import {
  ApiError,
  api,
  decideRun,
  getHealth,
  getMe,
  getRun,
  logout,
  startRun,
} from "./api.js";
import {
  LOGIN_ERRORS,
  PROFILES,
  SESSION_ENDED,
  STATUS_TEXT,
  STORAGE_KEY,
  readable,
} from "./format.js";
import { Button, Notice } from "./ui.jsx";
import Landing from "./pages/Landing.jsx";
import Overview from "./pages/Overview.jsx";
import Research from "./pages/Research.jsx";
import Portfolio from "./pages/Portfolio.jsx";
import Report from "./pages/Report.jsx";
import HowItWorks from "./pages/HowItWorks.jsx";

const NAV_LINKS = [
  { name: "overview", label: "Overview", hash: "#/" },
  { name: "research", label: "Research", hash: "#/research" },
  { name: "portfolio", label: "Portfolio", hash: "#/portfolio" },
  { name: "report", label: "Report", hash: "#/report" },
  { name: "how-it-works", label: "How it works", hash: "#/how-it-works" },
];

/** Reads the hash route: `#/`, `#/research`, `#/research/SYM`, `#/portfolio`, `#/report`, `#/how-it-works`. */
function parseRoute(hash) {
  const path = hash.replace(/^#/, "").replace(/^\/+/, "");
  const [head, ...rest] = path.split("/");
  if (head === "research") {
    const symbol =
      rest.length > 0 ? decodeURIComponent(rest.join("/")) : undefined;
    return symbol ? { name: "research", symbol } : { name: "research" };
  }
  if (head === "portfolio" || head === "report" || head === "how-it-works") {
    return { name: head };
  }
  return { name: "overview" };
}

/** Sets the hash. Accepts "#/research" or "/research". */
function hashFor(path) {
  return path.startsWith("#")
    ? path
    : `#${path.startsWith("/") ? "" : "/"}${path}`;
}

export default function App() {
  const [ready, setReady] = useState(false);
  const [health, setHealth] = useState(null);
  const [me, setMe] = useState(null);
  const [notice, setNotice] = useState("");
  const [run, setRun] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [route, setRoute] = useState(() => parseRoute(window.location.hash));
  const [routeVersion, setRouteVersion] = useState(0);
  // Set by "New run" from another page: after the route changes, scroll to the start section instead of the top.
  const scrollToStart = useRef(false);

  /** Drops the signed-in state and everything shown for it. */
  const endSession = (message = "") => {
    localStorage.removeItem(STORAGE_KEY);
    setMe(null);
    setRun(null);
    setError("");
    setBusy(false);
    setNotice(message);
  };

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const loginCode = params.get("login_error");
    if (loginCode !== null) {
      params.delete("login_error");
      const query = params.toString();
      window.history.replaceState(
        null,
        "",
        `${window.location.pathname}${query ? `?${query}` : ""}${window.location.hash}`,
      );
      setNotice(LOGIN_ERRORS[loginCode] ?? "");
    }

    const loadSession = async () => {
      const healthValue = await getHealth();
      setHealth(healthValue);
      let current = null;
      try {
        current = await getMe();
      } catch (failure) {
        if (failure.status !== 401) throw failure;
      }
      if (current === null) {
        setReady(true);
        return;
      }
      setMe(current);
      setReady(true);
      const saved = localStorage.getItem(STORAGE_KEY);
      if (!saved) return;
      getRun(saved)
        .then(setRun)
        .catch((failure) => {
          if (failure.status === 401) endSession(SESSION_ENDED);
          else if (failure.status === 404) localStorage.removeItem(STORAGE_KEY);
          else setNotice(failure.message);
        });
    };
    loadSession().catch((failure) => {
      setNotice(failure.message);
      setReady(true);
    });

    const onHashChange = () => {
      setRoute(parseRoute(window.location.hash));
      setRouteVersion((version) => version + 1);
    };
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  // On route change: scroll to the top (or to the start section after "New run") and focus the page h1.
  useEffect(() => {
    if (routeVersion === 0) return;
    const start = document.getElementById("start");
    if (scrollToStart.current && start) {
      scrollToStart.current = false;
      start.scrollIntoView();
      return;
    }
    window.scrollTo(0, 0);
    document.querySelector("main h1")?.focus({ preventScroll: true });
  }, [routeVersion]);

  const navigate = (path) => {
    window.location.hash = hashFor(path);
  };

  /** Runs a request with the busy flag. A 401 ends the session; other errors are shown to the page. */
  const withBusy = async (action) => {
    setBusy(true);
    setError("");
    try {
      const view = await action();
      setRun(view);
      localStorage.setItem(STORAGE_KEY, view.run_id);
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) {
        endSession(SESSION_ENDED);
        return;
      }
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  };

  const onStart = (profile) => {
    if (busy) return;
    const onOverview = route.name === "overview";
    scrollToStart.current = !onOverview;
    return withBusy(async () => {
      const created = await startRun(profile);
      return getRun(created.run_id);
    }).then(() => {
      navigate("#/");
      if (onOverview) document.getElementById("start")?.scrollIntoView();
    });
  };

  const onDecide = (approved) => {
    if (busy || !run) return;
    return withBusy(() => decideRun(run.run_id, run.proposal_id, approved));
  };

  const signOut = async () => {
    try {
      await logout();
      endSession();
    } catch (failure) {
      setError(failure.message);
    }
  };

  const signedIn = Boolean(me);
  const profileName =
    PROFILES.find((profile) => profile.id === run?.profile)?.name ??
    readable(run?.profile);
  const showSubNav = signedIn && Boolean(run) && route.name !== "how-it-works";
  const activeName = route.name;

  let page = null;
  if (ready) {
    const pageProps = {
      run,
      me,
      health,
      busy,
      error,
      navigate,
      onStart,
      onDecide,
      route,
    };
    if (!signedIn) {
      page =
        route.name === "how-it-works" ? (
          <HowItWorks {...pageProps} />
        ) : (
          <Landing {...pageProps} />
        );
    } else {
      const Page =
        {
          overview: Overview,
          research: Research,
          portfolio: Portfolio,
          report: Report,
          "how-it-works": HowItWorks,
        }[route.name] ?? Overview;
      page = <Page {...pageProps} />;
    }
  }

  return (
    <>
      <a className="skip-link" href="#content">
        Skip to content
      </a>
      <header className="global-nav">
        <nav className="nav-inner" aria-label="Main">
          <a className="nav-brand" href="#/">
            Agent of Odds
          </a>
          <ul className="nav-links">
            {signedIn
              ? NAV_LINKS.map((link) => (
                  <li key={link.name}>
                    <a
                      href={link.hash}
                      aria-current={
                        activeName === link.name ? "page" : undefined
                      }
                    >
                      {link.label}
                    </a>
                  </li>
                ))
              : [
                  <li key="how">
                    <a
                      href="#/how-it-works"
                      aria-current={
                        activeName === "how-it-works" ? "page" : undefined
                      }
                    >
                      How it works
                    </a>
                  </li>,
                ]}
          </ul>
          <div className="nav-util">
            {signedIn ? (
              <>
                {me.name ? <span className="nav-user">{me.name}</span> : null}
                <Button kind="dark" onClick={signOut}>
                  Sign out
                </Button>
              </>
            ) : ready && health?.login_configured !== false ? (
              <a className="nav-signin" href="/auth/login">
                Sign in
              </a>
            ) : null}
          </div>
        </nav>
      </header>
      {showSubNav ? (
        <div className="sub-nav">
          <div className="sub-nav-inner">
            <span className="sub-nav-text">
              {profileName} profile,{" "}
              {(STATUS_TEXT[run.status] ?? readable(run.status)).toLowerCase()}
            </span>
            <Button
              kind="primary"
              href="#/"
              onClick={(event) => {
                event.preventDefault();
                if (route.name === "overview") {
                  document.getElementById("start")?.scrollIntoView();
                } else {
                  scrollToStart.current = true;
                  navigate("#/");
                }
              }}
            >
              New run
            </Button>
          </div>
        </div>
      ) : null}
      <main id="content" tabIndex={-1}>
        {!ready ? (
          <p className="status" role="status">
            Checking sign-in…
          </p>
        ) : null}
        {ready && notice ? (
          <div className="page-notice">
            <Notice tone={notice === SESSION_ENDED ? "info" : "error"}>
              {notice}
            </Notice>
          </div>
        ) : null}
        {page}
      </main>
      <footer className="site-footer">
        <div className="footer-inner">
          <p>Paper portfolio for a college project. Not investment advice.</p>
          <p>
            {run?.data_label ||
              "SEC filings, Finnhub news and Yahoo prices up to 31 Dec 2025"}
          </p>
          <p>
            Major project, CSE (AI &amp; ML), CMR College of Engineering &amp;
            Technology, batch 91.
          </p>
        </div>
      </footer>
    </>
  );
}
