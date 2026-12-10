import { useState } from "react";
import {
  CHECK_RESULT_TEXT,
  STANCE_TEXT,
  SKILL_LABELS,
  citationLabel,
  formatMetric,
  metricLabel,
  money,
  percent,
  readable,
} from "./format.js";

const TONE_CLASS = {
  white: "tile-white",
  parchment: "tile-parchment",
  dark: "tile-dark",
};

/**
 * Full-bleed section. Tone sets the surface. Every tile shares one 1200px container, so content starts on the
 * same left edge; narrow only caps the content at 980px inside that container (still left-aligned).
 */
export function Tile({ tone = "white", id, narrow = false, children }) {
  return (
    <section id={id} className={`tile ${TONE_CLASS[tone] ?? TONE_CLASS.white}`}>
      <div className="tile-inner">
        <div className={`tile-body${narrow ? " is-narrow" : ""}`}>
          {children}
        </div>
      </div>
    </section>
  );
}

/** Pill button. kind: primary (blue), secondary (outline; on dark tiles it switches automatically), dark (utility on black), link. */
export function Button({
  kind = "primary",
  href,
  onClick,
  disabled = false,
  type = "button",
  children,
}) {
  const className = `btn btn-${kind}`;
  if (href) {
    return (
      <a className={className} href={href} onClick={onClick}>
        {children}
      </a>
    );
  }
  return (
    <button
      type={type}
      className={className}
      onClick={onClick}
      disabled={disabled}
    >
      {children}
    </button>
  );
}

const STATUS_TONE_CLASS = {
  good: "is-good",
  warn: "is-warn",
  bad: "is-bad",
  neutral: "is-neutral",
};

/** A status word with a dot. Colour is never the only signal: the text always says the status. */
export function StatusText({ tone = "neutral", children }) {
  return (
    <span
      className={`status-text ${STATUS_TONE_CLASS[tone] ?? STATUS_TONE_CLASS.neutral}`}
    >
      <span className="status-dot" aria-hidden="true" />
      {children}
    </span>
  );
}

const STANCE_TONES = { buy: "good", hold: "warn", avoid: "bad" };

/** The one stance display: "Hold, medium confidence". Case-insensitive; an unknown stance shows its raw value. */
export function Stance({ stance, confidence }) {
  const key = String(stance ?? "").toLowerCase();
  const text = STANCE_TEXT[key] ?? (stance ? String(stance) : "—");
  return (
    <StatusText tone={STANCE_TONES[key] ?? "neutral"}>
      {confidence ? `${text}, ${readable(confidence)} confidence` : text}
    </StatusText>
  );
}

const CHECK_TONES = { pass: "good", concern: "warn", fail: "bad" };

/** Pass, Concern or Fail with its tone. */
export function CheckResult({ result }) {
  return (
    <StatusText tone={CHECK_TONES[result] ?? "neutral"}>
      {CHECK_RESULT_TEXT[result] ?? readable(result)}
    </StatusText>
  );
}

/** One large value with its label. Used inside StatRow. numeric keeps money, percent and count values on one line. */
export function Stat({ label, value, note, numeric = false }) {
  return (
    <div className="stat">
      <span className={`stat-value${numeric ? " is-numeric" : ""}`}>
        {value}
      </span>
      <span className="stat-label">{label}</span>
      {note ? <span className="stat-note">{note}</span> : null}
    </div>
  );
}

/** Responsive grid of Stat items. */
export function StatRow({ children }) {
  return <div className="stat-row">{children}</div>;
}

/** Inline message box. Errors are announced to assistive technology. */
export function Notice({ tone = "info", children }) {
  return (
    <div
      className={`notice notice-${tone}`}
      role={tone === "error" ? "alert" : undefined}
    >
      {children}
    </div>
  );
}

const SECTION_LABELS = {
  item1: "Item 1 (Business)",
  item1a: "Item 1A (Risk Factors)",
  item7: "Item 7 (MD&A)",
  full: "Full filing text",
};

