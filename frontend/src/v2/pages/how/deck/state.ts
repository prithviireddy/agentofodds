// Screen state and its moves. Pure: the keyboard, buttons and clicks all dispatch these actions.
import type { Detail } from "./contract";
import { DETAILS, REPLAY } from "../details";
import { DECIDE, LAST_MAIN, MAIN_IDS, QUESTIONS, mainIndex } from "./ids";

export interface DeckState {
  /** Main screen shown, or the one a detail returns to. */
  index: number;
  /** Where Back goes: questions, or the decision screen for the replay. Null on plain main screens. */
  from: number | null;
  detail: string | null;
  step: number;
}

export type DeckAction =
  | { type: "next" }
  | { type: "prev" }
  | { type: "back" }
  | { type: "leaveDetail" }
  | { type: "home" }
  | { type: "setStep"; step: number }
  | { type: "scene"; id: string | null }
  | { type: "open"; id: string; from?: number };

const ALL: readonly Detail[] = [...DETAILS, REPLAY];

export const START: DeckState = { index: 0, from: null, detail: null, step: 0 };

export function detailOf(id: string | null): Detail | undefined {
  return ALL.find((detail) => detail.id === id);
}

/** The id shown in the address bar. */
export function sceneId(state: DeckState): string {
  return state.detail ?? MAIN_IDS[state.index] ?? MAIN_IDS[0];
}

/** The state for a ?scene= id. Unknown ids show the title. */
export function stateFor(id: string | null): DeckState {
  if (id === null) return START;
  return open({ id });
}

function open(action: { id: string; from?: number }): DeckState {
  const main = mainIndex(action.id);
  if (main >= 0)
    return { index: main, from: action.from ?? null, detail: null, step: 0 };
  const detail = detailOf(action.id);
  if (!detail) return START;
  const origin = action.from ?? (detail.id === REPLAY.id ? DECIDE : QUESTIONS);
  return { index: origin, from: origin, detail: detail.id, step: 0 };
}

function back(state: DeckState): DeckState {
  if (state.from === null) return state;
  return { index: state.from, from: null, detail: null, step: 0 };
}

export function deckReducer(state: DeckState, action: DeckAction): DeckState {
  switch (action.type) {
    case "home":
      return START;
    case "back":
      return back(state);
    case "leaveDetail":
      return state.detail === null ? state : back(state);
    case "setStep":
      return { ...state, step: action.step };
    case "open":
      return open(action);
    case "scene":
      return stateFor(action.id);
    case "next": {
      const detail = detailOf(state.detail);
      if (detail) {
        if (state.step < Math.max(1, detail.steps) - 1)
          return { ...state, step: state.step + 1 };
        return back(state);
      }
      if (state.from !== null) return back(state);
      return { ...state, index: Math.min(LAST_MAIN, state.index + 1) };
    }
    case "prev": {
      if (state.detail !== null) {
        if (state.step > 0) return { ...state, step: state.step - 1 };
        return back(state);
      }
      if (state.from !== null) return back(state);
      return { ...state, index: Math.max(0, state.index - 1) };
    }
  }
}

/** Screens where a click on empty space does not move on. */
export function clickAdvances(state: DeckState): boolean {
  if (state.detail !== null) return false;
  return (
    state.index !== 4 && state.index !== DECIDE && state.index !== QUESTIONS
  );
}
