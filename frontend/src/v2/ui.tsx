import { useState, type MouseEvent, type ReactNode } from "react";
import {
  isNewsSource,
  isToolSource,
  type Confidence,
  type Judgement,
  type Source,
  type Stance,
  type ToolSource,
} from "./types";
import {
  CHECK_RESULT_TEXT,
  JUDGEMENT_TEXT,
  SKILL_LABELS,
  citationLabel,
  formatMetric,
  metricLabel,
  ratingWord,
  readable,
  stanceKey,
  type Tone,
} from "./format";

// Shared primitives for the desktop dashboard. Colour is never the only signal: every mark has a word.

const PATHS = {
  home: "M3 11l9-7 9 7v9h-6v-6H9v6H3z",
  company: "M4 19V9m5 10V5m5 14v-7m5 7V8",
  agents:
    "M12 4a3 3 0 110 6 3 3 0 010-6zM5 14a2.5 2.5 0 110 5 2.5 2.5 0 010-5zm14 0a2.5 2.5 0 110 5 2.5 2.5 0 010-5zM10 9l-4 5m8-5l4 5",
  portfolio: "M12 3v9h9A9 9 0 1112 3z",
  usage: "M4 20h16M6 16l4-5 3 3 5-8",
  how: "M12 17v-5m0-4v.1M3 12a9 9 0 1018 0 9 9 0 00-18 0z",
  read: "M4 5h7v15H4zM13 5h7v15h-7z",
  scale: "M12 4v16M5 8h14M5 8l-2 6h5zM19 8l-3 6h5z",
  eye: "M3 12s3-6 9-6 9 6 9 6-3 6-9 6-9-6-9-6zm9-2a2 2 0 100 4 2 2 0 000-4z",
  up: "M12 19V5m-6 6l6-6 6 6",
  down: "M12 5v14m-6-6l6 6 6-6",
  mixed: "M5 9h14M5 15h14",
  nodata: "M6 12h12",
  search: "M11 4a7 7 0 100 14 7 7 0 000-14zm5 12l4 4",
  signout: "M10 4H5v16h5M14 8l4 4-4 4M18 12H9",
  sun: "M12 8a4 4 0 100 8 4 4 0 000-8zM12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4",
  moon: "M20 14.5A8 8 0 019.5 4a8 8 0 1010.5 10.5z",
};

export type IconName = keyof typeof PATHS;
export type Theme = "dark" | "light";
export type NoticeTone = "info" | "error";
export type ButtonKind = "primary" | "secondary" | "link";

export interface IconProps {
  name: IconName;
  label?: string;
  className?: string;
}

export interface ThemeButtonProps {
  theme: Theme;
  onToggle: () => void;
}

export interface ButtonProps {
  kind?: ButtonKind;
  href?: string;
  onClick?: (event: MouseEvent<HTMLElement>) => void;
  disabled?: boolean;
  type?: "button" | "submit" | "reset";
  children?: ReactNode;
  className?: string;
}

export interface RatingProps {
  stance: Stance | string | null | undefined;
  confidence?: Confidence | null;
  showConfidence?: boolean;
}

export interface JudgementProps {
  value: Judgement | string | null | undefined;
}

export interface CheckResultProps {
  result: string;
}

export interface StatusTextProps {
  tone?: Tone;
  children?: ReactNode;
}

export interface NoticeProps {
  tone?: NoticeTone;
  children?: ReactNode;
}

export interface RegionProps {
  title?: ReactNode;
  note?: ReactNode;
  actions?: ReactNode;
  id?: string;
  className?: string;
  labelledBy?: string;
  children?: ReactNode;
}

export interface PageHeaderProps {
  title: ReactNode;
  lead?: ReactNode;
  actions?: ReactNode;
}

export interface EmptyStateProps {
  title: ReactNode;
  body?: ReactNode;
  action?: ReactNode;
}

export interface WeightBarProps {
  fraction: string | number | null | undefined;
  muted?: boolean;
}

export interface SourcePanelProps {
  id: string;
  source: Source;
}

export interface CitationsProps {
  ids?: string[];
  sources?: Record<string, Source>;
}

/** Line icon from the shared path set. Decorative by default; pass label for a meaningful icon. */
export function Icon({ name, label, className = "icon" }: IconProps) {
  return (
    <svg
      className={className}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden={label ? undefined : "true"}
      role={label ? "img" : undefined}
    >
      {label ? <title>{label}</title> : null}
      <path d={PATHS[name] ?? PATHS.home} />
    </svg>
  );
}

/** Theme switch: a sun while the theme is dark (switching makes it light), a moon while it is light. */
export function ThemeButton({ theme, onToggle }: ThemeButtonProps) {
  const toLight = theme === "dark";
  const label = toLight ? "Switch to light theme" : "Switch to dark theme";
  return (
    <button
      type="button"
      className="icon-btn"
      aria-label={label}
      title={label}
      onClick={onToggle}
    >
      <Icon name={toLight ? "sun" : "moon"} />
    </button>
  );
}

/** Button. kind: primary (amber), secondary (outline), link (text). Use href for links that navigate. */
export function Button({
  kind = "primary",
  href,
  onClick,
  disabled = false,
  type = "button",
  children,
  className = "",
}: ButtonProps) {
  const cls = `btn btn-${kind}${className ? ` ${className}` : ""}`;
  if (href) {
    return (
      <a className={cls} href={href} onClick={onClick}>
        {children}
      </a>
    );
  }
  return (
    <button type={type} className={cls} onClick={onClick} disabled={disabled}>
      {children}
    </button>
  );
}

