import { useEffect, useRef, useState, type ReactNode } from "react";
import { ApiError, getUsage } from "../api";
import {
  type Amount,
  type Tone,
  PROVIDER_TEXT,
  PURPOSE_TEXT,
  USAGE_RANGES,
  USAGE_STATUS,
  countText,
  dateLabel,
  istClockText,
  istDayText,
  istStampText,
  modelName,
  readable,
  usdText,
} from "../format";
import { Button, Notice, PageHeader, Region, StatusText } from "../ui";
import type { PageCommonProps } from "../appTypes";
import type {
  UsageAggregate,
  UsageCall,
  UsageDay,
  UsageModel,
  UsagePurposeRow,
  UsageRange,
  UsageResponse,
  UsageRun,
} from "../types";
import "../styles/usage.css";

/** The result of the last usage request for one range (see Usage). */
interface UsageView {
  range: UsageRange;
  data: UsageResponse | null;
  error: string | null;
  refreshFailed: boolean;
  updatedAt: Date | null;
}

/** The error message of a failed request, when it has one. */
function failureMessage(failure: unknown): string | null {
  return failure instanceof Error ? failure.message : null;
}

// Display only. Every figure comes from the API; the browser only formats it and scales bar heights.
const DEFAULT_RANGE = "30d";
const REFRESH_MS = 10 * 1000;
const EMPTY_TEXT =
  "No AI calls recorded yet. Calls appear here after you run research.";

const dayFormat = new Intl.DateTimeFormat("en-GB", {
  timeZone: "UTC",
  day: "numeric",
  month: "short",
});

/** "2026-12-13" as "13 Dec" for the chart axis; the day string is a plain date, so UTC is exact. */
function dayShort(day: string): string {
  const date = new Date(`${day}T00:00:00Z`);
  return Number.isNaN(date.getTime()) ? String(day) : dayFormat.format(date);
}

function unknownNote(count: Amount): string | null {
  const number = Number(count);
  if (!Number.isFinite(number) || number <= 0) return null;
  return `plus ${countText(number)} ${number === 1 ? "call" : "calls"} with unknown cost`;
}

function providerText(provider: string): string {
  return PROVIDER_TEXT[provider] ?? readable(provider);
}

function purposeText(purpose: string): string {
  return PURPOSE_TEXT[purpose] ?? readable(purpose);
}

/** Money cell: the amount, then the count of calls whose cost is unknown beside it. */
interface CostCellProps {
  agg: UsageAggregate;
}

function CostCell({ agg }: CostCellProps) {
  const note = unknownNote(agg.unknown_cost_calls);
  return (
    <>
      {usdText(agg.cost_usd)}
      {note ? <span className="usg-note">{note}</span> : null}
    </>
  );
}

const istDayKey = new Intl.DateTimeFormat("en-CA", {
  timeZone: "Asia/Kolkata",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
});

/** Budget for the current monthly period (Anthropic only). Dates from the API are plain days, shown without a zone shift. */
interface BudgetProps {
  budget: UsageResponse["budget"];
  trackingSince: string | null;
}

function Budget({ budget, trackingSince }: BudgetProps) {
  const limit = Number(budget.limit_usd);
  const spent = Number(budget.spent_usd);
  const percentUsed =
    Number.isFinite(limit) && limit > 0 && Number.isFinite(spent)
      ? Math.min(100, Math.max(0, (spent / limit) * 100))
      : 0;
  const valueText = `${usdText(budget.spent_usd)} of ${usdText(budget.limit_usd)} used this month`;
  const unknown = unknownNote(budget.unknown_cost_calls);
  // Tracking began after the period started: say that earlier calls are not counted.
  const trackingLate =
    trackingSince &&
    budget.period_start &&
    istDayKey.format(new Date(trackingSince)) > String(budget.period_start);
  return (
    <>
      <p className="usg-figure">
        {valueText}
        {unknown ? <span className="usg-note">{unknown}</span> : null}
      </p>
      <div
        className="usg-meter"
        role="progressbar"
        aria-label="Anthropic budget used"
        aria-valuemin={0}
        aria-valuemax={Number.isFinite(limit) ? limit : 0}
        aria-valuenow={Number.isFinite(spent) ? spent : 0}
        aria-valuetext={valueText}
      >
        <span className="usg-meter-fill" style={{ width: `${percentUsed}%` }} />
      </div>
      <p className="usg-budget-left">
        {usdText(budget.left_usd)} left (estimate), renews{" "}
        {dateLabel(budget.resets_on)}
      </p>
      <p className="usg-fine">
        Estimates from token counts and list prices. The Anthropic Console shows
        the actual bill.
      </p>
      <p className="usg-fine">
        Anthropic only; LiteLLM is billed separately.
        {trackingLate && trackingSince
          ? ` Tracking started ${istDayText(trackingSince)}, so earlier calls this month are not included.`
          : null}
      </p>
    </>
  );
}

