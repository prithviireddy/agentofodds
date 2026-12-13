import { useRef, useState, type FocusEvent, type KeyboardEvent } from "react";
import { Button, Icon, ThemeButton, type IconName, type Theme } from "../ui";
import { marketText, nameOr } from "../format";
import type { RouteName, Route } from "../appTypes";
import PortfolioSwitcher from "./PortfolioSwitcher";
import type {
  Company,
  HealthResponse,
  MeResponse,
  PortfolioSummary,
  UsageResponse,
  WatchlistResponse,
} from "../types";

export interface CompanySearchProps {
  companies: Company[] | null;
  navigate: (path: string) => void;
}

export interface TopBarProps {
  companies: Company[] | null;
  watch: WatchlistResponse | null;
  theme: Theme;
  onToggleTheme: () => void;
  navigate: (path: string) => void;
}

export interface SidebarProps {
  route: Route;
  companyHref: string;
  runningNow: boolean;
  spend: UsageResponse["budget"] | null;
  me: MeResponse | null;
  portfolios: PortfolioSummary[] | null;
  current: PortfolioSummary | null;
  onPickPortfolio: (portfolioId: string) => void;
  onSignOut: () => void;
}

export interface SiteHeadProps {
  route: Route;
  health: HealthResponse | null;
  theme: Theme;
  onToggleTheme: () => void;
}

/** Plain-text search over symbol, name and sector, case-insensitive. */
function matches(company: Company, needle: string): boolean {
  return [company.symbol, company.name, company.sector].some((text) =>
    String(text ?? "")
      .toLowerCase()
      .includes(needle),
  );
}

/**
 * Company search for the top bar. Same keyboard behaviour as the earlier Prices chooser: the list opens while the
 * box is focused or has text, Escape closes it and returns focus to the box, leaving the chooser closes it, and a
 * chosen row navigates to that company's page.
 */
export function CompanySearch({ companies, navigate }: CompanySearchProps) {
  const [query, setQuery] = useState("");
  const [focused, setFocused] = useState(false);
  const [dismissed, setDismissed] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  if (!companies) {
    return (
      <div className="find">
        <input
          className="find-input"
          aria-label="Find a company"
          placeholder="Company list not loaded"
          disabled
        />
      </div>
    );
  }

  const needle = query.trim().toLowerCase();
  const visible = needle
    ? companies.filter((company) => matches(company, needle))
    : companies;
  const open = !dismissed && (focused || needle !== "");

  const onBlur = (event: FocusEvent<HTMLDivElement>) => {
    if (!event.currentTarget.contains(event.relatedTarget)) {
      setFocused(false);
      setDismissed(false);
    }
  };

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "Escape" && open) {
      event.preventDefault();
      setDismissed(true);
      inputRef.current?.focus();
    }
  };

  const onPick = (symbol: string) => {
    setQuery("");
    setDismissed(true);
    navigate(`/company/${symbol}`);
  };

  return (
    <div
      className="find"
      onFocus={() => setFocused(true)}
      onBlur={onBlur}
      onKeyDown={onKeyDown}
    >
      <input
        ref={inputRef}
        id="company-search"
        className="find-input"
        type="search"
        value={query}
        placeholder="Find a company, e.g. Microsoft"
        aria-label="Find a company"
        aria-controls="company-search-results"
        aria-expanded={open}
        autoComplete="off"
        onChange={(event) => {
          setQuery(event.target.value);
          setDismissed(false);
        }}
      />
      {open ? (
        <div
          id="company-search-results"
          className="find-panel"
          // Keeps focus in the box when a row is pressed, so the list does not close before the click.
          onMouseDown={(event) => event.preventDefault()}
        >
          {visible.length === 0 ? (
            <p className="find-empty">
              No company matches “{query.trim()}”. Try a name, symbol or sector.
            </p>
          ) : (
            visible.map((company) => (
              <a
                key={company.symbol}
                className="find-row"
                href={`/company/${company.symbol}`}
                onClick={(event) => {
                  event.preventDefault();
                  onPick(company.symbol);
                }}
              >
                <span className="find-symbol">{company.symbol}</span>
                <span className="find-name">
                  {nameOr(company.name, company.symbol)}
                </span>
              </a>
            ))
          )}
        </div>
      ) : null}
    </div>
  );
}

