// Part 5, why you can trust it: the rating rules you can try (10), the sources behind a claim (11), and the limits the
// AI is not allowed to cross (12).
import { useMemo, useState } from "react";
import { Rating } from "../../ui";
import {
  COMPANIES,
  CUTOFF_DATE,
  FEATURED,
  readableText,
  areasOf,
  company,
  usd,
  usdBillions,
  signedPct,
  type Company,
  type Featured,
} from "./data";
import {
  deriveConfidence,
  deriveStance,
  ratingReason,
  type Area,
  type Areas,
  type Judgement as JudgementCode,
} from "./rules";
import type { SceneProps } from "./model";
import { CompanyPicker, Who } from "./shared";
import type { WhoKind } from "./model";

const RULE_AREAS: { key: Area; label: string }[] = [
  { key: "fundamentals", label: "Fundamentals" },
  { key: "news", label: "News" },
  { key: "technicals", label: "Price trend" },
  { key: "market_context", label: "Market" },
];

const OPTIONS: { value: JudgementCode; label: string }[] = [
  { value: "positive", label: "Positive" },
  { value: "mixed", label: "Mixed" },
  { value: "negative", label: "Negative" },
  { value: "no_data", label: "No data" },
];

const CONFIDENCE_TEXT = { high: "High", medium: "Medium", low: "Low" } as const;

/** Scene 10: four switches and a serious-risk switch. The rating and its reason update at once. */
export function RulesScene(_props: SceneProps) {
  const [areas, setAreas] = useState<Areas>(() => areasOf(company("LIN")));
  const [risk, setRisk] = useState(false);
  const [preset, setPreset] = useState<Featured | null>("LIN");

  const stance = deriveStance(areas, risk);
  const confidence = deriveConfidence(areas);
  const reason = ratingReason(areas, risk, stance);

  const choose = (area: Area, value: JudgementCode) => {
    setAreas((current) => ({ ...current, [area]: value }));
    setPreset(null);
  };
  const loadPreset = (symbol: Featured) => {
    setAreas(areasOf(company(symbol)));
    setRisk(false);
    setPreset(symbol);
  };

  return (
    <div className="how-rules">
      <div className="how-rules-inputs">
        <div className="how-presets" role="group" aria-label="Load a company">
          <span className="how-small">Load a company:</span>
          {FEATURED.map((symbol) => (
            <button
              key={symbol}
              type="button"
              className="how-button"
              aria-pressed={preset === symbol}
              onClick={() => loadPreset(symbol)}
            >
              {COMPANIES[symbol]?.name ?? symbol}
            </button>
          ))}
        </div>
        {RULE_AREAS.map((item) => (
          <div key={item.key} className="how-rule-switch">
            <span className="how-rule-name">{item.label}</span>
            <div
              className="how-segments"
              role="group"
              aria-label={`${item.label} judgement`}
            >
              {OPTIONS.map((option) => (
                <button
                  key={option.value}
                  type="button"
                  className="how-segment"
                  aria-pressed={areas[item.key] === option.value}
                  onClick={() => choose(item.key, option.value)}
                >
                  {option.label}
                </button>
              ))}
            </div>
          </div>
        ))}
        <div className="how-rule-switch">
          <span className="how-rule-name">Serious risk reported</span>
          <button
            type="button"
            className="how-button"
            role="switch"
            aria-checked={risk}
            onClick={() => {
              setRisk((value) => !value);
              setPreset(null);
            }}
          >
            {risk ? "Yes" : "No"}
          </button>
        </div>
      </div>

      <div className="how-rules-output" aria-live="polite">
        <p className="how-rules-label">Rating</p>
        <p className="how-rules-rating">
          <Rating stance={stance} confidence={confidence} />
        </p>
        <p className="how-rules-confidence">
          {CONFIDENCE_TEXT[confidence]} confidence
        </p>
        <p className="how-rules-reason">{reason}</p>
        <p className="how-small">
          Buy needs positive fundamentals, at least 3 positive areas and no
          serious risk. Avoid: negative fundamentals or a serious risk.
          Otherwise Hold. Confidence is High when all four areas have data and
          at least 3 agree; Low when two or more have no data.
        </p>
        <p className="how-small">
          The same rules as backend/app/agents/rating.py. Checked against it for
          all 512 combinations of inputs.
        </p>
      </div>
    </div>
  );
}

/** The figures a "figures" source is built from, read from the recorded company. */
function figuresFor(item: Company, sourceId: string): [string, string][] {
  if (sourceId.includes("fundamentals")) {
    const f = item.fundamentals;
    return [
      ["Revenue, latest year", usdBillions(f.revenue_latest)],
      ["Revenue, year before", usdBillions(f.revenue_prior)],
      ["Net income, latest year", usdBillions(f.net_income_latest)],
      ["Net income, year before", usdBillions(f.net_income_prior)],
      ["Debt to equity", f.debt_to_equity.toFixed(2)],
    ];
  }
  if (sourceId.includes("technicals")) {
    const t = item.technicals;
    return [
      ["Last close", usd(t.last_close)],
      ["50-day average", usd(t.sma_50)],
      ["200-day average", usd(t.sma_200)],
      ["Return over 6 months", signedPct(t.return_6m)],
    ];
  }
  const m = item.market;
  return [
    ["Return over 12 months", signedPct(item.technicals.return_12m)],
    ["SPY, over 12 months", signedPct(m.benchmark_return_12m)],
    ["Beta (sensitivity to the market)", m.beta.toFixed(2)],
  ];
}