/** Rating mark: Buy is a teal circle, Hold an amber square, Avoid a red diamond, always with the word. */
export function Rating({
  stance,
  confidence,
  showConfidence = false,
}: RatingProps) {
  const key = stanceKey(stance);
  const known = key === "buy" || key === "hold" || key === "avoid";
  return (
    <span className={`rating${known ? ` rating-${key}` : ""}`}>
      <span className="rating-mark" aria-hidden="true" />
      <span className="rating-word">{ratingWord(stance)}</span>
      {showConfidence && confidence ? (
        <span className="rating-confidence">
          {readable(confidence)} confidence
        </span>
      ) : null}
    </span>
  );
}

const JUDGEMENT_ICON: Record<string, IconName> = {
  positive: "up",
  negative: "down",
  mixed: "mixed",
  no_data: "nodata",
};

/** An area judgement: icon and word together, e.g. "▲ Positive" as an icon plus text. */
export function Judgement({ value }: JudgementProps) {
  const key = String(value ?? "");
  const known = JUDGEMENT_TEXT[key] !== undefined;
  return (
    <span className={`judgement judgement-${known ? key : "unknown"}`}>
      <Icon
        name={JUDGEMENT_ICON[key] ?? "nodata"}
        className="icon judgement-icon"
      />
      <span>{known ? JUDGEMENT_TEXT[key] : "Not recorded"}</span>
    </span>
  );
}

const CHECK_TONES: Record<string, Tone> = {
  pass: "good",
  concern: "warn",
  fail: "bad",
};

/** Pass, Concern or Fail with its tone and word. */
export function CheckResult({ result }: CheckResultProps) {
  return (
    <StatusText tone={CHECK_TONES[result] ?? "neutral"}>
      {CHECK_RESULT_TEXT[result] ?? readable(result)}
    </StatusText>
  );
}

/** A status word with a dot. The text always says the status. */
export function StatusText({ tone = "neutral", children }: StatusTextProps) {
  return (
    <span className={`status-text is-${tone}`}>
      <span className="status-dot" aria-hidden="true" />
      {children}
    </span>
  );
}

/** Inline message box. Errors are announced to assistive technology. */
export function Notice({ tone = "info", children }: NoticeProps) {
  return (
    <div
      className={`notice notice-${tone}`}
      role={tone === "error" ? "alert" : undefined}
    >
      {children}
    </div>
  );
}

/** A region of the page: a block split from its neighbours by rules, with a title row. */
export function Region({
  title,
  note,
  actions,
  id,
  className = "",
  labelledBy,
  children,
}: RegionProps) {
  return (
    <section
      id={id}
      className={`region ${className}`.trim()}
      aria-labelledby={labelledBy}
    >
      {title || note || actions ? (
        <div className="region-head">
          {title ? <h2 id={labelledBy}>{title}</h2> : null}
          {note ? <span className="region-note">{note}</span> : null}
          {actions ? <span className="region-actions">{actions}</span> : null}
        </div>
      ) : null}
      {children}
    </section>
  );
}

/** Page heading. The h1 is focusable so the app can move focus to it on route change. */
export function PageHeader({ title, lead, actions }: PageHeaderProps) {
  return (
    <header className="page-header">
      <div>
        <h1 tabIndex={-1}>{title}</h1>
        {lead ? <p className="page-lead">{lead}</p> : null}
      </div>
      {actions ? <div className="page-actions">{actions}</div> : null}
    </header>
  );
}

/** Empty state: what this place is for and what to do next. */
export function EmptyState({ title, body, action }: EmptyStateProps) {
  return (
    <div className="empty">
      <h2 className="empty-title">{title}</h2>
      {body ? <p className="empty-body">{body}</p> : null}
      {action ? <div className="empty-action">{action}</div> : null}
    </div>
  );
}

/** Weight bar. The width is scaled from the API's fraction; nothing is derived. */
export function WeightBar({ fraction, muted = false }: WeightBarProps) {
  const width = Math.max(0, Math.min(1, Number(fraction) || 0)) * 100;
  return (
    <span className={`bar${muted ? " is-muted" : ""}`} aria-hidden="true">
      <span style={{ width: `${width}%` }} />
    </span>
  );
}

const SECTION_LABELS: Record<string, string> = {
  item1: "Item 1 (Business)",
  item1a: "Item 1A (Risk Factors)",
  item7: "Item 7 (MD&A)",
  full: "Full filing text",
};

/** The skill named in a tool source's values, or "" when it has none. */
function skillOf(source: ToolSource): string {
  const skill = source.values.skill;
  return typeof skill === "string" ? skill : "";
}

/** The text behind one citation: a news item, a 10-K passage, or the metrics a tool returned. */
function SourcePanel({ id, source }: SourcePanelProps) {
  if (isNewsSource(source)) {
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
  if (isToolSource(source)) {
    const entries = Object.entries(source.values).filter(
      ([key]) => key !== "skill",
    );
    return (
      <div className="source-panel">
        <strong>
          {source.symbol}, {SKILL_LABELS[skillOf(source)] ?? "Price statistics"}
        </strong>
        <span className="muted">{id}</span>
        <table className="tbl tbl-compact">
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

/** Citation ids of one finding. A known id opens its source panel when clicked (kept from the earlier design). */
export function Citations({ ids = [], sources }: CitationsProps) {
  const [open, setOpen] = useState<string | null>(null);
  const shown = open && sources?.[open] ? open : null;
  const panel = shown ? sources?.[shown] : undefined;
  if (!ids.length) return null;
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
      {shown && panel ? <SourcePanel id={shown} source={panel} /> : null}
    </div>
  );
}
