// Part 4, inside each agent: the Research Analyst (7), the Portfolio & Risk Manager (8) and the Critic & Reporter (9).
import { Fragment, useEffect, useRef, useState, type ReactNode } from "react";
import { Judgement, Rating } from "../../ui";
import {
  BOARD,
  CHECKS,
  RUN,
  company,
  confidenceOf,
  pct,
  readableText,
  type BoardRow,
  type Featured,
} from "./data";
import type { SceneProps } from "./model";
import { CompanyPicker, Who } from "./shared";

// ---------- Scene 7: the Research Analyst's instructions: four key sentences, and the full text on request ----------

const KEY_SENTENCES = [
  "Use only the evidence and tool results supplied in the input.",
  "Cite the id of every item you rely on in each finding.",
  "Do not invent facts or numbers.",
  "Python derives the rating (BUY, HOLD or AVOID) and the confidence from your area judgements, so you do not give a stance or a confidence.",
];

/** The text with each key sentence wrapped and numbered. Returns the wrapped nodes; the chosen key is lit. */
function markInstructions(text: string, active: number | null): ReactNode[] {
  const nodes: ReactNode[] = [];
  let offset = 0;
  const found = KEY_SENTENCES.map((sentence, index) => ({
    index,
    sentence,
    at: text.indexOf(sentence),
  }))
    .filter((item) => item.at >= 0)
    .sort((a, b) => a.at - b.at);
  for (const item of found) {
    if (item.at < offset) continue;
    nodes.push(
      <Fragment key={`t${offset}`}>{text.slice(offset, item.at)}</Fragment>,
    );
    nodes.push(
      <mark
        key={`k${item.index}`}
        id={`key-${item.index}`}
        className={`how-key${active === item.index ? " is-on" : ""}`}
        data-key={item.index}
      >
        <span className="how-key-num">{item.index + 1}</span>
        {item.sentence}
      </mark>,
    );
    offset = item.at + item.sentence.length;
  }
  nodes.push(<Fragment key="end">{text.slice(offset)}</Fragment>);
  return nodes;
}

/** Highlights numbers in a text, for the "invent no numbers" link. */
function withNumbers(text: string, lit: boolean): ReactNode {
  const parts = text.split(/(\$?\d[\d,.]*%?[BM]?)/g);
  return parts.map((part, index) =>
    index % 2 === 1 && lit ? (
      <span key={index} className="how-lit">
        {part}
      </span>
    ) : (
      <Fragment key={index}>{part}</Fragment>
    ),
  );
}