/** One figure in the stat row: label, value and an optional note. */
interface StatProps {
  label: string;
  value: string;
  note?: string | null;
}

function Stat({ label, value, note }: StatProps) {
  return (
    <div className="stat">
      <span className="stat-label">{label}</span>
      <span className="stat-value">{value}</span>
      {note ? <span className="stat-note">{note}</span> : null}
    </div>
  );
}

interface TotalsProps {
  totals: UsageAggregate;
}

function Totals({ totals }: TotalsProps) {
  const cacheRead = Number(totals.cache_read_tokens) || 0;
  const cacheWrite = Number(totals.cache_write_tokens) || 0;
  return (
    <div className="stat-row usg-totals">
      <Stat
        label="Estimated cost"
        value={usdText(totals.cost_usd)}
        note={unknownNote(totals.unknown_cost_calls)}
      />
      <Stat label="Calls" value={countText(totals.calls)} />
      <Stat label="Input tokens" value={countText(totals.input_tokens)} />
      <Stat label="Output tokens" value={countText(totals.output_tokens)} />
      {cacheRead > 0 ? (
        <Stat
          label="Cache read tokens"
          value={countText(totals.cache_read_tokens)}
        />
      ) : null}
      {cacheWrite > 0 ? (
        <Stat
          label="Cache write tokens"
          value={countText(totals.cache_write_tokens)}
        />
      ) : null}
    </div>
  );
}

/** Daily cost bars, full width. Heights scale to the highest day; every label and value is the API's. */
interface DailyChartProps {
  days: UsageDay[];
}

function DailyChart({ days }: DailyChartProps) {
  const rows = [...days].sort((a, b) =>
    a.day < b.day ? -1 : a.day > b.day ? 1 : 0,
  );
  if (rows.length === 0) return null;
  const costs = rows.map((row) =>
    row.cost_usd === null || row.cost_usd === undefined
      ? null
      : Number(row.cost_usd),
  );
  const top = Math.max(
    0,
    ...costs.filter((cost): cost is number => cost !== null),
  );
  const highest = costs.reduce<number>(
    (best, cost, index) =>
      cost !== null &&
      (best === -1 || cost > (costs[best] ?? Number.NEGATIVE_INFINITY))
        ? index
        : best,
    -1,
  );
  const peak = highest >= 0 ? rows[highest] : undefined;
  const first = rows[0];
  const last = rows[rows.length - 1];

  return (
    <Region
      title="Daily cost"
      labelledBy="usage-chart-title"
      className="usg-region"
    >
      {peak ? (
        <p className="usg-caption">
          Highest day: {usdText(peak.cost_usd)} on {dateLabel(peak.day)}
        </p>
      ) : null}
      <ul className="usg-chart" aria-label="Estimated cost per day">
        {rows.map((row, index) => {
          const cost = costs[index] ?? null;
          const label = `${dateLabel(row.day)}: ${usdText(row.cost_usd)}, ${countText(row.calls)} calls`;
          const height = cost !== null && top > 0 ? (cost / top) * 100 : 0;
          return (
            <li key={row.day} className="usg-bar-item">
              <span
                className="usg-bar-hit"
                tabIndex={0}
                role="img"
                aria-label={label}
              >
                <span
                  className={`usg-bar${cost === null ? " is-unknown" : ""}`}
                  style={cost === null ? undefined : { height: `${height}%` }}
                  aria-hidden="true"
                />
                <span className="usg-tip" aria-hidden="true">
                  <strong>{dateLabel(row.day)}</strong>
                  <span>{usdText(row.cost_usd)}</span>
                  <span>{countText(row.calls)} calls</span>
                </span>
              </span>
            </li>
          );
        })}
      </ul>
      {first && last ? (
        <div className="usg-axis">
          <span>{dayShort(first.day)}</span>
          {rows.length > 1 ? <span>{dayShort(last.day)}</span> : null}
        </div>
      ) : null}
      <table className="sr-only">
        <caption>Estimated cost and calls per day</caption>
        <thead>
          <tr>
            <th scope="col">Day</th>
            <th scope="col">Estimated cost</th>
            <th scope="col">Calls</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.day}>
              <th scope="row">{dateLabel(row.day)}</th>
              <td>{usdText(row.cost_usd)}</td>
              <td>{countText(row.calls)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Region>
  );
}

