// Pure helpers for portfolios: the tab's saved choice, the words that say where a portfolio stands, the four
// journey steps, name rules and the messages for the portfolio API's errors. No rendering here.

import { ApiError } from "./api";
import { money, signedPercent } from "./format";
import type { PortfolioSummary, RunStatus } from "./types";

/** Key for the chosen portfolio: sessionStorage is this tab's choice; localStorage is the default for new tabs. */
export const PORTFOLIO_KEY = "agent-of-odds-portfolio";
export const NAME_MAX = 40;
export const PORTFOLIO_LIMIT = 20;
const SUGGESTED_NAME = "Panel demo";

/** The portfolio id saved for this tab, else the last one chosen in any tab. */
export function readSavedPortfolio(): string | null {
  try {
    return (
      window.sessionStorage.getItem(PORTFOLIO_KEY) ??
      window.localStorage.getItem(PORTFOLIO_KEY)
    );
  } catch {
    return null;
  }
}

/** Saves the choice for this tab and as the default for new tabs. Storage can be blocked; the choice still applies. */
export function saveSavedPortfolio(portfolioId: string): void {
  try {
    window.sessionStorage.setItem(PORTFOLIO_KEY, portfolioId);
    window.localStorage.setItem(PORTFOLIO_KEY, portfolioId);
  } catch {
    // Blocked storage: the choice still applies for this visit.
  }
}

/** The saved portfolio when it is in the list, else the first one (oldest). Null while the list is not loaded. */
export function resolveChoice(
  portfolios: PortfolioSummary[] | null,
  savedId: string | null,
): PortfolioSummary | null {
  if (!portfolios) return null;
  return (
    portfolios.find((item) => item.portfolio_id === savedId) ??
    portfolios[0] ??
    null
  );
}

export type PortfolioState =
  "not_started" | "running" | "waiting" | "approved" | "not_approved";

/** Where a portfolio stands, from its latest run and whether it has an approved book. */
export function portfolioState(portfolio: PortfolioSummary): PortfolioState {
  const status = portfolio.latest_run?.status;
  if (!portfolio.latest_run) return "not_started";
  if (status === "running") return "running";
  if (status === "awaiting_approval") return "waiting";
  if (portfolio.has_book) return "approved";
  return "not_approved";
}

/** Short state words, used in the switcher, the table and the journey. */
export const STATE_WORDS: Record<PortfolioState, string> = {
  not_started: "Not started",
  running: "Running",
  waiting: "Waiting for your approval",
  approved: "Approved",
  not_approved: "Not approved yet",
};

/** The line under a portfolio's name in the switcher: its state, or its value once it has a book. */
export function stateLine(portfolio: PortfolioSummary): string {
  const state = portfolioState(portfolio);
  if (state === "approved")
    return portfolio.value ? money(portfolio.value) : "Approved";
  return STATE_WORDS[state];
}

/** Gain text with its sign, e.g. "+2.35%"; null when the portfolio has no book. */
export function gainText(portfolio: PortfolioSummary): string | null {
  if (!portfolio.has_book || portfolio.gain_pct === null) return null;
  return signedPercent(portfolio.gain_pct);
}

export interface JourneyStep {
  title: string;
  sentence: string;
  state: "done" | "now" | "next";
  button: { label: string; href: string } | null;
}

/** The four steps and, for a run that went back to step 1, one sentence saying what happened. */
export interface Journey {
  steps: JourneyStep[];
  note: string | null;
}

const JOURNEY_STEPS = [
  {
    title: "Choose companies and risk",
    sentence: "Pick the companies and a risk level. Nothing is bought yet.",
  },
  {
    title: "Watch the agents work",
    sentence:
      "Three agents research each company and build a portfolio within the risk limits.",
  },
  {
    title: "Approve the portfolio",
    sentence:
      "Read the research and the proposed weights, then approve them or decline.",
  },
  {
    title: "Track its value",
    sentence: "Once approved, the paper portfolio's value and gain show here.",
  },
];

