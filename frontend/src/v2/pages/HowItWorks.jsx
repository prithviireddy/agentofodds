import ArchitectureDiagram from "../components/ArchitectureDiagram.jsx";
import { PageHeader, StatusText, Tile } from "../ui.jsx";
import "../styles/how.css";

const STATUS_TONES = {
  Built: "good",
  "Partly built": "warn",
  Planned: "neutral",
};

// Deck module, how it is built, status, and an optional note shown in muted text under the status.
const COMPONENTS = [
  {
    module: "Authentication",
    how: "Google sign-in with an allowlist; each user sees only their own runs",
    status: "Built",
  },
  {
    module: "Financial data retrieval",
    how: "SEC 10-K filings and XBRL facts, Finnhub company news, Yahoo daily prices for 20 companies and SPY, stored as snapshots up to 31 Dec 2025",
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
    how: "Claude Haiku through LiteLLM (deck: OpenAI or Gemini)",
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

const TEAM = [
  "Kanikaram Medara Yashwanth Krishna",
  "Reddygari Pruthvinath Reddy",
  "Mannam Mrudhula",
];

/** Public page: how the system is built, against the Phase-1 design. Reads no run data. */
export default function HowItWorks() {
  return (
    <>
      <Tile tone="white" narrow>
        <PageHeader
          title="How Agent of Odds works"
          lead="The Phase-1 design proposed seven specialised agents. The built system groups them into three agents with clear tools, coordinated by LangGraph."
        />
      </Tile>

      <Tile tone="parchment" narrow>
        <h2 className="section-title">Workflow</h2>
        <div className="diagram-panel">
          <ArchitectureDiagram />
        </div>
        <ul className="legend" aria-label="Diagram legend">
          <li>
            <span className="legend-swatch" aria-hidden="true" />
            Built
          </li>
          <li>
            <span className="legend-swatch" aria-hidden="true" />
            <span className="legend-tag">Partly built</span>
          </li>
          <li>
            <span className="legend-swatch is-planned" aria-hidden="true" />
            Planned
          </li>
        </ul>
      </Tile>

      <Tile tone="white" narrow>
        <h2 className="section-title">System components</h2>
        <div className="table-wrap">
          <table className="data-table component-table">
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
                  <td>{row.how}</td>
                  <td className="status-cell">
                    <StatusText tone={STATUS_TONES[row.status]}>
                      {row.status}
                    </StatusText>
                    {row.note ? (
                      <span className="status-note">({row.note})</span>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Tile>

      <Tile tone="dark" narrow>
        <h2 className="section-title">Three agents</h2>
        <div className="how-agents">
          {AGENTS.map((agent) => (
            <article key={agent.name} className="how-agent">
              <h3>{agent.name}</h3>
              <p>{agent.text}</p>
              <p className="uses">Uses: {agent.uses}</p>
            </article>
          ))}
        </div>
      </Tile>

      <Tile tone="white" narrow>
        <h2 className="section-title">Project</h2>
        <p className="lead">
          Major project phase 1, Department of CSE (AI &amp; ML), CMR College of
          Engineering &amp; Technology, batch 91 (2026–2027).
        </p>
        <div className="project-team">
          <h3>Team</h3>
          <ul>
            {TEAM.map((name) => (
              <li key={name}>{name}</li>
            ))}
          </ul>
        </div>
        <p className="project-guide">
          Guide: Dr. Anil Kumar, Assistant Professor.
        </p>
      </Tile>
    </>
  );
}