/** Table with its own horizontal scroll, so the page itself never scrolls sideways. */
interface UsageTableProps {
  caption: string;
  children?: ReactNode;
}

function UsageTable({ caption, children }: UsageTableProps) {
  return (
    <div className="usg-table-wrap">
      <table className="tbl usg-table">
        <caption className="sr-only">{caption}</caption>
        {children}
      </table>
    </div>
  );
}

/** Totals per model or per agent: the same five columns for both. */
interface AggTableProps<T extends UsageAggregate> {
  caption: string;
  labelHead: string;
  rows: T[];
  labelOf: (row: T) => string;
}

function AggTable<T extends UsageAggregate>({
  caption,
  labelHead,
  rows,
  labelOf,
}: AggTableProps<T>) {
  return (
    <UsageTable caption={caption}>
      <thead>
        <tr>
          <th scope="col">{labelHead}</th>
          <th scope="col" className="num">
            Calls
          </th>
          <th scope="col" className="num">
            Input tokens
          </th>
          <th scope="col" className="num">
            Output tokens
          </th>
          <th scope="col" className="num">
            Estimated cost
          </th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={labelOf(row)}>
            <th scope="row">{labelOf(row)}</th>
            <td className="num">{countText(row.calls)}</td>
            <td className="num">{countText(row.input_tokens)}</td>
            <td className="num">{countText(row.output_tokens)}</td>
            <td className="num">
              <CostCell agg={row} />
            </td>
          </tr>
        ))}
      </tbody>
    </UsageTable>
  );
}

interface RunTableProps {
  rows: UsageRun[];
  onOpenRun?: (runId: string) => void;
}

function RunTable({ rows, onOpenRun }: RunTableProps) {
  return (
    <UsageTable caption="Usage by run">
      <thead>
        <tr>
          <th scope="col">Run</th>
          <th scope="col">Started (IST)</th>
          <th scope="col" className="num">
            Calls
          </th>
          <th scope="col" className="num">
            Estimated cost
          </th>
          <th scope="col">
            <span className="sr-only">Actions</span>
          </th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => {
          const short = row.run_id ? row.run_id.slice(0, 8) : null;
          return (
            <tr key={row.run_id ?? "no-run"}>
              <th scope="row">{short ?? "No run"}</th>
              <td>{istStampText(row.started_at)}</td>
              <td className="num">{countText(row.calls)}</td>
              <td className="num">
                <CostCell agg={row} />
              </td>
              <td>
                {row.run_id && row.mine && onOpenRun ? (
                  <button
                    type="button"
                    className="usg-link-button"
                    onClick={() => onOpenRun(row.run_id)}
                    aria-label={`Open run ${short}, started ${istStampText(row.started_at)}`}
                  >
                    Open run
                  </button>
                ) : row.run_id && !row.mine ? (
                  <span className="usg-muted">Another account&apos;s run</span>
                ) : null}
              </td>
            </tr>
          );
        })}
      </tbody>
    </UsageTable>
  );
}

