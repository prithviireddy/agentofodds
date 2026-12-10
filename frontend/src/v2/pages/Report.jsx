import {
  CHECK_LABELS,
  PROFILES,
  SKILL_LABELS,
  SKILL_ORDER,
  companyName,
  dateLabel,
  exclusionLine,
  readable,
} from "../format.js";
import "../styles/report.css";
import { HoldingsTable } from "./Portfolio.jsx";
import {
  Button,
  CheckResult,
  EmptyState,
  PageHeader,
  Stance,
  Tile,
} from "../ui.jsx";

const CRITIC_VERDICTS = {
  APPROVE: "The Critic approved this portfolio",
  REVISE: "The Critic asked for one revision",
  REJECT: "The Critic rejected this portfolio",
};

/** Table with a scrollable wrapper for the report's lists. The first cell is the row header; others are right-aligned. */
function SimpleTable({ label, caption, headers, rows }) {
  return (
    <div className="table-wrap report-table" tabIndex={0} aria-label={label}>
      <table className="data-table">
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
            <tr key={cells[0]}>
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
function skillsPresent(entry) {
  const present = new Set(
    (Array.isArray(entry?.findings) ? entry.findings : []).map(
      (finding) => finding?.skill,
    ),
  );
  return SKILL_ORDER.filter((skill) => present.has(skill)).map(
    (skill) => SKILL_LABELS[skill] ?? readable(skill),
  );
}

/** Compact research table: one row per company; the full findings live on each company's research page. */
function ResearchTable({ research, excluded, run }) {
  const excludedEntries = Object.entries(excluded);
  return (
    <>
      <p className="muted">
        Each company&apos;s findings and cited sources are on its research page.
      </p>
      <div
        className="table-wrap report-table"
        tabIndex={0}
        aria-label="Research by company"
      >
        <table className="data-table">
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
                    <a className="symbol" href={`#/research/${symbol}`}>
                      {symbol}
                    </a>
                    {name ? (
                      <span className="muted company-name"> {name}</span>
                    ) : null}
                  </th>
                  <td>{entry?.sector ?? "—"}</td>
                  <td>
                    {entry?.stance ? (
                      <Stance
                        stance={entry.stance}
                        confidence={entry.confidence}
                      />
                    ) : (
                      "—"
                    )}
                  </td>
                  <td className="reason">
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
        <p className="caption muted">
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

export default function Report({ run }) {
  const report = run?.report;

  if (!report) {
    return (
      <Tile tone="white" narrow>
        <EmptyState
          title="No report yet"
          body="The Critic & Reporter writes the report after you approve a portfolio."
          action={
            <Button kind="primary" href="#/">
              Go to overview
            </Button>
          }
        />
      </Tile>
    );
  }

  const profileName =
    PROFILES.find((item) => item.id === report.profile)?.name ?? "—";
  const critic = report.critic ?? null;
  const checks = Array.isArray(critic?.checks) ? critic.checks : null;
  const notes = Array.isArray(critic?.notes) ? critic.notes : [];
  const verdict =
    CRITIC_VERDICTS[critic?.decision] ??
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
  const filings = data?.filings ?? {};
  const newsCounts = data?.news_counts ?? {};
  const sourceSymbols = [
    ...new Set([...Object.keys(filings), ...Object.keys(newsCounts)]),
  ];

  return (
    <Tile tone="white" narrow>
      <div className="report-doc">
        <PageHeader title={report.title ?? "Agent of Odds report"} />
        <p className="caption muted report-meta">
          {profileName} profile. Research cutoff {dateLabel(report.as_of)}.
        </p>
        <div className="no-print report-actions">
          <Button kind="secondary" onClick={() => window.print()}>
            Print or save as PDF
          </Button>
        </div>

        <section
          className="section report-section"
          aria-labelledby="report-summary"
        >
          <h2 id="report-summary">Summary</h2>
          {report.summary ? (
            <p className="prose">{report.summary}</p>
          ) : (
            <p className="muted">No summary recorded.</p>
          )}
        </section>

        <section
          className="section report-section"
          aria-labelledby="report-allocation"
        >
          <h2 id="report-allocation">Allocation</h2>
          <HoldingsTable run={run} />
        </section>

        <section
          className="section report-section"
          aria-labelledby="report-critic"
        >
          <h2 id="report-critic">Critic review</h2>
          {critic ? (
            <>
              <p className="critic-verdict">{verdict}</p>
              {critic.feedback ? (
                <p className="prose">{critic.feedback}</p>
              ) : null}
              {checks === null ? (
                <p className="muted">Checklist not recorded for this run.</p>
              ) : (
                <div
                  className="table-wrap report-table"
                  tabIndex={0}
                  aria-label="Critic checklist"
                >
                  <table className="data-table">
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
                        <tr key={check?.name ?? index}>
                          <th scope="row">
                            {CHECK_LABELS[check?.name] ?? readable(check?.name)}
                          </th>
                          <td>
                            <CheckResult result={check?.result} />
                          </td>
                          <td className="reason">{check?.note ?? "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              {notes.length > 0 ? (
                <>
                  <h3 className="report-subhead">Reviewer notes</h3>
                  <ul>
                    {notes.map((note, index) => (
                      <li key={index}>{note}</li>
                    ))}
                  </ul>
                </>
              ) : null}
            </>
          ) : (
            <p className="muted">Critic review not recorded for this run.</p>
          )}
        </section>

        <section
          className="section report-section"
          aria-labelledby="report-research"
        >
          <h2 id="report-research">Research</h2>
          {research.length === 0 ? (
            <p className="muted">No research recorded for this run.</p>
          ) : (
            <ResearchTable research={research} excluded={excluded} run={run} />
          )}
        </section>

        <section
          className="section report-section"
          aria-labelledby="report-data"
        >
          <h2 id="report-data">Data sources</h2>
          {data ? (
            <>
              <dl className="facts">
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
            <p className="muted">Data sources not recorded for this run.</p>
          )}
        </section>

        <section
          className="section report-section"
          aria-labelledby="report-limits"
        >
          <h2 id="report-limits">Limitations</h2>
          {limitations.length > 0 ? (
            <ul>
              {limitations.map((item, index) => (
                <li key={index}>{item}</li>
              ))}
            </ul>
          ) : (
            <p className="muted">No limitations recorded for this run.</p>
          )}
        </section>
      </div>
    </Tile>
  );
}
