// Small visuals shared by the stages: a price line with labels on the chart, horizontal bars, a headline list and the
// judgement mark. Values are text in the text colour; the lines are thin and carry their own labels.
import { dayLabel, signedPct, usd } from "../data";
import type { Headline, PricePoint } from "./pathData";
import type { Judgement } from "../rules";

export interface Level {
  name: string;
  value: number;
}

interface PriceChartProps {
  points: PricePoint[];
  min: number;
  max: number;
  levels: Level[];
  /** Labels sit on the chart, at the right edge, one line each. Used by the full-width chart. */
  inline?: boolean;
  /** A bare line for the small evidence pictures: no labels, no dates. */
  plain?: boolean;
  height: number;
  labelWidth?: number;
  dates?: boolean;
  animate: boolean;
  className?: string;
}

/** Labels are kept apart vertically so two levels that are close in value do not print on each other. */
function spreadLabels(tops: number[], gap: number): number[] {
  const order = tops
    .map((top, index) => ({ top, index }))
    .sort((a, b) => a.top - b.top);
  const placed: number[] = [];
  let floor = -Infinity;
  for (const item of order) {
    const top = Math.max(item.top, floor);
    placed[item.index] = top;
    floor = top + gap;
  }
  return placed;
}

export function PriceChart({
  points,
  min,
  max,
  levels,
  inline = false,
  plain = false,
  height,
  labelWidth = 0,
  dates = false,
  animate,
  className = "",
}: PriceChartProps) {
  if (inline && !plain) {
    // Two columns: the plot with its dates, and the averages beside it, never over the line.
    const span = max - min || 1;
    const top = 6;
    const bottom = height - 6;
    const y = (value: number) => top + ((max - value) / span) * (bottom - top);
    const trace = points
      .map((point, index) => {
        const x = points.length > 1 ? (index / (points.length - 1)) * 100 : 0;
        return `${x},${y(point.close)}`;
      })
      .join(" ");
    const sorted = [...levels].sort((a, b) => b.value - a.value);
    const first = points[0];
    const last = points[points.length - 1];
    return (
      <div className={`path-price is-inline ${className}`.trim()}>
        <div className="path-price-plot" style={{ height: height + 24 }}>
          <svg
            className={`path-price-svg${animate ? " path-draw" : ""}`}
            viewBox={`0 0 100 ${height}`}
            preserveAspectRatio="none"
            aria-hidden="true"
            focusable="false"
            style={{ height, width: "100%" }}
          >
            {levels.map((level) => (
              <line
                key={level.name}
                x1="0"
                x2="100"
                y1={y(level.value)}
                y2={y(level.value)}
                className="path-level-line"
                vectorEffect="non-scaling-stroke"
              />
            ))}
            <polyline
              points={trace}
              className="path-trace"
              vectorEffect="non-scaling-stroke"
            />
          </svg>
          {first ? (
            <span
              className="path-price-date is-start"
              style={{ top: height + 4 }}
            >
              {dayLabel(first.date)}
            </span>
          ) : null}
          {last ? (
            <span
              className="path-price-date is-end"
              style={{ top: height + 4 }}
            >
              {dayLabel(last.date)}
            </span>
          ) : null}
        </div>
        <div className="path-price-averages">
          {sorted.map((level) => (
            <span key={level.name} className="path-price-average">
              <span className="path-price-name">{level.name}</span>
              <span className="path-price-value">{usd(level.value)}</span>
            </span>
          ))}
        </div>
      </div>
    );
  }
  const span = max - min || 1;
  const top = 6;
  const bottom = height - 6;
  const yPx = (value: number) => top + ((max - value) / span) * (bottom - top);
  const xPct = (index: number) =>
    points.length > 1 ? (index / (points.length - 1)) * 100 : 0;
  const trace = points
    .map((point, index) => `${xPct(index)},${yPx(point.close)}`)
    .join(" ");
  const labelRows = plain
    ? []
    : levels.map((level) => ({
        key: level.name,
        name: level.name,
        value: level.value,
        y: yPx(level.value),
      }));
  const tops = spreadLabels(
    labelRows.map((row) => row.y - (inline ? 22 : 12)),
    inline ? 34 : 56,
  );
  const first = points[0];
  const last = points[points.length - 1];
  const reserve = inline ? 0 : labelWidth;
  return (
    <div
      className={`path-price${inline ? " is-inline" : ""} ${className}`.trim()}
      style={{ height, paddingRight: reserve }}
    >
      <svg
        className={`path-price-svg${animate ? " path-draw" : ""}`}
        viewBox={`0 0 100 ${height}`}
        preserveAspectRatio="none"
        aria-hidden="true"
        focusable="false"
        style={{ width: `calc(100% - ${reserve}px)` }}
      >
        {levels.map((level) => (
          <line
            key={level.name}
            x1="0"
            x2="100"
            y1={yPx(level.value)}
            y2={yPx(level.value)}
            className="path-level-line"
            vectorEffect="non-scaling-stroke"
          />
        ))}
        <polyline
          points={trace}
          className="path-trace"
          vectorEffect="non-scaling-stroke"
        />
      </svg>
      {labelRows.map((row, index) => (
        <span
          key={row.key}
          className={`path-price-label${inline ? " is-inline" : ""}`}
          style={{
            top: tops[index] ?? row.y,
            ...(inline
              ? { right: 0 }
              : { left: `calc(100% - ${labelWidth}px + 12px)` }),
          }}
        >
          <span className="path-price-name">{row.name}</span>
          <span className="path-price-value">{usd(row.value)}</span>
        </span>
      ))}
      {dates && !plain && first && last ? (
        <>
          <span className="path-price-date is-start">
            {dayLabel(first.date)}
          </span>
          <span
            className="path-price-date is-end"
            style={{ right: inline ? 0 : labelWidth }}
          >
            {dayLabel(last.date)}
          </span>
        </>
      ) : null}
    </div>
  );
}

