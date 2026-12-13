// Part 1, the problem: the title screen (1), the overload that the four points make visible (2), and the comparison
// with other systems (3). All numbers and headlines are read from the recorded run.
import { Fragment, type ReactNode } from "react";
import {
  BOARD,
  COMPANIES,
  RUN,
  count,
  pct,
  readableText,
  usd,
  usdBillions,
} from "./data";
import type { SceneProps } from "./model";

const TEAM = [
  "Kanikaram Medara Yashwanth Krishna",
  "Reddygari Pruthvinath Reddy",
  "Mannam Mrudhula",
];

const STANCE_WORD: Record<string, string> = {
  BUY: "Buy",
  HOLD: "Hold",
  AVOID: "Avoid",
};

/** Scene 1: the title, one sentence, the twenty ratings settling into place, and the team as one quiet row. */
export function TitleScene(_props: SceneProps) {
  return (
    <div className="how-title">
      <p className="how-title-about">
        It researches 20 companies from their filings, news and prices, rates
        each one with rules you can read, and builds a $100,000 practice
        portfolio that you approve.
      </p>
      <div
        className="how-settle-grid"
        aria-label="The twenty ratings from the recorded run"
      >
        {BOARD.map((row, index) => (
          <div
            key={row.symbol}
            className={`how-settle-tile is-${row.stance.toLowerCase()}`}
            style={{ animationDelay: `${index * 70}ms` }}
          >
            <span className="how-settle-symbol">{row.symbol}</span>
            <span className="how-settle-stance">
              <span className="how-settle-mark" aria-hidden="true" />
              {STANCE_WORD[row.stance] ?? row.stance}
            </span>
          </div>
        ))}
      </div>
      <div className="how-title-foot">
        <p>
          <span className="how-title-label">Team</span>
          {TEAM.map((name) => (
            <span key={name} className="how-title-name">
              {name}
            </span>
          ))}
        </p>
        <p>
          <span className="how-title-label">Guide</span>
          <span className="how-title-name">
            Dr. Anil Kumar, Assistant Professor
          </span>
        </p>
        <p className="how-title-college">
          Major project phase 1, Department of CSE (AI &amp; ML), CMR College of
          Engineering &amp; Technology, batch 91 (2026–2027).
        </p>
      </div>
    </div>
  );
}

// Fragments taken from the recorded data for Linde: real headlines, a real filing sentence, real figures and prices.
const LIN = COMPANIES.LIN;
const linNews = LIN?.findings
  .flatMap((finding) => finding.sources)
  .find((source) => source.kind === "news");
const linFilings =
  LIN?.findings
    .flatMap((finding) => finding.sources)
    .filter((source) => source.kind === "filing") ?? [];

/** A real sentence from a Linde 10-K passage, cut to a short fragment. Falls back to the start of the first passage. */
function filingFragment(): { title: string; text: string } {
  for (const source of linFilings) {
    const at = source.detail.indexOf("Sales of");
    if (at >= 0) {
      const end = source.detail.indexOf(". ", at);
      return {
        title: readableText(source.title),
        text:
          end >= 0
            ? source.detail.slice(at, end + 1)
            : `${source.detail.slice(at, at + 118).trimEnd()}…`,
      };
    }
  }
  const first = linFilings[0];
  return {
    title: readableText(first?.title ?? "10-K passage"),
    text: `${(first?.detail ?? "").slice(0, 118).trimEnd()}…`,
  };
}

const FILING = filingFragment();

/** Linde's recorded daily closes as one polyline in a 300 by 56 box (higher close, higher line). */
const closesLine = (() => {
  const closes = (LIN?.closes ?? []).map((point) => Number(point[1]));
  if (closes.length < 2) return "";
  const low = Math.min(...closes);
  const high = Math.max(...closes);
  const span = high - low || 1;
  return closes
    .map(
      (close, index) =>
        `${((index / (closes.length - 1)) * 300).toFixed(1)},${(54 - ((close - low) / span) * 50).toFixed(1)}`,
    )
    .join(" ");
})();