/** Scene 7: four key sentences as large quotes beside the real answer. Choosing one lights its part of the answer. */
export function AnalystScene(_props: SceneProps) {
  const [symbol, setSymbol] = useState<Featured>("LIN");
  const [key, setKey] = useState<number | null>(null);
  const [full, setFull] = useState(false);
  const scroller = useRef<HTMLDivElement | null>(null);
  const item = company(symbol);
  const finding =
    item.findings.find((entry) => entry.skill === "fundamentals") ??
    item.findings[0];
  const sources = finding?.sources ?? [];

  // Inside the full text, the chosen key sentence comes into view.
  useEffect(() => {
    if (key === null || !full) return;
    const target = scroller.current?.querySelector<HTMLElement>(
      `[data-key="${key}"]`,
    );
    if (target && scroller.current) {
      scroller.current.scrollTo({
        top: Math.max(0, target.offsetTop - 16),
        behavior: "smooth",
      });
    }
  }, [key, full]);

  return (
    <div className="how-analyst">
      <div className="how-analyst-top">
        <CompanyPicker
          value={symbol}
          onChange={setSymbol}
          label="Choose a company"
        />
      </div>
      <div className="how-analyst-body">
        <div className="how-keys">
          <p className="how-rules-label">
            Key sentences from the instructions to the Research Analyst
          </p>
          {KEY_SENTENCES.map((sentence, index) => (
            <Fragment key={sentence}>
              {index > 0 ? (
                <p className="how-ellipsis" aria-hidden="true">
                  …
                </p>
              ) : null}
              <button
                type="button"
                className={`how-quote${key === index ? " is-on" : ""}`}
                aria-pressed={key === index}
                onClick={() => setKey(key === index ? null : index)}
              >
                <span className="how-key-num">{index + 1}</span>
                <q>{sentence}</q>
              </button>
            </Fragment>
          ))}
          <button
            type="button"
            className="how-button how-full-button"
            aria-expanded={full}
            onClick={() => setFull((open) => !open)}
          >
            {full ? "Hide the full instructions" : "Show the full instructions"}
          </button>
          {full ? (
            <div
              className="how-full-panel"
              role="region"
              aria-label="Full instructions"
            >
              <div className="how-panel-bar">
                <p className="how-rules-label">
                  The full instructions, as sent to the model
                </p>
                <button
                  type="button"
                  className="how-button"
                  onClick={() => setFull(false)}
                >
                  Close
                </button>
              </div>
              <div className="how-scroll how-instructions-text" ref={scroller}>
                {markInstructions(RUN.instructions.analyst, key)}
              </div>
            </div>
          ) : null}
        </div>
        <div className="how-answer-box">
          <p className="how-rules-label">
            Its answer for {item.name}: fundamentals
          </p>
          <p className={`how-answer-text${key === 2 ? " is-lit" : ""}`}>
            {withNumbers(readableText(finding?.text ?? ""), key === 2)}
          </p>
          <p className={`how-answer-sources${key === 1 ? " is-lit" : ""}`}>
            <span className="how-small">Cited: </span>
            {sources.map((source) => (
              <span key={source.id} className="how-cite">
                {readableText(source.title)}
              </span>
            ))}
          </p>
          <p className={`how-answer-judgement${key === 3 ? " is-lit" : ""}`}>
            <span className="how-small">Judgement (AI): </span>
            <Judgement value={item.areas.fundamentals.judgement} />
          </p>
          <p className="how-small how-recheck">
            Python re-checks the growth figures, then derives the rating:
          </p>
          <p className={`how-rating-line${key === 3 ? " is-lit" : ""}`}>
            <Rating
              stance={item.stance}
              confidence={confidenceOf(item.confidence)}
              showConfidence
            />
          </p>
          <p
            className={`how-answer-evidence${key === 0 ? " is-lit" : ""} how-small`}
          >
            It uses only the evidence supplied for {item.name}: the SEC figures
            and the 10-K passages it was given.
          </p>
        </div>
      </div>
    </div>
  );
}

// ---------- Scene 8: the holdings as a scatter plot, with the ordered weights beside it ----------

const PLOT = { w: 560, h: 420, left: 78, right: 20, top: 20, bottom: 62 };
const X_MIN = 0.1;
const X_MAX = 0.45;
const Y_MIN = -0.5;
const Y_MAX = 0.8;

function plotX(value: number): number {
  return (
    PLOT.left +
    ((value - X_MIN) / (X_MAX - X_MIN)) * (PLOT.w - PLOT.left - PLOT.right)
  );
}
function plotY(value: number): number {
  return (
    PLOT.top +
    ((Y_MAX - value) / (Y_MAX - Y_MIN)) * (PLOT.h - PLOT.top - PLOT.bottom)
  );
}

