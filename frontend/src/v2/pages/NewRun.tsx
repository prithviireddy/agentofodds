import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import CompanyPicker from "../components/CompanyPicker";
import { ApiError, getEstimate, startRun } from "../api";
import {
  PROFILES,
  countText,
  modelName,
  money,
  usdText,
  type Amount,
} from "../format";
import { Button, Notice, PageHeader, Region } from "../ui";
import type { LoadStatus, PageCommonProps } from "../appTypes";
import type { EstimateResponse, Profile } from "../types";
import "../styles/newrun.css";

const ESTIMATE_DEBOUNCE_MS = 250;

/** The estimate state: which company count it is for, its load status and the response. */
interface EstimateState {
  count: number | null;
  status: LoadStatus;
  data: EstimateResponse | null;
}

/** The failure shown under the header: a run already going, or a message. */
type SubmitError =
  { kind: "running" } | { kind: "message"; text: string } | null;

export interface NewRunProps extends Pick<
  PageCommonProps,
  | "companies"
  | "runs"
  | "navigate"
  | "onSignedOut"
  | "refreshRuns"
  | "portfolio"
  | "portfolioId"
> {
  presetSymbol?: string;
}

/** An estimate amount: cents when at least a cent, otherwise the small-amount format. */
function estimateAmount(value: Amount): string {
  const number = Number(value);
  if (!Number.isFinite(number) || number < 0.01) return usdText(value);
  return money(Math.round(number * 100) / 100);
}

const plural = (count: number, one: string, many: string): string =>
  Number(count) === 1 ? one : many;

function errorText(error: unknown): string {
  if (!error) return "";
  if (typeof error === "string") return error;
  if (error instanceof Error && error.message) return error.message;
  return "Something went wrong.";
}

/**
 * Estimate for `count` companies. Debounced, cached by count, and stale responses are dropped.
 * Returns { count, status, data }; the caller checks that count is the current one.
 */
