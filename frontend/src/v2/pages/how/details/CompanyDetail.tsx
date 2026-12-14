// "Follow one company": the five steps a recorded company goes through, from research to your decision.
import { Fragment, useState } from "react";
import type { CSSProperties, ReactNode } from "react";
import { FEATURED, PURCHASE_DATE, pct, type Featured } from "../data";
import { positiveCount, type Area } from "../rules";
import type { DetailProps } from "../deck/contract";
import {
  CASH_SHARE,
  HOLDINGS,
  MAX_ONE_COMPANY,
  PORTFOLIO_VOLATILITY,
  RECORDED_CHECKS,
  companyView,
  type CompanyView,
} from "./detailData";
import {
  JUDGEMENT_COLOUR,
  JUDGEMENT_WORD,
  STANCE_COLOUR,
  STANCE_WORD,
  Tag,
  capitalise,
  money,
} from "./common";

const STEPS = [
  "Research",
  "Rating",
  "Portfolio & risk",
  "Critic",
  "You decide",
];

const COMPANY_NAME: Record<Featured, string> = {
  AAPL: "Apple",
  MSFT: "Microsoft",
  XOM: "Exxon Mobil",
};

const AREAS: { area: Area; label: string }[] = [
  { area: "fundamentals", label: "Fundamentals" },
  { area: "news", label: "News" },
  { area: "technicals", label: "Price trend" },
  { area: "market_context", label: "Market" },
];

const CRITIC_ROWS: { check: string; label: string; kind: "ai" | "py" }[] = [
  { check: "evidence_support", label: "Claims match the sources", kind: "ai" },
  { check: "skill_coverage", label: "All four areas covered", kind: "ai" },
  {
    check: "stance_consistency",
    label: "Ratings fit the findings",
    kind: "ai",
  },
  { check: "risk_disclosure", label: "Risks are stated", kind: "ai" },
  { check: "portfolio_fit", label: "Portfolio fits the research", kind: "ai" },
  { check: "constraints", label: "Within the risk limits", kind: "py" },
];

const up = (value: number) => (value > 0 ? "up" : "down");
const signed = (value: number) => (value > 0 ? "+" : "−");

/** Plain-language share of the swing: against, on its own, or with the market. */
function movement(correlation: number): string {
  if (correlation < -0.1) return "It tends to move against the market";
  if (correlation <= 0.2) return "It moves largely on its own";
  return "It tends to move with the market";
}

/** Rating sentence without its "Buy:" prefix, in sentence case. */
function reasonText(view: CompanyView): string {
  return capitalise(view.ratingReason.replace(/^\w+: /, ""));
}

/** One label and value row. Wide rows have no value column. */
function Kv({
  label,
  value,
  wide,
}: {
  label: string;
  value?: ReactNode;
  wide?: boolean;
}) {
  return (
    <div className={`dd-kv${wide ? " dd-kv--wide" : ""}`}>
      <span>{label}</span>
      {value !== undefined && <b>{value}</b>}
    </div>
  );
}

function ResearchStep({ view }: { view: CompanyView }) {
  return (
    <>
      {AREAS.map(({ area, label }, index) => {
        const judgement = view.areas[area];
        return (
          <div
            key={area}
            className="dd-research-row"
            style={{ top: 300 + index * 118 }}
          >
            <span className="dd-research-name">{label}</span>
            <span className="dd-research-evidence">{evidence(view, area)}</span>
            <span
              className="dd-research-judgement"
              style={{ color: JUDGEMENT_COLOUR[judgement] }}
            >
              {JUDGEMENT_WORD[judgement]}
            </span>
            <span className="dd-research-tags">
              <Tag kind="ai">AI</Tag>
              {area === "news" ? null : <Tag kind="py">Python re-checks</Tag>}
            </span>
          </div>
        );
      })}
    </>
  );
}

function evidence(view: CompanyView, area: Area): ReactNode {
  if (area === "fundamentals")
    return (
      <>
        Revenue {up(view.revenueGrowth)}{" "}
        <b>{Math.abs(view.revenueGrowth * 100).toFixed(1)}%</b>, profit{" "}
        {up(view.netIncomeGrowth)}{" "}
        <b>{Math.abs(view.netIncomeGrowth * 100).toFixed(0)}%</b>
      </>
    );
  if (area === "news")
    return (
      <>
        <b>{view.headlines}</b> headlines read
      </>
    );
  if (area === "technicals")
    return (
      <>
        Last price <b>${view.close.toFixed(2)}</b>, 50-day average{" "}
        <b>${view.sma50.toFixed(2)}</b>
      </>
    );
  return (
    <>
      <b>
        {signed(view.return12m)}
        {Math.abs(view.return12m * 100).toFixed(1)}%
      </b>{" "}
      in a year. The market, <b>+{(view.benchmark12m * 100).toFixed(1)}%</b>
    </>
  );
}

