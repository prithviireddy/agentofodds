// The deck: screen state shown through the keys, the buttons and the clicks. Used inline on the page and full window when presenting.
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  type ComponentType,
  type MouseEvent,
} from "react";
import { BOARD } from "../data";
import {
  AgentsScreen,
  DecideScreen,
  NextScreen,
  QuestionsScreen,
  RolesScreen,
  TitleScreen,
} from "./screens";
import {
  AreasScreen,
  CriticScreen,
  MeasuredScreen,
  MoneyScreen,
  ProblemScreen,
  RatingsScreen,
} from "./dataScreens";
import { ArchitectureScreen } from "./Architecture";
import Stage from "./Stage";
import { DECIDE, MAIN_IDS, QUESTIONS } from "./ids";
import {
  clickAdvances,
  detailOf,
  type DeckAction,
  type DeckState,
} from "./state";
import { tilesFor, type TileSpec } from "./tiles";
import type { ScreenProps } from "./shared";

// Main screens in the order of MAIN_IDS.
const MAIN_SCREENS: ComponentType<ScreenProps>[] = [
  TitleScreen,
  ProblemScreen,
  RolesScreen,
  AgentsScreen,
  ArchitectureScreen,
  AreasScreen,
  RatingsScreen,
  MoneyScreen,
  CriticScreen,
  DecideScreen,
  MeasuredScreen,
  NextScreen,
  QuestionsScreen,
];

/** The part of a keyboard event the deck reads. */
type KeyLike = Pick<
  KeyboardEvent,
  "key" | "target" | "metaKey" | "ctrlKey" | "altKey" | "preventDefault"
>;

interface DeckProps {
  state: DeckState;
  dispatch: (action: DeckAction) => void;
  presenting: boolean;
  onExit: () => void;
}

function isTyping(target: EventTarget | null): boolean {
  return (
    target instanceof HTMLInputElement ||
    target instanceof HTMLTextAreaElement ||
    target instanceof HTMLSelectElement ||
    (target instanceof HTMLElement && target.isContentEditable)
  );
}

function isControl(target: EventTarget | null): boolean {
  return (
    target instanceof HTMLButtonElement || target instanceof HTMLAnchorElement
  );
}

function toggleFullscreen(): void {
  if (document.fullscreenElement) {
    document.exitFullscreen().catch(() => undefined);
  } else {
    document.documentElement.requestFullscreen().catch(() => undefined);
  }
}

function TileNode({ spec }: { spec: TileSpec }) {
  const labelled = spec.shown && spec.fontSize > 0;
  return (
    <div
      className={spec.tone === "plain" ? "dk-tile" : `dk-tile is-${spec.tone}`}
      aria-hidden={labelled ? undefined : true}
      style={{
        left: spec.x,
        top: spec.y,
        width: spec.w,
        height: spec.h,
        opacity: spec.shown ? 1 : 0,
        fontSize: spec.fontSize,
      }}
    >
      {spec.fontSize > 0 ? (
        <>
          {spec.symbol}
          {spec.sub ? <small>{spec.sub}</small> : null}
        </>
      ) : null}
    </div>
  );
}

export default function Deck({
  state,
  dispatch,
  presenting,
  onExit,
}: DeckProps) {
  const detail = detailOf(state.detail);
  const Body = detail?.Component;
  // While a detail is open the tiles stay out of the way, as on the questions screen.
  const tileScreen = state.detail === null ? state.index : QUESTIONS;
  const tiles = useMemo(() => tilesFor(tileScreen, BOARD), [tileScreen]);

  // A button that goes inert when its screen leaves drops focus; keep the keys with the deck.
  const rootRef = useRef<HTMLDivElement>(null);
  const ready = useRef(false);
  useEffect(() => {
    if (!ready.current) {
      ready.current = true;
      return;
    }
    const root = rootRef.current;
    const focused = document.activeElement;
    if (
      root &&
      !presenting &&
      (focused === null || focused === document.body || root.contains(focused))
    ) {
      root.focus({ preventScroll: true });
    }
  }, [state, presenting]);

  const open = useCallback(
    (id: string, from?: number) => dispatch({ type: "open", id, from }),
    [dispatch],
  );
  const setStep = useCallback(
    (step: number) => dispatch({ type: "setStep", step }),
    [dispatch],
  );

  const handleKey = (event: KeyLike) => {
    if (
      event.metaKey ||
      event.ctrlKey ||
      event.altKey ||
      isTyping(event.target)
    )
      return;
    switch (event.key) {
      case "ArrowRight":
      case "PageDown":
        event.preventDefault();
        dispatch({ type: "next" });
        return;
      case " ":
        // A focused button keeps its own Space.
        if (isControl(event.target)) return;
        event.preventDefault();
        dispatch({ type: "next" });
        return;
      case "ArrowLeft":
      case "PageUp":
        event.preventDefault();
        dispatch({ type: "prev" });
        return;
      case "Home":
        event.preventDefault();
        dispatch({ type: "home" });
        return;
      case "Escape":
        if (state.detail !== null || state.from !== null) {
          event.preventDefault();
          dispatch({ type: "back" });
        } else if (presenting) {
          onExit();
        }
        return;
      case "f":
      case "F":
        if (presenting) toggleFullscreen();
        return;
      default:
    }
  };

  useEffect(() => {
    if (!presenting) return undefined;
    const onKey = (event: KeyboardEvent) => handleKey(event);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [presenting, state, dispatch, onExit]);

  const onStageClick = (event: MouseEvent<HTMLDivElement>) => {
    if (event.target instanceof Element && event.target.closest("button, a"))
      return;
    if (clickAdvances(state)) dispatch({ type: "next" });
  };

  const backLabel =
    state.from === DECIDE ? "Back to the demo" : "Back to questions";
  const dark =
    state.detail === null && (state.index === 2 || state.index === DECIDE);

  return (
    <div
      ref={rootRef}
      className="dk-root"
      tabIndex={-1}
      onKeyDown={presenting ? undefined : handleKey}
    >
      <Stage onClick={onStageClick}>
        {MAIN_SCREENS.map((Screen, i) => {
          const on = state.detail === null && state.index === i;
          return (
            <section
              key={MAIN_IDS[i]}
              className={`dk-screen${on ? " is-on" : ""}`}
              inert={!on}
            >
              <Screen active={on} open={open} />
            </section>
          );
        })}
        {Body ? (
          <section className="dk-screen is-on dk-detail">
            <Body step={state.step} setStep={setStep} />
          </section>
        ) : null}
        {tiles.map((spec) => (
          <TileNode key={spec.symbol} spec={spec} />
        ))}
        {state.from !== null ? (
          <button
            type="button"
            className="dk-small dk-back"
            onClick={() => dispatch({ type: "back" })}
          >
            {backLabel}
          </button>
        ) : null}
        <p className={`dk-page-no${dark ? " is-dark" : ""}`}>
          {state.detail === null
            ? `${state.index + 1} / ${MAIN_IDS.length}`
            : ""}
        </p>
      </Stage>
    </div>
  );
}