function useRunEstimate(
  count: number | null,
  onSignedOut: (() => void) | undefined,
): EstimateState {
  const [state, setState] = useState<EstimateState>({
    count: null,
    status: "idle",
    data: null,
  });
  const cache = useRef(new Map<number, EstimateResponse>());
  const signedOutRef = useRef(onSignedOut);

  useEffect(() => {
    signedOutRef.current = onSignedOut;
  }, [onSignedOut]);

  useEffect(() => {
    if (count === null) return undefined;
    const cached = cache.current.get(count);
    if (cached) {
      setState({ count, status: "ready", data: cached });
      return undefined;
    }
    setState({ count, status: "loading", data: null });
    let active = true;
    const timer = setTimeout(() => {
      getEstimate(count)
        .then((data) => {
          if (!active) return;
          cache.current.set(count, data);
          setState({ count, status: "ready", data });
        })
        .catch((failure: unknown) => {
          if (!active) return;
          if (failure instanceof ApiError && failure.status === 401) {
            signedOutRef.current?.();
            return;
          }
          setState({ count, status: "error", data: null });
        });
    }, ESTIMATE_DEBOUNCE_MS);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [count]);

  return state;
}

/**
 * The estimate line above the Run button. The region is always rendered at a fixed height, so the
 * button does not move when the estimate arrives. Polite live region for screen readers.
 */
interface RunEstimateProps {
  count: number | null;
  state: EstimateState;
}

function RunEstimate({ count, state }: RunEstimateProps) {
  if (count === null) {
    return <div className="np-estimate" aria-live="polite" />;
  }
  const current: EstimateState =
    state.count === count ? state : { count, status: "loading", data: null };
  let cost: string | null = null;
  let detail: string | null = null;
  if (current.status === "loading") {
    cost = "Estimating cost…";
  } else if (current.status === "error") {
    cost = "Cost estimate unavailable";
  } else if (current.status === "ready" && current.data !== null) {
    const data = current.data;
    const expectedMissing =
      data.expected_usd === null || data.expected_usd === undefined;
    if (data.provider === "fixture" && Number(data.expected_usd) === 0) {
      cost = "No cost: offline test model";
    } else if (expectedMissing) {
      cost = "Estimated cost: unknown for this model";
    } else {
      const upper =
        data.upper_usd === null || data.upper_usd === undefined
          ? ""
          : `, up to ${estimateAmount(data.upper_usd)}`;
      cost = `Estimated cost: about ${estimateAmount(data.expected_usd)}${upper}`;
    }
    if (data.calls !== undefined) {
      detail = `About ${countText(data.calls)} AI ${plural(data.calls, "call", "calls")} for ${countText(data.companies)} ${plural(data.companies, "company", "companies")}, using ${modelName(data.model)}.`;
    }
  }
  return (
    <div className="np-estimate" aria-live="polite">
      {cost ? <p className="np-estimate-cost">{cost}</p> : null}
      {detail ? <p className="np-estimate-detail">{detail}</p> : null}
    </div>
  );
}

/**
 * The new run form: risk profile, company selection, estimate and the Run research button.
 * presetSymbol (from /new?symbol=SYM) starts with only that company selected; otherwise all companies are selected.
 */
export default function NewRun({
  presetSymbol,
  companies: companyList,
  runs,
  navigate,
  onSignedOut,
  refreshRuns,
  portfolio,
  portfolioId,
}: NewRunProps) {
  const [profile, setProfile] = useState<Profile>("moderate");
  const [picked, setPicked] = useState<string[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<SubmitError>(null);
  const groupName = useId();

  const companies = companyList ?? null;
  const allSymbols = companies
    ? companies.map((company) => company.symbol)
    : [];
  const wanted = presetSymbol ? String(presetSymbol).toUpperCase() : null;
  const presetList =
    companies &&
    wanted &&
    companies.some((company) => company.symbol === wanted)
      ? [wanted]
      : null;
  const selected = picked ?? presetList ?? allSymbols;
  const tooFew = companies !== null && selected.length < 2;
  // Only the preset is chosen: say what is needed before the user picks another company.
  const presetHint = presetList !== null && picked === null;
  const estimateCount = companies !== null && !tooFew ? selected.length : null;
  const estimate = useRunEstimate(estimateCount, onSignedOut);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || tooFew) return;
    if (!portfolioId) return;
    setBusy(true);
    setError(null);
    try {
      const run = await startRun(
        portfolioId,
        profile,
        companies ? selected : undefined,
      );
      if (!run?.run_id) {
        setBusy(false);
        setError({ kind: "message", text: "The server did not return a run." });
        return;
      }
      refreshRuns?.();
      navigate(`/agents/${run.run_id}`);
    } catch (failure) {
      setBusy(false);
      if (failure instanceof ApiError && failure.status === 401) {
        onSignedOut?.();
        return;
      }
      if (failure instanceof ApiError && failure.status === 409) {
        setError({ kind: "running" });
        return;
      }
      setError({ kind: "message", text: errorText(failure) });
    }
  }

  // Only a run of this portfolio blocks a new one; other portfolios can run at the same time.
  const running = (runs ?? []).find((item) => item.status === "running");
  const name = portfolio?.name ?? "this portfolio";

  return (
    <>
      <PageHeader
        title="New research run"
        lead={`For ${name}. Choose a risk profile and companies. The agents research them, build a portfolio and stop for your approval.`}
      />
      {error?.kind === "running" || running ? (
        <div className="np-notice">
          <Notice tone="error">
            {name} already has a research run going.{" "}
            <a href={running ? `/agents/${running.run_id}` : "/agents"}>
              Open it to watch it finish.
            </a>
          </Notice>
        </div>
      ) : null}
      {error?.kind === "message" ? (
        <div className="np-notice">
          <Notice tone="error">
            {errorText(error.text).replace(/\.?$/, ".")} Try again. If it keeps
            failing, check the server log.
          </Notice>
        </div>
      ) : null}
      <form className="np-form" onSubmit={submit}>
        <div className="np-grid">
          <div className="np-side">
            <fieldset className="np-fieldset" disabled={busy}>
              <legend className="np-section-title">Risk profile</legend>
              <div className="np-options">
                {PROFILES.map((option) => {
                  const chosen = profile === option.id;
                  return (
                    <label
                      key={option.id}
                      className={`np-option${chosen ? " is-selected" : ""}`}
                    >
                      <input
                        type="radio"
                        name={groupName}
                        value={option.id}
                        checked={chosen}
                        onChange={() => setProfile(option.id)}
                      />
                      <span className="np-option-name">{option.name}</span>
                      <span className="np-option-blurb">{option.blurb}</span>
                      <span className="np-option-limits">{option.limits}</span>
                    </label>
                  );
                })}
              </div>
            </fieldset>

            <div className="np-run">
              <RunEstimate count={estimateCount} state={estimate} />
              <div className="np-actions">
                <Button
                  kind="primary"
                  type="submit"
                  disabled={busy || tooFew || Boolean(running)}
                >
                  {busy ? "Starting…" : "Run research"}
                </Button>
                {!busy && presetHint ? (
                  <p className="np-hint" role="status">
                    Research needs at least 2 companies. Pick another.
                  </p>
                ) : null}
                {!busy && tooFew && !presetHint ? (
                  <p className="np-hint" role="status">
                    Choose at least 2 companies.
                  </p>
                ) : null}
                {busy ? (
                  <p className="np-muted" role="status">
                    This can take a few minutes with live data.
                  </p>
                ) : null}
              </div>
              <p className="np-muted">
                <a href="/usage">See usage</a>
              </p>
            </div>
          </div>

          <Region
            className="np-companies"
            title="Companies"
            labelledBy="np-companies-title"
          >
            {companies ? (
              <fieldset className="np-fieldset" disabled={busy}>
                <div className="np-scroll">
                  <CompanyPicker
                    companies={companies}
                    selected={selected}
                    onChange={setPicked}
                  />
                </div>
              </fieldset>
            ) : (
              <p className="np-muted">Loading companies…</p>
            )}
          </Region>
        </div>
      </form>
    </>
  );
}
