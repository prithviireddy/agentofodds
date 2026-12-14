// "Try the rating rules": pick each judgement and see the rating the fixed rules give. Uses rules.ts only.
import { useState } from "react";
import {
  AREAS,
  deriveStance,
  ratingReason,
  type Areas,
  type Area,
  type Judgement,
} from "../rules";
import { areasOf, company, FEATURED, type Featured } from "../data";
import { STANCE_COLOUR, STANCE_WORD, capitalise } from "./common";
import type { DetailProps } from "../deck/contract";

const AREA_LABEL: Record<Area, string> = {
  fundamentals: "Fundamentals",
  news: "News",
  technicals: "Price trend",
  market_context: "Market",
};

const OPTIONS: { value: Judgement; label: string }[] = [
  { value: "positive", label: "Positive" },
  { value: "mixed", label: "Mixed" },
  { value: "negative", label: "Negative" },
];

const COMPANY_NAME: Record<Featured, string> = {
  AAPL: "Apple",
  MSFT: "Microsoft",
  XOM: "Exxon Mobil",
};

/** Plain sentence for the panel: the rule's reason without its "Buy:" prefix, in sentence case. */
function reasonSentence(areas: Areas, risk: boolean): string {
  const stance = deriveStance(areas, risk);
  const body = ratingReason(areas, risk, stance)
    .replace(/^\w+: /, "")
    .replace(/\.$/, "");
  return `${capitalise(body)}.`;
}

export function RulesDetail(_props: DetailProps) {
  const [areas, setAreas] = useState<Areas>(() => areasOf(company("AAPL")));
  const [risk, setRisk] = useState(false);
  const stance = deriveStance(areas, risk);
  const colour = STANCE_COLOUR[stance];

  return (
    <div className="dd-screen">
      <h1 className="dd-title">Try the rating rules</h1>

      {AREAS.map((area, index) => (
        <div
          key={area}
          className="dd-rule-row"
          style={{ top: 190 + index * 92 }}
        >
          <span className="dd-rule-name">{AREA_LABEL[area]}</span>
          <span className="dd-seg" role="group" aria-label={AREA_LABEL[area]}>
            {OPTIONS.map((option) => (
              <button
                key={option.value}
                type="button"
                aria-pressed={areas[area] === option.value}
                onClick={() => setAreas({ ...areas, [area]: option.value })}
              >
                {option.label}
              </button>
            ))}
          </span>
        </div>
      ))}

      <div className="dd-rule-row" style={{ top: 558 }}>
        <span className="dd-rule-name">Serious risk</span>
        <span
          className="dd-seg dd-seg--two"
          role="group"
          aria-label="Serious risk"
        >
          <button
            type="button"
            aria-pressed={!risk}
            onClick={() => setRisk(false)}
          >
            No
          </button>
          <button
            type="button"
            aria-pressed={risk}
            onClick={() => setRisk(true)}
          >
            Yes
          </button>
        </span>
      </div>

      <div
        className="dd-pick dd-rules-load"
        role="group"
        aria-label="Load a real company"
      >
        <span className="dd-pick-label">Load a real company</span>
        {FEATURED.map((symbol) => (
          <button
            key={symbol}
            type="button"
            onClick={() => {
              setAreas(areasOf(company(symbol)));
              setRisk(false);
            }}
          >
            {COMPANY_NAME[symbol]}
          </button>
        ))}
      </div>

      <div
        className="dd-rules-panel"
        style={{ background: colour.bg, color: colour.ink }}
      >
        <div className="dd-rules-word">{STANCE_WORD[stance]}</div>
        <p className="dd-rules-reason">{reasonSentence(areas, risk)}</p>
        <p className="dd-rules-note">
          Python applies these rules. The AI cannot change them.
        </p>
      </div>
    </div>
  );
}
