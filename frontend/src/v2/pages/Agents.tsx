import {
  useEffect,
  useRef,
  useState,
  type Dispatch,
  type KeyboardEvent,
  type ReactNode,
  type SetStateAction,
} from "react";
import {
  ApiError,
  decideRun,
  getEstimate,
  getRun,
  getRunUsage,
  getUniverse,
} from "../api";
import type { PageCommonProps } from "../appTypes";
import type {
  CompanyState,
  EstimateResponse,
  Figures,
  RunListItem,
  RunStatus,
  RunUsageResponse,
  UniverseResponse,
  Card,
  RunView as RunData,
} from "../types";
import {
  AREAS,
  CHECK_TEXT,
  PROFILES,
  STATUS_TEXT,
  checkText,
  companyName,
  countText,
  dateLabel,
  direction,
  elapsedText,
  exclusionText,
  istStampText,
  money,
  percent,
  readable,
  signedPercent,
  usdText,
  type Amount,
  type Tone,
} from "../format";
import {
  Button,
  CheckResult,
  EmptyState,
  Icon,
  Judgement,
  Notice,
  PageHeader,
  Rating,
  Region,
  StatusText,
  WeightBar,
} from "../ui";
import "../styles/agents.css";

/** Run state held by the board: the loaded run, or the failure that kept it from loading. */
interface RunState {
  run: RunData | null;
  error: unknown;
}

/** One row of the critic checklist: a model check with its result, or an unreviewed item when result is null. */
interface CheckRow {
  name: string;
  result: string | null;
  note?: string;
}

const POLL_MS = 1000;
const TICK_MS = 1000;
const LIVE_STATES: CompanyState[] = ["working", "done", "failed"];
const VERDICT_WORDS: Record<string, string> = {
  APPROVE: "approved",
  REVISE: "asked for one revision",
  REJECT: "rejected",
};
const STATUS_TONE: Record<string, Tone> = {
  completed: "good",
  awaiting_approval: "warn",
  running: "warn",
  failed: "bad",
  rejected: "bad",
};
const HEADLINES: Partial<Record<RunStatus, string>> = {
  awaiting_approval: "Your portfolio is ready",
  completed: "Your paper portfolio is open",
  rejected: "The Critic rejected this portfolio",
  not_approved: "You declined this portfolio",
  failed: "This run did not finish",
};

// Estimates by company count, shared by every board so the same count is fetched once.
const estimateCache = new Map<number, EstimateResponse>();

/** The message of a failure: an error's or a run's {status, message}; otherwise its status word. */
function errorText(error: unknown): string {
  if (!error) return "";
  if (typeof error === "string") return error;
  if (typeof error !== "object") return "";
  if ("message" in error && typeof error.message === "string" && error.message)
    return error.message;
  const status =
    "status" in error && error.status !== null && error.status !== undefined
      ? String(error.status)
      : "";
  return readable(status);
}

/** An estimate amount: cents when at least a cent, otherwise the small-amount format. */
function estimateAmount(value: Amount): string {
  const number = Number(value);
  if (!Number.isFinite(number) || number < 0.01) return usdText(value);
  return money(Math.round(number * 100) / 100);
}

/** The first sentence of a finding, for the evidence panel. Numbers such as "$1.5bn" do not end a sentence. */
function firstSentence(text: string | null | undefined): string {
  const clean = String(text ?? "").trim();
  const match = clean.match(/^.*?[.!?](?=\s|$)/);
  return match ? match[0] : clean;
}

function profileName(id: string): string {
  return PROFILES.find((option) => option.id === id)?.name ?? readable(id);
}

/** Company rows in order: progress order, then the run's symbols, then the cards. */
function boardSymbols(run: RunData): string[] {
  const fromProgress = run.progress?.companies
    ? Object.keys(run.progress.companies)
    : [];
  if (fromProgress.length) return fromProgress;
  if (run.symbols?.length) return run.symbols;
  return Object.keys(run.cards ?? {});
}

/**
 * The row to show when the user has not picked one. A live run follows the most recently finished company
 * (from the events). A finished run shows the first row that has a card, so the evidence is not the bottom row.
 */
