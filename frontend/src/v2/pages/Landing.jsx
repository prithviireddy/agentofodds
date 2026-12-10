import ArchitectureDiagram from "../components/ArchitectureDiagram.jsx";
import { Button, Tile } from "../ui.jsx";
import "../styles/landing.css";

const AGENTS = [
  {
    name: "Research Analyst",
    text: "Reads SEC filings, news and price history for each company and writes a cited research card with a stance.",
  },
  {
    name: "Portfolio & Risk Manager",
    text: "Turns the eligible companies into a minimum-variance portfolio within your risk profile's limits, then explains each weight.",
  },
  {
    name: "Critic & Reporter",
    text: "Checks the research and the portfolio against six tests, can send work back once, and writes the final report.",
  },
];

/** Signed-out home: what the product does, how a run flows, and the three agents. */
export default function Landing({ health }) {
  const loginConfigured = health?.login_configured !== false;
  return (
    <>
      <Tile tone="white">
        <div className="landing-hero">
          <h1 className="hero" tabIndex={-1}>
            Multi-agent financial research and portfolio management
          </h1>
          <p className="tagline">
            Three AI agents research 20 US companies, build a risk-limited paper
            portfolio and check it before you approve it.
          </p>
          {loginConfigured ? (
            <Button kind="primary" href="/auth/login">
              Sign in with Google
            </Button>
          ) : (
            <p className="caption">Sign-in is not configured on this server.</p>
          )}
          <p className="fine">Paper trading only. Data up to 31 Dec 2025.</p>
        </div>
      </Tile>

      <Tile tone="parchment">
        <h2 className="section-title">How a run works</h2>
        <div className="diagram-panel">
          <ArchitectureDiagram />
        </div>
        <p className="landing-link">
          <Button kind="link" href="#/how-it-works">
            Read how it works
          </Button>
        </p>
      </Tile>

      <Tile tone="dark">
        <h2 className="section-title">Three agents, one decision</h2>
        <div className="agent-grid">
          {AGENTS.map((agent) => (
            <article key={agent.name} className="agent">
              <h3>{agent.name}</h3>
              <p>{agent.text}</p>
            </article>
          ))}
        </div>
      </Tile>
    </>
  );
}
