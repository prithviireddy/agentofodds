// "How it works": the deck on the page (16:9, with small arrow and play buttons under it), and the same deck full window when presenting.
// The address keeps the presented screen as ?scene=<id>; this page never touches the router.
import { useCallback, useEffect, useReducer, useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { PageCommonProps } from "../appTypes";
import Deck from "./how/deck/Deck";
import { MAIN_IDS } from "./how/deck/ids";
import {
  deckReducer,
  sceneId,
  stateFor,
  type DeckState,
} from "./how/deck/state";
import "../styles/deck.css";
import "../styles/deck-details.css";

const SCENE_PARAM = "scene";

function readScene(): string | null {
  return new URLSearchParams(window.location.search).get(SCENE_PARAM);
}

function writeScene(id: string | null): void {
  const params = new URLSearchParams(window.location.search);
  if (id === null) params.delete(SCENE_PARAM);
  else params.set(SCENE_PARAM, id);
  const query = params.toString();
  window.history.replaceState(
    null,
    "",
    `${window.location.pathname}${query ? `?${query}` : ""}`,
  );
}

function screenNumber(state: DeckState): string {
  return state.detail === null ? `${state.index + 1} / ${MAIN_IDS.length}` : "";
}

export default function HowItWorks(_props: Partial<PageCommonProps>) {
  const [presenting, setPresenting] = useState(() => readScene() !== null);
  const [state, dispatch] = useReducer(deckReducer, null, () =>
    stateFor(readScene()),
  );
  const enteredFullscreen = useRef(false);

  const exit = useCallback(() => {
    setPresenting(false);
    enteredFullscreen.current = false;
    if (document.fullscreenElement)
      document.exitFullscreen().catch(() => undefined);
  }, []);

  const start = useCallback(() => {
    dispatch({ type: "home" });
    setPresenting(true);
    const root = document.documentElement;
    if (!document.fullscreenElement) {
      // Allowed only from a click; a refusal is fine, the layer still fills the window.
      root.requestFullscreen().catch(() => undefined);
    }
  }, []);

  // Keep ?scene in the address while presenting; drop it when the presentation ends.
  useEffect(() => {
    if (presenting) writeScene(sceneId(state));
    else if (readScene() !== null) writeScene(null);
  }, [presenting, state]);

  // Back or Forward between two addresses of this page follows the scene in the address.
  useEffect(() => {
    const onPop = () => {
      const id = readScene();
      if (id === null) setPresenting(false);
      else {
        dispatch({ type: "scene", id });
        setPresenting(true);
      }
    };
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  // Leaving full screen (the browser's own Esc, or F11) only steps back out of a detail. The presentation
  // stays in the window until a further Esc on a main screen.
  useEffect(() => {
    const onChange = () => {
      if (document.fullscreenElement) {
        enteredFullscreen.current = true;
      } else if (enteredFullscreen.current) {
        enteredFullscreen.current = false;
        dispatch({ type: "leaveDetail" });
      }
    };
    document.addEventListener("fullscreenchange", onChange);
    return () => document.removeEventListener("fullscreenchange", onChange);
  }, []);

  // The page behind the layer does not scroll, and it is inert while presenting.
  useEffect(() => {
    if (!presenting) return undefined;
    const app = document.getElementById("root");
    document.documentElement.classList.add("dk-presenting");
    app?.setAttribute("inert", "");
    return () => {
      document.documentElement.classList.remove("dk-presenting");
      app?.removeAttribute("inert");
    };
  }, [presenting]);

  if (presenting) {
    return createPortal(
      <div className="dk-root dk-present">
        <Deck state={state} dispatch={dispatch} presenting onExit={exit} />
      </div>,
      document.body,
    );
  }

  return (
    <section className="dk-root dk-page">
      <header className="dk-page-head">
        <h1>How Agent of Odds works</h1>
        <p>
          The same slides you see in the presentation. Use the arrows to move,
          or press play for full screen.
        </p>
      </header>
      <div className="dk-frame">
        <Deck
          state={state}
          dispatch={dispatch}
          presenting={false}
          onExit={exit}
        />
      </div>
      <div className="dk-controls">
        <button
          type="button"
          className="dk-icon"
          aria-label="Back"
          title="Back"
          onClick={() => dispatch({ type: "prev" })}
        >
          <svg
            viewBox="0 0 24 24"
            width="18"
            height="18"
            aria-hidden="true"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <path d="M19 12H5M11 6l-6 6 6 6" />
          </svg>
        </button>
        <button
          type="button"
          className="dk-icon"
          aria-label="Next"
          title="Next"
          onClick={() => dispatch({ type: "next" })}
        >
          <svg
            viewBox="0 0 24 24"
            width="18"
            height="18"
            aria-hidden="true"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <path d="M5 12h14M13 6l6 6-6 6" />
          </svg>
        </button>
        <span className="dk-counter">{screenNumber(state)}</span>
        <button
          type="button"
          className="dk-icon is-primary"
          aria-label="Start presentation"
          title="Start presentation"
          onClick={start}
        >
          <svg
            viewBox="0 0 24 24"
            width="18"
            height="18"
            aria-hidden="true"
            fill="currentColor"
          >
            <path d="M8 5.5v13l10.5-6.5z" />
          </svg>
        </button>
      </div>
    </section>
  );
}
