// Part 6, live demo: how to start from zero (13), and the recorded run filling the research board. The board is a
// replay of the recorded run, always labelled as such. It is the fallback when the network or the AI is not available.
import { useEffect, useRef, useState } from "react";
import { Rating } from "../../ui";
import {
  BOARD,
  CALLS,
  RECORDED_DATE,
  SECONDS,
  pct,
  type BoardRow,
  type Call,
} from "./data";
import type { SceneProps } from "./model";

/** Short names so each company fits on one line of the board. */
const SHORT_NAME: Record<string, string> = {
  JPM: "JPMorgan",
  JNJ: "J&J",
  PG: "P&G",
};

function nameOf(row: BoardRow): string {
  return SHORT_NAME[row.symbol] ?? row.name;
}

const SPEEDS = [1, 2, 4] as const;
type Speed = (typeof SPEEDS)[number];
type State = "waiting" | "working" | "done";

/** A company's research window: from its first analyst call to the end of its last one. */
function spanOf(symbol: string): { start: number; end: number } {
  const calls: Call[] = CALLS.filter(
    (call) => call.purpose === "analyst" && call.symbol === symbol,
  );
  return {
    start: Math.min(...calls.map((call) => call.start)),
    end: Math.max(...calls.map((call) => call.end)),
  };
}

function stateAt(symbol: string, time: number): State {
  const span = spanOf(symbol);
  if (time <= span.start) return "waiting";
  if (time < span.end) return "working";
  return "done";
}

/** Research ends with the last analyst call; the portfolio and the critic follow, as recorded. */
const RESEARCH_END = Math.max(
  ...CALLS.filter((call) => call.purpose === "analyst").map((call) => call.end),
);
const PORTFOLIO = CALLS.find((call) => call.purpose === "rationale");
const CRITIC = CALLS.find((call) => call.purpose === "critic");
const PORTFOLIO_START = PORTFOLIO?.start ?? RESEARCH_END;
const PORTFOLIO_END = PORTFOLIO?.end ?? PORTFOLIO_START;
const CRITIC_START = CRITIC?.start ?? PORTFOLIO_END;
const CRITIC_END = Math.min(CRITIC?.end ?? SECONDS, SECONDS);

function phaseText(time: number): string {
  if (time >= SECONDS)
    return "Run complete: 54 seconds, 24 AI calls, $1.26 in total.";
  if (time >= CRITIC_START)
    return "The Critic checks the research and the portfolio.";
  if (time >= PORTFOLIO_START)
    return "The Portfolio & Risk Manager writes the explanation for each weight.";
  return "The analysts judge the companies. Up to 4 companies are in progress at once.";
}

