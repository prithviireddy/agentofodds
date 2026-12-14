// Replay of the recorded run. Not in the mockup. The timing follows the recorded calls (data/exampleRun.json);
// nothing here calls the server or the AI.
import { useEffect, useState } from "react";
import { BOARD, RECORDED_DATE, SECONDS, pct } from "../data";
import { STANCE_COLOUR, STANCE_WORD } from "./common";
import { callSpan, stanceOf } from "./detailData";

const SPEEDS = [1, 2, 4] as const;
type Speed = (typeof SPEEDS)[number];
type State = "waiting" | "working" | "done";

interface Span {
  start: number;
  end: number;
}

/** A company's research window. Without a recorded call it waits for the whole run. */
function researchSpan(symbol: string): Span {
  return callSpan("analyst", symbol) ?? { start: SECONDS, end: SECONDS };
}

function stateAt(span: Span, time: number): State {
  if (time <= span.start) return "waiting";
  if (time < span.end) return "working";
  return "done";
}

const RESEARCH: Span = {
  start: 0,
  end: Math.max(...BOARD.map((row) => researchSpan(row.symbol).end)),
};
const PORTFOLIO: Span = callSpan("rationale") ?? {
  start: RESEARCH.end,
  end: RESEARCH.end,
};
// The recorded critic call ends a few tenths of a second after the 54 second run; the run ends with it.
const CRITIC_CALL = callSpan("critic");
const CRITIC: Span = {
  start: CRITIC_CALL?.start ?? PORTFOLIO.end,
  end: Math.min(CRITIC_CALL?.end ?? PORTFOLIO.end, SECONDS),
};

/** Fraction of a span that has passed, from 0 to 1. */
function progress(span: Span, time: number): number {
  if (span.end <= span.start) return time >= span.end ? 1 : 0;
  return Math.min(
    1,
    Math.max(0, (time - span.start) / (span.end - span.start)),
  );
}

const LANES: { label: string; span: Span; colour: string }[] = [
  { label: "Research Analyst", span: RESEARCH, colour: "var(--dk-ai)" },
  {
    label: "Portfolio & Risk Manager",
    span: PORTFOLIO,
    colour: "var(--dk-py)",
  },
  { label: "Critic", span: CRITIC, colour: "var(--dk-ai)" },
];

const LANE_WORD: Record<State, string> = {
  waiting: "Waiting",
  working: "Working",
  done: "Done",
};

/** The clock of the replay: advances with animation frames at 1x, 2x or 4x, and stops at the end. */
function useReplayClock() {
  const [time, setTime] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState<Speed>(1);
  const finished = time >= SECONDS;

  useEffect(() => {
    if (finished) setPlaying(false);
  }, [finished]);

  useEffect(() => {
    if (!playing || finished) return undefined;
    let frame = 0;
    let last: number | null = null;
    const tick = (now: number) => {
      const delta = last === null ? 0 : (now - last) / 1000;
      last = now;
      setTime((current) => Math.min(SECONDS, current + delta * speed));
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [playing, speed, finished]);

  return {
    time,
    playing: playing && !finished,
    finished,
    speed,
    setSpeed,
    togglePlay: () => setPlaying((on) => !on),
    restart: () => {
      setTime(0);
      setPlaying(true);
    },
  };
}

export function ReplayDetail() {
  const clock = useReplayClock();
  const { time } = clock;
  const portfolioStarted = time >= PORTFOLIO.start;

  return (
    <div className="dd-screen">
      <h1 className="dd-title">Replay of the recorded run</h1>
      <p className="dd-replay-label">Recorded {RECORDED_DATE}, not live</p>

      <div
        className="dd-replay-controls"
        role="group"
        aria-label="Replay controls"
      >
        <button
          type="button"
          onClick={clock.togglePlay}
          disabled={clock.finished}
        >
          {clock.playing ? "Pause" : "Play"}
        </button>
        <button type="button" onClick={clock.restart}>
          Restart
        </button>
        <span className="dd-seg dd-seg--speed" role="group" aria-label="Speed">
          {SPEEDS.map((value) => (
            <button
              key={value}
              type="button"
              aria-pressed={clock.speed === value}
              onClick={() => clock.setSpeed(value)}
            >
              {value}×
            </button>
          ))}
        </span>
      </div>

      <div className="dd-replay-clock">
        <div className="dd-replay-seconds">{Math.floor(time)}</div>
        <p>
          {clock.finished
            ? `run complete, ${SECONDS} seconds`
            : `seconds elapsed of ${SECONDS}`}
        </p>
      </div>

      <div className="dd-tiles" role="list" aria-label="Companies">
        {BOARD.map((row) => {
          const state = stateAt(researchSpan(row.symbol), time);
          const stance = stanceOf(row.stance);
          const colour = state === "done" ? STANCE_COLOUR[stance] : null;
          return (
            <div
              key={row.symbol}
              role="listitem"
              className={`dd-tile dd-tile--${state}`}
              style={
                colour
                  ? { background: colour.bg, color: colour.ink }
                  : undefined
              }
            >
              <span className="dd-tile-symbol">{row.symbol}</span>
              {state === "working" && (
                <span className="dd-tile-status">Researching</span>
              )}
              {state === "done" && (
                <span className="dd-tile-status">{STANCE_WORD[stance]}</span>
              )}
              {state === "done" && portfolioStarted && (
                <span className="dd-tile-share">{pct(row.weight)}</span>
              )}
            </div>
          );
        })}
      </div>

      <div className="dd-lanes">
        {LANES.map((lane) => {
          const state = stateAt(lane.span, time);
          return (
            <div key={lane.label} className="dd-lane">
              <span className="dd-lane-name">{lane.label}</span>
              <span className={`dd-lane-state dd-lane-state--${state}`}>
                {LANE_WORD[state]}
              </span>
              <span className="dd-lane-track">
                <span
                  className="dd-lane-fill"
                  style={{
                    width: `${progress(lane.span, time) * 100}%`,
                    background: lane.colour,
                  }}
                />
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
