// "How money is split": step 1 shows equal weights, step 2 shows Python's split. Both use the same 18 holdings.
import { pct } from "../data";
import type { DetailProps } from "../deck/contract";
import {
  CASH_SHARE,
  COMPANY_COUNT,
  EQUAL_SPLIT_VOLATILITY,
  MAX_CASH,
  MAX_ONE_COMPANY,
  MIN_CASH,
  PORTFOLIO_VOLATILITY,
  RATED,
} from "./detailData";

const STEPS: { title: string; text: string }[] = [
  {
    title: "1. Remove the Avoids",
    text: `${COMPANY_COUNT} companies become ${RATED.length}. This is the only way a rating changes the money today.`,
  },
  {
    title: "2. Measure the risk",
    text: "A year of daily prices shows how much each one swings, and which ones move together.",
  },
  {
    title: "3. Set the limits",
    text: `Your risk profile: at most ${Math.round(MAX_ONE_COMPANY * 100)}% in one company, ${Math.round(MIN_CASH * 100)}% to ${Math.round(MAX_CASH * 100)}% in cash.`,
  },
  {
    title: "4. Find the steadiest mix",
    text: "Python adjusts the shares until the total swing cannot go any lower.",
  },
];

const SPLITS = ["Equal split", "Python’s split"];
const BAR_SCALE = 1500;
const BAR_TOP = 276;
const BAR_STEP = 29;

export function SplitDetail({ step, setStep }: DetailProps) {
  const equal = step <= 0;
  const equalWeight = (1 - CASH_SHARE) / RATED.length;
  const swing = equal ? EQUAL_SPLIT_VOLATILITY : PORTFOLIO_VOLATILITY;

  return (
    <div className="dd-screen">
      <h1 className="dd-title">How the percentages are decided</h1>

      {STEPS.map((item, index) => (
        <div
          key={item.title}
          className="dd-split-step"
          style={{ top: 186 + index * 150 }}
        >
          <h2>{item.title}</h2>
          <p>{item.text}</p>
        </div>
      ))}

      <div className="dd-pick dd-pick--split" role="group" aria-label="Split">
        {SPLITS.map((label, index) => (
          <button
            key={label}
            type="button"
            aria-pressed={index === (equal ? 0 : 1)}
            onClick={() => setStep(index)}
          >
            {label}
          </button>
        ))}
      </div>

      {RATED.map((row, index) => {
        const weight = equal ? equalWeight : row.weight;
        const length = Math.max(2, weight * BAR_SCALE);
        const top = BAR_TOP + index * BAR_STEP;
        return (
          <div key={row.symbol}>
            <span className="dd-split-label" style={{ top }}>
              {row.symbol}
            </span>
            <div
              className={`dd-split-bar ${equal ? "dd-split-bar--equal" : "dd-split-bar--python"}`}
              style={{ top, width: length }}
            />
            <span
              className="dd-split-value"
              style={{ top, left: 890 + length + 12 }}
            >
              {pct(weight)}
            </span>
          </div>
        );
      })}

      <div className="dd-split-swing">
        <div className="dd-split-number">{pct(swing)}</div>
        <p>expected yearly swing, with {pct(CASH_SHARE, 0)} in cash</p>
      </div>
    </div>
  );
}
