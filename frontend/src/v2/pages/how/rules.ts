// The rating rules shown in scene 10. A TypeScript port of backend/app/agents/rating.py (derive_stance,
// derive_confidence, rating_reason). Pure functions with no imports. A check in the scratch folder compares
// every combination of inputs with the Python functions.

export const AREAS = [
  "fundamentals",
  "news",
  "technicals",
  "market_context",
] as const;
export type Area = (typeof AREAS)[number];
export type Judgement = "positive" | "mixed" | "negative" | "no_data";
export type Areas = Record<Area, Judgement>;
export type Stance = "BUY" | "HOLD" | "AVOID";
export type Confidence = "low" | "medium" | "high";

// Plain-language names used in the reason sentence (same as AREA_NAMES in rating.py).
const AREA_NAMES: Record<Area, string> = {
  fundamentals: "fundamentals",
  news: "news",
  technicals: "price trend",
  market_context: "market",
};

/** AVOID on negative fundamentals or any serious risk; BUY on positive fundamentals, at least 3 positive areas and
 * no serious risk; otherwise HOLD. */
export function deriveStance(areas: Areas, seriousRisk: boolean): Stance {
  if (areas.fundamentals === "negative" || seriousRisk) return "AVOID";
  const positives = AREAS.filter((area) => areas[area] === "positive").length;
  if (areas.fundamentals === "positive" && positives >= 3) return "BUY";
  return "HOLD";
}

/** low when two or more areas have no data; high when none is missing and at least 3 share a judgement; else medium. */
export function deriveConfidence(areas: Areas): Confidence {
  const judgements = AREAS.map((area) => areas[area]);
  const noData = judgements.filter((value) => value === "no_data").length;
  if (noData >= 2) return "low";
  if (noData === 0) {
    const counts = new Map<Judgement, number>();
    for (const value of judgements)
      counts.set(value, (counts.get(value) ?? 0) + 1);
    if (Math.max(...counts.values()) >= 3) return "high";
  }
  return "medium";
}

/** "a", "a and b", "a, b and c" (same wording as _join in rating.py). */
function join(names: string[]): string {
  if (names.length <= 1) return names.join("");
  return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1] ?? ""}`;
}

/** One plain sentence explaining the stance; built from the same inputs as deriveStance. */
export function ratingReason(
  areas: Areas,
  seriousRisk: boolean,
  stance: Stance,
): string {
  const positive = AREAS.filter((area) => areas[area] === "positive").map(
    (area) => AREA_NAMES[area],
  );
  if (stance === "BUY")
    return `Buy: ${join(positive)} are positive, with no serious risk.`;
  if (stance === "AVOID") {
    const reasons: string[] = [];
    if (areas.fundamentals === "negative")
      reasons.push("fundamentals are negative");
    if (seriousRisk) reasons.push("a serious risk is reported");
    return `Avoid: ${reasons.join(" and ")}.`;
  }
  const count = positive.length;
  if (count === 0) return "Hold: no area is positive.";
  if (count >= 3) {
    const state =
      areas.fundamentals === "no_data" ? "have no data" : "are mixed";
    return `Hold: ${count} of 4 areas are positive, but fundamentals ${state}.`;
  }
  const verb = count === 1 ? "is" : "are";
  return `Hold: only ${count} of 4 areas ${verb} positive.`;
}

/** Number of areas judged positive. */
export function positiveCount(areas: Areas): number {
  return AREAS.filter((area) => areas[area] === "positive").length;
}
