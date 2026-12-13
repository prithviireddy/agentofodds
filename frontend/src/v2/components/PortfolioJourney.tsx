import { Button } from "../ui";
import { journeyFor, type JourneyStep } from "../portfolioState";
import type { PortfolioSummary } from "../types";
import "../styles/portfolios.css";

const STATE_WORDS: Record<JourneyStep["state"], string> = {
  done: "Done",
  now: "Now",
  next: "Next",
};

export interface PortfolioJourneyProps {
  portfolio: PortfolioSummary;
}

/**
 * The four steps shown on Home for a portfolio without an approved book. Each step has its state from the portfolio's
 * latest run; the current step has the button for what to do next.
 */
export default function PortfolioJourney({ portfolio }: PortfolioJourneyProps) {
  const { steps, note } = journeyFor(portfolio);
  return (
    <section className="journey" aria-labelledby="journey-title">
      <div className="journey-head">
        <h2 id="journey-title">Set up {portfolio.name}</h2>
        <span className="region-note">
          Four steps. Nothing is bought until you approve.
        </span>
      </div>
      {note ? (
        <p className="journey-note" role="status">
          {note}
        </p>
      ) : null}
      <ol className="journey-steps">
        {steps.map((step, index) => (
          <li
            key={step.title}
            className={`journey-step is-${step.state}`}
            aria-current={step.state === "now" ? "step" : undefined}
          >
            <div className="journey-top">
              <span className="journey-num">{index + 1}</span>
              <span className="journey-state">{STATE_WORDS[step.state]}</span>
            </div>
            <h3 className="journey-title">{step.title}</h3>
            <p className="journey-sentence">{step.sentence}</p>
            {step.button ? (
              <div className="journey-action">
                <Button kind="primary" href={step.button.href}>
                  {step.button.label}
                </Button>
              </div>
            ) : null}
          </li>
        ))}
      </ol>
    </section>
  );
}
