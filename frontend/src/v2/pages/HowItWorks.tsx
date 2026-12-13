import ArchitectureDiagram from "../components/ArchitectureDiagram";
import { dateLabel, type Tone } from "../format";
import { PageHeader, Rating, Region, StatusText } from "../ui";
import type { PageCommonProps } from "../appTypes";
import type { Confidence, Stance } from "../types";
import "../styles/how.css";

const STATUS_TONES: Record<string, Tone> = {
  Built: "good",
  "Partly built": "warn",
  Planned: "neutral",
};

// Deck module, how it is built, status, and an optional note shown in muted text under the status.
interface ComponentRow {
  module: string;
  how: string | ((cutoff: string | null) => string);
  status: string;
  note?: string;
}

const COMPONENTS: ComponentRow[] = [
  {
    module: "Authentication",
    how: "Google sign-in with an allowlist; each user sees only their own runs",
    status: "Built",
  },
  {
    module: "Financial data retrieval",
    how: (cutoff) =>
      `SEC 10-K filings and XBRL facts, Finnhub company news, Yahoo daily prices for the companies and SPY, stored as snapshots up to the configured cutoff${cutoff ? ` (currently ${cutoff})` : ""}`,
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
    module: "Validation",
    how: "Critic checklist: five model checks plus a Python limits check; can send work back once",
    status: "Built",
  },
  {
    module: "Report",
    how: "Report with allocation, research, critic review, data sources and limitations",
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
    how: "Claude through the Anthropic API, with LiteLLM as the fallback (deck: OpenAI or Gemini)",
    status: "Built",
  },
  {
    module: "Databases",
    how: "One PostgreSQL database with the pgvector extension (deck: PostgreSQL plus a vector database)",
    status: "Built",
  },
  {
    module: "Web",
    how: "FastAPI backend, React and Vite frontend",
    status: "Built",
  },
  {
    module: "LLM usage",
    how: "Every paid model call is stored with its tokens and estimated cost, whatever the provider",
    status: "Built",
  },
];

const AGENTS = [
  {
    name: "Research Analyst",
    text: "Reads SEC filings, news and price history for each company and writes a cited research card with a stance.",
    uses: "fundamentals, news, technicals and market-context tools; retrieved 10-K passages",
  },
  {
    name: "Portfolio & Risk Manager",
    text: "Turns the eligible companies into a minimum-variance portfolio within your risk profile's limits, then explains each weight.",
    uses: "eligibility rules, minimum-variance optimiser, risk figures",
  },
  {
    name: "Critic & Reporter",
    text: "Checks the research and the portfolio against six tests, can send work back once, and writes the final report.",
    uses: "six-point checklist, one revision round, report writer",
  },
];

const RATING_RULES = [
  {
    word: "Buy",
    text: "Fundamentals are Positive, at least 3 of the 4 areas are Positive, and no serious risk is reported.",
  },
  {
    word: "Avoid",
    text: "Fundamentals are Negative, or a serious risk is reported. Avoid companies are not bought.",
  },
  {
    word: "Hold",
    text: "Everything else.",
  },
  {
    word: "Confidence",
    text: "High when all four areas have data and at least 3 agree. Low when two or more areas have no data. Otherwise Medium.",
  },
];

// Illustrative only: these are not real companies or real ratings.
const RATING_EXAMPLES: {
  stance: Stance;
  confidence: Confidence;
  text: string;
}[] = [
  {
    stance: "BUY",
    confidence: "high",
    text: "Fundamentals, news and price trend are Positive, market is Mixed, and no serious risk is reported.",
  },
  {
    stance: "HOLD",
    confidence: "medium",
    text: "Fundamentals are Mixed, news and price trend are Positive, market is Negative. No area is missing and only two agree.",
  },
  {
    stance: "AVOID",
    confidence: "low",
    text: "Fundamentals are Negative. News and price trend have no data, so confidence is Low.",
  },
];