const RETURNED_NOTES: Partial<Record<RunStatus, string>> = {
  not_approved:
    "You declined the last portfolio, so nothing was bought. Start a new run to propose another.",
  rejected:
    "The last run was rejected, so nothing was bought. Start a new run to try again.",
  failed:
    "The last run failed before it finished, so nothing was bought. Start a new run to try again.",
};

/**
 * The journey for a portfolio without an approved book. The current step comes from the latest run:
 * no run is step 1; running is step 2; awaiting approval is step 3; approved or completed is step 4.
 * A declined, rejected or failed run goes back to step 1 with a sentence saying what happened.
 */
export function journeyFor(portfolio: PortfolioSummary): Journey {
  const run = portfolio.latest_run;
  const status = run?.status;
  const note = status ? (RETURNED_NOTES[status] ?? null) : null;
  let current = 0;
  if (run && status === "running") current = 1;
  else if (run && status === "awaiting_approval") current = 2;
  else if (run && (status === "approved" || status === "completed"))
    current = 3;

  const buttons: ({ label: string; href: string } | null)[] = [
    { label: "New research run", href: "/new" },
    run ? { label: "Watch the run", href: `/agents/${run.run_id}` } : null,
    run ? { label: "Review and approve", href: `/agents/${run.run_id}` } : null,
    { label: "See the portfolio", href: "/portfolio" },
  ];

  const steps: JourneyStep[] = JOURNEY_STEPS.map((step, index) => {
    const state: JourneyStep["state"] =
      index < current ? "done" : index === current ? "now" : "next";
    return {
      ...step,
      state,
      button: state === "now" ? (buttons[index] ?? null) : null,
    };
  });
  return { steps, note };
}

/** A name is 1 to 40 characters once trimmed. Returns the problem to show, or null. */
export function nameProblem(raw: string): string | null {
  const name = raw.trim();
  if (name.length === 0) return "Enter a name for the portfolio.";
  if (name.length > NAME_MAX) return `Use ${NAME_MAX} characters or fewer.`;
  return null;
}

/** "Panel demo", or the next free "Panel demo N" when that name is taken (case ignored). */
export function suggestName(names: string[]): string {
  const taken = new Set(names.map((name) => name.trim().toLowerCase()));
  if (!taken.has(SUGGESTED_NAME.toLowerCase())) return SUGGESTED_NAME;
  for (let number = 2; number < 1000; number += 1) {
    const candidate = `${SUGGESTED_NAME} ${number}`;
    if (!taken.has(candidate.toLowerCase())) return candidate;
  }
  return SUGGESTED_NAME;
}

/** Why a portfolio cannot be deleted right now, or null when it can. */
export function deleteBlock(
  portfolio: PortfolioSummary,
  count: number,
): string | null {
  if (count <= 1)
    return "Your only portfolio. Create another to delete this one.";
  if (portfolio.latest_run?.status === "running")
    return "A run is going. Delete it after the run finishes.";
  return null;
}

/** The message for a failed portfolio call, by the server's error status word. */
export function portfolioErrorText(failure: unknown): string {
  if (failure instanceof ApiError) {
    switch (failure.code) {
      case "name_taken":
        return "Another portfolio already has this name. Choose a different name.";
      case "invalid_name":
        return `The name must be 1 to ${NAME_MAX} characters.`;
      case "too_many_portfolios":
        return `You already have ${PORTFOLIO_LIMIT} portfolios, the most allowed. Delete one before you create another.`;
      case "last_portfolio":
        return "The last portfolio cannot be deleted. Create another one first.";
      case "run_in_progress":
        return "This portfolio has a research run going. Wait for it to finish first.";
      case "portfolio_not_found":
        return "That portfolio is no longer there. Reload the page to see the current list.";
      default:
        break;
    }
  }
  return failure instanceof Error && failure.message
    ? failure.message
    : "Something went wrong. Try again.";
}
