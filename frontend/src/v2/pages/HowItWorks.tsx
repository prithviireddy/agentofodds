// "How it works": one page with two ways to use it. Reading mode is a normal page with a contents list. Presenting
// mode is a full-window layer with one scene at a time. Both render the same scene components (pages/how/scenes).
// The address keeps the presented scene as ?scene=<id>; this page never touches the router.
import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { PageCommonProps } from "../appTypes";
import { PARTS } from "./how/model";
import { SCENES } from "./how/scenes";
import { StepNav } from "./how/shared";
import "../styles/how.css";

interface View {
  index: number;
  step: number;
}

const LAST = SCENES.length - 1;

function sceneIndex(id: string | null): number {
  return id === null ? -1 : SCENES.findIndex((scene) => scene.id === id);
}

function stepsOf(index: number): number {
  return SCENES[index]?.steps ?? 1;
}

/** One key press: the next inner step, else the first step of the next scene. */
function forward(view: View): View {
  if (view.step < stepsOf(view.index) - 1)
    return { index: view.index, step: view.step + 1 };
  if (view.index < LAST) return { index: view.index + 1, step: 0 };
  return view;
}

/** One key press back: the previous inner step, else the last step of the previous scene. */
function backward(view: View): View {
  if (view.step > 0) return { index: view.index, step: view.step - 1 };
  if (view.index > 0) {
    return { index: view.index - 1, step: stepsOf(view.index - 1) - 1 };
  }
  return view;
}

function firstOfPart(part: number): number {
  return SCENES.findIndex((scene) => scene.part === part);
}

/** Editable fields keep their keys; the presentation keys do nothing there. */
function isTyping(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  return (
    target.isContentEditable ||
    target instanceof HTMLInputElement ||
    target instanceof HTMLTextAreaElement ||
    target instanceof HTMLSelectElement
  );
}

function readUrlScene(): number {
  return sceneIndex(new URLSearchParams(window.location.search).get("scene"));
}

function writeUrlScene(id: string | null): void {
  const params = new URLSearchParams(window.location.search);
  if (id === null) params.delete("scene");
  else params.set("scene", id);
  const query = params.toString();
  window.history.replaceState(
    null,
    "",
    `${window.location.pathname}${query ? `?${query}` : ""}`,
  );
}

function elapsedText(ms: number): string {
  const total = Math.floor(ms / 1000);
  const minutes = Math.floor(total / 60);
  const seconds = String(total % 60).padStart(2, "0");
  return `${minutes}:${seconds}`;
}

