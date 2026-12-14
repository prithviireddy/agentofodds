// Small pieces shared by the detail screens. Colour says who does it: blue is the AI, white is Python, amber is you.
import type { ReactNode } from "react";
import type { Judgement, Stance } from "../rules";

export const STANCE_WORD: Record<Stance, string> = {
  BUY: "Buy",
  HOLD: "Hold",
  AVOID: "Avoid",
};

/** Background and text colour of a rating, always shown with its word. */
export const STANCE_COLOUR: Record<Stance, { bg: string; ink: string }> = {
  BUY: { bg: "var(--dk-buy)", ink: "var(--dk-on)" },
  HOLD: { bg: "var(--dk-hold)", ink: "var(--dk-ink)" },
  AVOID: { bg: "var(--dk-avoid)", ink: "var(--dk-on)" },
};

export const JUDGEMENT_WORD: Record<Judgement, string> = {
  positive: "▲ Positive",
  mixed: "= Mixed",
  negative: "▼ Negative",
  no_data: "No data",
};

export const JUDGEMENT_COLOUR: Record<Judgement, string> = {
  positive: "var(--dk-buy)",
  mixed: "var(--dk-muted)",
  negative: "var(--dk-avoid)",
  no_data: "var(--dk-muted)",
};

export type TagKind = "ai" | "py" | "you";

/** AI, Python or You label. */
export function Tag({
  kind,
  children,
}: {
  kind: TagKind;
  children: ReactNode;
}) {
  return <span className={`dd-tag dd-tag--${kind}`}>{children}</span>;
}

/** Upper-cases the first letter of a sentence fragment. */
export function capitalise(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** Dollar amount with no cents, for example $10,856. */
export function money(value: number): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 0,
  }).format(value);
}
