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

/** Calls the v2 API. Non-2xx responses throw with the server's error message. */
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
    throw new Error(
      value?.error?.message || `Request failed (HTTP ${response.status})`,
    );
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

function Badge({ tone, children }) {
  return <span className={`badge badge-${tone}`}>{children}</span>;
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

function ResearchCards({ cards }) {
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
              {card?.stance ? (
                <Badge tone={String(card.stance).toLowerCase()}>
                  {card.stance}
                </Badge>
              ) : null}
            </header>
            <p className="muted">
              Confidence: {readable(card?.confidence) || "—"}
              {insufficient ? " · insufficient evidence" : ""}
            </p>
            {findings.length > 0 ? (
              <ul className="findings">
                {findings.map((finding, index) => (
                  <li key={index}>
                    <span className="skill">{readable(finding?.skill)}</span>
                    <span>{finding?.text ?? ""}</span>
                    {(finding?.citations ?? []).length > 0 ? (
                      <span className="citations">
                        Cited: {finding.citations.join(", ")}
                      </span>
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
              return (
                <tr key={symbol}>
                  <th scope="row">{symbol}</th>
                  <td>{percent(weight)}</td>
                  <td>{money(allocation.amounts?.[symbol])}</td>
                  <td>{holding?.recommendation ?? "—"}</td>
                  <td>{holding?.reason ?? "—"}</td>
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

function App() {
  const [profile, setProfile] = useState("moderate");
  const [run, setRun] = useState(null);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (!saved) return;
    api(`/api/v2/runs/${encodeURIComponent(saved)}`)
      .then(setRun)
      .catch(() => localStorage.removeItem(STORAGE_KEY));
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
      setError(failure.message);
      setStatus("");
    } finally {
      setBusy(false);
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

  return (
    <>
      <a className="skip-link" href="#main-content">
        Skip to content
      </a>
      <header className="global-header">
        <div className="header-inner">
          <span className="brand">Agent of Odds</span>
          <span className="mode-label">Synthetic paper portfolio</span>
        </div>
      </header>
      <main id="main-content" tabIndex={-1}>
        <section className="intro">
          <h1>Research and paper portfolio</h1>
          <p className="sub">
            Cited company research, a constrained minimum-variance allocation
            and an approved synthetic paper book. No real orders are placed.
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
                {runError ? (
                  <div className="notice" role="alert">
                    {runError.message || readable(runError.status)}
                  </div>
                ) : null}
                <section aria-labelledby="research-title">
                  <h2 id="research-title">Research</h2>
                  <ResearchCards cards={run.cards} />
                </section>
                <Eligibility eligibility={run.eligibility} />
                <Allocation
                  allocation={run.allocation}
                  rationale={run.rationale}
                />
                <Rationale rationale={run.rationale} critic={run.critic} />
                {canApprove ? (
                  <section
                    className="panel approval"
                    aria-labelledby="approve-title"
                  >
                    <h2 id="approve-title">Approval</h2>
                    <p>
                      Approving records this synthetic allocation in the paper
                      book. Nothing is sent to a broker.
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
            ) : (
              <p className="muted">
                Choose a profile and run research to see cited findings and a
                proposed allocation.
              </p>
            )}
          </div>
        </div>
      </main>
    </>
  );
}

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
