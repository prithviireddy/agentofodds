import {
  useEffect,
  useId,
  useRef,
  useState,
  type FocusEvent,
  type KeyboardEvent,
} from "react";
import { ARROW, direction } from "../format";
import { gainText, stateLine } from "../portfolioState";
import type { PortfolioSummary } from "../types";
import "../styles/portfolios.css";

export interface PortfolioSwitcherProps {
  portfolios: PortfolioSummary[] | null;
  current: PortfolioSummary | null;
  onPick: (portfolioId: string) => void;
}

/**
 * Portfolio switcher for the top of the sidebar. The button shows the current portfolio; the list opens below it with
 * each portfolio's state or value and gain, then New portfolio and Manage portfolios. Keyboard: Enter or Space opens,
 * Arrow keys, Home and End move through the list, Escape closes and returns focus to the button.
 */
export default function PortfolioSwitcher({
  portfolios,
  current,
  onPick,
}: PortfolioSwitcherProps) {
  const [open, setOpen] = useState(false);
  const wrapRef = useRef<HTMLDivElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const panelId = useId();
  const list = portfolios ?? [];

  // Closes when a press lands outside the switcher.
  useEffect(() => {
    if (!open) return undefined;
    const onPress = (event: MouseEvent) => {
      if (
        event.target instanceof Node &&
        !wrapRef.current?.contains(event.target)
      ) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", onPress);
    return () => document.removeEventListener("mousedown", onPress);
  }, [open]);

  // When the list opens, focus moves to the current portfolio.
  useEffect(() => {
    if (!open) return;
    const target =
      panelRef.current?.querySelector<HTMLElement>('[aria-current="true"]') ??
      panelRef.current?.querySelector<HTMLElement>("button");
    target?.focus();
  }, [open]);

  const items = (): HTMLElement[] =>
    Array.from(
      panelRef.current?.querySelectorAll<HTMLElement>(
        "button:not(:disabled), a",
      ) ?? [],
    );

  const close = (returnFocus: boolean): void => {
    setOpen(false);
    if (returnFocus) buttonRef.current?.focus();
  };

  const pick = (portfolioId: string): void => {
    close(true);
    onPick(portfolioId);
  };

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (!open) {
      if (event.key === "ArrowDown" && event.target === buttonRef.current) {
        event.preventDefault();
        setOpen(true);
      }
      return;
    }
    if (event.key === "Escape") {
      event.preventDefault();
      close(true);
      return;
    }
    const all = items();
    if (all.length === 0) return;
    const index = all.findIndex((element) => element === event.target);
    let next: number | null = null;
    if (event.key === "ArrowDown")
      next = index < 0 ? 0 : (index + 1) % all.length;
    if (event.key === "ArrowUp") next = index <= 0 ? all.length - 1 : index - 1;
    if (event.key === "Home") next = 0;
    if (event.key === "End") next = all.length - 1;
    if (next !== null) {
      event.preventDefault();
      all[next]?.focus();
    }
  };

  const onBlur = (event: FocusEvent<HTMLDivElement>) => {
    if (open && !event.currentTarget.contains(event.relatedTarget)) {
      setOpen(false);
    }
  };

  const currentGain = current ? gainText(current) : null;
  const currentDir = current ? direction(current.gain_pct) : "flat";

  return (
    <div
      className="pf-switch"
      ref={wrapRef}
      onKeyDown={onKeyDown}
      onBlur={onBlur}
    >
      <button
        ref={buttonRef}
        type="button"
        className="pf-switch-btn"
        aria-expanded={open}
        aria-controls={panelId}
        disabled={portfolios === null}
        onClick={() => setOpen((value) => !value)}
      >
        <span className="pf-switch-kicker">Portfolio</span>
        <span className="pf-switch-name">
          {current?.name ?? (portfolios === null ? "Loading…" : "No portfolio")}
        </span>
        {current ? (
          <span className="pf-switch-line">
            <span>{stateLine(current)}</span>
            {currentGain ? (
              <span className={`pf-switch-gain is-${currentDir}`}>
                <span aria-hidden="true">{ARROW[currentDir]}</span>{" "}
                {currentGain}
              </span>
            ) : null}
          </span>
        ) : null}
        <span className="pf-switch-caret" aria-hidden="true">
          ▾
        </span>
      </button>

      {open ? (
        <div
          id={panelId}
          ref={panelRef}
          className="pf-panel"
          role="group"
          aria-label="Your portfolios"
          // Keeps focus where it is when a row is pressed, so the list does not close before the click.
          onMouseDown={(event) => event.preventDefault()}
        >
          {list.length === 0 ? (
            <p className="pf-panel-empty">No portfolios yet.</p>
          ) : (
            <ul className="pf-list">
              {list.map((item) => {
                const isCurrent = item.portfolio_id === current?.portfolio_id;
                const gain = gainText(item);
                const dir = direction(item.gain_pct);
                return (
                  <li key={item.portfolio_id}>
                    <button
                      type="button"
                      className="pf-item"
                      aria-current={isCurrent ? "true" : undefined}
                      onClick={() => pick(item.portfolio_id)}
                    >
                      <span className="pf-item-top">
                        <span className="pf-item-name">{item.name}</span>
                        {isCurrent ? (
                          <span className="pf-item-tag">Current</span>
                        ) : null}
                      </span>
                      <span className="pf-item-line">
                        <span>{stateLine(item)}</span>
                        {gain ? (
                          <span className={`pf-item-gain is-${dir}`}>
                            <span aria-hidden="true">{ARROW[dir]}</span> {gain}
                          </span>
                        ) : null}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
          <div className="pf-panel-actions">
            <a className="pf-action" href="/portfolios/new">
              New portfolio
            </a>
            <a className="pf-action" href="/portfolios">
              Manage portfolios
            </a>
          </div>
        </div>
      ) : null}
    </div>
  );
}