function defaultSymbol(run: RunData, symbols: string[]): string | null {
  const firstRated = symbols.find((symbol) => run.cards?.[symbol]);
  if (run.status !== "running") return firstRated ?? symbols[0] ?? null;
  const events = run.progress?.events ?? [];
  for (let index = events.length - 1; index >= 0; index -= 1) {
    const symbol = events[index]?.symbol;
    if (symbol && run.cards?.[symbol]) return symbol;
  }
  const rated = symbols.filter((symbol) => run.cards?.[symbol]);
  const lastRated = rated[rated.length - 1];
  return lastRated ?? symbols[0] ?? null;
}

function headlineFor(run: RunData, total: number): string {
  if (run.status === "running") {
    const phase = run.progress?.phase;
    if (phase === "research") return `Researching ${total} companies`;
    if (phase === "allocation") return "Splitting the money";
    if (phase === "critic") return "Checking the work";
    return "Starting the run";
  }
  return HEADLINES[run.status] ?? "Research in progress";
}

/** Load the run, poll it every second while it runs and the tab is visible, and fetch again when the tab returns. */
function useRunState(
  runId: string,
  onSignedOut: (() => void) | undefined,
): [RunState, Dispatch<SetStateAction<RunState>>] {
  const [state, setState] = useState<RunState>({ run: null, error: null });
  const signedOutRef = useRef(onSignedOut);

  useEffect(() => {
    signedOutRef.current = onSignedOut;
  }, [onSignedOut]);

  useEffect(() => {
    let active = true;
    let timer: number | undefined = undefined;
    const visible = () => document.visibilityState === "visible";
    const load = () => {
      getRun(runId)
        .then((run) => {
          if (!active) return;
          setState({ run, error: null });
          clearTimeout(timer);
          timer = undefined;
          if (run.status === "running" && visible()) {
            timer = setTimeout(poll, POLL_MS);
          }
        })
        .catch((failure) => {
          if (!active) return;
          if (failure instanceof ApiError && failure.status === 401) {
            signedOutRef.current?.();
            return;
          }
          setState((previous) => ({ run: previous.run, error: failure }));
        });
    };
    const poll = () => {
      if (visible()) load();
    };
    const onVisibility = () => {
      if (visible()) {
        clearTimeout(timer);
        load();
      }
    };
    load();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      active = false;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [runId]);

  return [state, setState];
}

/** Re-renders once a second while active, so the elapsed time moves. */
function useTicker(active: boolean): void {
  const [, setTick] = useState(0);
  useEffect(() => {
    if (!active) return undefined;
    const timer = setInterval(() => setTick((count) => count + 1), TICK_MS);
    return () => clearInterval(timer);
  }, [active]);
}

/** The configured fill date (the day purchases use), from the public universe. Cached; null until it loads. */
let fillDateCache: string | null = null;
function useFillDate(): string | null {
  const [fillDate, setFillDate] = useState<string | null>(fillDateCache);
  useEffect(() => {
    if (fillDateCache !== null) return undefined;
    let active = true;
    getUniverse()
      .then((data: UniverseResponse) => {
        fillDateCache = data.fill_date;
        if (active) setFillDate(data.fill_date);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, []);
  return fillDate;
}

/** The estimate for a company count, cached. Null until it arrives. */
function useRunEstimate(
  count: number | null,
  onSignedOut: (() => void) | undefined,
): EstimateResponse | null {
  const [view, setView] = useState<{
    count: number | null;
    data: EstimateResponse | null;
  }>({
    count: null,
    data: null,
  });
  const signedOutRef = useRef(onSignedOut);

  useEffect(() => {
    signedOutRef.current = onSignedOut;
  }, [onSignedOut]);

  useEffect(() => {
    if (!count) return undefined;
    const cached = estimateCache.get(count);
    if (cached) {
      setView({ count, data: cached });
      return undefined;
    }
    let active = true;
    getEstimate(count)
      .then((data) => {
        if (!active) return;
        estimateCache.set(count, data);
        setView({ count, data });
      })
      .catch((failure) => {
        if (!active) return;
        if (failure instanceof ApiError && failure.status === 401) {
          signedOutRef.current?.();
        }
      });
    return () => {
      active = false;
    };
  }, [count]);

  return count && view.count === count ? view.data : null;
}

/** Recorded cost of the run. Fetched once the run is not running, and again when its status changes. */
function useRunCost(
  runId: string,
  status: RunStatus | null,
  onSignedOut: (() => void) | undefined,
): RunUsageResponse | null {
  const [view, setView] = useState<{
    key: string | null;
    data: RunUsageResponse | null;
  }>({
    key: null,
    data: null,
  });
  const signedOutRef = useRef(onSignedOut);

  useEffect(() => {
    signedOutRef.current = onSignedOut;
  }, [onSignedOut]);

  const key = status && status !== "running" ? `${runId}|${status}` : null;

  useEffect(() => {
    if (!key) return undefined;
    let active = true;
    getRunUsage(runId)
      .then((data) => {
        if (active) setView({ key, data });
      })
      .catch((failure) => {
        if (!active) return;
        if (failure instanceof ApiError && failure.status === 401) {
          signedOutRef.current?.();
          return;
        }
        setView({ key, data: null });
      });
    return () => {
      active = false;
    };
  }, [key, runId]);

  return key && view.key === key ? view.data : null;
}

/** Past runs: the user's runs, newest first, each with an Open button. */
interface PastRunsProps {
  runs: RunListItem[] | null;
  currentId: string | null;
  navigate: (path: string) => void;
}

function PastRuns({ runs, currentId, navigate }: PastRunsProps) {
  return (
    <Region
      title="Past runs"
      labelledBy="board-past-title"
      className="board-past"
    >
      {runs === null ? (
        <p className="board-muted" role="status">
          Loading…
        </p>
      ) : runs.length === 0 ? (
        <p className="board-muted">No past runs yet.</p>
      ) : (
        <table className="board-table">
          <thead>
            <tr>
              <th scope="col">Started</th>
              <th scope="col">Profile</th>
              <th scope="col">Status</th>
              <th scope="col">
                <span className="sr-only">Open</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {runs.map((item) => {
              const current = item.run_id === currentId;
              return (
                <tr
                  key={item.run_id}
                  className={current ? "is-current" : undefined}
                  aria-current={current ? "true" : undefined}
                >
                  <td>
                    <span>{istStampText(item.created_at)}</span>
                  </td>
                  <td>{profileName(item.profile)}</td>
                  <td>
                    <StatusText tone={STATUS_TONE[item.status] ?? "neutral"}>
                      {STATUS_TEXT[item.status] ??
                        (item.status === "running"
                          ? "Running"
                          : readable(item.status))}
                    </StatusText>
                  </td>
                  <td className="board-open">
                    {current ? (
                      <span className="board-muted">Showing</span>
                    ) : null}
                    <Button
                      kind="secondary"
                      onClick={() => navigate(`/agents/${item.run_id}`)}
                    >
                      Open
                    </Button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </Region>
  );
}

/** Evidence for the selected company: rating, the four areas, and a link to its company page. */
interface EvidenceProps {
  run: RunData;
  symbol: string | null;
  navigate: (path: string) => void;
}

function Evidence({ run, symbol, navigate }: EvidenceProps) {
  const card: Card | null =
    symbol !== null ? (run.cards[symbol] ?? null) : null;
  if (!card || symbol === null) {
    return (
      <p className="board-muted">
        Pick a company once it is rated to read the evidence.
      </p>
    );
  }
  const areas = card.areas ?? null;
  return (
    <>
      <div className="board-ev-head">
        <h2>{companyName(run, symbol)}</h2>
        <Rating
          stance={card.stance}
          confidence={card.confidence}
          showConfidence
        />
        <span className="board-spacer" />
        <Button
          kind="link"
          href={`/company/${symbol}`}
          onClick={(event) => {
            event.preventDefault();
            navigate(`/company/${symbol}`);
          }}
        >
          Open company page
        </Button>
      </div>
      <dl className="board-ev-list">
        {AREAS.map((area) => {
          const own = areas?.[area.key];
          const finding =
            own?.why ||
            card.findings?.find((item) => item.skill === area.key)?.text;
          return (
            <div className="board-ev-row" key={area.key}>
              <dt>{area.label}</dt>
              <dd>
                {areas ? <Judgement value={own?.judgement} /> : null}
                <p>
                  {finding ? firstSentence(finding) : "No data for this area."}
                </p>
              </dd>
            </div>
          );
        })}
      </dl>
    </>
  );
}

/** The Critic's checks, with its verdict once it has reviewed the portfolio. */
interface CriticPanelProps {
  run: RunData;
}

function CriticPanel({ run }: CriticPanelProps) {
  const critic = run.critic ?? null;
  const checking = run.status === "running" && run.progress?.phase === "critic";
  const word = critic ? "done" : checking ? "checking" : "waiting";
  const rows: CheckRow[] =
    critic?.checks ??
    Object.keys(CHECK_TEXT).map((name) => ({ name, result: null }));
  return (
    <aside className="board-critic" aria-label="Critic">
      <div className="board-crit-head">
        <Icon name="eye" />
        <h2>Critic</h2>
        <span className="board-muted">{word}</span>
      </div>
      <ul className="board-checks">
        {rows.map((check) => (
          <li key={check.name} className="board-check">
            <span className="board-check-name">{checkText(check.name)}</span>
            {check.result ? (
              <CheckResult result={check.result} />
            ) : (
              <span className="board-off" aria-hidden="true">
                ·
              </span>
            )}
            {check.result && check.result !== "pass" && check.note ? (
              <span className="board-note">{check.note}</span>
            ) : null}
          </li>
        ))}
      </ul>
      {critic?.decision === "REVISE" ? (
        <div className="board-verdict">
          <p>The Critic asked for one revision.</p>
          {critic.feedback ? <p>{critic.feedback}</p> : null}
        </div>
      ) : null}
      {critic?.decision === "REJECT" ? (
        <div className="board-verdict">
          <p>The Critic rejected this portfolio.</p>
          {critic.feedback ? <p>{critic.feedback}</p> : null}
        </div>
      ) : null}
    </aside>
  );
}

/** One run on the board: header, approval, the research board, the Critic, evidence and past runs. */
interface RunViewProps {
  run: RunData;
  setRunState: Dispatch<SetStateAction<RunState>>;
  runId: string;
  runs: RunListItem[] | null;
  navigate: (path: string) => void;
  onSignedOut: (() => void) | undefined;
  refreshRuns: (() => Promise<void>) | undefined;
}

function RunView({
  run,
  setRunState,
  runId,
  runs,
  navigate,
  onSignedOut,
  refreshRuns,
}: RunViewProps) {
  const status = run.status;
  const running = status === "running";
  const progress = run.progress ?? null;
  const states = progress?.companies ?? {};
  const symbols = boardSymbols(run);
  const total = symbols.length;

  useTicker(running);
  const estimate = useRunEstimate(total || null, onSignedOut);
  const universeFillDate = useFillDate();
  const cost = useRunCost(runId, status, onSignedOut);

  const [picked, setPicked] = useState<string | null>(null);
  const [outcome, setOutcome] = useState<"approved" | "declined" | null>(null);
  const [sending, setSending] = useState(false);
  const [decideError, setDecideError] = useState<string | null>(null);
  // Cell keys already shown for this run. Null until the first load, so that load does not flash.
  const seen = useRef<Set<string> | null>(null);

  const selected =
    picked && symbols.includes(picked) ? picked : defaultSymbol(run, symbols);

  // Keys of the cells that have content in this render; the effect below records them as shown.
  const filled: string[] = [];
  const freshNow = (key: string): boolean =>
    seen.current !== null && !seen.current.has(key);
  const cell = (key: string, content: ReactNode, className = ""): ReactNode => {
    if (content === null || content === undefined) {
      return (
        <td
          className={`board-cell board-off ${className}`.trim()}
          title="Not yet"
        >
          ·
        </td>
      );
    }
    filled.push(key);
    const flash = freshNow(key) ? " board-fresh" : "";
    return (
      <td className={`board-cell ${className}${flash}`.trim()}>{content}</td>
    );
  };

  const figureCell = (
    symbol: string,
    name: string,
    field: keyof Figures,
    figures: Partial<Figures>,
    shown: boolean,
  ): ReactNode => {
    if (!shown) return cell(`${symbol}:${name}`, null, "board-num");
    const value = figures[field];
    const content =
      value === null || value === undefined ? (
        <span>—</span>
      ) : (
        <span className={`board-${direction(value)}`}>
          {signedPercent(value, 1)}
        </span>
      );
    return cell(`${symbol}:${name}`, content, "board-num");
  };

  const rowFor = (symbol: string): ReactNode => {
    const card = run.cards?.[symbol] ?? null;
    const figures = run.figures?.[symbol] ?? null;
    const state = states[symbol] ?? null;
    // A finished run has no progress states: its figures show as soon as they exist.
    const shown =
      Boolean(figures) && (state === null || LIVE_STATES.includes(state));

    let news: string | null = null;
    if (shown) {
      news =
        figures?.news_count === null || figures?.news_count === undefined
          ? "—"
          : `${countText(figures.news_count)} read`;
    }

    let rating: ReactNode = null;
    if (card) rating = <Rating stance={card.stance} />;
    else if (state === "working")
      rating = <span className="board-act">Reading</span>;
    else if (state === "failed")
      rating = <StatusText tone="bad">Failed</StatusText>;

    let share: ReactNode = null;
    const weight = Number(run.allocation?.weights?.[symbol]);
    const reasons = run.eligibility?.excluded?.[symbol];
    if (run.allocation) {
      if (weight > 0) {
        share = (
          <span className="board-share">
            <WeightBar fraction={weight} />
            <span className="board-pct">{percent(weight, 1)}</span>
          </span>
        );
      } else if (reasons) {
        const reasonText =
          (Array.isArray(reasons) ? reasons : [])
            .map((code) => exclusionText(code))
            .join(", ") || "no reason given";
        share = (
          <span className="board-excluded">
            <span>Not included</span>
            <span className="board-reason">{reasonText}</span>
          </span>
        );
      } else {
        share = <span className="board-muted">Not held</span>;
      }
    }

    const name = companyName(run, symbol);
    const selectRow = (): void => setPicked(symbol);
    return (
      <tr
        key={symbol}
        role="row"
        className={`board-row${selected === symbol ? " is-selected" : ""}`}
        aria-selected={selected === symbol}
        tabIndex={0}
        onClick={selectRow}
        onKeyDown={(event: KeyboardEvent<HTMLTableRowElement>) => {
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            selectRow();
          }
        }}
      >
        <th scope="row" className="board-company">
          <span className="board-symbol">{symbol}</span>
          {name && name !== symbol ? (
            <span className="board-name"> {name}</span>
          ) : null}
        </th>
        {figureCell(symbol, "rev", "revenue_growth", figures ?? {}, shown)}
        {cell(`${symbol}:news`, news, "board-num")}
        {figureCell(symbol, "r12", "return_12m", figures ?? {}, shown)}
        {figureCell(
          symbol,
          "spy",
          "excess_return_vs_benchmark",
          figures ?? {},
          shown,
        )}
        {cell(`${symbol}:rating`, rating)}
        {cell(`${symbol}:share`, share, "board-share-cell")}
      </tr>
    );
  };

  const cashWeight = run.allocation?.cash_weight;
  const cashShare =
    run.allocation && cashWeight !== null && cashWeight !== undefined ? (
      <span className="board-share">
        <WeightBar fraction={cashWeight} muted />
        <span className="board-pct">{percent(cashWeight, 1)}</span>
      </span>
    ) : null;

  // Stage words for the table's group headers and the Critic.
  const phase = progress?.phase ?? null;
  const stageWord = (done: boolean, active: boolean): string =>
    done ? "done" : active ? "working" : running ? "waiting" : "not reached";
  const analystWord = stageWord(Boolean(run.allocation), phase === "research");
  const managerWord = stageWord(
    Boolean(run.allocation),
    phase === "allocation",
  );

  const doneCount = symbols.filter(
    (symbol) => states[symbol] === "done",
  ).length;
  const workingCount = symbols.filter(
    (symbol) => states[symbol] === "working",
  ).length;
  const profile = profileName(run.profile);
  const meta = [
    `${profile} profile, ${total} ${total === 1 ? "company" : "companies"}`,
    running && phase === "research"
      ? `${doneCount} done, ${workingCount} in progress`
      : null,
  ]
    .filter(Boolean)
    .join(" · ");

  // A run that has stopped without a finish time (awaiting approval) ends at its last progress event.
  const events = progress?.events ?? [];
  const lastEventAt = events[events.length - 1]?.at ?? null;
  const elapsedEnd = running
    ? undefined
    : (progress?.finished_at ?? lastEventAt);
  const elapsed =
    !progress || (!running && !elapsedEnd)
      ? "—"
      : elapsedText(progress.started_at, elapsedEnd);
  const calls = estimate?.calls ?? null;
  const callsDone = progress?.calls_done ?? 0;
  // A rejected answer is asked again, so the count can pass the estimate while the run is still working.
  const callsText = !running
    ? `${countText(cost ? cost.calls : callsDone)} AI calls`
    : calls !== null && callsDone <= calls
      ? `${countText(callsDone)} of about ${countText(calls)} AI calls`
      : `${countText(callsDone)} AI calls so far`;
  const estimatePart = estimate
    ? estimate.expected_usd === null || estimate.expected_usd === undefined
      ? "Estimated cost unknown"
      : `Estimated ${estimateAmount(estimate.expected_usd)}`
    : null;
  const actualPart =
    running || cost?.cost_usd === null || cost?.cost_usd === undefined
      ? "Actual cost not recorded yet"
      : `Actual ${usdText(cost.cost_usd)}`;
  // Finished runs with no progress record: the date and what the run cost, from the recorded calls only.
  const startedAt =
    progress?.started_at ??
    runs?.find((item) => item.run_id === run.run_id)?.created_at ??
    null;
  const recordedCalls = Number(cost?.calls) || 0;
  const recordedCostText =
    recordedCalls === 0
      ? null
      : cost?.cost_usd === null || cost?.cost_usd === undefined
        ? `This run's cost is unknown (${countText(recordedCalls)} AI ${recordedCalls === 1 ? "call" : "calls"})`
        : `This run cost ${usdText(cost.cost_usd)} (${countText(recordedCalls)} AI ${recordedCalls === 1 ? "call" : "calls"})`;

  const fillDate = run.report?.data_sources?.fill_date ?? universeFillDate;
  const holdingCount = Object.values(run.allocation?.weights ?? {}).filter(
    (weight) => Number(weight) > 0,
  ).length;
  const opensText = fillDate
    ? `The paper portfolio opens at the ${dateLabel(fillDate)} close.`
    : "The paper portfolio opens at the next market close.";

  // Approval: the decision is sent, and the run is replaced by the response.
  async function decide(approved: boolean): Promise<void> {
    const proposalId = run.proposal_id;
    if (proposalId === null) return;
    setSending(true);
    setDecideError(null);
    try {
      const next = await decideRun(run.run_id, proposalId, approved);
      setRunState({ run: next, error: null });
      setOutcome(approved ? "approved" : "declined");
      refreshRuns?.();
    } catch (failure: unknown) {
      if (failure instanceof ApiError && failure.status === 401) {
        onSignedOut?.();
        return;
      }
      setDecideError(
        `Your decision was not saved. ${errorText(failure).replace(/\.?$/, ".")} Refresh the page to see the current state.`,
      );
    } finally {
      setSending(false);
    }
  }

  // Record the cells that are now filled, so the next render does not flash them again.
  useEffect(() => {
    const set = seen.current ?? new Set();
    for (const key of filled) set.add(key);
    seen.current = set;
  });

  const verdict =
    VERDICT_WORDS[run.critic?.decision ?? ""] ?? "has reviewed it";

  return (
    <>
      <PageHeader
        title={headlineFor(run, total)}
        lead={meta}
        actions={
          progress ? (
            <div className="board-stats">
              <span>
                <span className="board-stat-label">Elapsed</span>{" "}
                <span className="board-stat-value">{elapsed}</span>
              </span>
              <span className="board-stat-value">{callsText}</span>
              {estimatePart ? (
                <span className="board-stat-muted">
                  Estimated cost: {estimatePart.replace(/^Estimated /, "")}
                </span>
              ) : null}
              <span className="board-stat-muted">
                {actualPart.includes("not recorded")
                  ? "Actual cost: not recorded yet"
                  : `Actual cost: ${actualPart.replace(/^Actual /, "")}`}
              </span>
            </div>
          ) : (
            <div className="board-stats">
              {startedAt ? (
                <span className="board-stat-muted">
                  Run from {dateLabel(startedAt)}
                </span>
              ) : null}
              {recordedCostText ? (
                <span className="board-stat-muted">{recordedCostText}</span>
              ) : null}
            </div>
          )
        }
      />

      {status === "failed" ? (
        <div className="board-banner">
          <Notice tone="error">
            {errorText(run.error) || "No reason was recorded for this run."}
          </Notice>
          <div className="board-banner-action">
            <Button kind="primary" href="/new">
              Start a new run
            </Button>
          </div>
        </div>
      ) : null}

      {status === "awaiting_approval" && !outcome ? (
        <section
          className="board-approve"
          aria-labelledby="board-approve-title"
        >
          <div className="board-approve-text">
            <h2 id="board-approve-title">Buy this practice portfolio?</h2>
            <p>
              {holdingCount} {holdingCount === 1 ? "company" : "companies"} with{" "}
              {percent(run.allocation?.cash_weight, 1)} in cash. The Critic{" "}
              {verdict}. No real money is used.
            </p>
            <p className="board-muted">{opensText}</p>
          </div>
          <span className="board-spacer" />
          <Button
            kind="secondary"
            disabled={sending || !run.proposal_id}
            onClick={() => decide(false)}
          >
            Decline
          </Button>
          <Button
            kind="primary"
            disabled={sending || !run.proposal_id}
            onClick={() => decide(true)}
          >
            Approve portfolio
          </Button>
        </section>
      ) : null}

      {outcome === "approved" ? (
        <section className="board-approve" role="status">
          <div className="board-approve-text">
            <h2>
              {fillDate
                ? `Approved. The paper portfolio opens at the ${dateLabel(fillDate)} close.`
                : "Approved. The paper portfolio opens at the next market close."}
            </h2>
          </div>
          <span className="board-spacer" />
          <Button kind="primary" href="/portfolio">
            Go to portfolio
          </Button>
        </section>
      ) : null}
      {outcome === "declined" ? (
        <section className="board-approve" role="status">
          <div className="board-approve-text">
            <h2>Declined. Nothing was bought.</h2>
          </div>
          <span className="board-spacer" />
          <Button kind="secondary" href="/">
            Back to home
          </Button>
        </section>
      ) : null}
      {decideError ? (
        <div className="board-banner">
          <Notice tone="error">{decideError}</Notice>
        </div>
      ) : null}

      <div className="board-stage">
        <div className="board-main">
          <div className="board-scroll">
            <table className="board" role="grid" aria-label="Research board">
              <colgroup>
                <col style={{ width: "22%" }} />
                <col style={{ width: "12%" }} />
                <col style={{ width: "10%" }} />
                <col style={{ width: "12%" }} />
                <col style={{ width: "11%" }} />
                <col style={{ width: "12%" }} />
                <col style={{ width: "21%" }} />
              </colgroup>
              <thead>
                <tr className="board-groups">
                  <th scope="colgroup" colSpan={6}>
                    <span className="board-group">
                      <Icon name="read" />
                      <span>Research Analyst</span>
                      <span className="board-muted">{analystWord}</span>
                    </span>
                  </th>
                  <th scope="colgroup" className="board-split">
                    <span className="board-group">
                      <Icon name="scale" />
                      <span>Portfolio Manager</span>
                      <span className="board-muted">{managerWord}</span>
                    </span>
                  </th>
                </tr>
                <tr>
                  <th scope="col">Company</th>
                  <th scope="col" className="board-num board-nowrap">
                    Revenue growth
                  </th>
                  <th scope="col" className="board-num">
                    News
                  </th>
                  <th scope="col" className="board-num">
                    12 months
                  </th>
                  <th scope="col" className="board-num">
                    vs SPY
                  </th>
                  <th scope="col">Rating</th>
                  <th scope="col" className="board-split">
                    Share of portfolio
                  </th>
                </tr>
              </thead>
              <tbody>
                {symbols.map(rowFor)}
                <tr className="board-row board-cash">
                  <th scope="row" className="board-company">
                    Cash
                  </th>
                  <td className="board-cell" />
                  <td className="board-cell" />
                  <td className="board-cell" />
                  <td className="board-cell" />
                  <td className="board-cell" />
                  {cell("cash:share", cashShare, "board-share-cell")}
                </tr>
              </tbody>
            </table>
          </div>
        </div>
        <CriticPanel run={run} />
      </div>

      <section className="board-evidence">
        <Evidence run={run} symbol={selected} navigate={navigate} />
      </section>

      <PastRuns runs={runs} currentId={runId} navigate={navigate} />
    </>
  );
}

/** Loads one run and renders it. Shows the loading or error state until the run arrives. */
interface RunBoardProps {
  runId: string;
  runs: RunListItem[] | null;
  navigate: (path: string) => void;
  onSignedOut: (() => void) | undefined;
  refreshRuns: (() => Promise<void>) | undefined;
}

function RunBoard({
  runId,
  runs,
  navigate,
  onSignedOut,
  refreshRuns,
}: RunBoardProps) {
  const [{ run, error }, setRunState] = useRunState(runId, onSignedOut);
  if (!run) {
    return (
      <>
        <PageHeader title="Research run" />
        {error ? (
          <Notice tone="error">
            Could not load this run. {errorText(error).replace(/\.?$/, ".")}{" "}
            Refresh the page to try again.
          </Notice>
        ) : (
          <p className="board-muted" role="status">
            Loading…
          </p>
        )}
        <PastRuns runs={runs} currentId={runId} navigate={navigate} />
      </>
    );
  }
  return (
    <RunView
      run={run}
      setRunState={setRunState}
      runId={runId}
      runs={runs}
      navigate={navigate}
      onSignedOut={onSignedOut}
      refreshRuns={refreshRuns}
    />
  );
}

/** Agents board: the run named by the route, or the newest run. */
export interface AgentsProps extends Pick<
  PageCommonProps,
  "runs" | "navigate" | "onSignedOut" | "refreshRuns"
> {
  runId?: string | null;
}

export default function Agents({
  runId = null,
  runs,
  navigate,
  onSignedOut,
  refreshRuns,
}: AgentsProps) {
  const activeId = runId ?? runs?.[0]?.run_id ?? null;
  if (!activeId) {
    if (runs === null || runs === undefined) {
      return (
        <>
          <PageHeader title="Agents" />
          <p className="board-muted" role="status">
            Loading…
          </p>
        </>
      );
    }
    return (
      <>
        <PageHeader
          title="Agents"
          lead="The research agents show each run here as it works."
        />
        <EmptyState
          title="No runs yet"
          body="Start a research run. The agents research the companies, the Critic checks the work, and you approve the paper portfolio before it opens."
          action={
            <Button kind="primary" href="/new">
              New research run
            </Button>
          }
        />
      </>
    );
  }
  return (
    <RunBoard
      key={activeId}
      runId={activeId}
      runs={runs}
      navigate={navigate}
      onSignedOut={onSignedOut}
      refreshRuns={refreshRuns}
    />
  );
}
