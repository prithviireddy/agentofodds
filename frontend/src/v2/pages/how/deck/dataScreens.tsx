// Main screens whose words or numbers come from the recorded run (data/exampleRun.json, via facts.ts).
import {
  focus,
  countStance,
  buyWithoutMoney,
  CASH_PCT,
  MAX_CASH_PCT,
  MAX_ONE_PCT,
  MIN_CASH_PCT,
  SWING,
  COST_TEXT,
  CAPITAL_TEXT,
  word,
  modelLabel,
} from "./facts";
import {
  AUTOMATED_TESTS,
  BOARD,
  CHECKS,
  RECORDED_DATE,
  RUN,
  SECONDS,
  areasOf,
} from "../data";
import { at } from "./shared";
import type { Judgement } from "../rules";

/** A polyline through the closes, in a 540 by 90 box. */
function sparkPoints(values: number[]): string {
  const low = Math.min(...values);
  const high = Math.max(...values);
  const last = Math.max(1, values.length - 1);
  return values
    .map((value, i) => {
      const x = (i / last) * 540;
      const y = 86 - ((value - low) / (high - low || 1)) * 82;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
}

/** Real filing text, shortened: the full sentence runs past two lines in this row. */
const REPORT_QUOTE =
  "“R&D expense increased during 2026 … including investments in artificial intelligence”";

export function ProblemScreen() {
  const closes = focus.closes.map((row) => Number(row[1]));
  return (
    <>
      <h1 className="dk-h">
        One company.
        <br />
        Too much to read.
      </h1>
      <div className="dk-row" style={at(400, 290)}>
        <span className="dk-k">Annual report</span>
        <span className="dk-v">{REPORT_QUOTE}</span>
        <span className="dk-v">A 10-K filing</span>
      </div>
      <div className="dk-row" style={at(400, 422)}>
        <span className="dk-k">News</span>
        <span className="dk-v">
          “Apple Stocks Edge Lower as EU Court Hears Its $2 Billion Fine Appeal”
        </span>
        <span className="dk-v">
          <b>{focus.news_count}</b> headlines
        </span>
      </div>
      <div className="dk-row" style={at(400, 554)}>
        <span className="dk-k">Prices</span>
        <svg
          className="dk-spark"
          viewBox="0 0 540 90"
          width={540}
          height={90}
          aria-hidden="true"
        >
          <polyline
            fill="none"
            stroke="currentColor"
            strokeWidth={3}
            points={sparkPoints(closes)}
          />
        </svg>
        <span className="dk-v">
          <b>1 year</b>, daily
        </span>
      </div>
      <div className="dk-row is-last" style={at(400, 686)}>
        <span className="dk-k">Financials</span>
        <span className="dk-v">Revenue, profit, debt, cash flow</span>
        <span className="dk-v">SEC data</span>
      </div>
      <p className="dk-lead" style={{ ...at(80, 560, 270), fontSize: 30 }}>
        Now repeat it for {BOARD.length - 1} more.
      </p>
    </>
  );
}

const JUDGE: Record<Judgement, { text: string; kind: string }> = {
  positive: { text: "▲ Positive", kind: "is-positive" },
  mixed: { text: "= Mixed", kind: "is-mixed" },
  negative: { text: "▼ Negative", kind: "is-negative" },
  no_data: { text: "No data", kind: "is-mixed" },
};

function signed(value: number, capital = false): string {
  const word = value >= 0 ? "up" : "down";
  return capital ? word.charAt(0).toUpperCase() + word.slice(1) : word;
}

function newsWords(judgement: Judgement): string {
  if (judgement === "positive") return "mostly favourable";
  if (judgement === "negative") return "mostly unfavourable";
  return "good and bad";
}

function trendWords(close: number, sma50: number, sma200: number): string {
  if (close > sma50 && close > sma200)
    return "Above its 50-day and 200-day averages";
  if (close < sma50 && close < sma200)
    return "Below its 50-day and 200-day averages";
  return "Between its 50-day and 200-day averages";
}

export function AreasScreen() {
  const areas = areasOf(focus);
  const t = focus.technicals;
  const f = focus.fundamentals;
  const rows = [
    {
      name: "Fundamentals",
      judgement: areas.fundamentals,
      python: true,
      text: (
        <>
          Revenue {signed(f.revenue_growth)}{" "}
          <b>{Math.abs(f.revenue_growth * 100).toFixed(1)}%</b>, profit{" "}
          {signed(f.net_income_latest - f.net_income_prior)}{" "}
          <b>
            {Math.abs(
              (f.net_income_latest / f.net_income_prior - 1) * 100,
            ).toFixed(0)}
            %
          </b>
        </>
      ),
    },
    {
      name: "News",
      judgement: areas.news,
      python: false,
      text: (
        <>
          <b>{focus.news_count}</b> headlines, {newsWords(areas.news)}
        </>
      ),
    },
    {
      name: "Price trend",
      judgement: areas.technicals,
      python: true,
      text: trendWords(t.last_close, t.sma_50, t.sma_200),
    },
    {
      name: "Market",
      judgement: areas.market_context,
      python: true,
      text: (
        <>
          {signed(t.return_12m, true)}{" "}
          <b>{Math.abs(t.return_12m * 100).toFixed(1)}%</b> in a year. The
          market,{" "}
          <b>{Math.abs(focus.market.benchmark_return_12m * 100).toFixed(1)}%</b>
        </>
      ),
    },
  ];
  return (
    <>
      <h1 className="dk-h">
        The Research Analyst
        <br />
        judges four areas
      </h1>
      {rows.map((row, i) => (
        <div
          key={row.name}
          className={`dk-row is-areas${i === rows.length - 1 ? " is-last" : ""}`}
          style={at(400, 290 + i * 132)}
        >
          <span className="dk-k">
            {row.name}
            <br />
            <span className={`dk-judge ${JUDGE[row.judgement].kind}`}>
              {JUDGE[row.judgement].text}
            </span>
          </span>
          <span className="dk-v">{row.text}</span>
          <span className="dk-tags">
            <span className="dk-tag dk-ai">AI</span>
            {row.python ? (
              <span className="dk-tag dk-py">Python re-checks</span>
            ) : null}
          </span>
        </div>
      ))}
      <p className="dk-lead" style={{ ...at(80, 560, 270), fontSize: 28 }}>
        Every claim links to its source.
      </p>
    </>
  );
}

const RULES = [
  {
    name: "Buy",
    stance: "BUY",
    tone: "buy",
    text: "Strong fundamentals, and at least 3 of 4 areas positive",
    left: 80,
    width: 440,
  },
  {
    name: "Hold",
    stance: "HOLD",
    tone: "hold",
    text: "Everything in between",
    left: 580,
    width: 560,
  },
  {
    name: "Avoid",
    stance: "AVOID",
    tone: "avoid",
    text: "Weak fundamentals, or a serious risk",
    left: 1200,
    width: 320,
  },
] as const;

export function RatingsScreen() {
  return (
    <>
      <h1 className="dk-h">Fixed rules give the rating</h1>
      {RULES.map((rule) => (
        <div
          key={rule.stance}
          className={`dk-rule is-${rule.tone}`}
          style={at(rule.left, 200, rule.width)}
        >
          <h2>
            {rule.name}{" "}
            <span className="dk-muted">{countStance(rule.stance)}</span>
          </h2>
          <p>{rule.text}</p>
        </div>
      ))}
      <div className="dk-abs dk-note-line" style={at(80, 812)}>
        <span className="dk-tag dk-py">Python</span>
        <span className="dk-muted">The AI cannot choose the rating.</span>
      </div>
    </>
  );
}

export function MoneyScreen() {
  return (
    <>
      <h1 className="dk-h">Python splits the {CAPITAL_TEXT}</h1>
      <div className="dk-abs dk-lead" style={at(1180, 230, 340)}>
        <span className="dk-num" style={{ fontSize: 104 }}>
          {(SWING * 100).toFixed(1)}%
        </span>
        <br />
        expected yearly swing, the lowest it could find within the limits
      </div>
      <p className="dk-lead" style={{ ...at(1180, 540, 340), fontSize: 30 }}>
        <b>Limits</b>
        <br />
        At most {MAX_ONE_PCT}% in one company
        <br />
        {MIN_CASH_PCT}% to {MAX_CASH_PCT}% in cash
      </p>
      <div
        className="dk-cash"
        style={{ left: 912, top: 200, width: 204, height: 556 }}
      >
        <div className="dk-cash-label">
          Cash
          <br />
          {CASH_PCT}%
        </div>
      </div>
      <p className="dk-note dk-abs" style={at(80, 790)}>
        No money:
      </p>
    </>
  );
}

const CHECK_ROWS = [
  { id: "evidence_support", label: "Claims match the sources", by: "AI" },
  { id: "skill_coverage", label: "All four areas covered", by: "AI" },
  { id: "stance_consistency", label: "Ratings fit the findings", by: "AI" },
  { id: "risk_disclosure", label: "Risks are stated", by: "AI" },
  { id: "constraints", label: "Within the risk limits", by: "Python" },
  { id: "portfolio_fit", label: "Portfolio fits the research", by: "AI" },
] as const;

export function CriticScreen() {
  const gap = buyWithoutMoney.length;
  return (
    <>
      <h1 className="dk-h">The Critic checks the work</h1>
      {CHECK_ROWS.map((row, i) => {
        const check = CHECKS.find((item) => item.name === row.id);
        const pass = check?.result === "pass";
        return (
          <div
            key={row.id}
            className="dk-check"
            style={at(80, 200 + i * 98, 780)}
          >
            <span>
              <span className={`dk-tag ${row.by === "AI" ? "dk-ai" : "dk-py"}`}>
                {row.by}
              </span>
            </span>
            <span className="dk-check-label">{row.label}</span>
            <span
              className={`dk-check-result ${pass ? "is-pass" : "is-concern"}`}
            >
              {pass ? "✓ Pass" : "! Concern"}
            </span>
          </div>
        );
      })}
      <div className="dk-col dk-abs" style={at(960, 200, 560)}>
        <h2>It found a real gap</h2>
        <p style={{ fontSize: 32 }}>
          {word(gap)} {gap === 1 ? "company" : "companies"} rated Buy received
          no money, and the portfolio did not say why.
        </p>
      </div>
      <p className="dk-lead" style={{ ...at(960, 660, 560), fontSize: 30 }}>
        {RUN.decision === "APPROVE"
          ? "It still approved the run, and reported the concern."
          : `Recorded decision: ${RUN.decision}.`}
      </p>
    </>
  );
}

const STATS: [string, string][] = [
  [`${SECONDS} s`, `to research ${BOARD.length} companies`],
  [COST_TEXT, "AI cost for the whole run"],
  ["19 of 20", "ratings unchanged when repeated"],
  [String(AUTOMATED_TESTS), "automated tests passing"],
];

export function MeasuredScreen() {
  return (
    <>
      <h1 className="dk-h">What we measured</h1>
      {STATS.map(([value, caption], i) => (
        <div
          key={caption}
          className="dk-stat"
          style={at(80 + (i % 2) * 740, 230 + Math.floor(i / 2) * 280, 700)}
        >
          <div className="dk-num">{value}</div>
          <div className="dk-cap">{caption}</div>
        </div>
      ))}
      <p className="dk-lead" style={{ ...at(80, 800), fontSize: 24 }}>
        Recorded run, {RECORDED_DATE}, {BOARD.length} companies on{" "}
        {modelLabel(RUN.model)}
      </p>
    </>
  );
}
