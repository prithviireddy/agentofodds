import {
  companyName,
  dateLabel,
  exclusionLine,
  formatMetric,
  heldRows,
  money,
  notHeld,
  percent,
  PROFILES,
  readable,
  toolValues,
} from "../format.js";
import "../styles/portfolio.css";
import {
  AllocationBar,
  Button,
  EmptyState,
  PageHeader,
  Stance,
  Stat,
  StatRow,
  Tile,
} from "../ui.jsx";

const OBJECTIVE_TEXT = {
  minimum_variance: "Minimum variance",
};

/** Cash of a run: report cash when present, else the allocation's cash fields. Values are shown as given. */
export function cashOf(run) {
  return {
    weight: run?.report?.cash?.weight ?? run?.allocation?.cash_weight,
    amount: run?.report?.cash?.amount ?? run?.allocation?.cash_amount,
  };
}

/** Holdings of a run (held only, by weight), a cash row, then the not-held and excluded notes. */
export function HoldingsTable({ run }) {
  const rows = heldRows(run).filter((row) => row.held);
  const cash = cashOf(run);
  const notHeldSymbols = notHeld(run);
  const excluded = Object.entries(
    run?.report?.excluded ?? run?.eligibility?.excluded ?? {},
  );
  return (
    <>
      <div
        className="table-wrap portfolio-table holdings-table"
        tabIndex={0}
        aria-label="Holdings"
      >
        <table className="data-table">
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
                  <span className="symbol">{row.symbol}</span>
                  {row.name && row.name !== row.symbol ? (
                    <span className="muted company-name">{row.name}</span>
                  ) : null}
                </th>
                <td className="num">{percent(row.weight)}</td>
                <td className="num">{money(row.amount)}</td>
                <td>
                  {row.recommendation ? (
                    <Stance stance={row.recommendation} />
                  ) : (
                    "—"
                  )}
                </td>
                <td className="reason">{row.reason ?? "—"}</td>
              </tr>
            ))}
            <tr>
              <th scope="row">Cash</th>
              <td className="num">{percent(cash.weight)}</td>
              <td className="num">{money(cash.amount)}</td>
              <td>—</td>
              <td className="reason">Kept in cash within the profile range.</td>
            </tr>
          </tbody>
        </table>
      </div>
      <ul className="holdings-stack" aria-label="Holdings">
        {rows.map((row) => (
          <li key={row.symbol} className="holding-item">
            <p className="holding-head">
              <span className="symbol">{row.symbol}</span>
              {row.name && row.name !== row.symbol ? (
                <span className="muted holding-name">{row.name}</span>
              ) : null}
            </p>
            <div className="holding-figures">
              <span>
                {percent(row.weight)}, {money(row.amount)}
              </span>
              {row.recommendation ? (
                <Stance stance={row.recommendation} />
              ) : (
                <span>—</span>
              )}
            </div>
            <p className="holding-reason">{row.reason ?? "—"}</p>
          </li>
        ))}
        <li className="holding-item">
          <p className="holding-head">
            <span className="symbol">Cash</span>
          </p>
          <div className="holding-figures">
            <span>
              {percent(cash.weight)}, {money(cash.amount)}
            </span>
            <span>—</span>
          </div>
          <p className="holding-reason">
            Kept in cash within the profile range.
          </p>
        </li>
      </ul>
      {notHeldSymbols.length > 0 ? (
        <p className="caption muted holdings-note">
          Not held (optimiser weight 0): {notHeldSymbols.join(", ")}
        </p>
      ) : null}
      {excluded.length > 0 ? (
        <p className="caption muted holdings-note">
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

const RISK_COLUMNS = [
  {
    source: "technicals",
    key: "annualised_volatility",
    label: "Yearly volatility",
  },
  { source: "technicals", key: "max_drawdown", label: "Largest fall" },
  { source: "market", key: "beta", label: "Beta vs SPY" },
  { source: "market", key: "correlation", label: "Correlation with SPY" },
  { source: "technicals", key: "return_12m", label: "12-month return" },
];

/** Risk metrics of the held companies, read from the tool sources. */
function RiskTable({ run, rows }) {
  const priceWindow = run?.report?.data_sources?.price_window;
  const benchmark = rows
    .map((row) => toolValues(run, "market", row.symbol)?.benchmark_return_12m)
    .find((value) => value !== undefined && value !== null);
  return (
    <>
      <div
        className="table-wrap portfolio-table risk-table"
        tabIndex={0}
        aria-label="Risk by holding"
      >
        <table className="data-table">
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
            {rows.map((row) => (
              <tr key={row.symbol}>
                <th scope="row">
                  <span className="symbol">{row.symbol}</span>
                </th>
                {RISK_COLUMNS.map((column) => (
                  <td className="num" key={column.key}>
                    {formatMetric(
                      column.key,
                      toolValues(run, column.source, row.symbol)?.[column.key],
                    )}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="caption muted holdings-note">
        {Array.isArray(priceWindow) && priceWindow.length >= 2
          ? `From daily closing prices, ${dateLabel(priceWindow[0])} to ${dateLabel(priceWindow[1])}.`
          : "From daily closing prices in 2025."}
      </p>
      {benchmark !== undefined ? (
        <p className="caption muted holdings-note">
          SPY 12-month return: {formatMetric("benchmark_return_12m", benchmark)}
        </p>
      ) : null}
    </>
  );
}

/** The paper book: shares as the API gives them, cost in money, and the cash row. No total. */
function PaperBook({ run, book }) {
  const holdings = Object.entries(book.holdings ?? {});
  return (
    <>
      <p className="lead book-date">
        Bought at the close on {dateLabel(book.execution_at)}.
      </p>
      <div
        className="table-wrap portfolio-table"
        tabIndex={0}
        aria-label="Paper book"
      >
        <table className="data-table">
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
            {holdings.map(([symbol, holding]) => {
              const name = companyName(run, symbol);
              return (
                <tr key={symbol}>
                  <th scope="row">
                    <span className="symbol">{symbol}</span>
                    {name !== symbol ? (
                      <span className="muted company-name">{name}</span>
                    ) : null}
                  </th>
                  <td className="num">{holding?.quantity_display ?? "—"}</td>
                  <td className="num">{money(holding?.cost_display)}</td>
                </tr>
              );
            })}
            <tr>
              <th scope="row">Cash</th>
              <td className="num">—</td>
              <td className="num">{money(book.cash_display)}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p className="caption muted holdings-note">
        Tracking performance after purchase is planned for a later phase.
      </p>
    </>
  );
}

export default function Portfolio({ run }) {
  const allocation = run?.allocation;
  if (!allocation?.weights) {
    return (
      <Tile tone="white">
        <EmptyState
          title="No portfolio yet"
          body="A proposed portfolio appears here after a run finishes its allocation step."
          action={
            <Button kind="primary" href="#/">
              Go to overview
            </Button>
          }
        />
      </Tile>
    );
  }

  const book = run?.report?.book ?? null;
  const policy = allocation.policy ?? {};
  const rows = heldRows(run).filter((row) => row.held);
  const cash = cashOf(run);
  const profile = PROFILES.find((item) => item.id === run?.profile);
  const objective =
    (OBJECTIVE_TEXT[policy.objective] ?? readable(policy.objective)) || "—";
  const limitsLine = policy.max_asset_weight
    ? `${profile?.name ?? readable(run?.profile)} profile limits: up to ${percent(policy.max_asset_weight, 0)} in one company, ${percent(policy.min_cash_weight, 0)}–${percent(policy.max_cash_weight, 0)} cash.`
    : null;
  const summary = run?.rationale?.summary;

  return (
    <>
      <Tile tone="dark">
        <PageHeader
          title={book ? "Your paper portfolio" : "Proposed portfolio"}
          lead={summary}
        />
        <StatRow>
          <Stat
            label="Capital"
            value={money(allocation.capital)}
            note={profile ? `${profile.name} profile` : undefined}
            numeric
          />
          <Stat
            label="Cash"
            value={percent(cash.weight)}
            note={money(cash.amount)}
            numeric
          />
          <Stat
            label="Expected yearly volatility"
            value={percent(allocation.volatility)}
            numeric
          />
          <Stat label="Objective" value={objective} />
        </StatRow>
        {limitsLine ? <p className="caption muted">{limitsLine}</p> : null}
        <AllocationBar
          rows={rows}
          cashWeight={cash.weight}
          cashAmount={cash.amount}
          tone="dark"
        />
      </Tile>

      <Tile tone="white">
        <h2 className="section-title">Holdings</h2>
        <HoldingsTable run={run} />
      </Tile>

      <Tile tone="parchment">
        <h2 className="section-title">Risk by holding</h2>
        <RiskTable run={run} rows={rows} />
      </Tile>

      <Tile tone="white">
        <h2 className="section-title">Paper book</h2>
        {book ? (
          <PaperBook run={run} book={book} />
        ) : run?.status === "awaiting_approval" ? (
          <p className="lead book-date">
            The paper book opens after you approve the portfolio on the Overview
            page.{" "}
            <Button kind="link" href="#/">
              Go to overview
            </Button>
          </p>
        ) : (
          <p className="muted">No paper book for this run.</p>
        )}
      </Tile>
    </>
  );
}