function RatingStep({ view }: { view: CompanyView }) {
  const fundamentals = view.areas.fundamentals;
  const positives = positiveCount(view.areas);
  const questions: { text: string; answer: string }[] = [
    {
      text: "Negative fundamentals, or a serious risk?",
      answer: fundamentals === "negative" ? "Yes" : "No",
    },
    {
      text: "Fundamentals positive?",
      answer: fundamentals === "positive" ? "Yes" : "No",
    },
    {
      text: "At least 3 of 4 areas positive?",
      answer: `${positives >= 3 ? "Yes" : "No"}, ${positives}`,
    },
  ];
  const colour = STANCE_COLOUR[view.stance];
  return (
    <>
      <div className="dd-two-left">
        {questions.map((question, index) =>
          fundamentals === "negative" && index > 0 ? (
            <div key={question.text} className="dd-kv dd-kv--dim">
              <span>{question.text}</span>
              <span>Not needed</span>
            </div>
          ) : (
            <Kv
              key={question.text}
              label={question.text}
              value={question.answer}
            />
          ),
        )}
        <p className="dd-say dd-say--gap dd-say--note">
          Python answers three fixed questions. The AI cannot choose the rating.
        </p>
      </div>
      <div
        className="dd-rating-box"
        style={{ background: colour.bg, color: colour.ink }}
      >
        <div className="dd-rating-word">{STANCE_WORD[view.stance]}</div>
        <p className="dd-rating-reason">{reasonText(view)}</p>
      </div>
    </>
  );
}

function PortfolioStep({ view }: { view: CompanyView }) {
  const colour = STANCE_COLOUR[view.stance];
  const out = view.amount === null;
  let x = 80;
  const segments = [
    ...HOLDINGS.map((row) => ({ symbol: row.symbol, weight: row.weight })),
    { symbol: "Cash", weight: CASH_SHARE },
  ];
  return (
    <>
      {segments.map((segment) => {
        const width = segment.weight * 1440;
        const left = x;
        x += width;
        const isView = segment.symbol === view.symbol;
        const isCash = segment.symbol === "Cash";
        const className = isView
          ? "dd-bar dd-bar--picked"
          : isCash
            ? "dd-bar dd-bar--cash"
            : "dd-bar dd-bar--other";
        const style: CSSProperties = isView
          ? {
              left,
              width: Math.max(1, width - 3),
              background: colour.bg,
              color: colour.ink,
            }
          : { left, width: Math.max(1, width - 3) };
        // A narrow picked slice cannot hold its ticker, so the ticker sits under it.
        const under = isView && width <= 70;
        return (
          <Fragment key={segment.symbol}>
            <div className={className} style={style}>
              {width > 70 ? (
                isCash ? (
                  <span className="dd-bar-chip">Cash</span>
                ) : (
                  segment.symbol
                )
              ) : null}
            </div>
            {under ? (
              <div
                className="dd-bar-under"
                style={{ left: left - 10, width: Math.max(width, 80) }}
              >
                {segment.symbol}
              </div>
            ) : null}
          </Fragment>
        );
      })}
      <div className="dd-portfolio-left">
        {out ? (
          <p className="dd-say">
            <b>{view.name} is left out before the split</b>
            Python removes every company rated Avoid, so it gets no money.
          </p>
        ) : (
          <>
            <Kv label="Share of the $100,000" value={pct(view.weight)} />
            <Kv
              label="Limit for one company"
              value={`${Math.round(MAX_ONE_COMPANY * 100)}% at most`}
            />
            <Kv label="Money" value={money(view.amount ?? 0)} />
          </>
        )}
      </div>
      <div className="dd-portfolio-right">
        <Kv label={`${view.name}'s yearly swing`} value={pct(view.swing)} />
        <Kv
          label="Whole portfolio's yearly swing"
          value={pct(PORTFOLIO_VOLATILITY)}
        />
        <Kv label={movement(view.correlation)} value={undefined} wide />
      </div>
      <p className="dd-portfolio-note">
        Python picks the mix with the lowest overall swing. The AI then explains
        it.
      </p>
    </>
  );
}

