// Shared by the main screens: absolute placement on the stage (the design's own coordinates, so inline) and the screen props.
import type { CSSProperties } from "react";

export interface ScreenProps {
  /** True while this screen is the one shown. */
  active: boolean;
  /** Opens a question or a main screen; `from` is where Back returns. */
  open: (id: string, from?: number) => void;
}

export function at(left: number, top: number, width?: number): CSSProperties {
  return width === undefined ? { left, top } : { left, top, width };
}
