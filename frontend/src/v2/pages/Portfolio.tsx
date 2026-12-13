import { useEffect, useRef, useState } from "react";
import { ApiError, getPortfolio, getRun } from "../api";
import PortfolioStrip from "../components/PortfolioStrip";
import type { LoadStatus, PageCommonProps } from "../appTypes";
import type { PortfolioResponse, RunView } from "../types";
import {
  ARROW,
  PROFILES,
  companyName,
  dateLabel,
  direction,
  exclusionLine,
  formatMetric,
  heldRows,
  money,
  notHeld,
  percent,
  readable,
  signedPercent,
  toolValues,
} from "../format";
import "../styles/portfolio.css";
import { Button, EmptyState, Notice, Rating, Region, WeightBar } from "../ui";

export interface HoldingsTableProps {
  run: RunView | null | undefined;
}

interface RiskColumn {
  source: "technicals" | "market";
  key: string;
  label: string;
}

interface RiskTableProps {
  run: RunView;
  symbols: string[];
}

interface PortfolioTableProps {
  portfolio: PortfolioResponse;
  navigate: (path: string) => void;
}

interface BookState {
  status: LoadStatus;
  portfolio: PortfolioResponse | null;
}

interface ExplainedState {
  runId: string | null;
  status: LoadStatus;
  run: RunView | null;
}

/** Cash of a run: report cash when present, else the allocation's cash fields. Values are shown as given. */
export function cashOf(run: RunView | null | undefined) {
  return {
    weight: run?.report?.cash?.weight ?? run?.allocation?.cash_weight,
    amount: run?.report?.cash?.amount ?? run?.allocation?.cash_amount,
  };
}

/** Holdings of a run (held only, by weight), a cash row, then the not-held and excluded notes. Used by the report. */
export function HoldingsTable({ run }: HoldingsTableProps) {
  const rows = heldRows(run).filter((row) => row.held);
  const cash = cashOf(run);
  const notHeldSymbols = notHeld(run);
  const excluded = Object.entries(
    run?.report?.excluded ?? run?.eligibility?.excluded ?? {},
  );
  return (
    <>
      <div
        className="table-wrap pf-wrap"
        tabIndex={0}
        aria-label="Holdings by weight"
      >
        <table className="tbl pf-table">
          <caption className="sr-only">Holdings by weight</caption>
          <thead>
            <tr>
              <th scope="col">Company</th>
              <th scope="col" className="num">
                Weight
              </th>
              <th scope="col" className="num">
                Amount
              </th>
              <th scope="col">Stance</th>
              <th scope="col">Why</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.symbol}>
                <th scope="row">
                  <span className="pf-ticker">{row.symbol}</span>
                  {row.name && row.name !== row.symbol ? (
                    <span className="pf-muted pf-name">{row.name}</span>
                  ) : null}
                </th>
                <td className="num">{percent(row.weight)}</td>
                <td className="num">{money(row.amount)}</td>
                <td>
                  {row.recommendation ? (
                    <Rating stance={row.recommendation} />
                  ) : (
                    "—"
                  )}
                </td>
                <td className="pf-reason">{row.reason ?? "—"}</td>
              </tr>
            ))}
            <tr className="pf-cash">
              <th scope="row">Cash</th>
              <td className="num">{percent(cash.weight)}</td>
              <td className="num">{money(cash.amount)}</td>
              <td>—</td>
              <td className="pf-reason">
                Kept in cash within the profile range.
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      {notHeldSymbols.length > 0 ? (
        <p className="pf-note pf-muted">
          Not held (optimiser weight 0): {notHeldSymbols.join(", ")}
        </p>
      ) : null}
      {excluded.length > 0 ? (
        <p className="pf-note pf-muted">
          Excluded before optimisation:{" "}
          {excluded
            .map(([symbol, reasons]) =>
              exclusionLine(symbol, companyName(run, symbol), reasons),
            )
            .join("; ")}
        </p>
      ) : null}
    </>
  );
}