/** The Critic's remark about this company, from the recorded critic notes; other companies have none. */
function criticNote(view: CompanyView): { heading: string; text: string } {
  if (view.symbol === "AAPL")
    return {
      heading: "A note about Apple",
      text: "The explanation called its market sensitivity “low”. The Critic checked the figure and accepted it.",
    };
  if (view.symbol === "MSFT")
    return {
      heading: "A note about Microsoft",
      text: `The explanation called ${pct(view.weight)} a “meaningful weight”. The Critic marked the wording as minor.`,
    };
  return {
    heading: `Nothing raised about ${view.name}`,
    text: "The concern is about other companies: rated Buy, but given no money.",
  };
}

function CriticStep({ view }: { view: CompanyView }) {
  const note = criticNote(view);
  return (
    <>
      <div className="dd-two-left">
        {CRITIC_ROWS.map((row) => {
          const record = RECORDED_CHECKS.find(
            (item) => item.name === row.check,
          );
          const passed = record?.result === "pass";
          return (
            <div key={row.check} className="dd-critic-row">
              <span>
                <Tag kind={row.kind}>{row.kind === "ai" ? "AI" : "Python"}</Tag>
              </span>
              <span className="dd-critic-text">{row.label}</span>
              <b className={passed ? "dd-pass" : "dd-concern"}>
                {record === undefined
                  ? "Not recorded"
                  : passed
                    ? "✓ Pass"
                    : "! Concern"}
              </b>
            </div>
          );
        })}
      </div>
      <div className="dd-critic-right">
        <p className="dd-say">
          <b>{note.heading}</b>
          {note.text}
        </p>
        <p className="dd-say dd-say--gap dd-say--decision">
          <b>Decision: approved</b>
          Weak work goes back once. This run did not need it.
        </p>
      </div>
    </>
  );
}

function DecideStep({ view }: { view: CompanyView }) {
  if (view.amount === null || view.shares === null) {
    return (
      <div className="dd-decide dd-decide--out">
        <div className="dd-decide-word">Not bought</div>
        <p className="dd-decide-text">
          You approve the portfolio without {view.name}. The research is still
          saved, so you can see why.
        </p>
      </div>
    );
  }
  return (
    <div className="dd-decide dd-decide--you">
      <p className="dd-decide-lead">You approve, then {view.name} is bought</p>
      <div className="dd-decide-money">{money(view.amount)}</div>
      <p className="dd-decide-text">
        {view.shares.toFixed(2)} shares at $
        {(view.amount / view.shares).toFixed(2)}, the {PURCHASE_DATE} close
        <br />
        Practice money only
      </p>
    </div>
  );
}

export function CompanyDetail({ step, setStep }: DetailProps) {
  const [symbol, setSymbol] = useState<Featured>("AAPL");
  const view = companyView(symbol);
  const current = Math.min(Math.max(step, 0), STEPS.length - 1);
  const leftOut = view.amount === null;

  return (
    <div className="dd-screen">
      <h1 className="dd-title dd-title--narrow">Follow one company</h1>

      <div
        className="dd-pick dd-pick--corner"
        role="group"
        aria-label="Company"
      >
        {FEATURED.map((item) => (
          <button
            key={item}
            type="button"
            aria-pressed={item === symbol}
            onClick={() => setSymbol(item)}
          >
            {COMPANY_NAME[item]}
          </button>
        ))}
      </div>

      <div className="dd-rail-row" role="group" aria-label="Steps">
        {STEPS.map((label, index) => (
          <button
            key={label}
            type="button"
            className={`dd-rail dd-rail--${index}${leftOut && index > 2 ? " dd-rail--off" : ""}`}
            style={{ left: 80 + index * 290 }}
            aria-pressed={index === current}
            onClick={() => setStep(index)}
          >
            {index + 1}. {label}
          </button>
        ))}
      </div>

      <div className="dd-path">
        {current === 0 && <ResearchStep view={view} />}
        {current === 1 && <RatingStep view={view} />}
        {current === 2 && <PortfolioStep view={view} />}
        {current === 3 && <CriticStep view={view} />}
        {current === 4 && <DecideStep view={view} />}
      </div>
    </div>
  );
}