/** The four evidence groups, one per corner, in the order they appear on screen. */
type Corner = "filing" | "news" | "figures" | "prices";

const GROUP_LABEL: Record<Corner, string> = {
  filing: "Annual report (10-K)",
  news: "News",
  figures: "Financial figures (SEC)",
  prices: "Daily prices, one year",
};

const POINTS = [
  "Information is scattered across four places, and the 10-K sits apart from the news.",
  "There is too much of it: up to 20 news items per company, and hundreds of thousands of price candles.",
  "Many AI tools give an answer without showing where it came from.",
  "Most systems do one task only: find the information, judge it, or allocate the money.",
];

const TOOLS: { name: string; text: string }[] = [
  { name: "Find", text: "Reads the filings and the news" },
  { name: "Judge", text: "Judges the four areas, each with a reason" },
  { name: "Allocate", text: "Splits the money inside the limits" },
];

/** One evidence group in its corner. From step 2 it is a stack of copies with a count under it. */
function EvidenceGroup({
  corner,
  stacked,
  count: countText,
  children,
}: {
  corner: Corner;
  stacked: boolean;
  count: string;
  children: ReactNode;
}) {
  return (
    <div className={`how-group is-${corner}${stacked ? " is-stacked" : ""}`}>
      <p className="how-group-label">{GROUP_LABEL[corner]}</p>
      <div className="how-group-card">{children}</div>
      {stacked ? <p className="how-group-count">{countText}</p> : null}
    </div>
  );
}

/** Scene 2: the overload made visible. The company sits in the centre; each point changes the picture. */
export function ScatteredScene({ step }: SceneProps) {
  const stacked = step >= 1;
  const separate = step >= 3;
  const stance = LIN ? (STANCE_WORD[LIN.stance] ?? LIN.stance) : "";
  return (
    <div className="how-scatter">
      <div className="how-scatter-visual">
        <EvidenceGroup
          corner="filing"
          stacked={stacked}
          count={`${count(RUN.stats.filing_passages)} filing passages stored`}
        >
          <p className="how-frag-title">{FILING.title}</p>
          <p className="how-frag-text">{FILING.text.trimEnd()}</p>
        </EvidenceGroup>
        <EvidenceGroup
          corner="news"
          stacked={stacked}
          count={`${LIN?.news_count ?? 0} news items for ${LIN?.name ?? "Linde"}`}
        >
          <p className="how-frag-title">{readableText(linNews?.title ?? "")}</p>
          <p className="how-frag-text">{readableText(linNews?.detail ?? "")}</p>
        </EvidenceGroup>
        <EvidenceGroup
          corner="figures"
          stacked={stacked}
          count="5 figures for each company"
        >
          <p className="how-frag-line-text">
            Revenue {usdBillions(LIN?.fundamentals.revenue_latest ?? 0)}, up{" "}
            {pct(LIN?.fundamentals.revenue_growth ?? 0)}
          </p>
          <p className="how-frag-text">
            Debt to equity {(LIN?.fundamentals.debt_to_equity ?? 0).toFixed(2)}
          </p>
        </EvidenceGroup>
        <EvidenceGroup
          corner="prices"
          stacked={stacked}
          count={`${count(RUN.stats.price_bars)} price candles stored`}
        >
          <p className="how-frag-line-text">
            Close {usd(LIN?.technicals.last_close ?? 0)}
          </p>
          <svg
            viewBox="0 0 300 56"
            preserveAspectRatio="none"
            className="how-frag-line"
            aria-hidden="true"
          >
            <polyline points={closesLine} />
          </svg>
        </EvidenceGroup>

        <div className="how-scatter-centre">
          {separate ? null : <p className="how-hub">{LIN?.name ?? "Linde"}</p>}
          {step === 2 ? (
            <div className="how-bubble">
              <p className="how-bubble-tag">Illustration</p>
              <p className="how-bubble-text">
                {`${LIN?.name ?? "Linde"}: ${stance} with ${LIN?.confidence ?? ""} confidence.`}
              </p>
              <p className="how-bubble-missing">Source: none shown</p>
            </div>
          ) : null}
          {separate ? (
            <ol className="how-tools" aria-label="Three separate tools">
              {TOOLS.map((tool, index) => (
                <Fragment key={tool.name}>
                  {index > 0 ? (
                    <li className="how-tool-gap" aria-hidden="true">
                      <span>no link between them</span>
                    </li>
                  ) : null}
                  <li className="how-tool">
                    <strong>{tool.name}</strong>
                    <span>{tool.text}</span>
                  </li>
                </Fragment>
              ))}
            </ol>
          ) : null}
        </div>
      </div>
      <p className="how-scatter-point" aria-live="polite">
        {POINTS[step] ?? POINTS[0]}
      </p>
    </div>
  );
}

