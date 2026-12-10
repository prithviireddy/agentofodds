import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./v2.css";

const PROFILES = [
  [
    "conservative",
    "Conservative",
    "Lower single-company limit, larger cash buffer.",
  ],
  ["moderate", "Moderate", "Balanced limits and cash range."],
  [
    "aggressive",
    "Aggressive",
    "Higher single-company limit, little required cash.",
  ],
];
const STORAGE_KEY = "agent-of-odds-v2-run";
const STATUS_LABELS = {
  awaiting_approval: "Awaiting your approval",
  completed: "Completed",
  rejected: "Rejected by critic",
  failed: "Failed",
  not_approved: "Not approved",
};
const usd = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
});

const LOGIN_ERRORS = {
  not_allowed: "This Google account is not allowed to use Agent of Odds.",
  failed: "Sign-in did not complete. Please try again.",
};
const SESSION_ENDED = "Your session has ended. Sign in again.";

const SKILL_LABELS = {
  fundamentals: "Fundamentals",
  news: "News",
  technicals: "Technicals",
  market_context: "Market",
};
const CHECK_RESULTS = {
  pass: "Pass",
  concern: "Concern",
  fail: "Fail",
};
const usdCompact = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  notation: "compact",
  maximumFractionDigits: 1,
});
// Metric names in tool items (see research_tools) that hold money, prices or fractions shown as percentages.
const USD_COMPACT_KEYS = new Set([
  "revenue_latest",
  "revenue_prior",
  "net_income_latest",
  "net_income_prior",
  "operating_cash_flow_latest",
  "operating_cash_flow_prior",
  "equity_latest",
  "long_term_debt_latest",
]);
const USD_KEYS = new Set(["last_close", "sma_50", "sma_200"]);
const PERCENT_KEYS = new Set([
  "revenue_growth",
  "net_margin",
  "operating_cash_flow_growth",
  "return_1m",
  "return_3m",
  "return_6m",
  "return_12m",
  "max_drawdown",
  "mean_simple_return",
  "sample_volatility",
  "annualised_volatility",
  "benchmark_return_12m",
  "excess_return_vs_benchmark",
  "universe_return_12m",
  "excess_return_vs_universe",
]);
const RATIO_KEYS = new Set(["debt_to_equity", "beta", "correlation"]);

/** Calls the v2 API. Non-2xx responses throw an Error with the server's message and the HTTP `status`. */
async function api(path, body) {
  const response = await fetch(
    path,
    body === undefined
      ? {}
      : {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        },
  );
  let value = null;
  try {
    value = await response.json();
  } catch {
    value = null;
  }
  if (!response.ok) {
    const failure = new Error(
      value?.error?.message || `Request failed (HTTP ${response.status})`,
    );
    failure.status = response.status;
    throw failure;
  }
  return value;
}

/** Formats a decimal string (or number) as USD; returns a dash when unusable. */
function money(value) {
  const number = Number(value);
  return value === null || value === undefined || !Number.isFinite(number)
    ? "—"
    : usd.format(number);
}

/** Formats a decimal fraction string (e.g. "0.3") as a percentage. */
function percent(value, digits = 1) {
  const number = Number(value);
  return value === null || value === undefined || !Number.isFinite(number)
    ? "—"
    : `${(number * 100).toFixed(digits)}%`;
}

/** Turns snake_case codes such as "too_few_returns" into readable text. */
function readable(code) {
  return String(code ?? "").replaceAll("_", " ");
}

const SECTION_LABELS = {
  item1: "Item 1 (Business)",
  item1a: "Item 1A (Risk Factors)",
  item7: "Item 7 (MD&A)",
  full: "Full filing text",
};

function Badge({ tone, children }) {
  return <span className={`badge badge-${tone}`}>{children}</span>;
}

/** The text behind one citation: a 10-K passage with its filing details, or the price statistics a tool returned. */
/** Capitalises the first letter of a readable label, e.g. "evidence support" -> "Evidence support". */
function label(text) {
  const plain = readable(text);
  return plain.charAt(0).toUpperCase() + plain.slice(1);
}