/** The clock of the replay. Advances with animation frames while playing, at 1x, 2x or 4x, and stops at the end. */
function useReplayClock() {
  const [time, setTime] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState<Speed>(1);
  const last = useRef<number | null>(null);

  useEffect(() => {
    if (!playing) {
      last.current = null;
      return undefined;
    }
    let frame = 0;
    const tick = (now: number) => {
      const previous = last.current ?? now;
      last.current = now;
      const delta = (now - previous) / 1000;
      setTime((current) => {
        const next = Math.min(SECONDS, current + delta * speed);
        if (next >= SECONDS) setPlaying(false);
        return next;
      });
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [playing, speed]);

  const restart = () => {
    setTime(0);
    setPlaying(true);
  };

  return {
    time,
    playing,
    speed,
    setSpeed,
    restart,
    togglePlay: () => setPlaying((on) => !on),
  };
}

type Clock = ReturnType<typeof useReplayClock>;

/** Scene 13: how to start from zero, the one amber button, and the replay of the recorded run. */
export function DemoScene(_props: SceneProps) {
  const clock = useReplayClock();
  return (
    <div className="how-demo">
      <div className="how-demo-side">
        <p className="how-steps-title">Steps to show</p>
        <ol className="how-plain-steps">
          <li>Choose companies and a risk profile.</li>
          <li>
            Start the run. The research board fills as each company is judged.
          </li>
          <li>Open one company&apos;s report to see its sources.</li>
          <li>Approve the portfolio.</li>
        </ol>
        <div className="how-demo-buttons">
          <a className="how-button is-primary is-big" href="/portfolios/new">
            Open a new portfolio
          </a>
          <button type="button" className="how-button" onClick={clock.restart}>
            Replay the recorded run
          </button>
          <p className="how-small">
            If the network or the AI is not available, use the recorded run.
          </p>
          <p className="how-small how-replay-label">
            Recorded {RECORDED_DATE}, not live.
          </p>
        </div>
      </div>
      <ReplayBoard clock={clock} />
    </div>
  );
}

/** A thin timeline of the 54 seconds: research, portfolio and critic, with a playhead. */
function Timeline({ time }: { time: number }) {
  const at = (value: number) => `${(value / SECONDS) * 100}%`;
  return (
    <div className="how-timeline" aria-label="Timeline of the 54 seconds">
      <div className="how-timeline-track">
        <span
          className="how-timeline-seg is-research"
          style={{ left: "0%", width: at(RESEARCH_END) }}
        />
        <span
          className="how-timeline-seg is-portfolio"
          style={{
            left: at(PORTFOLIO_START),
            width: at(PORTFOLIO_END - PORTFOLIO_START),
          }}
        />
        <span
          className="how-timeline-seg is-critic"
          style={{
            left: at(CRITIC_START),
            width: at(CRITIC_END - CRITIC_START),
          }}
        />
        <span
          className="how-timeline-head"
          style={{ left: at(Math.min(time, SECONDS)) }}
          aria-hidden="true"
        />
      </div>
      <div className="how-timeline-labels">
        <span style={{ left: "0%" }}>
          Research, {secondsRange(0, RESEARCH_END)}
        </span>
        <span style={{ left: at(PORTFOLIO_START) }}>
          Portfolio, {secondsRange(PORTFOLIO_START, PORTFOLIO_END)}
        </span>
        <span className="is-end">
          Critic, {secondsRange(CRITIC_START, CRITIC_END)}
        </span>
      </div>
    </div>
  );
}

/** "0 to 41 s": whole seconds of a part of the replay. */
function secondsRange(from: number, to: number): string {
  return `${Math.round(from)} to ${Math.round(to)} s`;
}

/** The research board, filled from the recorded timing. Rows fill when the company's last recorded call ends. */
function ReplayBoard({ clock }: { clock: Clock }) {
  const { time, playing, speed, setSpeed, restart, togglePlay } = clock;
  const rows = BOARD.map((row) => {
    const state = stateAt(row.symbol, time);
    const fresh = state === "done" && time - spanOf(row.symbol).end < 0.8;
    return { row, state, fresh };
  });
  const inProgress = rows.filter((item) => item.state === "working").length;
  const half = Math.ceil(rows.length / 2);
  const first = rows.slice(0, half);
  const second = rows.slice(half);

  return (
    <div className="how-replay">
      <Timeline time={time} />
      <div className="how-replay-controls">
        <button
          type="button"
          className="how-button how-play"
          onClick={togglePlay}
          disabled={time >= SECONDS}
        >
          {playing ? "Pause" : "Play"}
        </button>
        <button type="button" className="how-button" onClick={restart}>
          Restart
        </button>
        <div className="how-segments" role="group" aria-label="Speed">
          {SPEEDS.map((value) => (
            <button
              key={value}
              type="button"
              className="how-segment"
              aria-pressed={speed === value}
              onClick={() => setSpeed(value)}
            >
              {`${value}×`}
            </button>
          ))}
        </div>
        <span className="how-replay-time">
          {`${Math.floor(time)} of ${SECONDS} s, ${inProgress} in progress`}
        </span>
      </div>
      <p className="how-replay-phase" aria-live="polite">
        {phaseText(time)}
      </p>
      <div className="how-board-wrap">
        <BoardTable
          label="Research board, first half"
          rows={first}
          time={time}
        />
        <BoardTable
          label="Research board, second half"
          rows={second}
          time={time}
        />
      </div>
    </div>
  );
}

interface BoardItem {
  row: BoardRow;
  state: State;
  fresh: boolean;
}

function BoardTable({
  label,
  rows,
  time,
}: {
  label: string;
  rows: BoardItem[];
  time: number;
}) {
  return (
    <table className="how-board">
      <caption className="how-visually-hidden">{label}</caption>
      <thead>
        <tr>
          <th scope="col">Company</th>
          <th scope="col">Research</th>
          <th scope="col">Rating</th>
          <th scope="col">Weight</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(({ row, state, fresh }) => (
          <tr
            key={row.symbol}
            className={`is-${state}${fresh ? " is-fresh" : ""}`}
          >
            <th scope="row">{nameOf(row)}</th>
            <td>
              {state === "waiting"
                ? "Waiting"
                : state === "working"
                  ? "Working"
                  : "Done"}
            </td>
            <td>{state === "done" ? <Rating stance={row.stance} /> : "—"}</td>
            <td className="how-board-num">
              {state === "done" && time >= PORTFOLIO_START
                ? pct(row.weight)
                : "—"}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