interface RecentTableProps {
  rows: UsageCall[];
}

function RecentTable({ rows }: RecentTableProps) {
  return (
    <UsageTable caption="Recent calls">
      <thead>
        <tr>
          <th scope="col">Time (IST)</th>
          <th scope="col">Agent</th>
          <th scope="col">Company</th>
          <th scope="col">Model</th>
          <th scope="col" className="num">
            Tokens
          </th>
          <th scope="col" className="num">
            Estimated cost
          </th>
          <th scope="col">Status</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row, index) => {
          const status: { text: string; tone: Tone } = USAGE_STATUS[
            row.status
          ] ?? {
            text: readable(row.status),
            tone: "neutral",
          };
          const cacheRead = Number(row.cache_read_tokens) || 0;
          const cacheWrite = Number(row.cache_write_tokens) || 0;
          return (
            <tr key={`${row.created_at}-${index}`}>
              <th scope="row">{istStampText(row.created_at)}</th>
              <td>{purposeText(row.purpose)}</td>
              <td>{row.symbol ?? "—"}</td>
              <td>
                {modelName(row.model)}
                <span className="usg-note">{providerText(row.provider)}</span>
              </td>
              <td className="num">
                {countText(row.input_tokens)} in, {countText(row.output_tokens)}{" "}
                out
                {cacheRead > 0 || cacheWrite > 0 ? (
                  <span className="usg-note">
                    cache {countText(row.cache_read_tokens)} read,{" "}
                    {countText(row.cache_write_tokens)} write
                  </span>
                ) : null}
              </td>
              <td className="num">{usdText(row.cost_usd)}</td>
              <td>
                <StatusText tone={status.tone}>{status.text}</StatusText>
                {row.duration_ms !== null && row.duration_ms !== undefined ? (
                  <span className="usg-note">
                    {(Number(row.duration_ms) / 1000).toFixed(1)} s
                  </span>
                ) : null}
              </td>
            </tr>
          );
        })}
      </tbody>
    </UsageTable>
  );
}

/**
 * LLM usage page (/usage). Refetches when the tab becomes visible and every 10 seconds while it is visible.
 * A response for a range that is no longer selected is dropped. A failed refresh keeps the last figures.
 */
