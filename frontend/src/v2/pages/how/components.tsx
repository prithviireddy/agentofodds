// The component table (scene 5, "All components"). Content kept from the earlier page; statuses updated for what is
// built now: multiple portfolios, price charts, usage tracking and the TypeScript frontend.
import { CUTOFF_DATE } from "./data";

interface ComponentRow {
  module: string;
  how: string;
  status: "Built" | "Partly built" | "Planned";
  note?: string;
}

export const COMPONENTS: ComponentRow[] = [
  {
    module: "Authentication",
    how: "Google sign-in with an allowlist; each user sees only their own runs",
    status: "Built",
  },
  {
    module: "Financial data retrieval",
    how: `SEC 10-K filings and XBRL facts, Finnhub company news, Yahoo daily prices for the companies and SPY, stored as snapshots up to the configured cutoff (currently ${CUTOFF_DATE})`,
    status: "Built",
  },
  {
    module: "Price charts",
    how: "Yahoo 1-minute, 5-minute and daily prices stored in PostgreSQL; refreshed every minute while the US market is open; display only, not used by the agents",
    status: "Built",
  },
  {
    module: "Agentic RAG",
    how: "10-K passages embedded with pgvector; the top 5 passages per company are retrieved before research and cited in every finding",
    status: "Built",
    note: "retrieval runs before the agent rather than being chosen by it",
  },
  {
    module: "Multi-agent analysis",
    how: "Research Analyst with four skills: fundamentals, technicals, news, market context",
    status: "Built",
    note: "three agents instead of seven",
  },
  {
    module: "Risk assessment",
    how: "Portfolio & Risk Manager: eligibility, volatility, beta and correlation from Python",
    status: "Partly built",
    note: "no separate risk-revision loop",
  },
  {
    module: "Portfolio management",
    how: "Minimum-variance optimiser in Python within the risk profile's limits",
    status: "Built",
  },
  {
    module: "Multiple portfolios",
    how: "Several portfolios per user, each with its own name, runs, approvals and holdings; a new one starts empty",
    status: "Built",
  },
  {
    module: "Validation",
    how: "Critic checklist: five model checks plus a Python limits check; can send work back once",
    status: "Built",
  },
  {
    module: "Report",
    how: "Assembled in Python from the saved results: allocation, research, critic review, data sources and limitations",
    status: "Built",
  },
  {
    module: "Monitoring and rebalancing",
    how: "Performance since purchase, news since purchase, comparison with SPY",
    status: "Planned",
  },
  {
    module: "User profiling",
    how: "Risk profile (conservative, moderate, aggressive); capital fixed at $100,000",
    status: "Partly built",
    note: "amount and horizon planned",
  },
  {
    module: "Orchestration",
    how: "LangGraph state graph with a saved checkpoint that pauses for your approval",
    status: "Built",
  },
  {
    module: "Language model",
    how: "Claude through the Anthropic API, with LiteLLM as the fallback (Phase 1 design: OpenAI or Gemini)",
    status: "Built",
  },
  {
    module: "Databases",
    how: "One PostgreSQL database with the pgvector extension (Phase 1 design: PostgreSQL plus a vector database)",
    status: "Built",
  },
  {
    module: "Web",
    how: "FastAPI backend; React and Vite frontend written in strict TypeScript",
    status: "Built",
  },
  {
    module: "Usage tracking",
    how: "Every paid model call is stored with its tokens and estimated cost, whatever the provider",
    status: "Built",
  },
];

const STATUS_CLASS: Record<ComponentRow["status"], string> = {
  Built: "is-built",
  "Partly built": "is-partly",
  Planned: "is-planned",
};

/** The full component table. Scrolls inside its own box; the page never scrolls in presenting mode. */
export function ComponentTable() {
  return (
    <div className="how-components">
      <table className="how-table">
        <caption className="how-visually-hidden">
          Components of Agent of Odds and their status
        </caption>
        <thead>
          <tr>
            <th scope="col">Component</th>
            <th scope="col">How it is built</th>
            <th scope="col">Status</th>
          </tr>
        </thead>
        <tbody>
          {COMPONENTS.map((row) => (
            <tr key={row.module}>
              <th scope="row">{row.module}</th>
              <td>{row.how}</td>
              <td className="how-status-cell">
                <span className={`how-status ${STATUS_CLASS[row.status]}`}>
                  {row.status}
                </span>
                {row.note ? (
                  <span className="how-status-note">({row.note})</span>
                ) : null}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
