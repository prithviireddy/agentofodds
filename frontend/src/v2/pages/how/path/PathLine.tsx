// The eight steps as one slim line. The ticker token rides to the current step; a followed company that stops
// (Exxon Mobil at step 6) parks its token there and the steps after it fade. The dashed loop is the Critic's
// "send back once" from step 7 to step 4; it was not needed in this run.
import { SEND_BACK_NOTE } from "./stepText";

export const STEP_COUNT = 8;

interface PathLineProps {
  labels: string[];
  step: number;
  stopAt: number;
  symbol: string;
  stopped: boolean;
  /** Quiet note beside the parked token, e.g. "Exxon Mobil stopped at step 6". */
  stopNote: string | null;
  onStep: (step: number) => void;
}

/** The send-back loop belongs to step 7 only: that is where the Critic may send work back to step 4. */
const LOOP_STEP = 6;

const center = (index: number) => ((index + 0.5) / STEP_COUNT) * 100;

export function PathLine({
  labels,
  step,
  stopAt,
  symbol,
  stopped,
  stopNote,
  onStep,
}: PathLineProps) {
  const tokenAt = Math.min(step, stopAt);
  return (
    <nav
      className={`path-line${step === LOOP_STEP ? " has-loop" : ""}`}
      aria-label="Eight steps"
    >
      <ol className="path-steps">
        {labels.map((label, index) => {
          const off = index > stopAt;
          const state =
            index === step
              ? "is-current"
              : index < step && !off
                ? "is-done"
                : off
                  ? "is-off"
                  : "";
          return (
            <li
              key={label}
              className={`path-step ${state}`.trim()}
              aria-current={index === step ? "step" : undefined}
            >
              <button
                type="button"
                className="path-dot"
                onClick={(event) => {
                  event.currentTarget.blur();
                  onStep(index);
                }}
                aria-label={`Step ${index + 1}: ${label}`}
              >
                {index + 1}
              </button>
              <span className="path-step-label">{label}</span>
            </li>
          );
        })}
      </ol>
      <span
        className={`path-token${stopped ? " is-parked" : ""}`}
        style={{ left: `${center(tokenAt)}%` }}
        aria-hidden="true"
      >
        {symbol}
      </span>
      {stopped && stopNote ? (
        <span
          className="path-stop-note"
          style={{ left: `calc(${center(stopAt)}% + 64px)` }}
        >
          {stopNote}
        </span>
      ) : null}
      {stopAt < STEP_COUNT - 1 ? (
        <span
          className="path-fade"
          aria-hidden="true"
          style={{ left: `${((stopAt + 1) / STEP_COUNT) * 100}%` }}
        />
      ) : null}
      {step === LOOP_STEP ? (
        <span
          className="path-loop"
          aria-hidden="true"
          title={SEND_BACK_NOTE}
          style={{
            left: `${center(3)}%`,
            width: `${center(6) - center(3)}%`,
          }}
        >
          <span className="path-loop-text">{SEND_BACK_NOTE}</span>
        </span>
      ) : null}
    </nav>
  );
}