const RISK_COLUMNS: RiskColumn[] = [
  {
    source: "technicals",
    key: "annualised_volatility",
    label: "Expected yearly swing",
  },
  { source: "technicals", key: "max_drawdown", label: "Largest fall" },
  { source: "market", key: "beta", label: "Beta vs SPY" },
  { source: "market", key: "correlation", label: "Correlation with SPY" },
  { source: "technicals", key: "return_12m", label: "12-month return" },
];

/** Per-holding risk figures from the run's tool sources. Missing figures show as the formatter's "unavailable". */
function RiskTable({ run, symbols }: RiskTableProps) {
  const priceWindow = run?.report?.data_sources?.price_window;
  const hasWindow = Array.isArray(priceWindow) && priceWindow.length >= 2;
  const benchmark = symbols
    .map((symbol) => toolValues(run, "market", symbol)?.benchmark_return_12m)
    .find((value) => value !== undefined && value !== null);
  return (
    <>
      <div
        className="table-wrap pf-wrap"
        tabIndex={0}
        aria-label="Risk by holding"
      >
        <table className="tbl pf-table">
          <caption className="sr-only">Risk measures by held company</caption>
          <thead>
            <tr>
              <th scope="col">Company</th>
              {RISK_COLUMNS.map((column) => (
                <th scope="col" className="num" key={column.key}>
                  {column.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {symbols.map((symbol) => (
              <tr key={symbol}>
                <th scope="row">
                  <span className="pf-ticker">{symbol}</span>
                </th>
                {RISK_COLUMNS.map((column) => (
                  <td className="num" key={column.key}>
                    {formatMetric(
                      column.key,
                      toolValues(run, column.source, symbol)?.[column.key],
                    )}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="pf-note pf-muted">
        From daily closing prices
        {hasWindow
          ? `, ${dateLabel(priceWindow[0])} to ${dateLabel(priceWindow[1])}`
          : ""}
        .
      </p>
      {benchmark !== undefined ? (
        <p className="pf-note pf-muted">
          SPY 12-month return: {formatMetric("benchmark_return_12m", benchmark)}
        </p>
      ) : null}
    </>
  );
}

/** Holdings of the approved portfolio: shares, prices, value, gain and the rating, then the cash row. */
function PortfolioTable({ portfolio, navigate }: PortfolioTableProps) {
  const holdings = Array.isArray(portfolio.holdings) ? portfolio.holdings : [];
  return (
    <div className="table-wrap pf-wrap" tabIndex={0} aria-label="Holdings">
      <table className="tbl pf-table">
        <caption className="sr-only">
          Holdings of the approved portfolio
        </caption>
        <thead>
          <tr>
            <th scope="col">Company</th>
            <th scope="col">Share of portfolio</th>
            <th scope="col" className="num">
              Shares
            </th>
            <th scope="col" className="num">
              Bought at
            </th>
            <th scope="col" className="num">
              Last price
            </th>
            <th scope="col" className="num">
              Value
            </th>
            <th scope="col" className="num">
              Gain or loss
            </th>
            <th scope="col">Rating</th>
          </tr>
        </thead>
        <tbody>
          {holdings.map((holding) => {
            const dir = direction(holding.gain);
            const arrow = ARROW[dir];
            return (
              <tr key={holding.symbol}>
                <th scope="row" className="pf-company">
                  <button
                    type="button"
                    className="pf-symbol"
                    onClick={() => navigate(`/company/${holding.symbol}`)}
                  >
                    {holding.symbol}
                  </button>
                  {holding.name && holding.name !== holding.symbol ? (
                    <span className="pf-muted pf-name">{holding.name}</span>
                  ) : null}
                </th>
                <td className="pf-share">
                  <span className="pf-weight">
                    <WeightBar fraction={holding.weight} />
                    <span className="num">{percent(holding.weight, 1)}</span>
                  </span>
                </td>
                <td className="num">{holding.shares ?? "—"}</td>
                <td className="num">{money(holding.bought_at)}</td>
                <td className="num">{money(holding.last_price)}</td>
                <td className="num">{money(holding.value)}</td>
                <td className={`num ${dir}`}>
                  {arrow ? `${arrow} ` : ""}
                  {money(Math.abs(Number(holding.gain)))}{" "}
                  <span className="pf-pct">
                    {signedPercent(holding.gain_pct)}
                  </span>
                </td>
                <td>
                  <Rating
                    stance={holding.stance}
                    confidence={holding.confidence}
                    showConfidence
                  />
                </td>
              </tr>
            );
          })}
          <tr className="pf-cash">
            <th scope="row">Cash</th>
            <td>—</td>
            <td className="num">—</td>
            <td className="num">—</td>
            <td className="num">—</td>
            <td className="num">{money(portfolio.cash)}</td>
            <td className="num">—</td>
            <td>—</td>
          </tr>
        </tbody>
      </table>
    </div>
  );
}

/** Profile limits as the run recorded them. Null when the run has no policy figures. */
function limitsText(run: RunView): string | null {
  const policy = run?.allocation?.policy;
  if (
    !policy ||
    policy.max_asset_weight == null ||
    policy.min_cash_weight == null ||
    policy.max_cash_weight == null
  ) {
    return null;
  }
  const profile = PROFILES.find((item) => item.id === run.profile);
  return `${profile?.name ?? readable(run.profile)} profile limits: up to ${percent(policy.max_asset_weight, 0)} in one company, ${percent(policy.min_cash_weight, 0)}–${percent(policy.max_cash_weight, 0)} cash.`;
}

const isUnauthorised = (failure: unknown): boolean =>
  failure instanceof ApiError && failure.status === 401;

/** The approved portfolio (/portfolio): strip, holdings, why this mix, risk by holding and limits. */
export default function Portfolio({
  navigate,
  runs,
  onSignedOut,
  portfolioId,
}: Pick<PageCommonProps, "navigate" | "runs" | "onSignedOut" | "portfolioId">) {
  const [attempt, setAttempt] = useState(0);
  const [book, setBook] = useState<BookState>({
    status: "loading",
    portfolio: null,
  });
  const [explained, setExplained] = useState<ExplainedState>({
    runId: null,
    status: "idle",
    run: null,
  });
  const signedOutRef = useRef(onSignedOut);

  useEffect(() => {
    signedOutRef.current = onSignedOut;
  }, [onSignedOut]);

  useEffect(() => {
    if (!portfolioId) return undefined;
    let active = true;
    getPortfolio(portfolioId).then(
      (portfolio) => {
        if (active) setBook({ status: "ready", portfolio });
      },
      (failure) => {
        if (!active) return;
        if (isUnauthorised(failure)) {
          signedOutRef.current?.();
          return;
        }
        if (failure instanceof ApiError && failure.code === "no_portfolio") {
          setBook({ status: "none", portfolio: null });
        } else {
          setBook({ status: "error", portfolio: null });
        }
      },
    );
    return () => {
      active = false;
    };
  }, [attempt, portfolioId]);

  const portfolio = book.portfolio;
  const runId = portfolio?.run_id ?? null;

  // The run is fetched once per approved portfolio; it feeds the explanation, risk and limits regions.
  useEffect(() => {
    if (!runId) return undefined;
    let active = true;
    getRun(runId).then(
      (run) => {
        if (active) setExplained({ runId, status: "ready", run });
      },
      (failure) => {
        if (!active) return;
        if (isUnauthorised(failure)) {
          signedOutRef.current?.();
          return;
        }
        setExplained({ runId, status: "error", run: null });
      },
    );
    return () => {
      active = false;
    };
  }, [runId]);

  const retry = () => {
    setBook({ status: "loading", portfolio: null });
    setAttempt((value) => value + 1);
  };

  // A run from an earlier portfolio is never shown for this one.
  const run =
    explained.runId === runId && explained.status === "ready"
      ? explained.run
      : null;
  // No run id on the portfolio means there is no run to read: the explanation says so instead of loading.
  let runStatus = "error";
  if (runId) {
    runStatus = explained.runId === runId ? explained.status : "loading";
  }
  const runNote = runStatus === "loading" ? "Loading…" : null;

  const heldSymbols = Array.isArray(portfolio?.holdings)
    ? portfolio.holdings.map((holding) => holding.symbol)
    : [];
  const limits = run ? limitsText(run) : null;
  const summary = run?.rationale?.summary;

  return (
    <div className="pf-page">
      <h1 className="sr-only">Portfolio</h1>
      <PortfolioStrip
        portfolio={portfolio}
        status={book.status}
        navigate={navigate}
      />

      {book.status === "loading" ? (
        <p className="status" role="status">
          Loading portfolio…
        </p>
      ) : null}

      {book.status === "error" ? (
        <div className="pf-block">
          <Notice tone="error">
            <span>
              Could not load your portfolio. Check the connection, then try
              again.
            </span>{" "}
            <Button kind="secondary" onClick={retry}>
              Retry
            </Button>
          </Notice>
        </div>
      ) : null}

      {book.status === "none" ? (
        <div className="pf-empty">
          <EmptyState
            title="No portfolio yet"
            body="Approve a portfolio after a research run and it appears here. Nothing is bought for real."
            action={
              <>
                <Button kind="primary" href="/new">
                  New research run
                </Button>
                {runs && runs.length > 0 ? (
                  <Button kind="link" href="/agents">
                    See the latest run
                  </Button>
                ) : null}
              </>
            }
          />
        </div>
      ) : null}

      {book.status === "ready" && portfolio ? (
        <>
          <Region
            title="Holdings"
            labelledBy="pf-holdings"
            note={
              portfolio.opened_at
                ? `Bought on ${dateLabel(portfolio.opened_at)}`
                : undefined
            }
          >
            <PortfolioTable portfolio={portfolio} navigate={navigate} />
          </Region>

          <Region title="Why this mix" labelledBy="pf-why">
            {runNote ? (
              <p className="pf-muted">{runNote}</p>
            ) : summary ? (
              <p className="pf-prose">{summary}</p>
            ) : (
              <p className="pf-muted">
                The explanation is not available for this run.
              </p>
            )}
          </Region>

          <Region title="Risk by holding" labelledBy="pf-risk">
            {runNote ? (
              <p className="pf-muted">{runNote}</p>
            ) : run ? (
              <RiskTable run={run} symbols={heldSymbols} />
            ) : (
              <p className="pf-muted">
                Risk figures are not available for this run.
              </p>
            )}
          </Region>

          <Region title="Limits" labelledBy="pf-limits">
            {runNote ? (
              <p className="pf-muted">{runNote}</p>
            ) : limits ? (
              <p className="pf-prose">{limits}</p>
            ) : run ? (
              <p className="pf-muted">Limits are not recorded for this run.</p>
            ) : (
              <p className="pf-muted">Limits are not available for this run.</p>
            )}
          </Region>

          {run?.report?.book ? (
            <Region title="Paper book" labelledBy="pf-book">
              <p className="pf-muted">
                Bought at the close on {dateLabel(run.report.book.execution_at)}
                .
              </p>
              <table className="tbl pf-book-table">
                <caption className="sr-only">Paper book holdings</caption>
                <thead>
                  <tr>
                    <th scope="col">Company</th>
                    <th scope="col" className="num">
                      Shares
                    </th>
                    <th scope="col" className="num">
                      Cost
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(run.report.book.holdings ?? {}).map(
                    ([symbol, holding]) => (
                      <tr key={symbol}>
                        <th scope="row">{symbol}</th>
                        <td className="num">
                          {holding?.quantity_display ?? "—"}
                        </td>
                        <td className="num">{money(holding?.cost_display)}</td>
                      </tr>
                    ),
                  )}
                  <tr>
                    <th scope="row">Cash</th>
                    <td className="num">—</td>
                    <td className="num">
                      {money(run.report.book.cash_display)}
                    </td>
                  </tr>
                </tbody>
              </table>
              <p className="pf-muted pf-book-note">
                Tracking performance after purchase is planned for a later
                phase.
              </p>
            </Region>
          ) : null}
        </>
      ) : null}
    </div>
  );
}