/** Shows one tool metric in plain units. Older runs and missing metrics show "unavailable". */
function formatMetric(key, value) {
  if (value === null || value === undefined) return "unavailable";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (Array.isArray(value)) {
    return value.length > 0 ? value.map(readable).join(", ") : "none";
  }
  if (USD_COMPACT_KEYS.has(key)) return compactUsd(value);
  if (USD_KEYS.has(key)) return money(value);
  if (PERCENT_KEYS.has(key)) return percent(value);
  if (RATIO_KEYS.has(key)) {
    const number = Number(value);
    return Number.isFinite(number) ? number.toFixed(2) : String(value);
  }
  return String(value);
}

/** Formats USD in compact form, e.g. 281700000000 -> "$281.7B"; a dash when unusable. */
function compactUsd(value) {
  const number = Number(value);
  return Number.isFinite(number) ? usdCompact.format(number) : "—";
}

/** The text behind one citation: a news item, a 10-K passage with its filing details, or the metrics a tool returned. */
function SourcePanel({ id, source }) {
  if (source.kind === "news") {
    return (
      <div className="source-panel">
        <strong>
          {source.symbol} · News · {source.publisher ?? "Unknown publisher"}
        </strong>
        <span className="muted">
          Published {source.published ?? "—"} · {id}
        </span>
        <span className="source-text">{source.text}</span>
        {source.url ? (
          <a href={source.url} target="_blank" rel="noreferrer">
            Open the article
          </a>
        ) : null}
      </div>
    );
  }
  if (source.values) {
    const entries = Object.entries(source.values).filter(
      ([key]) => key !== "skill",
    );
    return (
      <div className="source-panel">
        <strong>
          {source.symbol} ·{" "}
          {SKILL_LABELS[source.values.skill] ?? "Price statistics"}
        </strong>
        <span className="muted">{id}</span>
        <table className="stat-table">
          <caption className="sr-only">
            {source.symbol} metrics from {id}
          </caption>
          <tbody>
            {entries.map(([key, value]) => (
              <tr key={key}>
                <th scope="row">{label(key)}</th>
                <td>{formatMetric(key, value)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }
  return (
    <div className="source-panel">
      <strong>
        {source.symbol} ·{" "}
        {SECTION_LABELS[source.section] ?? readable(source.section)}
      </strong>
      <span className="muted">
        Filed {source.filed ?? "—"} · filing {source.filing_id ?? "—"}
      </span>
      <span className="source-text">{source.text}</span>
      {source.url ? (
        <a href={source.url} target="_blank" rel="noreferrer">
          Open the SEC filing
        </a>
      ) : null}
    </div>
  );
}

/** Citation ids of one finding. An id with a known source opens its panel when clicked. */
function Citations({ ids, sources }) {
  const [open, setOpen] = useState(null);
  const shown = open && sources?.[open] ? open : null;
  return (
    <div className="citations">
      <span>Cited:</span>
      <span className="cite-list">
        {ids.map((id) =>
          sources?.[id] ? (
            <button
              type="button"
              key={id}
              className="cite"
              aria-expanded={shown === id}
              onClick={() => setOpen(shown === id ? null : id)}
            >
              {id}
            </button>
          ) : (
            <span key={id} className="cite-missing">
              {id}
            </span>
          ),
        )}
      </span>
      {shown ? <SourcePanel id={shown} source={sources[shown]} /> : null}
    </div>
  );
}

function ProfileForm({ profile, onProfile, onRun, busy }) {
  return (
    <form
      className="panel"
      onSubmit={(event) => {
        event.preventDefault();
        onRun();
      }}
    >
      <fieldset className="profiles" disabled={busy}>
        <legend>Risk profile</legend>
        {PROFILES.map(([value, label, hint]) => (
          <label className="profile-option" key={value}>
            <input
              type="radio"
              name="profile"
              value={value}
              checked={profile === value}
              onChange={() => onProfile(value)}
            />
            <span>
              <strong>{label}</strong>
              <span className="muted">{hint}</span>
            </span>
          </label>
        ))}
      </fieldset>
      <button type="submit" className="primary" disabled={busy}>
        {busy ? "Running…" : "Run research"}
      </button>
    </form>
  );
}

function ResearchCards({ cards, sources }) {
  const entries = Object.entries(cards ?? {});
  if (entries.length === 0) {
    return <p className="muted">No research cards yet.</p>;
  }
  return (
    <div className="card-grid">
      {entries.map(([symbol, card]) => {
        const findings = card?.findings ?? [];
        const risks = card?.risks ?? [];
        const limitations = card?.limitations ?? [];
        const insufficient = card?.status === "insufficient_evidence";
        const failed = card?.status === "failed";
        return (
          <article
            className="card"
            key={symbol}
            aria-labelledby={`card-${symbol}`}
          >
            <header className="card-head">
              <h3 id={`card-${symbol}`}>
                {symbol}
                {card?.company && card.company !== symbol ? (
                  <span className="muted"> · {card.company}</span>
                ) : null}
              </h3>
              {failed ? (
                <Badge tone="failed">Research failed</Badge>
              ) : card?.stance ? (
                <Badge tone={String(card.stance).toLowerCase()}>
                  {card.stance}
                </Badge>
              ) : null}
            </header>
            {failed ? (
              <p className="card-error" role="alert">
                {card?.error?.message ||
                  readable(card?.error?.status) ||
                  "Research failed."}
              </p>
            ) : (
              <p className="muted">
                Confidence: {readable(card?.confidence) || "—"}
                {insufficient ? " · insufficient evidence" : ""}
              </p>
            )}
            {findings.length > 0 ? (
              <ul className="findings">
                {findings.map((finding, index) => (
                  <li key={index}>
                    <span>
                      <Badge tone="skill">
                        {SKILL_LABELS[finding?.skill] ??
                          readable(finding?.skill)}
                      </Badge>
                    </span>
                    <span>{finding?.text ?? ""}</span>
                    {(finding?.citations ?? []).length > 0 ? (
                      <Citations ids={finding.citations} sources={sources} />
                    ) : null}
                  </li>
                ))}
              </ul>
            ) : null}
            {risks.length > 0 ? (
              <>
                <h4>Risks</h4>
                <ul>
                  {risks.map((risk, index) => (
                    <li key={index}>{risk}</li>
                  ))}
                </ul>
              </>
            ) : null}
            {limitations.length > 0 ? (
              <>
                <h4>Limitations</h4>
                <ul>
                  {limitations.map((item, index) => (
                    <li key={index}>{item}</li>
                  ))}
                </ul>
              </>
            ) : null}
          </article>
        );
      })}
    </div>
  );
}

function Eligibility({ eligibility }) {
  if (!eligibility) return null;
  const eligible = eligibility.eligible ?? [];
  const excluded = Object.entries(eligibility.excluded ?? {});
  return (
    <section className="panel" aria-labelledby="eligibility-title">
      <h2 id="eligibility-title">Eligibility</h2>
      <p>Eligible: {eligible.length > 0 ? eligible.join(", ") : "none"}</p>
      {excluded.length > 0 ? (
        <>
          <h3>Excluded</h3>
          <ul>
            {excluded.map(([symbol, reasons]) => (
              <li key={symbol}>
                <strong>{symbol}</strong>:{" "}
                {(reasons ?? []).map(readable).join(", ") || "no reason given"}
              </li>
            ))}
          </ul>
        </>
      ) : null}
    </section>
  );
}

function Allocation({ allocation, rationale }) {
  if (!allocation) return null;
  const weights = Object.entries(allocation.weights ?? {});
  const holdings = rationale?.holdings ?? [];
  const bySymbol = Object.fromEntries(
    holdings.map((holding) => [holding?.symbol, holding]),
  );
  return (
    <section className="panel" aria-labelledby="allocation-title">
      <h2 id="allocation-title">Allocation</h2>
      <p className="muted">
        Capital {money(allocation.capital)} · estimated volatility{" "}
        {percent(allocation.volatility, 2)}
      </p>
      <div className="table-wrap">
        <table>
          <caption className="sr-only">Proposed paper allocation</caption>
          <thead>
            <tr>
              <th scope="col">Symbol</th>
              <th scope="col">Weight</th>
              <th scope="col">Amount</th>
              <th scope="col">Recommendation</th>
              <th scope="col">Reason</th>
            </tr>
          </thead>
          <tbody>
            {weights.map(([symbol, weight]) => {
              const holding = bySymbol[symbol];
              const held = Number(weight) > 0;
              return (
                <tr key={symbol}>
                  <th scope="row">{symbol}</th>
                  <td>{percent(weight)}</td>
                  <td>{money(allocation.amounts?.[symbol])}</td>
                  <td>{held ? (holding?.recommendation ?? "—") : "—"}</td>
                  <td>
                    {held
                      ? (holding?.reason ?? "—")
                      : "Not held (optimiser weight 0)"}
                  </td>
                </tr>
              );
            })}
            <tr>
              <th scope="row">Cash</th>
              <td>{percent(allocation.cash_weight)}</td>
              <td>{money(allocation.cash_amount)}</td>
              <td>—</td>
              <td>—</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Rationale({ rationale, critic }) {
  if (!rationale && !critic) return null;
  return (
    <section className="panel" aria-labelledby="review-title">
      <h2 id="review-title">Review</h2>
      {rationale?.summary ? <p>{rationale.summary}</p> : null}
      {critic ? (
        <p>
          Critic verdict: <strong>{critic.decision ?? "—"}</strong>
          {critic.target ? ` · target ${critic.target}` : ""}
          {critic.source ? ` · source ${readable(critic.source)}` : ""}
        </p>
      ) : null}
      {critic?.feedback ? <p className="muted">{critic.feedback}</p> : null}
      {critic?.notes?.length ? (
        <>
          <p className="muted">Reviewer notes</p>
          <ul>
            {critic.notes.map((note, index) => (
              <li key={index}>{note}</li>
            ))}
          </ul>
        </>
      ) : null}
    </section>
  );
}

function Book({ book }) {
  if (!book) return null;
  const holdings = Object.entries(book.holdings ?? {});
  return (
    <section className="panel" aria-labelledby="book-title">
      <h2 id="book-title">Paper book</h2>
      <p className="muted">
        Cash {money(book.cash_display ?? book.cash)}
        {book.execution_at ? ` · executed at ${book.execution_at}` : ""}
      </p>
      {holdings.length > 0 ? (
        <div className="table-wrap">
          <table>
            <caption className="sr-only">Paper holdings</caption>
            <thead>
              <tr>
                <th scope="col">Symbol</th>
                <th scope="col">Quantity</th>
                <th scope="col">Cost</th>
              </tr>
            </thead>
            <tbody>
              {holdings.map(([symbol, holding]) => (
                <tr key={symbol}>
                  <th scope="row">{symbol}</th>
                  <td>
                    {holding?.quantity_display != null
                      ? `${holding.quantity_display} shares`
                      : (holding?.quantity ?? "—")}
                  </td>
                  <td>{money(holding?.cost_display ?? holding?.cost)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </section>
  );
}

/** Findings of one company grouped by skill as [skill, findings] pairs. Uses findings_by_skill, or groups the flat list for older runs. */
function findingGroups(entry) {
  const bySkill = entry?.findings_by_skill;
  if (bySkill && typeof bySkill === "object") {
    return Object.entries(bySkill).filter(
      ([, items]) => Array.isArray(items) && items.length > 0,
    );
  }
  const groups = {};
  for (const finding of entry?.findings ?? []) {
    const key = finding?.skill ?? "other";
    groups[key] = [...(groups[key] ?? []), finding];
  }
  return Object.entries(groups);
}

function ReportAllocation({ report }) {
  const holdings = Array.isArray(report.allocation) ? report.allocation : [];
  return (
    <section className="panel" aria-labelledby="report-allocation-title">
      <h2 id="report-allocation-title">Allocation</h2>
      <p className="muted">
        Estimated volatility {percent(report.volatility, 2)}
      </p>
      <div className="table-wrap">
        <table>
          <caption className="sr-only">Proposed paper allocation</caption>
          <thead>
            <tr>
              <th scope="col">Symbol</th>
              <th scope="col">Weight</th>
              <th scope="col">Amount</th>
              <th scope="col">Recommendation</th>
              <th scope="col">Reason</th>
            </tr>
          </thead>
          <tbody>
            {holdings.map((holding) => (
              <tr key={holding?.symbol}>
                <th scope="row">{holding?.symbol}</th>
                <td>{percent(holding?.weight)}</td>
                <td>{money(holding?.amount)}</td>
                <td>
                  {holding?.held ? (holding?.recommendation ?? "—") : "—"}
                </td>
                <td>{holding?.reason ?? "—"}</td>
              </tr>
            ))}
            <tr>
              <th scope="row">Cash</th>
              <td>{percent(report.cash?.weight)}</td>
              <td>{money(report.cash?.amount)}</td>
              <td>—</td>
              <td>—</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  );
}

/** One company in the report research list: stance, confidence, skill-grouped findings, risks and limitations. */
function ReportCompany({ entry, skill, sources }) {
  const symbol = entry?.symbol ?? "";
  const failed = entry?.status === "failed";
  const groups = findingGroups(entry).filter(
    ([key]) => skill === "all" || key === skill,
  );
  const risks = entry?.risks ?? [];
  const limitations = entry?.limitations ?? [];
  return (
    <article className="report-company" aria-labelledby={`report-${symbol}`}>
      <header className="card-head">
        <h3 id={`report-${symbol}`}>
          {symbol}
          {entry?.name && entry.name !== symbol ? (
            <span className="muted"> · {entry.name}</span>
          ) : null}
        </h3>
        <span className="badge-row">
          {failed ? (
            <Badge tone="failed">Research failed</Badge>
          ) : entry?.stance ? (
            <Badge tone={String(entry.stance).toLowerCase()}>
              {entry.stance}
            </Badge>
          ) : null}
          {entry?.confidence ? (
            <Badge tone="neutral">
              Confidence {readable(entry.confidence)}
            </Badge>
          ) : null}
        </span>
      </header>
      {entry?.sector ? <p className="muted">{entry.sector}</p> : null}
      {groups.length === 0 ? (
        <p className="muted">
          {failed
            ? "No findings: research failed."
            : skill === "all"
              ? "No findings."
              : "No findings for this skill."}
        </p>
      ) : (
        groups.map(([key, items]) => (
          <div className="skill-group" key={key}>
            <div>
              <Badge tone="skill">{SKILL_LABELS[key] ?? readable(key)}</Badge>
            </div>
            <ul className="findings">
              {items.map((finding, index) => (
                <li key={index}>
                  <span>{finding?.text ?? ""}</span>
                  {(finding?.citations ?? []).length > 0 ? (
                    <Citations ids={finding.citations} sources={sources} />
                  ) : null}
                </li>
              ))}
            </ul>
          </div>
        ))
      )}
      {risks.length > 0 ? (
        <>
          <h4>Risks</h4>
          <ul>
            {risks.map((risk, index) => (
              <li key={index}>{risk}</li>
            ))}
          </ul>
        </>
      ) : null}
      {limitations.length > 0 ? (
        <>
          <h4>Limitations</h4>
          <ul>
            {limitations.map((item, index) => (
              <li key={index}>{item}</li>
            ))}
          </ul>
        </>
      ) : null}
    </article>
  );
}

function ReportResearch({ research, sources }) {
  const [skill, setSkill] = useState("all");
  const entries = Array.isArray(research) ? research : [];
  return (
    <section className="panel" aria-labelledby="report-research-title">
      <h2 id="report-research-title">Research by company</h2>
      <div className="filters" role="group" aria-label="Filter by skill">
        {[["all", "All"], ...Object.entries(SKILL_LABELS)].map(
          ([value, text]) => (
            <button
              type="button"
              key={value}
              className="filter"
              aria-pressed={skill === value}
              onClick={() => setSkill(value)}
            >
              {text}
            </button>
          ),
        )}
      </div>
      {entries.length === 0 ? (
        <p className="muted">No research recorded for this run.</p>
      ) : null}
      {entries.map((entry) => (
        <ReportCompany
          key={entry?.symbol}
          entry={entry}
          skill={skill}
          sources={sources}
        />
      ))}
    </section>
  );
}

function ReportCritic({ critic }) {
  if (!critic) return null;
  const checks = Array.isArray(critic.checks) ? critic.checks : null;
  return (
    <section className="panel" aria-labelledby="report-critic-title">
      <h2 id="report-critic-title">Critic</h2>
      <p>
        Decision: <strong>{critic.decision ?? "—"}</strong>
      </p>
      {critic.feedback ? <p className="muted">{critic.feedback}</p> : null}
      <h3>Checklist</h3>
      {checks === null ? (
        <p className="muted">Checklist not recorded for this run.</p>
      ) : (
        <div className="table-wrap">
          <table>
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
                  <th scope="row">{label(check?.name)}</th>
                  <td>
                    <span className={`check-result check-${check?.result}`}>
                      {CHECK_RESULTS[check?.result] ?? label(check?.result)}
                    </span>
                  </td>
                  <td>{check?.note ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {critic.notes?.length ? (
        <>
          <h3>Reviewer notes</h3>
          <ul>
            {critic.notes.map((note, index) => (
              <li key={index}>{note}</li>
            ))}
          </ul>
        </>
      ) : null}
    </section>
  );
}

function ReportDataSources({ info }) {
  if (!info) return null;
  const filings = info.filings ?? {};
  const news = info.news_counts ?? {};
  const symbols = [...new Set([...Object.keys(filings), ...Object.keys(news)])];
  const priceWindow = Array.isArray(info.price_window)
    ? info.price_window.join(" to ")
    : "—";
  return (
    <section className="panel" aria-labelledby="report-data-title">
      <h2 id="report-data-title">Data sources</h2>
      <ul>
        <li>Data cutoff: {info.cutoff ?? "—"}</li>
        <li>Price window: {priceWindow}</li>
        <li>Fill date: {info.fill_date ?? "—"}</li>
        <li>Benchmark: {info.benchmark ?? "none"}</li>
        {info.availability ? <li>Availability: {info.availability}</li> : null}
      </ul>
      {symbols.length > 0 ? (
        <div className="table-wrap">
          <table>
            <caption className="sr-only">Data available per company</caption>
            <thead>
              <tr>
                <th scope="col">Symbol</th>
                <th scope="col">Latest 10-K filed</th>
                <th scope="col">News items</th>
              </tr>
            </thead>
            <tbody>
              {symbols.map((symbol) => (
                <tr key={symbol}>
                  <th scope="row">{symbol}</th>
                  <td>{filings[symbol] ?? "—"}</td>
                  <td>{news[symbol] ?? 0}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </section>
  );
}

/** The Report tab: the finished report built in Python from the run, shown without re-computing any numbers. */
function ReportView({ report, sources }) {
  const profile =
    PROFILES.find(([value]) => value === report.profile)?.[1] ?? report.profile;
  const excluded = Object.entries(report.excluded ?? {});
  const limitations = Array.isArray(report.limitations)
    ? report.limitations
    : [];
  return (
    <>
      <section className="panel" aria-labelledby="report-title">
        <h2 id="report-title">{report.title ?? "Agent of Odds report"}</h2>
        <p className="muted">
          Profile {profile ?? "—"} · as of {report.as_of ?? "—"}
        </p>
        {report.summary ? <p>{report.summary}</p> : null}
      </section>
      <ReportAllocation report={report} />
      <ReportResearch research={report.research} sources={sources} />
      {excluded.length > 0 ? (
        <section className="panel" aria-labelledby="report-excluded-title">
          <h2 id="report-excluded-title">Excluded companies</h2>
          <ul>
            {excluded.map(([symbol, reasons]) => (
              <li key={symbol}>
                <strong>{symbol}</strong>:{" "}
                {(reasons ?? []).map(readable).join(", ") || "no reason given"}
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      <ReportCritic critic={report.critic} />
      <ReportDataSources info={report.data_sources} />
      {limitations.length > 0 ? (
        <section className="panel" aria-labelledby="report-limits-title">
          <h2 id="report-limits-title">Limitations</h2>
          <ul>
            {limitations.map((item, index) => (
              <li key={index}>{item}</li>
            ))}
          </ul>
        </section>
      ) : null}
      <Book book={report.book ?? null} />
    </>
  );
}

/** Signed-out state: product name, one sentence and the Google sign-in button (or a note when sign-in is not configured). */
function SignIn({ loginConfigured, notice }) {
  return (
    <section className="panel signin-card" aria-labelledby="signin-title">
      <h1 id="signin-title">Agent of Odds</h1>
      <p className="muted">
        Sign in to run research and keep your own paper portfolios.
      </p>
      {notice ? (
        <div className="notice" role="alert">
          {notice}
        </div>
      ) : null}
      {loginConfigured === false ? (
        <p className="muted">
          Sign-in is not configured. Set GOOGLE_CLIENT_ID and
          GOOGLE_CLIENT_SECRET in .env and restart the server.
        </p>
      ) : (
        <button
          type="button"
          className="primary"
          onClick={() => {
            window.location.href = "/auth/login";
          }}
        >
          Sign in with Google
        </button>
      )}
    </section>
  );
}

function App() {
  const [auth, setAuth] = useState("loading");
  const [user, setUser] = useState(null);
  const [loginConfigured, setLoginConfigured] = useState(null);
  const [signedOutNotice, setSignedOutNotice] = useState("");
  const [profile, setProfile] = useState("moderate");
  const [run, setRun] = useState(null);
  const [tab, setTab] = useState("run");
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");

  /** Drops the signed-in state and everything shown for it. */
  const endSession = (notice = "") => {
    localStorage.removeItem(STORAGE_KEY);
    setUser(null);
    setRun(null);
    setTab("run");
    setStatus("");
    setError("");
    setBusy(false);
    setSignedOutNotice(notice);
    setAuth("signed-out");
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
      setSignedOutNotice(LOGIN_ERRORS[loginCode] ?? "");
    }

    const loadSession = async () => {
      const health = await api("/api/v2/health");
      setLoginConfigured(Boolean(health.login_configured));
      let me = null;
      try {
        me = await api("/api/v2/me");
      } catch (failure) {
        if (failure.status !== 401) throw failure;
      }
      if (me === null) {
        setAuth("signed-out");
        return;
      }
      setUser(me);
      setAuth("signed-in");
      const saved = localStorage.getItem(STORAGE_KEY);
      if (!saved) return;
      api(`/api/v2/runs/${encodeURIComponent(saved)}`)
        .then(setRun)
        .catch((failure) => {
          if (failure.status === 401) endSession(SESSION_ENDED);
          else localStorage.removeItem(STORAGE_KEY);
        });
    };
    loadSession().catch((failure) => {
      setSignedOutNotice(failure.message);
      setAuth("signed-out");
    });
  }, []);

  /** Runs a request, keeping the busy flag and messages consistent. */
  const request = async (label, action) => {
    setBusy(true);
    setError("");
    setStatus(label);
    try {
      const view = await action();
      setRun(view);
      localStorage.setItem(STORAGE_KEY, view.run_id);
      setStatus(STATUS_LABELS[view.status] ?? "");
    } catch (failure) {
      if (failure.status === 401) {
        endSession(SESSION_ENDED);
        return;
      }
      setError(failure.message);
      setStatus("");
    } finally {
      setBusy(false);
    }
  };

  const signOut = async () => {
    try {
      await api("/auth/logout", {});
      endSession();
    } catch (failure) {
      setError(failure.message);
    }
  };

  const startRun = () =>
    request("Running research…", () =>
      api("/api/v2/runs", { profile }).then((created) =>
        api(`/api/v2/runs/${encodeURIComponent(created.run_id)}`),
      ),
    );

  const approve = () =>
    request("Recording approval…", () =>
      api(`/api/v2/runs/${encodeURIComponent(run.run_id)}/approve`, {
        proposal_id: run.proposal_id,
        approved: true,
      }),
    );

  const runError = run?.error;
  const canApprove =
    run?.status === "awaiting_approval" && Boolean(run?.proposal_id);
  const showReport = tab === "report" && Boolean(run?.report);

  return (
    <>
      <a className="skip-link" href="#main-content">
        Skip to content
      </a>
      <header className="global-header">
        <div className="header-inner">
          <span className="brand">Agent of Odds</span>
          <div className="header-side">
            <span className="mode-label">Synthetic paper portfolio</span>
            {auth === "signed-in" && user ? (
              <>
                <span className="header-user">{user.name || user.email}</span>
                <button
                  type="button"
                  className="header-button"
                  onClick={signOut}
                >
                  Sign out
                </button>
              </>
            ) : null}
          </div>
        </div>
      </header>
      <main id="main-content" tabIndex={-1}>
        {auth === "loading" ? (
          <p className="status" role="status">
            Checking sign-in…
          </p>
        ) : null}
        {auth === "signed-out" ? (
          <SignIn loginConfigured={loginConfigured} notice={signedOutNotice} />
        ) : null}
        {auth === "signed-in" ? (
          <>
            <section className="intro">
              <h1>Research and paper portfolio</h1>
              <p className="sub">
                Cited company research, a constrained minimum-variance
                allocation and an approved synthetic paper book. No real orders
                are placed.
              </p>
            </section>
            <div className="layout">
              <ProfileForm
                profile={profile}
                onProfile={setProfile}
                onRun={startRun}
                busy={busy}
              />
              <div className="results">
                <p className="status" role="status" aria-live="polite">
                  {status}
                </p>
                {error ? (
                  <div className="notice" role="alert">
                    {error}
                  </div>
                ) : null}
                {run ? (
                  <>
                    <p className="muted">
                      Run {run.run_id} · profile {run.profile} ·{" "}
                      {STATUS_LABELS[run.status] ?? readable(run.status)}
                    </p>
                    {run.data_label ? (
                      <p className="data-label">Data: {run.data_label}</p>
                    ) : null}
                    <div className="tabs" role="tablist" aria-label="Run views">
                      <button
                        type="button"
                        role="tab"
                        className="tab"
                        aria-selected={!showReport}
                        onClick={() => setTab("run")}
                      >
                        Run
                      </button>
                      <button
                        type="button"
                        role="tab"
                        className="tab"
                        aria-selected={showReport}
                        disabled={!run.report}
                        onClick={() => setTab("report")}
                      >
                        Report
                      </button>
                    </div>
                    {runError ? (
                      <div className="notice" role="alert">
                        {runError.message || readable(runError.status)}
                      </div>
                    ) : null}
                    {showReport ? (
                      <ReportView report={run.report} sources={run.sources} />
                    ) : (
                      <>
                        <section aria-labelledby="research-title">
                          <h2 id="research-title">Research</h2>
                          <ResearchCards
                            cards={run.cards}
                            sources={run.sources}
                          />
                        </section>
                        <Eligibility eligibility={run.eligibility} />
                        <Allocation
                          allocation={run.allocation}
                          rationale={run.rationale}
                        />
                        <Rationale
                          rationale={run.rationale}
                          critic={run.critic}
                        />
                        {canApprove ? (
                          <section
                            className="panel approval"
                            aria-labelledby="approve-title"
                          >
                            <h2 id="approve-title">Approval</h2>
                            <p>
                              Approving records this synthetic allocation in the
                              paper book. Nothing is sent to a broker.
                            </p>
                            <button
                              type="button"
                              className="primary"
                              onClick={approve}
                              disabled={busy}
                            >
                              Approve paper portfolio
                            </button>
                          </section>
                        ) : null}
                        <Book book={run.report?.book ?? null} />
                      </>
                    )}
                  </>
                ) : (
                  <p className="muted">
                    Choose a profile and run research to see cited findings and
                    a proposed allocation.
                  </p>
                )}
              </div>
            </div>
          </>
        ) : null}
      </main>
    </>
  );
}

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
