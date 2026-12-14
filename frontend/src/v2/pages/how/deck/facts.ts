// Numbers and words the screens show, all read from the recorded run. Only prose wording is written by hand.
import { BOARD, CAPITAL, CASH_WEIGHT, RUN, FEATURED, company } from "../data";

/** A holding is any company with more than this weight; smaller weights count as no money. */
export const HOLDING_MIN = 0.0005;

export const STANCE_WORD: Record<string, string> = {
  BUY: "Buy",
  HOLD: "Hold",
  AVOID: "Avoid",
};

export const holdings = BOARD.filter((row) => row.weight > HOLDING_MIN);
export const unfunded = BOARD.filter((row) => row.weight <= HOLDING_MIN);
/** Buy-rated companies that got no money. */
export const buyWithoutMoney = unfunded.filter((row) => row.stance === "BUY");
export const notAvoided = BOARD.filter((row) => row.stance !== "AVOID");

export function countStance(stance: string): number {
  return BOARD.filter((row) => row.stance === stance).length;
}

/** The company the screens follow by default. */
export const FOCUS = FEATURED[0];
export const focus = company(FOCUS);
export const focusShort = focus.name.split(" ")[0] ?? focus.name;

export const COST_TEXT = `$${Number(RUN.cost_usd).toFixed(2)}`;
export const EQUAL_SPLIT_SWING = RUN.stats.equal_split_volatility;
export const SWING = RUN.volatility;
export const CASH_PCT = Math.round(CASH_WEIGHT * 100);
export const MAX_ONE_PCT = Math.round(
  Number(RUN.policy.max_asset_weight) * 100,
);
export const MIN_CASH_PCT = Math.round(
  Number(RUN.policy.min_cash_weight) * 100,
);
export const MAX_CASH_PCT = Math.round(
  Number(RUN.policy.max_cash_weight) * 100,
);
export const CAPITAL_TEXT = `$${CAPITAL.toLocaleString("en-US")}`;

/** "claude-sonnet-5-5" becomes "Claude Sonnet 5.5". */
export function modelLabel(id: string): string {
  const [family = "", ...version] = id.replace(/^claude-/, "").split("-");
  const name = family.charAt(0).toUpperCase() + family.slice(1);
  return `Claude ${name} ${version.join(".")}`;
}

const WORDS = [
  "No",
  "One",
  "Two",
  "Three",
  "Four",
  "Five",
  "Six",
  "Seven",
  "Eight",
  "Nine",
  "Ten",
];
/** Small counts as words, as the prose uses them. */
export function word(count: number): string {
  return WORDS[count] ?? String(count);
}