/** Public page: explains the system. Reads no run data from the server and makes no AI call. */
export default function HowItWorks(_props: Partial<PageCommonProps>) {
  const [view, setView] = useState<View | null>(() => {
    const index = readUrlScene();
    return index >= 0 ? { index, step: 0 } : null;
  });
  const [timerOn, setTimerOn] = useState(false);
  const [helpOn, setHelpOn] = useState(false);
  const [now, setNow] = useState(() => Date.now());
  const startedAt = useRef<number>(Date.now());
  const fullscreenEntered = useRef(false);
  const presenting = view !== null;

  const exit = useCallback(() => {
    setView(null);
    fullscreenEntered.current = false;
    if (document.fullscreenElement) {
      document.exitFullscreen().catch(() => undefined);
    }
  }, []);

  const start = useCallback((index: number) => {
    startedAt.current = Date.now();
    setView({ index, step: 0 });
    const root = document.documentElement;
    if (root.requestFullscreen && !document.fullscreenElement) {
      // Allowed only from a click; a refusal is fine, the layer still fills the window.
      root.requestFullscreen().catch(() => undefined);
    }
  }, []);

  const goTo = useCallback((id: string) => {
    const index = sceneIndex(id);
    if (index < 0) return;
    setView((current) => (current ? { index, step: 0 } : current));
  }, []);

  // Reading mode: a link to another scene scrolls to its section.
  const jumpInPage = useCallback((id: string) => {
    document.getElementById(`scene-${id}`)?.scrollIntoView({ block: "start" });
  }, []);

  // Keep ?scene in the address while presenting; drop it when reading.
  useEffect(() => {
    writeUrlScene(view ? (SCENES[view.index]?.id ?? null) : null);
  }, [view]);

  // Back or Forward between two addresses of this page: follow the scene in the address.
  useEffect(() => {
    const onPop = () => {
      const index = readUrlScene();
      setView(index >= 0 ? { index, step: 0 } : null);
    };
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  // The browser leaving full screen (its own Esc, or F11) also leaves the presentation.
  useEffect(() => {
    const onChange = () => {
      if (document.fullscreenElement) {
        fullscreenEntered.current = true;
      } else if (fullscreenEntered.current) {
        fullscreenEntered.current = false;
        setView(null);
      }
    };
    document.addEventListener("fullscreenchange", onChange);
    return () => document.removeEventListener("fullscreenchange", onChange);
  }, []);

  // The page behind the layer does not scroll or show a scrollbar while presenting.
  useEffect(() => {
    if (!presenting) return undefined;
    document.documentElement.classList.add("how-presenting");
    return () => document.documentElement.classList.remove("how-presenting");
  }, [presenting]);

  // Presentation keys. Nothing here waits for an animation: a key always moves on at once.
  useEffect(() => {
    if (!presenting) return undefined;
    const onKey = (event: KeyboardEvent) => {
      if (
        isTyping(event.target) ||
        event.metaKey ||
        event.ctrlKey ||
        event.altKey
      )
        return;
      const key = event.key;
      if (key === "Escape") {
        event.preventDefault();
        exit();
        return;
      }
      if (key === "ArrowRight" || key === "PageDown" || key === " ") {
        event.preventDefault();
        setView((current) => (current ? forward(current) : current));
      } else if (key === "ArrowLeft" || key === "PageUp") {
        event.preventDefault();
        setView((current) => (current ? backward(current) : current));
      } else if (key === "Home") {
        event.preventDefault();
        setView({ index: 0, step: 0 });
      } else if (key === "End") {
        event.preventDefault();
        setView({ index: LAST, step: 0 });
      } else if (/^[1-7]$/.test(key)) {
        event.preventDefault();
        const index = firstOfPart(Number(key));
        if (index >= 0) setView({ index, step: 0 });
      } else if (key === "t" || key === "T") {
        setTimerOn((on) => !on);
      } else if (key === "?") {
        setHelpOn((on) => !on);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [presenting, exit]);

  // The optional elapsed timer ticks once a second while it is shown.
  useEffect(() => {
    if (!presenting || !timerOn) return undefined;
    const tick = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(tick);
  }, [presenting, timerOn]);

  if (view !== null) {
    const scene = SCENES[view.index];
    if (!scene) return null;
    const part = PARTS.find((item) => item.number === scene.part);
    const Component = scene.Component;
    return createPortal(
      <div className="how-present" role="region" aria-label="Presentation">
        <div className="how-stage">
          <div className="how-present-top">
            <span className="how-present-part">
              <span>
                Part {scene.part} of {PARTS.length}
              </span>
              {part ? (
                <span className="how-present-part-title">{part.title}</span>
              ) : null}
            </span>
            <span>
              Scene {view.index + 1} of {SCENES.length}
            </span>
          </div>
          <div className="how-frame how-present-frame">
            <section
              className={`how-scene is-presenting${scene.id === "team" ? " is-cover" : ""}`}
              aria-labelledby="how-scene-title"
            >
              <h1 id="how-scene-title" tabIndex={-1}>
                {scene.title}
              </h1>
              {scene.lead ? (
                <p className="how-scene-lead">{scene.lead}</p>
              ) : null}
              <div className="how-scene-body">
                <Component
                  key={scene.id}
                  step={view.step}
                  presenting
                  onStep={(step) => setView({ index: view.index, step })}
                  onGo={goTo}
                />
              </div>
            </section>
          </div>
          <footer className="how-present-foot">
            <div className="how-progress" aria-hidden="true">
              {PARTS.map((item) => (
                <span
                  key={item.number}
                  className={`how-progress-part${item.number === scene.part ? " is-current" : ""}${item.number < scene.part ? " is-done" : ""}`}
                />
              ))}
            </div>
            <span className="how-present-steps">
              {scene.steps && scene.steps > 1
                ? `Step ${view.step + 1} of ${scene.steps}`
                : ""}
            </span>
            <span
              className={`how-present-hint${view.index < 2 || helpOn ? " is-shown" : ""}`}
            >
              <span>Right or Space: next</span>
              <span>Left: back</span>
              <span>Esc: leave</span>
              <span>?: this help</span>
              {timerOn ? (
                <span>Elapsed {elapsedText(now - startedAt.current)}</span>
              ) : null}
            </span>
          </footer>
        </div>
      </div>,
      document.body,
    );
  }

  return (
    <div className="how-reading">
      <header className="how-head">
        <div>
          <h1 tabIndex={-1}>How Agent of Odds works</h1>
          <p className="how-lead">
            The Phase-1 design proposed seven specialised agents. The built
            system groups them into three agents with clear tools, coordinated
            by LangGraph.
          </p>
        </div>
        <div className="how-head-actions">
          <button
            type="button"
            className="how-button is-primary"
            onClick={() => start(0)}
          >
            Start presentation
          </button>
        </div>
      </header>

      <div className="how-reading-grid">
        <nav className="how-contents" aria-label="Contents">
          <p className="how-contents-title">Contents</p>
          <ol>
            {PARTS.map((part) => (
              <li key={part.number}>
                <span className="how-contents-part">
                  Part {part.number}: {part.title}
                  <span className="how-contents-minutes">{part.minutes}</span>
                </span>
                <ul>
                  {SCENES.filter((scene) => scene.part === part.number).map(
                    (scene) => (
                      <li key={scene.id}>
                        <a href={`#scene-${scene.id}`}>{scene.title}</a>
                      </li>
                    ),
                  )}
                </ul>
              </li>
            ))}
          </ol>
        </nav>

        <div className="how-sections">
          {SCENES.map((scene, index) => {
            const part = PARTS.find((item) => item.number === scene.part);
            const startsPart =
              index === 0 || SCENES[index - 1]?.part !== scene.part;
            return (
              <div key={scene.id}>
                {startsPart && part ? (
                  <p className="how-part-tag">
                    <span>Part {part.number}</span>
                    <span>{part.title}</span>
                    <span>{part.minutes}</span>
                  </p>
                ) : null}
                <ReadingScene index={index} onGo={jumpInPage} />
              </div>
            );
          })}
          <footer className="how-foot-note">
            Major project phase 1, Department of CSE (AI &amp; ML), CMR College
            of Engineering &amp; Technology, batch 91 (2026–2027).
          </footer>
        </div>
      </div>
    </div>
  );
}

/** One scene in reading mode: heading, the same component as presenting mode, and Back and Next for inner steps. */
function ReadingScene({
  index,
  onGo,
}: {
  index: number;
  onGo: (id: string) => void;
}) {
  const scene = SCENES[index];
  const [step, setStep] = useState(0);
  if (!scene) return null;
  const Component = scene.Component;
  const steps = scene.steps ?? 0;
  return (
    <section
      id={`scene-${scene.id}`}
      className="how-section"
      aria-labelledby={`h-${scene.id}`}
    >
      <h2 id={`h-${scene.id}`}>{scene.title}</h2>
      {scene.lead ? <p className="how-scene-lead">{scene.lead}</p> : null}
      <div className="how-frame">
        <div className="how-scene">
          <Component
            step={step}
            presenting={false}
            onStep={setStep}
            onGo={onGo}
          />
        </div>
      </div>
      {steps > 1 ? (
        <StepNav step={step} steps={steps} onStep={setStep} />
      ) : null}
    </section>
  );
}
