// The 13 main screens, in order. Ids are the ?scene= values; detail ids live in the details folder.
export const MAIN_IDS = [
  "title",
  "problem",
  "roles",
  "agents",
  "system",
  "areas",
  "ratings",
  "money",
  "critic",
  "decide",
  "measured",
  "next",
  "questions",
] as const;

export type MainId = (typeof MAIN_IDS)[number];

export const SYSTEM = 4;
export const DECIDE = 9;
export const QUESTIONS = 12;
export const LAST_MAIN = MAIN_IDS.length - 1;

export function mainIndex(id: string): number {
  return MAIN_IDS.indexOf(id as MainId);
}
