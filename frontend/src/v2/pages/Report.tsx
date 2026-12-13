import { useEffect, useState, type ReactNode } from "react";
import { ApiError, getPortfolio, getRun } from "../api";
import {
  CHECK_LABELS,
  PROFILES,
  SKILL_LABELS,
  SKILL_ORDER,
  companyName,
  dateLabel,
  exclusionLine,
  readable,
} from "../format";
import "../styles/report.css";
import { HoldingsTable } from "./Portfolio";
import {
  Button,
  CheckResult,
  EmptyState,
  Notice,
  PageHeader,
  Rating,
  Region,
} from "../ui";
import type { LoadStatus, PageCommonProps } from "../appTypes";
import type {
  CriticCheck,
  Report as ReportData,
  ReportResearch,
  RunView,
} from "../types";

const CRITIC_VERDICTS: Record<string, string> = {
  APPROVE: "The Critic approved this portfolio",
  REVISE: "The Critic asked for one revision",
  REJECT: "The Critic rejected this portfolio",
};

/** Table with a scrollable wrapper for the report's lists. The first cell is the row header; others are right-aligned. */
interface SimpleTableProps {
  label: string;
  caption: string;
  headers: string[];
  rows: ReactNode[][];
}

function SimpleTable({ label, caption, headers, rows }: SimpleTableProps) {
  return (
    <div className="table-wrap rep-wrap" tabIndex={0} aria-label={label}>
      <table className="tbl rep-table">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr>
            {headers.map((header, index) => (
              <th
                scope="col"
                key={header}
                className={index > 0 ? "num" : undefined}
              >
                {header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((cells) => (
            <tr key={String(cells[0] ?? "")}>
              {cells.map((cell, index) =>
                index === 0 ? (
                  <th scope="row" key={index}>
                    {cell}
                  </th>
                ) : (
                  <td className="num" key={index}>
                    {cell}
                  </td>
                ),
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Skills that produced findings for one company, in skill order, as names. */
function skillsPresent(entry: ReportResearch | undefined): string[] {
  const present = new Set<string>(
    (entry?.findings ?? []).map((finding) => finding.skill),
  );
  return SKILL_ORDER.filter((skill) => present.has(skill)).map(
    (skill) => SKILL_LABELS[skill] ?? readable(skill),
  );
}

/** Compact research table: one row per company; the full findings live on each company's page. */
interface ResearchTableProps {
  research: ReportResearch[];
  excluded: Record<string, string[]>;
  run: RunView;
}

function ResearchTable({ research, excluded, run }: ResearchTableProps) {
  const excludedEntries = Object.entries(excluded);
  return (
    <>
      <p className="rep-muted">
        Each company&apos;s findings and cited sources are on its research page.
      </p>
      <div
        className="table-wrap rep-wrap"
        tabIndex={0}
        aria-label="Research by company"
      >
        <table className="tbl rep-table">
          <caption className="sr-only">Research by company</caption>
          <thead>
            <tr>
              <th scope="col">Company</th>
              <th scope="col">Sector</th>
              <th scope="col">Stance</th>
              <th scope="col">Findings</th>
            </tr>
          </thead>
          <tbody>
            {research.map((entry, index) => {
              const symbol = entry?.symbol ?? "";
              const name =
                entry?.name && entry.name !== symbol ? entry.name : null;
              const skills = skillsPresent(entry);
              return (
                <tr key={symbol || index}>
                  <th scope="row">
                    <a className="rep-ticker" href={`/company/${symbol}`}>
                      {symbol}
                    </a>
                    {name ? <span className="rep-muted"> {name}</span> : null}
                  </th>
                  <td>{entry?.sector ?? "—"}</td>
                  <td>
                    {entry?.stance ? (
                      <Rating
                        stance={entry.stance}
                        confidence={entry.confidence}
                        showConfidence
                      />
                    ) : (
                      "—"
                    )}
                  </td>
                  <td className="rep-reason">
                    {entry?.status && entry.status !== "success"
                      ? "Research did not finish"
                      : skills.length > 0
                        ? skills.join(", ")
                        : "No findings recorded"}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {excludedEntries.length > 0 ? (
        <p className="rep-muted rep-note">
          Excluded from the portfolio:{" "}
          {excludedEntries
            .map(([symbol, reasons]) =>
              exclusionLine(symbol, companyName(run, symbol), reasons),
            )
            .join("; ")}
        </p>
      ) : null}
    </>
  );
}

/** The report of one run, in the order of the old report: summary, allocation, critic, research, data, limits. */
interface ReportBodyProps {
  run: RunView;
  report: ReportData;
}

function ReportBody({ run, report }: ReportBodyProps) {
  const profileName =
    PROFILES.find((item) => item.id === report.profile)?.name ?? "—";
  const critic = report.critic ?? null;
  const checks: CriticCheck[] | null = Array.isArray(critic?.checks)
    ? critic.checks
    : null;
  const notes = Array.isArray(critic?.notes) ? critic.notes : [];
  const verdict =
    CRITIC_VERDICTS[critic?.decision ?? ""] ??
    `Critic decision: ${critic?.decision ?? "—"}`;
  const excluded = report.excluded ?? {};
  const research = Array.isArray(report.research) ? report.research : [];
  const limitations = Array.isArray(report.limitations)
    ? report.limitations
    : [];
  const data = report.data_sources ?? null;
  const priceWindow = Array.isArray(data?.price_window)
    ? data.price_window
    : [];
  const filings: Record<string, string> = data?.filings ?? {};
  const newsCounts: Record<string, number> = data?.news_counts ?? {};
  const sourceSymbols = [
    ...new Set([...Object.keys(filings), ...Object.keys(newsCounts)]),
  ];

  return (
    <div className="rep-doc">
      <PageHeader title={report.title ?? "Agent of Odds report"} />
      <div className="rep-body">
        <p className="rep-muted rep-meta">
          {profileName} profile. Research cutoff {dateLabel(report.as_of)}.
        </p>
        <div className="no-print rep-actions">
          <Button
            kind="secondary"
            className="no-print"
            onClick={() => window.print()}
          >
            Print or save as PDF
          </Button>
        </div>

        <Region
          title="Summary"
          labelledBy="report-summary"
          className="rep-region"
        >
          {report.summary ? (
            <p className="rep-prose">{report.summary}</p>
          ) : (
            <p className="rep-muted">No summary recorded.</p>
          )}
        </Region>

        <Region
          title="Allocation"
          labelledBy="report-allocation"
          className="rep-region"
        >
          <HoldingsTable run={run} />
        </Region>

        <Region
          title="Critic review"
          labelledBy="report-critic"
          className="rep-region"
        >
          {critic ? (
            <>
              <p className="rep-verdict">{verdict}</p>
              {critic.feedback ? (
                <p className="rep-prose">{critic.feedback}</p>
              ) : null}
              {checks === null ? (
                <p className="rep-muted">
                  Checklist not recorded for this run.
                </p>
              ) : (
                <div
                  className="table-wrap rep-wrap"
                  tabIndex={0}
                  aria-label="Critic checklist"
                >
                  <table className="tbl rep-table">
                    <caption className="sr-only">Critic checklist</caption>
                    <thead>
                      <tr>
                        <th scope="col">Check</th>
                        <th scope="col">Result</th>
                        <th scope="col">Note</th>
                      </tr>
                    </thead>
                    <tbody>
                      {checks.map((check, index) => (
                        <tr key={check.name ?? index}>
                          <th scope="row">
                            {CHECK_LABELS[check.name] ?? readable(check.name)}
                          </th>
                          <td>
                            <CheckResult result={check.result} />
                          </td>
                          <td className="rep-reason">{check.note ?? "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              {notes.length > 0 ? (
                <>
                  <h3 className="rep-subhead">Reviewer notes</h3>
                  <ul className="rep-list">
                    {notes.map((note, index) => (
                      <li key={index}>{note}</li>
                    ))}
                  </ul>
                </>
              ) : null}
            </>
          ) : (
            <p className="rep-muted">
              Critic review not recorded for this run.
            </p>
          )}
        </Region>

        <Region
          title="Research"
          labelledBy="report-research"
          className="rep-region"
        >
          {research.length === 0 ? (
            <p className="rep-muted">No research recorded for this run.</p>
          ) : (
            <ResearchTable research={research} excluded={excluded} run={run} />
          )}
        </Region>

        <Region
          title="Data sources"
          labelledBy="report-data"
          className="rep-region"
        >
          {data ? (
            <>
              <dl className="rep-facts">
                <dt>Data cutoff</dt>
                <dd>{dateLabel(data.cutoff)}</dd>
                <dt>Price window</dt>
                <dd>
                  {priceWindow.length >= 2
                    ? `${dateLabel(priceWindow[0])} to ${dateLabel(priceWindow[1])}`
                    : "—"}
                </dd>
                <dt>Fill date</dt>
                <dd>{dateLabel(data.fill_date)}</dd>
                <dt>Benchmark</dt>
                <dd>{data.benchmark ?? "none"}</dd>
                {data.availability ? (
                  <>
                    <dt>Availability</dt>
                    <dd>{data.availability}</dd>
                  </>
                ) : null}
              </dl>
              {sourceSymbols.length > 0 ? (
                <SimpleTable
                  label="Data sources by company"
                  caption="Latest 10-K filing date and news item count per company"
                  headers={["Company", "Latest 10-K filed", "News items"]}
                  rows={sourceSymbols.map((symbol) => [
                    symbol,
                    dateLabel(filings[symbol]),
                    newsCounts[symbol] ?? "—",
                  ])}
                />
              ) : null}
            </>
          ) : (
            <p className="rep-muted">Data sources not recorded for this run.</p>
          )}
        </Region>

        <Region
          title="Limitations"
          labelledBy="report-limits"
          className="rep-region"
        >
          {limitations.length > 0 ? (
            <ul className="rep-list">
              {limitations.map((item, index) => (
                <li key={index}>{item}</li>
              ))}
            </ul>
          ) : (
            <p className="rep-muted">No limitations recorded for this run.</p>
          )}
        </Region>
      </div>
    </div>
  );
}

const isUnauthorised = (failure: unknown): boolean =>
  failure instanceof ApiError && failure.status === 401;

/**
 * The report (/report/RUN_ID). Without a run id it uses the approved portfolio's run,
 * else the newest run in the list.
 */
interface ReportProps {
  runId: string | null;
  runs: PageCommonProps["runs"];
  portfolioId: PageCommonProps["portfolioId"];
  onSignedOut: PageCommonProps["onSignedOut"];
}

/** The approved portfolio lookup used when the page has no run id. */
interface PortfolioRunState {
  status: "loading" | "skipped" | "done";
  runId: string | null;
}

interface FetchedRun {
  id: string | null;
  status: LoadStatus;
  run: RunView | null;
  failure: unknown;
}

export default function Report({
  runId,
  runs,
  portfolioId,
  onSignedOut,
}: ReportProps) {
  // Approved portfolio's run, looked up only when no run id is given.
  const [portfolioRun, setPortfolioRun] = useState<PortfolioRunState>({
    status: runId ? "skipped" : "loading",
    runId: null,
  });
  const [fetched, setFetched] = useState<FetchedRun>({
    id: null,
    status: "idle",
    run: null,
    failure: null,
  });

  useEffect(() => {
    if (runId || !portfolioId) return undefined;
    let active = true;
    getPortfolio(portfolioId).then(
      (portfolio) => {
        if (active) {
          setPortfolioRun({ status: "done", runId: portfolio?.run_id ?? null });
        }
      },
      (failure) => {
        if (!active) return;
        if (isUnauthorised(failure)) {
          onSignedOut?.();
          return;
        }
        setPortfolioRun({ status: "done", runId: null });
      },
    );
    return () => {
      active = false;
    };
    // onSignedOut is read once per lookup; the lookup runs once per run id.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runId, portfolioId]);

  const newestId = runs?.[0]?.run_id ?? null;
  let id = runId ?? null;
  if (!id && portfolioRun.status === "done") {
    id = portfolioRun.runId ?? newestId;
  }
  const waiting = !id && (portfolioRun.status === "loading" || runs == null);

  useEffect(() => {
    if (!id) return undefined;
    let active = true;
    getRun(id).then(
      (run) => {
        if (active) setFetched({ id, status: "ready", run, failure: null });
      },
      (failure) => {
        if (!active) return;
        if (isUnauthorised(failure)) {
          onSignedOut?.();
          return;
        }
        setFetched({ id, status: "error", run: null, failure });
      },
    );
    return () => {
      active = false;
    };
    // onSignedOut is read once per fetch; the fetch runs once per run id.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  const current: FetchedRun =
    fetched.id === id
      ? fetched
      : { id, status: "loading", run: null, failure: null };

  let body: ReactNode;
  if (!id) {
    body = waiting ? (
      <p className="status" role="status">
        Loading report…
      </p>
    ) : (
      <div className="rep-empty">
        <EmptyState
          title="No report yet"
          body="The Critic and Reporter write the report after you approve a portfolio."
          action={
            <Button kind="primary" href="/new">
              New research run
            </Button>
          }
        />
      </div>
    );
  } else if (current.status === "loading") {
    body = (
      <p className="status" role="status">
        Loading report…
      </p>
    );
  } else if (current.status === "error") {
    const notFound =
      current.failure instanceof ApiError && current.failure.status === 404;
    body = (
      <div className="rep-empty">
        <Notice tone="error">
          {notFound
            ? "This run was not found. Check the link, or open the latest run from Agents."
            : "Could not load this report. Check the connection, then reload the page."}
        </Notice>
      </div>
    );
  } else if (!current.run?.report) {
    body = (
      <div className="rep-empty">
        <EmptyState
          title="No report yet"
          body="The Critic and Reporter write the report after you approve a portfolio."
          action={
            <Button kind="primary" href={`/agents/${id}`}>
              Open the run
            </Button>
          }
        />
      </div>
    );
  } else {
    body = <ReportBody run={current.run} report={current.run.report} />;
  }

  return <div className="rep-page">{body}</div>;
}
