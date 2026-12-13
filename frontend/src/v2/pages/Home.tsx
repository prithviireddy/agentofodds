import { useEffect, useRef, useState, type ReactNode } from "react";
import { ApiError, getPortfolio, getRun } from "../api";
import PortfolioJourney from "../components/PortfolioJourney";
import PortfolioStrip from "../components/PortfolioStrip";
import PriceChart from "../components/PriceChart";
import {
  ARROW,
  cardsInOrder,
  direction,
  money,
  percent,
  shortDate,
  signedPercent,
} from "../format";
import { Notice, Rating, Region, WeightBar } from "../ui";
import type { LoadStatus, PageCommonProps } from "../appTypes";
import type { PortfolioResponse, RunView, WatchlistResponse } from "../types";
import "../styles/home.css";

// Numbers come from the API; the browser only formats them. A missing value shows a dash.
const plainPrice = (value: string | number | null | undefined): string =>
  Number.isFinite(Number(value)) && value !== null
    ? Number(value).toLocaleString("en-US", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      })
    : "—";

/** Line from the watchlist, drawn as a 62 by 24 polyline. Green when the change is up, red when down. */
interface SparklineProps {
  points: number[] | undefined;
  dir: "up" | "down" | "flat";
}

function Sparkline({ points, dir }: SparklineProps) {
  const values = (points ?? []).map(Number).filter(Number.isFinite);
  if (values.length < 2) {
    return (
      <svg className="home-spark" viewBox="0 0 62 24" aria-hidden="true" />
    );
  }
  const low = Math.min(...values);
  const high = Math.max(...values);
  const span = high - low || 1;
  const path = values
    .map(
      (value, index) =>
        `${((index / (values.length - 1)) * 62).toFixed(1)},${(22 - ((value - low) / span) * 20).toFixed(1)}`,
    )
    .join(" ");
  return (
    <svg
      className="home-spark"
      viewBox="0 0 62 24"
      preserveAspectRatio="none"
      aria-hidden="true"
    >
      <polyline className={`home-spark-line is-${dir}`} points={path} />
    </svg>
  );
}

/**
 * Home page for the current portfolio. Without an approved book it shows the journey; with one, the portfolio at a
 * glance. Below: the chart and watchlist, the holdings and the agents' ratings.
 */