const KIND_TEXT: Record<string, string> = {
  filing: "Passage from the 10-K filing",
  news: "News headline",
  figures: "Figures from the recorded data",
};

/** Scene 11: a real finding; selecting it shows the filing passage, headline or figures it came from. */
export function SourcesScene(_props: SceneProps) {
  const [symbol, setSymbol] = useState<Featured>("LIN");
  const item = company(symbol);
  const [chosen, setChosen] = useState(0);
  const finding = item.findings[chosen] ?? item.findings[0];
  const source = useMemo(() => finding?.sources[0], [finding]);
  return (
    <div className="how-sources">
      <CompanyPicker
        value={symbol}
        onChange={(next) => {
          setSymbol(next);
          setChosen(0);
        }}
        label="Choose a company"
      />
      <div className="how-sources-body">
        <ul className="how-finding-list" aria-label="Findings">
          {item.findings.map((entry, index) => (
            <li key={entry.skill}>
              <button
                type="button"
                className="how-finding"
                aria-pressed={index === chosen}
                onClick={() => setChosen(index)}
              >
                <strong>{FINDING_NAME[entry.skill] ?? entry.skill}</strong>
                <span>{readableText(entry.text.split(". ")[0] ?? "")}.</span>
              </button>
            </li>
          ))}
        </ul>
        <div className="how-source-detail" aria-live="polite">
          {source ? (
            <>
              <p className="how-rules-label">
                {KIND_TEXT[source.kind] ?? "Source"}
              </p>
              <p className="how-source-title">{readableText(source.title)}</p>
              {source.kind === "figures" ? (
                <dl className="how-figure-list">
                  {figuresFor(item, source.id).map(([label, value]) => (
                    <div key={label}>
                      <dt>{label}</dt>
                      <dd>{value}</dd>
                    </div>
                  ))}
                </dl>
              ) : (
                <p className="how-passage">
                  {source.detail
                    ? readableText(source.detail)
                    : "No text was stored for this source."}
                </p>
              )}
              <p className="how-small">Source id: {source.id}</p>
            </>
          ) : null}
        </div>
      </div>
    </div>
  );
}

const FINDING_NAME: Record<string, string> = {
  fundamentals: "Fundamentals",
  news: "News",
  technicals: "Price trend",
  market_context: "Market",
};

interface Limit {
  label: string;
  who: WhoKind;
}

/** What the AI does. Each line says what Python does with the same step, so the two columns read the same way. */
const AI_DOES: { label: string; note: string }[] = [
  {
    label: "Judges four areas, with a reason and sources",
    note: "News: the AI's judgement alone. Fundamentals: Python re-checks growth. Price trend and market: fixed number rules override the AI.",
  },
  {
    label: "Explains each weight in plain words",
    note: "Python sets the weight. The AI does not change it.",
  },
  {
    label: "Runs five checks on the research and the portfolio",
    note: "Python adds the limits check. The Critic can send work back once.",
  },
];

const AI_NOT: Limit[] = [
  { label: "Set the weights", who: "python" },
  { label: "Calculate the figures", who: "python" },
  { label: "Choose the final rating", who: "python" },
  {
    label: "Have the last word on growth, price trend or market",
    who: "python",
  },
  { label: "Write the report", who: "python" },
  { label: "Use data after the research date", who: "python" },
  { label: "Buy without your approval", who: "you" },
];

const DONE_BY: Record<string, string> = {
  "Set the weights": "Python optimiser",
  "Calculate the figures": "Python code on the stored data",
  "Choose the final rating": "Fixed Python rules",
  "Final say on growth, price trend or market":
    "Python re-checks, with fixed number rules",
  "Write the report": "Assembled in Python from the saved results",
  "Use data after the research date": `Python keeps data up to ${CUTOFF_DATE}`,
  "Buy without your approval": "You, at the checkpoint",
};

/** Scene 12: two columns of equal height. The AI's three jobs on the left; what it may not do, and who does it, on the right. */
export function LimitsScene(_props: SceneProps) {
  return (
    <div className="how-boundary">
      <div className="how-boundary-side">
        <h3>What the AI does</h3>
        <ul className="how-boundary-list is-does">
          {AI_DOES.map((line) => (
            <li key={line.label}>
              <span className="how-boundary-head">
                <Who kind="ai" />
                <strong>{line.label}</strong>
              </span>
              <span className="how-small">{line.note}</span>
            </li>
          ))}
        </ul>
      </div>
      <div className="how-boundary-line" aria-hidden="true" />
      <div className="how-boundary-side">
        <h3>What it may not do, and who does it instead</h3>
        <ul className="how-boundary-list">
          {AI_NOT.map((limit) => (
            <li key={limit.label}>
              <span className="how-boundary-head">
                <strong>{limit.label}</strong>
                <Who kind={limit.who} />
              </span>
              <span className="how-small">{DONE_BY[limit.label] ?? ""}</span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
