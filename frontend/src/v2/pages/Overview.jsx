import { useId, useState } from "react";
import ArchitectureDiagram from "../components/ArchitectureDiagram.jsx";
import {
  CHECK_LABELS,
  PROFILES,
  STANCE_TEXT,
  companyName,
  exclusionLine,
  heldRows,
  money,
  percent,
  readable,
} from "../format.js";
import {
  AllocationBar,
  Button,
  CheckResult,
  Notice,
  PageHeader,
  Stat,
  StatRow,
  Tile,
} from "../ui.jsx";
import "../styles/overview.css";

const HEADLINES = {
  awaiting_approval: "Your portfolio is ready for review",
  completed: "Your paper portfolio is open",
  not_approved: "You declined this portfolio",
  rejected: "The Critic rejected this portfolio",
  failed: "This run did not finish",
};

const VERDICT_TEXT = {
  APPROVE: "Approved",
  REVISE: "Revision asked",
  REJECT: "Rejected",
};

const STEP_NAMES = [
  "Research",
  "Allocation",
  "Critic",
  "Your approval",
  "Paper book",
];

const STEP_STATE_TEXT = {
  done: "Done",
  waiting: "Waiting",
  current: "Now",
  failed: "Failed",
  skipped: "Skipped",
};

const STANCE_ORDER = ["buy", "hold", "avoid"];

/** Which pipeline step is done, current, failed or skipped, from run.status and the fields the run has. */
function pipelineStates(run) {
  const finished = [
    Object.keys(run.cards ?? {}).length > 0 || Boolean(run.eligibility),
    Boolean(run.allocation),
    Boolean(run.critic),
    run.status === "completed",
    Boolean(run.report?.book) || run.status === "completed",
  ];
  const states = finished.map((ok) => (ok ? "done" : "waiting"));
  const open = finished.indexOf(false);
  if (run.status === "completed") return finished.map(() => "done");
  if (run.status === "awaiting_approval") {
    states[3] = "current";
  } else if (run.status === "not_approved") {
    states.fill("skipped", 3);
  } else if (run.status === "rejected") {
    states[2] = "failed";
    states.fill("skipped", 3);
  } else if (run.status === "failed") {
    if (open === -1) states[4] = "failed";
    else {
      states[open] = "failed";
      states.fill("skipped", open + 1);
    }
  } else if (open === -1) {
    return finished.map(() => "done");
  } else {
    states[open] = "current";
  }
  return states;
}

function errorText(error) {
  if (!error) return "";
  if (typeof error === "string") return error;
  return error.message || readable(error.status);
}

/** Profile chooser: a radio group of the three profiles, then the Run research button. */
function StartChooser({ busy, onStart, compact = false }) {
  const [profile, setProfile] = useState("moderate");
  const groupName = useId();
  return (
    <form
      className={`ov-chooser${compact ? " is-compact" : ""}`}
      onSubmit={(event) => {
        event.preventDefault();
        onStart(profile);
      }}
    >
      <fieldset className="ov-profiles" disabled={busy}>
        <legend className="ov-legend">Risk profile</legend>
        <div className="ov-options">
          {PROFILES.map((option) => {
            const selected = profile === option.id;
            return (
              <label
                key={option.id}
                className={`ov-option${selected ? " is-selected" : ""}`}
              >
                <input
                  type="radio"
                  name={groupName}
                  value={option.id}
                  checked={selected}
                  onChange={() => setProfile(option.id)}
                />
                <span className="ov-option-name">{option.name}</span>
                <span className="ov-option-blurb">{option.blurb}</span>
                <span className="ov-option-limits">{option.limits}</span>
              </label>
            );
          })}
        </div>
      </fieldset>
      <div className="ov-chooser-actions">
        <Button kind="primary" type="submit" disabled={busy}>
          {busy ? "Researching…" : "Run research"}
        </Button>
        {busy ? (
          <p className="ov-busy" role="status">
            This can take a few minutes with live data.
          </p>
        ) : null}
      </div>
    </form>
  );
}

function NoRun({ busy, error, onStart }) {
  return (
    <>
      <Tile tone="white" id="start" narrow>
        <PageHeader
          title="Start a research run"
          lead="Choose a risk profile. The agents research all 20 companies, build a portfolio and stop for your approval."
        />
        {error ? <Notice tone="error">{errorText(error)}</Notice> : null}
        <StartChooser busy={busy} onStart={onStart} />
      </Tile>
      <Tile tone="parchment">
        <ArchitectureDiagram compact />
      </Tile>
    </>
  );
}