export interface BarRow {
  label: string;
  value: number;
  text: string;
  tone?: "plain" | "amber" | "up" | "down";
}

/** Horizontal bars scaled to the largest value in the set; each bar's value is printed beside it. */
export function Bars({
  rows,
  animate,
  scale,
  start = 0,
}: {
  rows: BarRow[];
  animate: boolean;
  scale?: number;
  /** Seconds before the first bar grows; each following bar waits a little longer. */
  start?: number;
}) {
  const largest =
    scale ?? Math.max(...rows.map((row) => Math.abs(row.value)), 1);
  return (
    <div className="path-bars">
      {rows.map((row, index) => (
        <div key={row.label} className="path-bar-row">
          <span className="path-bar-label">{row.label}</span>
          <span className="path-bar-track">
            <span
              className={`path-bar-fill is-${row.tone ?? "plain"}${animate ? " path-grow" : ""}`}
              style={{
                width: `${(Math.abs(row.value) / largest) * 100}%`,
                animationDelay: `${start + index * 0.15}s`,
              }}
            />
          </span>
          <span className="path-bar-value">{row.text}</span>
        </div>
      ))}
    </div>
  );
}

/** A change with its arrow and colour: teal for up, red for down. */
export function Change({ growth }: { growth: number }) {
  const up = growth >= 0;
  return (
    <span className={`path-change ${up ? "is-up" : "is-down"}`}>
      {up ? "▲ " : "▼ "}
      {signedPct(growth)}
    </span>
  );
}

export function HeadlineList({
  items,
  shown,
  animate,
}: {
  items: Headline[];
  shown: number;
  animate: boolean;
}) {
  return (
    <ol className="path-headlines">
      {items.slice(0, shown).map((item, index) => (
        <li
          key={`${item.headline}-${index}`}
          className={animate ? "path-rise" : ""}
          style={animate ? { animationDelay: `${index * 0.12}s` } : undefined}
        >
          <span className="path-headline-text">{item.headline}</span>
          <span className="path-headline-meta">
            {item.publisher}, {dayLabel(item.published)}
          </span>
        </li>
      ))}
    </ol>
  );
}

const MARKS: Record<Judgement, { sign: string; word: string; tone: string }> = {
  positive: { sign: "▲", word: "Positive", tone: "is-up" },
  mixed: { sign: "◆", word: "Mixed", tone: "is-mixed" },
  negative: { sign: "▼", word: "Negative", tone: "is-down" },
  no_data: { sign: "–", word: "No data", tone: "is-mixed" },
};

/** The judgement as a sign and a word. Mixed is grey; teal and red are used only for positive and negative. */
export function Mark({ judgement }: { judgement: Judgement }) {
  const mark = MARKS[judgement];
  return (
    <span className={`path-mark ${mark.tone}`}>
      <span aria-hidden="true">{mark.sign}</span> {mark.word}
    </span>
  );
}