const TEAM = [
  "Kanikaram Medara Yashwanth Krishna",
  "Reddygari Pruthvinath Reddy",
  "Mannam Mrudhula",
];

/** Public page: how the system is built, against the Phase-1 design. Reads no run data. */
export default function HowItWorks({
  universe,
}: Pick<PageCommonProps, "universe">) {
  const cutoff = universe ? dateLabel(universe.cutoff) : null;
  const fillLabel = universe ? dateLabel(universe.fill_date) : undefined;
  return (
    <>
      <PageHeader
        title="How Agent of Odds works"
        lead="The Phase-1 design proposed seven specialised agents. The built system groups them into three agents with clear tools, coordinated by LangGraph."
      />

      <div className="how-top">
        <Region
          title="Workflow"
          labelledBy="how-workflow"
          className="how-workflow"
        >
          <ArchitectureDiagram
            cutoffLabel={cutoff ?? undefined}
            fillLabel={fillLabel}
          />
          <ul className="how-legend" aria-label="Diagram legend">
            <li>
              <span className="how-swatch" aria-hidden="true" />
              Built
            </li>
            <li>
              <span className="how-tag">Partly built</span>
            </li>
            <li>
              <span className="how-swatch is-planned" aria-hidden="true" />
              Planned
            </li>
          </ul>
        </Region>

        <Region
          title="Three agents"
          labelledBy="how-agents"
          className="how-agents-region"
        >
          {AGENTS.map((agent) => (
            <article key={agent.name} className="how-agent">
              <h3>{agent.name}</h3>
              <p>{agent.text}</p>
              <p className="how-uses">Uses: {agent.uses}</p>
            </article>
          ))}
        </Region>
      </div>

      <Region title="System components" labelledBy="how-components">
        <table className="how-table" aria-labelledby="how-components">
          <thead>
            <tr>
              <th scope="col">Deck module</th>
              <th scope="col">How it is built</th>
              <th scope="col">Status</th>
            </tr>
          </thead>
          <tbody>
            {COMPONENTS.map((row) => (
              <tr key={row.module}>
                <th scope="row">{row.module}</th>
                <td>
                  {typeof row.how === "function" ? row.how(cutoff) : row.how}
                </td>
                <td className="how-status-cell">
                  <StatusText tone={STATUS_TONES[row.status]}>
                    {row.status}
                  </StatusText>
                  {row.note ? (
                    <span className="how-status-note">({row.note})</span>
                  ) : null}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Region>

      <Region title="How a rating is decided" labelledBy="how-rating">
        <div className="how-rating-body">
          <div>
            <p className="how-rating-intro">
              The analyst judges four areas: fundamentals, news, price trend and
              market. Each area is Positive, Mixed, Negative or No data, with
              one sentence of reason.
            </p>
            <dl className="how-rules">
              {RATING_RULES.map((rule) => (
                <div key={rule.word} className="how-rule">
                  <dt>{rule.word}</dt>
                  <dd>{rule.text}</dd>
                </div>
              ))}
            </dl>
            <p className="how-rating-intro">
              A rating never changes the portfolio weights. The only effect is
              that Avoid companies are not bought.
            </p>
          </div>
          <div>
            <p className="how-examples-note">Examples, not real companies.</p>
            <ul className="how-examples">
              {RATING_EXAMPLES.map((example) => (
                <li key={example.stance}>
                  <Rating
                    stance={example.stance}
                    confidence={example.confidence}
                    showConfidence
                  />
                  <span>{example.text}</span>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </Region>

      <Region title="Project" labelledBy="how-project">
        <p className="how-project-lead">
          Major project phase 1, Department of CSE (AI &amp; ML), CMR College of
          Engineering &amp; Technology, batch 91 (2026–2027).
        </p>
        <div className="how-team">
          <h3>Team</h3>
          <ul>
            {TEAM.map((name) => (
              <li key={name}>{name}</li>
            ))}
          </ul>
        </div>
        <p className="how-guide">Guide: Dr. Anil Kumar, Assistant Professor.</p>
      </Region>
    </>
  );
}
