// Small pieces shared by several scenes: who-does-it badges, the company picker, step buttons, reduced motion.
import { useEffect, useState } from "react";
import { COMPANIES, FEATURED, type Featured } from "./data";
import type { WhoKind } from "./model";

const WHO: Record<WhoKind, { label: string; path: string[] }> = {
  ai: {
    label: "AI",
    path: ["M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"],
  },
  python: {
    label: "Python",
    path: ["M7 4h7l3 3v3H7z", "M17 20h-7l-3-3v-3h10z"],
  },
  you: {
    label: "You",
    path: ["M12 4a4 4 0 110 8 4 4 0 010-8z", "M4.5 21a7.5 7.5 0 0115 0"],
  },
  data: {
    label: "Data",
    path: [
      "M5 6c0-1.7 3.1-3 7-3s7 1.3 7 3v12c0 1.7-3.1 3-7 3s-7-1.3-7-3z",
      "M5 6c0 1.7 3.1 3 7 3s7-1.3 7-3",
    ],
  },
};

/** Who does the work: an icon and its word, e.g. "AI", "Python", "You", "Data". */
export function Who({ kind }: { kind: WhoKind }) {
  const entry = WHO[kind];
  return (
    <span className={`how-who how-who-${kind}`}>
      <svg
        className="how-who-icon"
        viewBox="0 0 24 24"
        aria-hidden="true"
        focusable="false"
      >
        {entry.path.map((d) => (
          <path key={d} d={d} />
        ))}
      </svg>
      <span>{entry.label}</span>
    </span>
  );
}

/** Company buttons for the three recorded companies. Switching keeps the step the caller holds. */
export function CompanyPicker({
  value,
  onChange,
  label = "Choose a company",
}: {
  value: Featured;
  onChange: (symbol: Featured) => void;
  label?: string;
}) {
  return (
    <div className="how-picker" role="group" aria-label={label}>
      {FEATURED.map((symbol) => (
        <button
          key={symbol}
          type="button"
          className="how-picker-button"
          aria-pressed={value === symbol}
          onClick={() => onChange(symbol)}
        >
          {COMPANIES[symbol]?.name ?? symbol}
        </button>
      ))}
    </div>
  );
}

/** Back and Next for inner steps, used in reading mode. Presenting mode uses the arrow keys instead. */
export function StepNav({
  step,
  steps,
  onStep,
}: {
  step: number;
  steps: number;
  onStep: (step: number) => void;
}) {
  return (
    <div className="how-stepnav">
      <button
        type="button"
        className="how-button"
        disabled={step <= 0}
        onClick={() => onStep(Math.max(0, step - 1))}
      >
        Back
      </button>
      <span className="how-stepnav-count" aria-live="polite">
        Step {step + 1} of {steps}
      </span>
      <button
        type="button"
        className="how-button is-primary"
        disabled={step >= steps - 1}
        onClick={() => onStep(Math.min(steps - 1, step + 1))}
      >
        Next
      </button>
    </div>
  );
}

/** True when the visitor asks for reduced motion. Updates when the setting changes. */
export function useReducedMotion(): boolean {
  const query = "(prefers-reduced-motion: reduce)";
  const [reduced, setReduced] = useState(
    () => typeof window !== "undefined" && window.matchMedia(query).matches,
  );
  useEffect(() => {
    const media = window.matchMedia(query);
    const update = () => setReduced(media.matches);
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);
  return reduced;
}