export default function Home({
  theme,
  watch,
  universe,
  navigate,
  onSignedOut,
  portfolio: summary,
  portfolioId,
}: Pick<
  PageCommonProps,
  | "theme"
  | "watch"
  | "universe"
  | "navigate"
  | "onSignedOut"
  | "portfolio"
  | "portfolioId"
>) {
  const [portfolioState, setPortfolioState] = useState<{
    status: LoadStatus;
    portfolio: PortfolioResponse | null;
  }>({
    status: "loading",
    portfolio: null,
  });
  const [runState, setRunState] = useState<{
    status: LoadStatus;
    run: RunView | null;
  }>({
    status: "idle",
    run: null,
  });
  const [picked, setPicked] = useState<string | null>(null);
  const signedOutRef = useRef(onSignedOut);

  useEffect(() => {
    signedOutRef.current = onSignedOut;
  }, [onSignedOut]);

  const hasBook = summary?.has_book === true;

  // The approved book is fetched once, when this portfolio has one. Without a book Home shows the journey.
  useEffect(() => {
    if (!portfolioId || !hasBook) return undefined;
    let active = true;
    getPortfolio(portfolioId)
      .then((book) => {
        if (active) setPortfolioState({ status: "ready", portfolio: book });
      })
      .catch((error) => {
        if (!active) return;
        if (error instanceof ApiError && error.status === 401) {
          signedOutRef.current?.();
          return;
        }
        setPortfolioState({ status: "error", portfolio: null });
      });
    return () => {
      active = false;
    };
  }, [portfolioId, hasBook]);

  const portfolio = portfolioState.portfolio;
  const runId = portfolio?.run_id ?? null;

  // The run behind the portfolio is fetched once, for the ratings list and the research marker.
  useEffect(() => {
    if (!runId) return undefined;
    let active = true;
    setRunState({ status: "loading", run: null });
    getRun(runId)
      .then((run) => {
        if (active) setRunState({ status: "ready", run });
      })
      .catch((error) => {
        if (!active) return;
        if (error instanceof ApiError && error.status === 401) {
          signedOutRef.current?.();
          return;
        }
        setRunState({ status: "error", run: null });
      });
    return () => {
      active = false;
    };
  }, [runId]);

  const run = runState.status === "ready" ? runState.run : null;
  const companies: WatchlistResponse["companies"] = watch?.companies ?? [];
  // Default company: the largest holding by weight when there is a portfolio, else the first company.
  const largestHolding = [...(portfolio?.holdings ?? [])].sort(
    (a, b) => (Number(b.weight) || 0) - (Number(a.weight) || 0),
  )[0]?.symbol;
  const selected =
    picked && companies.some((item) => item.symbol === picked)
      ? picked
      : (largestHolding ?? companies[0]?.symbol ?? null);
  const company = companies.find((item) => item.symbol === selected) ?? null;

  // Bought-at line only for a held company; the research marker only when the company has a card in this run.
  const holding =
    portfolio?.holdings?.find((item) => item.symbol === selected) ?? null;
  const boughtAt = holding?.bought_at ?? null;
  const hasCard = Boolean(selected && run?.cards?.[selected]);
  const researchDay = hasCard
    ? (run?.report?.as_of ?? universe?.cutoff ?? null)
    : null;

  const holdings = portfolio?.holdings ?? [];
  const ratings = run ? cardsInOrder(run) : [];
  const watchNote = watch
    ? watch.as_of
      ? `Last session, ${shortDate(watch.as_of)}`
      : "Last session"
    : null;

  let holdingsBody: ReactNode;
  if (!hasBook) {
    holdingsBody = (
      <p className="home-state">
        Your holdings appear here once you approve this portfolio.
      </p>
    );
  } else if (portfolioState.status === "loading") {
    holdingsBody = <p className="home-state">Loading your holdings…</p>;
  } else if (portfolioState.status === "error") {
    holdingsBody = (
      <Notice tone="error">
        Your holdings could not be loaded. Reload the page to try again.
      </Notice>
    );
  } else if (!portfolio) {
    holdingsBody = (
      <p className="home-state">
        Your holdings appear here once you approve this portfolio.
      </p>
    );
  } else {
    holdingsBody = (
      <table className="home-table">
        <caption className="sr-only">
          Holdings in the practice portfolio
        </caption>
        <thead>
          <tr>
            <th scope="col">Company</th>
            <th scope="col">Share of portfolio</th>
            <th scope="col" className="home-num">
              Value
            </th>
            <th scope="col" className="home-num">
              Gain or loss
            </th>
          </tr>
        </thead>
        <tbody>
          {holdings.map((item) => {
            const dir = direction(item.gain);
            return (
              <tr key={item.symbol}>
                <td>
                  <button
                    type="button"
                    className="home-link"
                    onClick={() => navigate(`/company/${item.symbol}`)}
                  >
                    {item.symbol}
                  </button>{" "}
                  <span className="home-muted">{item.name}</span>
                </td>
                <td>
                  <div className="home-share">
                    <WeightBar fraction={item.weight} />
                    <span className="home-num">{percent(item.weight, 1)}</span>
                  </div>
                </td>
                <td className="home-num">{money(item.value)}</td>
                <td className={`home-num home-gain is-${dir}`}>
                  <span aria-hidden="true">{ARROW[dir]}</span>{" "}
                  {money(Math.abs(Number(item.gain)))}{" "}
                  <span>({signedPercent(item.gain_pct)})</span>
                </td>
              </tr>
            );
          })}
          <tr>
            <td className="home-bold">Cash</td>
            <td />
            <td className="home-num">{money(portfolio.cash)}</td>
            <td className="home-num home-muted">no change</td>
          </tr>
        </tbody>
      </table>
    );
  }

  let ratingsBody: ReactNode;
  if (!portfolio) {
    ratingsBody = (
      <p className="home-state">
        The agents&apos; ratings appear here after a run is approved.
      </p>
    );
  } else if (!runId) {
    ratingsBody = (
      <p className="home-state">Not recorded for this portfolio.</p>
    );
  } else if (runState.status === "loading" || runState.status === "idle") {
    ratingsBody = (
      <p className="home-state">Loading the agents&apos; ratings…</p>
    );
  } else if (runState.status === "error") {
    ratingsBody = (
      <Notice tone="error">
        The agents&apos; ratings could not be loaded. Reload the page to try
        again.
      </Notice>
    );
  } else if (ratings.length === 0) {
    ratingsBody = (
      <p className="home-state">No ratings recorded in this run.</p>
    );
  } else {
    ratingsBody = ratings.map((card) => {
      const reason =
        card.rating_reason ||
        card.risks?.[0] ||
        "No reason recorded for this card.";
      return (
        <div className="home-verdict" key={card.symbol}>
          <div className="home-verdict-head">
            <button
              type="button"
              className="home-link"
              onClick={() => navigate(`/company/${card.symbol}`)}
            >
              {card.name}
            </button>
            <Rating stance={card.stance} />
          </div>
          <p className="home-muted">{reason}</p>
        </div>
      );
    });
  }

  return (
    <div className="home">
      {summary && !hasBook ? (
        <PortfolioJourney portfolio={summary} />
      ) : (
        <PortfolioStrip
          portfolio={portfolio}
          status={portfolioState.status}
          navigate={navigate}
        />
      )}

      <div className="home-top">
        <div className="home-chart">
          {company ? (
            <PriceChart
              symbol={company.symbol}
              name={company.name}
              theme={theme}
              researchDay={researchDay}
              boughtAt={boughtAt}
              defaultRange="1m"
              onSignedOut={onSignedOut}
            />
          ) : (
            <p className="home-state">Loading companies…</p>
          )}
        </div>

        <Region
          className="home-watchlist"
          title="Watchlist"
          note={watchNote}
          labelledBy="home-watchlist-title"
        >
          {!watch ? (
            <p className="home-state">Loading companies…</p>
          ) : companies.length === 0 ? (
            <p className="home-state">No companies to show yet.</p>
          ) : (
            <div className="home-watch-list">
              {companies.map((item) => {
                const dir = direction(item.change_pct);
                const selectedRow = item.symbol === selected;
                return (
                  <button
                    key={item.symbol}
                    type="button"
                    className="home-watch-row"
                    aria-pressed={selectedRow}
                    onClick={() => setPicked(item.symbol)}
                  >
                    <span className="home-watch-name">
                      <span className="home-bold">{item.symbol}</span>
                      <span className="home-muted home-ellipsis">
                        {item.name}
                      </span>
                    </span>
                    <Sparkline points={item.line} dir={dir} />
                    <span className="home-watch-price">
                      <span className="home-bold">
                        {plainPrice(item.last_price)}
                      </span>
                      <span className={`home-watch-change is-${dir}`}>
                        <span aria-hidden="true">{ARROW[dir]}</span>{" "}
                        {signedPercent(item.change_pct)}
                      </span>
                    </span>
                  </button>
                );
              })}
            </div>
          )}
        </Region>
      </div>

      <div className="home-bottom">
        <Region
          className="home-holdings"
          title="Holdings"
          note={
            portfolio ? `Bought on ${shortDate(portfolio.opened_at)}` : null
          }
          labelledBy="home-holdings-title"
        >
          {holdingsBody}
        </Region>

        <Region
          className="home-agents"
          title="What the agents think"
          labelledBy="home-agents-title"
        >
          {ratingsBody}
        </Region>
      </div>
    </div>
  );
}