export default function Usage({
  navigate,
  onSignedOut,
}: Pick<PageCommonProps, "navigate" | "onSignedOut">) {
  const [range, setRange] = useState<UsageRange>(DEFAULT_RANGE);
  // { range, data, error, refreshFailed, updatedAt }; only shown while its range is the selected one.
  const [view, setView] = useState<UsageView | null>(null);
  const signedOutRef = useRef(onSignedOut);
  const refreshRef = useRef<(() => Promise<void>) | null>(null);

  useEffect(() => {
    signedOutRef.current = onSignedOut;
  }, [onSignedOut]);

  useEffect(() => {
    let active = true;
    let latest = 0;
    let timer: number | undefined = undefined;

    const stop = () => {
      clearInterval(timer);
      timer = undefined;
    };
    const start = () => {
      if (timer === undefined) timer = setInterval(() => refresh(), REFRESH_MS);
    };

    const refresh = async (): Promise<void> => {
      const mine = ++latest;
      let data: UsageResponse | null = null;
      let failure: unknown = null;
      try {
        data = await getUsage(range);
      } catch (error) {
        failure = error;
      }
      if (!active || mine !== latest) return;

      if (failure) {
        if (failure instanceof ApiError && failure.status === 401) {
          stop();
          signedOutRef.current?.();
          return;
        }
        setView((prev) =>
          prev && prev.range === range && prev.data
            ? { ...prev, refreshFailed: true }
            : {
                range,
                data: null,
                error: failureMessage(failure),
                refreshFailed: false,
                updatedAt: null,
              },
        );
        return;
      }
      setView({
        range,
        data,
        error: null,
        refreshFailed: false,
        updatedAt: new Date(),
      });
    };

    const onVisibility = () => {
      if (document.visibilityState === "visible") {
        refresh();
        start();
      } else {
        stop();
      }
    };

    refreshRef.current = refresh;
    refresh();
    if (document.visibilityState === "visible") start();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      active = false;
      stop();
      document.removeEventListener("visibilitychange", onVisibility);
      refreshRef.current = null;
    };
  }, [range]);

  const current = view && view.range === range ? view : null;
  const data = current?.data ?? null;
  const retry = () => refreshRef.current?.();
  const onOpenRun = (runId: string) => navigate(`/agents/${runId}`);

  return (
    <div className="usg-page">
      <PageHeader
        title="LLM usage"
        lead="Every paid AI call this website makes, recorded as it finishes."
      />

      {data ? (
        <Region
          title="Anthropic budget"
          labelledBy="usage-budget-title"
          className="usg-region"
        >
          <Budget budget={data.budget} trackingSince={data.tracking_since} />
        </Region>
      ) : null}

      <div className="usg-region usg-controls">
        <div className="usg-control-row">
          <div className="seg-control" role="group" aria-label="Time range">
            {USAGE_RANGES.map((option) => (
              <button
                key={option.id}
                type="button"
                className="usg-range-button"
                aria-pressed={range === option.id}
                onClick={() => setRange(option.id)}
              >
                {option.label}
              </button>
            ))}
          </div>
          <div className="usg-refresh">
            <Button kind="secondary" onClick={retry}>
              Refresh
            </Button>
            {current?.updatedAt ? (
              <span className="usg-muted">
                Updated {istClockText(current.updatedAt)}
              </span>
            ) : null}
          </div>
        </div>

        {current?.refreshFailed && current.updatedAt ? (
          <div className="usg-notice">
            <Notice tone="info">
              Could not refresh usage. Showing the figures from{" "}
              {istClockText(current.updatedAt)}.
            </Notice>
          </div>
        ) : null}
      </div>

      {!current ? (
        <p className="status" role="status">
          Loading usage…
        </p>
      ) : null}

      {current && !data ? (
        <div className="usg-region">
          <Notice tone="error">
            <span>Could not load usage. {current.error}</span>{" "}
            <Button kind="secondary" onClick={retry}>
              Retry
            </Button>
          </Notice>
        </div>
      ) : null}

      {data && data.totals.calls === 0 ? (
        <p className="usg-empty">{EMPTY_TEXT}</p>
      ) : null}

      {data && data.totals.calls > 0 ? (
        <>
          <Region className="usg-region" labelledBy="usage-totals-title">
            <h2 id="usage-totals-title" className="sr-only">
              Totals
            </h2>
            <Totals totals={data.totals} />
          </Region>

          <DailyChart days={data.by_day} />

          <Region
            title="By model"
            labelledBy="usage-model-title"
            className="usg-region"
          >
            <AggTable
              caption="Usage by model"
              labelHead="Model"
              rows={data.by_model}
              labelOf={(row: UsageModel) =>
                `${modelName(row.model)} (${providerText(row.provider)})`
              }
            />
          </Region>

          <Region
            title="By agent"
            labelledBy="usage-agent-title"
            className="usg-region"
          >
            <AggTable
              caption="Usage by agent"
              labelHead="Agent"
              rows={data.by_purpose}
              labelOf={(row: UsagePurposeRow) => purposeText(row.purpose)}
            />
          </Region>

          <Region
            title="By run"
            labelledBy="usage-run-title"
            className="usg-region"
          >
            <RunTable rows={data.by_run} onOpenRun={onOpenRun} />
          </Region>

          <Region
            title="Recent calls"
            labelledBy="usage-recent-title"
            className="usg-region"
          >
            <RecentTable rows={data.recent} />
          </Region>
        </>
      ) : null}
    </div>
  );
}