/** Scene 8: yearly swing against how closely each company moves with SPY. Bubble size is the weight. */
export function PortfolioScene(_props: SceneProps) {
  const sorted = [...BOARD].sort((a, b) => b.weight - a.weight);
  const holdings = sorted.filter((row) => row.weight > 0);
  const labelled = new Set(
    holdings.filter((row) => row.weight >= 0.1).map((row) => row.symbol),
  );
  const avoided = BOARD.filter((row) => row.stance === "AVOID");
  const duke = BOARD.find((row) => row.symbol === "DUK");
  const axisY = PLOT.h - PLOT.bottom;
  return (
    <div className="how-portfolio">
      <div className="how-plot">
        <svg
          viewBox={`0 0 ${PLOT.w} ${PLOT.h}`}
          role="img"
          aria-label="Scatter of the 20 companies: yearly swing against correlation with SPY"
        >
          <line
            className="how-axis"
            x1={PLOT.left}
            y1={plotY(0)}
            x2={PLOT.w - PLOT.right}
            y2={plotY(0)}
          />
          <line
            className="how-axis-frame"
            x1={PLOT.left}
            y1={axisY}
            x2={PLOT.w - PLOT.right}
            y2={axisY}
          />
          <line
            className="how-axis-frame"
            x1={PLOT.left}
            y1={PLOT.top}
            x2={PLOT.left}
            y2={axisY}
          />
          <text className="how-axis-text" x={PLOT.left} y={axisY + 24}>
            10%
          </text>
          <text
            className="how-axis-text"
            x={PLOT.w - PLOT.right}
            y={axisY + 24}
            textAnchor="end"
          >
            45%
          </text>
          <text
            className="how-axis-text"
            x={PLOT.w / 2}
            y={PLOT.h - 6}
            textAnchor="middle"
          >
            Yearly swing: how much the price moves
          </text>
          <text
            className="how-axis-text"
            x={PLOT.left - 8}
            y={plotY(0.8) + 4}
            textAnchor="end"
          >
            +0.8
          </text>
          <text
            className="how-axis-text"
            x={PLOT.left - 8}
            y={plotY(0) + 4}
            textAnchor="end"
          >
            0
          </text>
          <text
            className="how-axis-text"
            x={PLOT.left - 8}
            y={plotY(-0.4) + 4}
            textAnchor="end"
          >
            -0.4
          </text>
          {BOARD.map((row) => {
            const cx = plotX(row.yearly_volatility);
            const cy = plotY(row.correlation_with_spy);
            const r = row.weight > 0 ? 6 + Math.sqrt(row.weight) * 70 : 7;
            const gap = r + 10;
            const onLeft = cx > plotX(0.34);
            const placement =
              row.symbol === "LIN"
                ? "above"
                : row.symbol === "DUK"
                  ? "below"
                  : "side";
            return (
              <g
                key={row.symbol}
                className={row.weight > 0 ? "is-held" : "is-hollow"}
              >
                <circle cx={cx} cy={cy} r={r} />
                {labelled.has(row.symbol) ? (
                  <text
                    x={
                      placement === "side"
                        ? onLeft
                          ? cx - gap
                          : cx + gap
                        : cx + (row.symbol === "LIN" ? -24 : 0)
                    }
                    y={
                      placement === "above"
                        ? cy - r - 10
                        : placement === "below"
                          ? cy + r + 20
                          : cy + 6
                    }
                    textAnchor={
                      placement !== "side" ? "middle" : onLeft ? "end" : "start"
                    }
                    className="how-bubble-label"
                  >
                    {row.name}
                  </text>
                ) : null}
              </g>
            );
          })}
          {avoided.length > 0 ? (
            <text
              className="how-bubble-note"
              x={PLOT.w - PLOT.right}
              y={plotY(-0.37) + 4}
              textAnchor="end"
            >
              <tspan x={PLOT.w - PLOT.right} dy="0">
                {`${avoided.map((row) => row.name).join(" and ")}:`}
              </tspan>
              <tspan x={PLOT.w - PLOT.right} dy="1.3em">
                left out (Avoid)
              </tspan>
            </text>
          ) : null}
          <text
            className="how-axis-text"
            transform={`translate(18 ${PLOT.top + (axisY - PLOT.top) / 2}) rotate(-90)`}
            textAnchor="middle"
          >
            Moves with SPY (correlation)
          </text>
        </svg>
        <p className="how-plot-note">Bigger circle, more money.</p>
        <p className="how-plot-note">
          Ratings do not change the size yet; Avoid companies are left out.
        </p>
      </div>
      <div className="how-portfolio-side">
        <ol className="how-weights" aria-label="Weights, largest first">
          {holdings.map((row) => (
            <li key={row.symbol}>
              <span>{row.name}</span>
              <span className="how-weight-value">{pct(row.weight)}</span>
            </li>
          ))}
          <li className="is-cash">
            <span>Cash</span>
            <span className="how-weight-value">{pct(RUN.cash_weight)}</span>
          </li>
        </ol>
        <p className="how-duke">
          {duke
            ? `Duke received the most: the smallest yearly swing of the 20 (${pct(duke.yearly_volatility)}), and it moves against the market (correlation ${duke.correlation_with_spy.toFixed(2)}).`
            : ""}
        </p>
        <p className="how-small">
          Expected yearly swing for the whole portfolio: {pct(RUN.volatility)}.
        </p>
      </div>
    </div>
  );
}

