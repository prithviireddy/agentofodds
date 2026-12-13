// Sentences and short notes for the eight stages. Each sentence is at most twenty words.
import type { Company } from "../data";

export const SEND_BACK_NOTE = "Send back once: not needed in this run";

export function stepSentence(step: number, item: Company): string {
  const name = item.name;
  switch (step) {
    case 0:
      return `You pick 20 companies and a moderate profile. ${name} is followed through the run.`;
    case 1:
      return `Three data streams arrive for ${name}, one after another, from the recorded data.`;
    case 2:
      return `The search compares meaning, not just words, to find passages for ${name}.`;
    case 3:
      return `Claude judges four areas. Python re-checks every one that can be settled with numbers.`;
    case 4:
      return `Python applies the fixed rating rules. The AI does not choose the rating.`;
    case 5:
      return item.weight > 0
        ? `The optimiser splits $100,000 across holdings and cash, inside the limits.`
        : `${name} stops here: its rating is Avoid, so it is not bought and gets no weight.`;
    case 6:
      return `The Critic checks the whole run against six tests and approves it.`;
    default:
      return item.weight > 0
        ? `You approve the portfolio, and the paper purchase is recorded at the close.`
        : `${name} has no weight, so no paper purchase is made.`;
  }
}