/** The text behind one citation: a news item, a 10-K passage, or the metrics a tool returned. */
function SourcePanel({ id, source }) {
  if (source.kind === "news") {
    return (
      <div className="source-panel">
        <strong>
          {source.symbol}, news, {source.publisher ?? "Unknown publisher"}
        </strong>
        <span className="muted">
          Published {source.published ?? "—"}, {id}
        </span>
        <span className="source-text">{source.text}</span>
        {source.url ? (
          <a href={source.url} target="_blank" rel="noreferrer">
            Open the article
          </a>
        ) : null}
      </div>
    );
  }
  if (source.values) {
    const entries = Object.entries(source.values).filter(
      ([key]) => key !== "skill",
    );
    return (
      <div className="source-panel">
        <strong>
          {source.symbol},{" "}
          {SKILL_LABELS[source.values.skill] ?? "Price statistics"}
        </strong>
        <span className="muted">{id}</span>
        <table className="stat-table">
          <caption className="sr-only">
            {source.symbol} metrics from {id}
          </caption>
          <tbody>
            {entries.map(([key, value]) => (
              <tr key={key}>
                <th scope="row">{metricLabel(key)}</th>
                <td className="num">{formatMetric(key, value)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }
  return (
    <div className="source-panel">
      <strong>
        {source.symbol},{" "}
        {SECTION_LABELS[source.section] ?? readable(source.section)}
      </strong>
      <span className="muted">
        Filed {source.filed ?? "—"}, filing {source.filing_id ?? "—"}
      </span>
      <span className="source-text">{source.text}</span>
      {source.url ? (
        <a href={source.url} target="_blank" rel="noreferrer">
          Open the SEC filing
        </a>
      ) : null}
    </div>
  );
}

/** Citation ids of one finding. A known id opens its source panel when clicked. */
export function Citations({ ids = [], sources }) {
  const [open, setOpen] = useState(null);
  const shown = open && sources?.[open] ? open : null;
  return (
    <div className="citations">
      <span className="citations-label">Cited:</span>
      <span className="cite-list">
        {ids.map((id) =>
          sources?.[id] ? (
            <button
              type="button"
              key={id}
              className="cite"
              aria-expanded={shown === id}
              title={id}
              onClick={() => setOpen(shown === id ? null : id)}
            >
              {citationLabel(id, sources?.[id])}
            </button>
          ) : (
            <span key={id} className="cite-missing" title={id}>
              {citationLabel(id, null)}
            </span>
          ),
        )}
      </span>
      {shown ? <SourcePanel id={shown} source={sources[shown]} /> : null}
    </div>
  );
}

const RAMP_LIGHT_START = [0xff, 0xff, 0xff];
const RAMP_DARK_START = [0x1d, 0x1d, 0x1f];
const RAMP_END = [0x8e, 0x8e, 0x93];
const LABEL_MIN_WEIGHT = 0.06;

/** Greyscale ramp by weight rank: t 0 is the largest segment, 1 the smallest. */
function rampColour(t, tone) {
  const start = tone === "dark" ? RAMP_LIGHT_START : RAMP_DARK_START;
  const mix = start.map((from, index) =>
    Math.round(from + (RAMP_END[index] - from) * t),
  );
  return mix;
}

/**
 * Stacked bar of holdings sized by weight (flex-grow is the weight itself; this is layout, not
 * displayed maths). Cash is a transparent dashed segment. Labels sit inside large segments on wide
 * screens. The list under the bar always names every segment; entries that are labelled in the bar are
 * hidden above 640px by CSS (alloc-list-item--labelled), and shown on narrow screens where the bar labels are hidden.
 */
export function AllocationBar({
  rows = [],
  cashWeight,
  cashAmount,
  cashLabel = "Cash",
  tone = "light",
}) {
  const segments = rows
    .filter((row) => Number(row.weight) > 0)
    .sort((a, b) => Number(b.weight) - Number(a.weight));
  const cash = Number(cashWeight);
  const cashShown = Number.isFinite(cash) && cash > 0;
  const legend = [];
  const count = segments.length;

  const nodes = segments.map((row, index) => {
    const weight = Number(row.weight);
    const t = count <= 1 ? 0 : index / (count - 1);
    const [red, green] = rampColour(t, tone);
    const name =
      row.name && row.name !== row.symbol
        ? `${row.symbol} (${row.name})`
        : row.symbol;
    const text = `${name}, ${percent(row.weight)}${row.amount !== undefined ? `, ${money(row.amount)}` : ""}`;
    legend.push({
      key: row.symbol,
      text,
      labelled: weight >= LABEL_MIN_WEIGHT,
    });
    // Greys have equal channels, so the red channel is the grey level. Dark text on light greys, white on dark.
    const labelColour = red < 0x80 ? "#ffffff" : "#1d1d1f";
    return (
      <span
        key={row.symbol}
        className="seg"
        role="img"
        aria-label={text}
        title={text}
        style={{
          flexGrow: weight,
          background: `rgb(${red}, ${green}, ${green})`,
          color: labelColour,
        }}
      >
        {weight >= LABEL_MIN_WEIGHT ? (
          <span className="seg-label">
            {row.symbol} {percent(row.weight, 0)}
          </span>
        ) : null}
      </span>
    );
  });

  if (cashShown) {
    const text = `${cashLabel}, ${percent(cashWeight)}${cashAmount !== undefined ? `, ${money(cashAmount)}` : ""}`;
    legend.push({ key: "cash", text, labelled: cash >= LABEL_MIN_WEIGHT });
    nodes.push(
      <span
        key="cash"
        className="seg seg-cash"
        role="img"
        aria-label={text}
        title={text}
        style={{ flexGrow: cash }}
      >
        {cash >= LABEL_MIN_WEIGHT ? (
          <span className="seg-label">
            {cashLabel} {percent(cashWeight, 0)}
          </span>
        ) : null}
      </span>,
    );
  }

  return (
    <div className={`allocation-bar tone-${tone}`}>
      <div className="bar" role="group" aria-label="Allocation by company">
        {nodes}
      </div>
      {legend.length > 0 ? (
        <ul className="bar-legend">
          {legend.map((item) => (
            <li
              key={item.key}
              className={`alloc-list-item${item.labelled ? " alloc-list-item--labelled" : ""}`}
            >
              {item.text}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

/** Empty state for a page without the data it needs. action is an optional node (e.g. a Button). */
export function EmptyState({ title, body, action }) {
  return (
    <div className="empty-state">
      <h2 className="empty-title">{title}</h2>
      {body ? <p className="lead">{body}</p> : null}
      {action ? <div className="empty-action">{action}</div> : null}
    </div>
  );
}

/** Page heading. The h1 is focusable so the app can move focus to it on route change. */
export function PageHeader({ title, lead }) {
  return (
    <header className="page-header">
      <h1 tabIndex={-1}>{title}</h1>
      {lead ? <p className="lead">{lead}</p> : null}
    </header>
  );
}
