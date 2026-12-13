// The scene model shared by reading mode and presenting mode. A scene is a typed entry: id, part, title, optional
// inner steps and the component that draws it. Both modes render the same component.
import type { ComponentType } from "react";

export interface SceneProps {
  /** Inner step shown (0-based). Scenes without steps always get 0. */
  step: number;
  /** True in presenting mode: larger type, no page scrolling, no links out of the stage. */
  presenting: boolean;
  /** Moves the inner step (reading mode keeps it per scene). */
  onStep: (step: number) => void;
  /** Jumps to another scene by id. */
  onGo: (sceneId: string) => void;
}

export interface Scene {
  id: string;
  part: number;
  title: string;
  /** One line under the heading, optional. */
  lead?: string;
  /** Number of inner steps; the arrow keys (or Back and Next) move through them before the next scene. */
  steps?: number;
  Component: ComponentType<SceneProps>;
}

export interface Part {
  number: number;
  title: string;
  /** Target speaking time, as planned for the panel. */
  minutes: string;
}

export const PARTS: Part[] = [
  { number: 1, title: "The problem", minutes: "2 min" },
  { number: 2, title: "The big picture", minutes: "2 min" },
  { number: 3, title: "Follow one company", minutes: "4 to 5 min" },
  { number: 4, title: "Inside each agent", minutes: "3 min" },
  { number: 5, title: "Why you can trust it", minutes: "2 to 3 min" },
  { number: 6, title: "Live demo", minutes: "4 min" },
  { number: 7, title: "Results and next steps", minutes: "2 min" },
];

/** Who does the work: shown by icon plus word, always. */
export type WhoKind = "ai" | "python" | "you" | "data";