const SYSTEMS = ["FinAgent", "HARLF", "MAMA", "Agent of Odds"];

const ROWS: { row: string; values: string[] }[] = [
  {
    row: "Financial document research",
    values: ["Limited", "Limited", "No", "Yes: searches company filings"],
  },
  {
    row: "Risk assessment",
    values: [
      "Trading risk metrics",
      "Yes",
      "Yes",
      "Yes: inside the Portfolio & Risk Manager",
    ],
  },
  {
    row: "Investor personalization",
    values: [
      "No",
      "Limited",
      "No",
      "Partly: risk level now; amount and time frame planned",
    ],
  },
  {
    row: "Evidence-based reasoning",
    values: [
      "Reasoning provided",
      "Limited",
      "No",
      "Yes: every finding cites its source",
    ],
  },
  {
    row: "Research and portfolio in one flow",
    values: ["No", "Partial", "Partial", "Yes"],
  },
];

type Mark = "yes" | "partial" | "no" | "other";

/** Reads the mark from the wording. Free-text cells (not a yes or no) are shown as they are, with no mark. */
function markOf(text: string): Mark {
  if (/^Yes\b/.test(text)) return "yes";
  if (/^(Partly|Partial|Limited)\b/.test(text)) return "partial";
  if (/^No\b/.test(text)) return "no";
  return "other";
}

const MARK_SYMBOL: Record<Mark, string> = {
  yes: "✓",
  partial: "◐",
  no: "✕",
  other: "–",
};

/** Scene 3: five rows from the Phase-1 literature review. Mark and word share one line; the last column is the widest. */
export function CompareScene(_props: SceneProps) {
  return (
    <div className="how-compare">
      <table className="how-table how-compare-table">
        <caption className="how-visually-hidden">
          Comparison with three other systems
        </caption>
        <colgroup>
          <col className="how-compare-label-col" />
          <col className="how-compare-col" />
          <col className="how-compare-col" />
          <col className="how-compare-col" />
          <col className="how-compare-ours-col" />
        </colgroup>
        <thead>
          <tr>
            <th scope="col">Feature</th>
            {SYSTEMS.map((name, index) => (
              <th
                scope="col"
                key={name}
                className={index === 3 ? "is-ours" : ""}
              >
                {name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {ROWS.map((item) => (
            <tr key={item.row}>
              <th scope="row">{item.row}</th>
              {item.values.map((value, index) => {
                const mark = markOf(value);
                return (
                  <td
                    key={`${item.row}-${index}`}
                    className={`is-${mark}${index === 3 ? " is-ours" : ""}`}
                  >
                    <span className="how-mark" aria-hidden="true">
                      {MARK_SYMBOL[mark]}
                    </span>
                    <span>{value}</span>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <div className="how-compare-foot">
        <p className="how-caption">
          Other systems: from our Phase-1 literature review. Agent of Odds: as
          built.
        </p>
        <p className="how-legend-row how-small">
          <span>✓ yes</span>
          <span>◐ partly</span>
          <span>✕ no</span>
          <span>– free text, not a yes or no</span>
        </p>
      </div>
    </div>
  );
}
