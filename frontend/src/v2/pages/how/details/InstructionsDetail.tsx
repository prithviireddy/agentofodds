// "Instructions given to the AI": four plain rules, and the full text in a panel that closes with Escape or Close.
import { useEffect, useRef, useState } from "react";
import type { DetailProps } from "../deck/contract";
import { ANALYST_INSTRUCTIONS } from "./detailData";

const RULES: { rule: string; note: string }[] = [
  {
    rule: "Use only the evidence and tool results supplied in the input.",
    note: "It cannot use outside knowledge as evidence.",
  },
  {
    rule: "Cite the id of every item you rely on in each finding.",
    note: "Every claim can be traced.",
  },
  {
    rule: "Do not invent facts or numbers.",
    note: "Figures come from our data.",
  },
  {
    rule: "… you do not give a stance or a confidence.",
    note: "Python sets the rating.",
  },
];

export function InstructionsDetail(_props: DetailProps) {
  const [open, setOpen] = useState(false);
  const panel = useRef<HTMLDivElement>(null);
  const showButton = useRef<HTMLButtonElement>(null);

  // Focus moves into the panel when it opens and back to its button when it closes.
  useEffect(() => {
    if (open) panel.current?.focus();
  }, [open]);

  const close = () => {
    setOpen(false);
    showButton.current?.focus();
  };

  return (
    <div className="dd-screen">
      <h1 className="dd-title">What we tell the AI</h1>
      <button
        ref={showButton}
        type="button"
        className="dd-small-button dd-show-full"
        onClick={() => setOpen(true)}
      >
        Show full text
      </button>
      {RULES.map((item, index) => (
        <div
          key={item.rule}
          className="dd-rule-text"
          style={{ top: 200 + index * 146 }}
        >
          <p className="dd-quote">“{item.rule}”</p>
          <p className="dd-quote-note">{item.note}</p>
        </div>
      ))}
      {open && (
        <div
          ref={panel}
          className="dd-full"
          role="dialog"
          aria-modal="true"
          aria-label="Full text of the instructions"
          tabIndex={-1}
          onKeyDown={(event) => {
            if (event.key !== "Escape") return;
            event.stopPropagation();
            close();
          }}
        >
          <button
            type="button"
            className="dd-small-button dd-full-close"
            onClick={close}
          >
            Close
          </button>
          <div className="dd-full-text">{ANALYST_INSTRUCTIONS}</div>
        </div>
      )}
    </div>
  );
}