// ---------- Scene 9: the critic's six checks, in plain words, with its own words behind a button ----------

const CHECK_TEXT: Record<string, string> = {
  evidence_support: "Claims match the sources",
  skill_coverage: "All four areas covered",
  stance_consistency: "Ratings fit the findings",
  risk_disclosure: "Risks are stated",
  portfolio_fit: "Portfolio fits the research",
  constraints: "Within the risk limits",
};

function namesOf(rows: BoardRow[]): string {
  const names = rows.map((row) => row.name);
  if (names.length <= 1) return names.join("");
  return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1] ?? ""}`;
}

/** Scene 9: the six checks in one grid. The marks share a column; the finding is joined to its Concern row by a line. */
export function CriticScene(_props: SceneProps) {
  const [own, setOwn] = useState(false);
  const buys = BOARD.filter((row) => row.stance === "BUY");
  const unweighted = buys.filter((row) => row.weight === 0);
  const concern = CHECKS.find((check) => check.result === "concern");
  const concernRow = Math.max(
    1,
    CHECKS.findIndex((check) => check.result === "concern") + 1,
  );
  return (
    <div className="how-critic">
      <ul className="how-checklist">
        {CHECKS.map((check, index) => (
          <li key={check.name} className="how-check-row">
            <span
              className="how-check-name"
              style={{ gridColumn: 1, gridRow: index + 1 }}
            >
              {CHECK_TEXT[check.name] ?? check.name}
              <Who kind={check.name === "constraints" ? "python" : "ai"} />
            </span>
            <span
              className={`how-check-mark ${check.result === "pass" ? "how-pass" : "how-concern"}`}
              style={{ gridColumn: 2, gridRow: index + 1 }}
            >
              {check.result === "pass" ? "✓ Pass" : "◐ Concern"}
            </span>
          </li>
        ))}
      </ul>
      <div
        className="how-critic-link"
        style={{ gridColumn: 3, gridRow: concernRow }}
        aria-hidden="true"
      />
      <div
        className="how-critic-side"
        style={{ gridColumn: 4, gridRow: `${concernRow} / span 2` }}
      >
        <p className="how-critic-finding">
          {namesOf(unweighted)} {unweighted.length === 1 ? "was" : "were"} rated
          Buy but received no money, and the portfolio did not explain why.
        </p>
        <p className="how-small">
          Six checks: five by the AI, one (limits) by Python. The Critic
          approved the run, so it was not sent back. Of {buys.length} companies
          rated Buy, {unweighted.length} received no weight.
        </p>
        <button
          type="button"
          className="how-button"
          aria-expanded={own}
          onClick={() => setOwn((open) => !open)}
        >
          {own ? "Hide the Critic's own words" : "Show the Critic's own words"}
        </button>
        {own ? (
          <div className="how-scroll how-own-words">
            <p className="how-small">{concern?.note}</p>
            {RUN.critic_notes.map((note) => (
              <p key={note} className="how-small">
                {note}
              </p>
            ))}
          </div>
        ) : null}
      </div>
    </div>
  );
}
