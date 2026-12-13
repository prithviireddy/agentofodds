// Stage motion. A stage plays once when entered going forward; it is complete at once when entered going back, when
// reading mode is shown, or when the visitor asks for reduced motion. The stage body is keyed by step, so a new
// step starts its CSS animations again and an instant one simply shows the finished state.
import { useState } from "react";
import { useReducedMotion } from "../shared";

export function useStageInstant(step: number, presenting: boolean): boolean {
  const reduced = useReducedMotion();
  const [seen, setSeen] = useState(step);
  // Entering the scene at a later step (coming back from further on) shows the stage complete.
  const [backward, setBackward] = useState(step > 0);
  if (seen !== step) {
    setSeen(step);
    setBackward(step < seen);
  }
  return !presenting || reduced || backward;
}

/** An animation delay in seconds, as a style object. */
export function delay(seconds: number): { animationDelay: string } {
  return { animationDelay: `${seconds}s` };
}

export type Kind = "rise" | "grow" | "draw";

/** The class and delay for one element that enters during a stage. Nothing is added when the stage is instant. */
export function motion(
  animate: boolean,
  seconds: number,
  kind: Kind = "rise",
): { className: string; style: { animationDelay: string } | undefined } {
  if (!animate) return { className: "", style: undefined };
  return { className: `path-${kind}`, style: delay(seconds) };
}