function RunOverview({ run, busy, error, onStart, onDecide }) {
  const allocation = run.allocation ?? null;
  const critic = run.critic ?? null;
  const profileName =
    PROFILES.find((option) => option.id === run.profile)?.name ??
    readable(run.profile);
  const headline = HEADLINES[run.status] ?? "Research in progress";
  const lead = [
    run.profile ? `${profileName} profile.` : null,
    run.data_label ? `${run.data_label}.` : null,
  ]
    .filter(Boolean)
    .join(" ");

  const states = pipelineStates(run);
  const rows = heldRows(run);
  const holdingCount = rows.filter((row) => row.held).length;
  const cashAmount = run.report?.cash?.amount ?? allocation?.cash_amount;

  const cards = Object.values(run.cards ?? {});
  const stanceCounts = {};
  for (const card of cards) {
    const stance = String(card?.stance ?? "").toLowerCase();
    if (stance) stanceCounts[stance] = (stanceCounts[stance] ?? 0) + 1;
  }
  const stanceLine = STANCE_ORDER.filter((stance) => stanceCounts[stance])
    .map((stance) => `${stanceCounts[stance]} ${STANCE_TEXT[stance]}`)
    .join(", ");
  const excluded = Object.entries(run.eligibility?.excluded ?? {}).map(
    ([symbol, reasons]) => ({
      key: symbol,
      text: exclusionLine(symbol, companyName(run, symbol), reasons),
    }),
  );

  // Tiles alternate white and parchment; the dark approval tile sits outside the alternation.
  let nextTone = "white";
  const takeTone = () => {
    const tone = nextTone;
    nextTone = nextTone === "white" ? "parchment" : "white";
    return tone;
  };
  const headlineTone = takeTone();
  const statsTone = allocation ? takeTone() : null;
  const checksTone = takeTone();
  const startTone = takeTone();

  return (
    <>
      <Tile tone={headlineTone} narrow>
        <PageHeader title={headline} lead={lead || undefined} />
        {run.error ? (
          <Notice tone="error">{errorText(run.error)}</Notice>
        ) : null}
        {error ? <Notice tone="error">{errorText(error)}</Notice> : null}
        <ol className="ov-progress" aria-label="Run progress">
          {STEP_NAMES.map((name, index) => {
            const state = states[index];
            return (
              <li
                key={name}
                className={`ov-step step-${state}`}
                aria-current={state === "current" ? "step" : undefined}
              >
                <span className="ov-step-num">{index + 1}</span>
                <span className="ov-step-name">{name}</span>
                <span className="ov-step-state">{STEP_STATE_TEXT[state]}</span>
              </li>
            );
          })}
        </ol>
      </Tile>

      {run.status === "awaiting_approval" ? (
        <Tile tone="dark" narrow>
          <h2 className="ov-dark-title">Approve the paper portfolio?</h2>
          <p className="ov-dark-text">
            Approving opens a paper book at the first market close after 31 Dec
            2025. Nothing is traded for real.
          </p>
          <div className="ov-actions">
            <Button
              kind="primary"
              onClick={() => onDecide(true)}
              disabled={busy || !run.proposal_id}
            >
              Approve and open paper book
            </Button>
            <Button
              kind="secondary"
              onClick={() => onDecide(false)}
              disabled={busy || !run.proposal_id}
            >
              Decline
            </Button>
          </div>
        </Tile>
      ) : null}

      {allocation ? (
        <Tile tone={statsTone}>
          <StatRow>
            <Stat label="Capital" value={money(allocation.capital)} numeric />
            <Stat label="Holdings" value={String(holdingCount)} numeric />
            <Stat
              label="Cash"
              value={percent(allocation.cash_weight)}
              numeric
            />
            <Stat
              label="Expected yearly volatility"
              value={percent(allocation.volatility)}
              numeric
            />
            <Stat
              label="Critic verdict"
              value={VERDICT_TEXT[critic?.decision] ?? "Not reviewed yet"}
            />
          </StatRow>
          <div className="ov-block">
            <AllocationBar
              rows={rows}
              cashWeight={allocation.cash_weight}
              cashAmount={cashAmount}
              tone="light"
            />
          </div>
          <div className="ov-actions">
            <Button kind="link" href="#/portfolio">
              See the full portfolio
            </Button>
          </div>
        </Tile>
      ) : null}

      <Tile tone={checksTone}>
        <div className="ov-two-col">
          <section aria-labelledby="ov-checks-heading">
            <h2 id="ov-checks-heading" className="section-title">
              Critic checklist
            </h2>
            {critic?.checks?.length ? (
              <ul className="ov-list">
                {critic.checks.map((check) => (
                  <li key={check.name}>
                    <span>
                      {CHECK_LABELS[check.name] ?? readable(check.name)}
                    </span>
                    <CheckResult result={check.result} />
                  </li>
                ))}
              </ul>
            ) : (
              <p className="lead">
                The Critic has not reviewed this portfolio yet.
              </p>
            )}
            {run.report ? (
              <div className="ov-actions">
                <Button kind="link" href="#/report">
                  Read the report
                </Button>
              </div>
            ) : null}
          </section>
          <section aria-labelledby="ov-research-heading">
            <h2 id="ov-research-heading" className="section-title">
              Research
            </h2>
            {cards.length > 0 ? (
              <p className="ov-summary">
                {cards.length} companies researched
                {stanceLine ? `: ${stanceLine}` : ""}
              </p>
            ) : (
              <p className="lead">No company research yet.</p>
            )}
            {excluded.length > 0 ? (
              <>
                <p className="caption">Excluded before allocation</p>
                <ul className="ov-list">
                  {excluded.map((item) => (
                    <li key={item.key}>
                      <span>{item.text}</span>
                    </li>
                  ))}
                </ul>
              </>
            ) : null}
            <div className="ov-actions">
              <Button kind="link" href="#/research">
                Browse the research
              </Button>
            </div>
          </section>
        </div>
      </Tile>

      <Tile tone={startTone} id="start">
        <h2 className="section-title">Start another run</h2>
        <StartChooser busy={busy} onStart={onStart} compact />
      </Tile>
    </>
  );
}

/** Overview: start a run when there is none, otherwise show the run's status, approval and results. */
export default function Overview({ run, busy, error, onStart, onDecide }) {
  if (!run) {
    return <NoRun busy={busy} error={error} onStart={onStart} />;
  }
  return (
    <RunOverview
      run={run}
      busy={busy}
      error={error}
      onStart={onStart}
      onDecide={onDecide}
    />
  );
}