/** Top bar: company search, market status in India time, theme switch and New research run. */
export function TopBar({
  companies,
  watch,
  theme,
  onToggleTheme,
  navigate,
}: TopBarProps) {
  const status = marketText(watch);
  return (
    <div className="topbar">
      <CompanySearch companies={companies} navigate={navigate} />
      {status ? (
        <span className={`mk${watch?.market_open ? " is-open" : ""}`}>
          {status}
        </span>
      ) : null}
      <span className="topbar-spacer" />
      <ThemeButton theme={theme} onToggle={onToggleTheme} />
      <Button kind="primary" href="/new">
        New research run
      </Button>
    </div>
  );
}

/** Sidebar: the portfolio switcher, navigation, the running mark on Agents, monthly AI spend, and the signed-in user with Sign out. */
export function Sidebar({
  route,
  companyHref,
  runningNow,
  spend,
  me,
  portfolios,
  current,
  onPickPortfolio,
  onSignOut,
}: SidebarProps) {
  const items: {
    name: RouteName;
    label: string;
    href: string;
    icon: IconName;
  }[] = [
    { name: "home", label: "Home", href: "/", icon: "home" },
    {
      name: "company",
      label: "Company",
      href: companyHref,
      icon: "company",
    },
    { name: "agents", label: "Agents", href: "/agents", icon: "agents" },
    {
      name: "portfolio",
      label: "Portfolio",
      href: "/portfolio",
      icon: "portfolio",
    },
    { name: "usage", label: "Usage", href: "/usage", icon: "usage" },
    { name: "how", label: "How it works", href: "/how-it-works", icon: "how" },
  ];
  const spent = Number(spend?.spent_usd);
  const limit = Number(spend?.limit_usd);
  const share =
    Number.isFinite(spent) && Number.isFinite(limit) && limit > 0
      ? Math.min(1, spent / limit)
      : 0;
  return (
    <nav className="side" aria-label="Main">
      <a className="brand" href="/">
        Agent of Odds
      </a>
      <PortfolioSwitcher
        portfolios={portfolios}
        current={current}
        onPick={onPickPortfolio}
      />
      {items.map((item) => (
        <a
          key={item.name}
          className="nav"
          href={item.href}
          aria-current={route.name === item.name ? "page" : undefined}
        >
          <Icon name={item.icon} />
          <span>{item.label}</span>
          {item.name === "agents" && runningNow ? (
            <span className="nav-mark">running</span>
          ) : null}
        </a>
      ))}
      <div className="side-foot">
        {spend ? (
          <div className="spend">
            <span className="m">AI spend this month</span>
            <span className="b">
              {spend.spent_usd !== null && spend.spent_usd !== undefined
                ? `$${spent.toFixed(2)} of $${limit.toFixed(0)}`
                : "Unknown"}
            </span>
            <span className="track" aria-hidden="true">
              <span style={{ width: `${Math.max(share * 100, 1)}%` }} />
            </span>
          </div>
        ) : null}
        <div className="me">
          <span className="me-name" title={me?.name ?? ""}>
            {me?.name || "Signed in"}
          </span>
          <Button kind="link" onClick={onSignOut}>
            Sign out
          </Button>
        </div>
      </div>
    </nav>
  );
}

/** Top band for signed-out pages: brand, links, theme switch and sign-in. */
export function SiteHead({
  route,
  health,
  theme,
  onToggleTheme,
}: SiteHeadProps) {
  const loginConfigured = health?.login_configured !== false;
  return (
    <header className="site-head">
      <a className="brand" href="/">
        Agent of Odds
      </a>
      <nav className="site-head-links" aria-label="Main">
        <a
          href="/how-it-works"
          aria-current={route.name === "how" ? "page" : undefined}
        >
          How it works
        </a>
        <ThemeButton theme={theme} onToggle={onToggleTheme} />
        {loginConfigured ? (
          <Button kind="primary" href="/auth/login">
            Sign in
          </Button>
        ) : null}
      </nav>
    </header>
  );
}
