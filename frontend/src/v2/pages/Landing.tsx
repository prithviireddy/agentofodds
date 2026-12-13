import ArchitectureDiagram from "../components/ArchitectureDiagram";
import { dateLabel } from "../format";
import { Button } from "../ui";
import type { PageCommonProps } from "../appTypes";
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
    text: "Runs five checks on the research and the portfolio, with a limits check in Python; it can send work back once, and Python assembles the final report.",
  },
];

/** Signed-out sign-in page: what the product does, the sign-in button, how a run flows, and the three agents. */
export default function Landing({
  health,
  universe,
}: Pick<PageCommonProps, "health" | "universe">) {
  const loginConfigured = health?.login_configured !== false;
  return (
    <div className="land-page">
      <div className="land-left">
        <h1 className="land-title" tabIndex={-1}>
          Multi-agent financial research and portfolio management
        </h1>
        <p className="land-tagline">
          Three AI agents research the US companies you choose, build a
          risk-limited paper portfolio and check it before you approve it.
        </p>
        {loginConfigured ? (
          <Button kind="primary" href="/auth/login">
            Sign in with Google
          </Button>
        ) : (
          <p className="land-caption">
            Sign-in is not configured on this server.
          </p>
        )}
        <p className="land-fine">
          Paper trading only.
          {universe ? ` Data up to ${dateLabel(universe.cutoff)}.` : ""}
        </p>
        <p className="land-link">
          <Button kind="link" href="/how-it-works">
            Read how it works
          </Button>
        </p>

        <section className="land-agents" aria-labelledby="land-agents-title">
          <h2 id="land-agents-title" className="land-agents-title">
            Three agents, one decision
          </h2>
          {AGENTS.map((agent) => (
            <article key={agent.name} className="land-agent">
              <h3>{agent.name}</h3>
              <p>{agent.text}</p>
            </article>
          ))}
        </section>
      </div>

      <section className="land-right" aria-labelledby="land-run">
        <h2 id="land-run" className="land-run-title">
          How a run works
        </h2>
        <ArchitectureDiagram
          cutoffLabel={universe ? dateLabel(universe.cutoff) : undefined}
          fillLabel={universe ? dateLabel(universe.fill_date) : undefined}
        />
      </section>
    </div>
  );
}
