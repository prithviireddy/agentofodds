import "../styles/how.css";

const BUILT = {
  fill: "#ffffff",
  stroke: "#1d1d1f",
  strokeWidth: 1.25,
};

const PLANNED = {
  fill: "#ffffff",
  stroke: "#7a7a7a",
  strokeWidth: 1.25,
  strokeDasharray: "5 4",
};

const GROUP = {
  fill: "#f5f5f7",
  stroke: "#1d1d1f",
  strokeWidth: 1.25,
};

/** One step box, 300 wide, centred on x=280. Planned steps are dashed and muted. */
function Step({ y, title, sub, planned = false }) {
  const style = planned ? PLANNED : BUILT;
  const ink = planned ? "#6e6e73" : "#1d1d1f";
  return (
    <g>
      <rect x={130} y={y} width={300} height={52} rx={8} {...style} />
      <text
        x={280}
        y={y + 22}
        textAnchor="middle"
        fontSize={14}
        fontWeight={600}
        fill={ink}
      >
        {title}
      </text>
      <text x={280} y={y + 40} textAnchor="middle" fontSize={11} fill="#6e6e73">
        {sub}
      </text>
    </g>
  );
}

/** Straight arrow from the bottom of one step to the top of the next. */
function Arrow({ y1, y2, planned = false }) {
  return (
    <line
      x1={280}
      y1={y1}
      x2={280}
      y2={y2}
      stroke={planned ? "#7a7a7a" : "#1d1d1f"}
      strokeWidth={1.25}
      strokeDasharray={planned ? "4 3" : undefined}
      markerEnd={planned ? "url(#arch-arrow-muted)" : "url(#arch-arrow)"}
    />
  );
}

/** Workflow diagram of a run, with the built and planned steps. compact only narrows the figure. */
export default function ArchitectureDiagram({ compact = false }) {
  return (
    <figure className={`arch-figure${compact ? " is-compact" : ""}`}>
      <div className="arch-scroll">
        <svg
          className="arch-svg"
          viewBox="0 0 600 1030"
          role="img"
          aria-labelledby="arch-title arch-desc"
        >
          <title id="arch-title">Agent of Odds workflow</title>
          <desc id="arch-desc">
            Steps in order: choose a risk profile, collect financial data,
            retrieve evidence with RAG, the Research Analyst agent with four
            skills, candidate selection, the Portfolio and Risk Manager, the
            Critic and Reporter review, your approval, the open paper book, and
            the report; planned steps are monitoring the portfolio and
            suggesting rebalancing.
          </desc>
          <defs>
            <marker
              id="arch-arrow"
              viewBox="0 0 8 8"
              refX={7}
              refY={4}
              markerWidth={8}
              markerHeight={8}
              orient="auto-start-reverse"
            >
              <path d="M0 0 L8 4 L0 8 z" fill="#1d1d1f" />
            </marker>
            <marker
              id="arch-arrow-muted"
              viewBox="0 0 8 8"
              refX={7}
              refY={4}
              markerWidth={8}
              markerHeight={8}
              orient="auto-start-reverse"
            >
              <path d="M0 0 L8 4 L0 8 z" fill="#6e6e73" />
            </marker>
          </defs>

          {/* Step 1, with its partly built tag */}
          <Step
            y={16}
            title="Choose a risk profile"
            sub="Conservative, moderate or aggressive"
          />
          <rect
            x={440}
            y={31}
            width={78}
            height={18}
            rx={9}
            fill="#f5f5f7"
            stroke="#6e6e73"
            strokeWidth={1}
          />
          <text x={479} y={44} textAnchor="middle" fontSize={10} fill="#333333">
            Partly built
          </text>

          <Step
            y={92}
            title="Collect financial data"
            sub="SEC filings, Finnhub news, Yahoo prices to 31 Dec 2025"
          />
          <Step
            y={168}
            title="Retrieve evidence (RAG)"
            sub="pgvector search over 10-K passages"
          />

          {/* Research Analyst agent group with four skills */}
          <rect x={110} y={244} width={340} height={144} rx={12} {...GROUP} />
          <text
            x={280}
            y={266}
            textAnchor="middle"
            fontSize={14}
            fontWeight={600}
            fill="#1d1d1f"
          >
            Research Analyst agent
          </text>
          {[
            { x: 122, label: "Fundamentals", size: 10 },
            { x: 199, label: "Technicals", size: 11 },
            { x: 276, label: "News", size: 11 },
            { x: 353, label: "Market", size: 11 },
          ].map((skill) => (
            <g key={skill.label}>
              <rect
                x={skill.x}
                y={280}
                width={74}
                height={40}
                rx={6}
                {...BUILT}
              />
              <text
                x={skill.x + 37}
                y={304}
                textAnchor="middle"
                fontSize={skill.size}
                fontWeight={600}
                fill="#1d1d1f"
              >
                {skill.label}
              </text>
            </g>
          ))}
          <text
            x={280}
            y={344}
            textAnchor="middle"
            fontSize={11}
            fill="#6e6e73"
          >
            One agent, four skills, cited findings
          </text>
          <text
            x={280}
            y={362}
            textAnchor="middle"
            fontSize={11}
            fill="#6e6e73"
          >
            (the deck&apos;s four research agents)
          </text>

          <Step
            y={420}
            title="Candidate selection"
            sub="Drops AVOID stances and failed research"
          />
          <Step
            y={496}
            title="Portfolio & Risk Manager"
            sub="Minimum-variance weights within limits"
          />
          <Step
            y={572}
            title="Critic & Reporter review"
            sub="Six checks. A rejection ends the run"
          />
          <Step
            y={648}
            title="Your approval"
            sub="The run pauses. Declining ends it"
          />
          <Step
            y={724}
            title="Open paper book"
            sub="Bought at the 2 Jan 2026 close"
          />
          <Step
            y={800}
            title="Write the report"
            sub="Research, portfolio, checks and sources"
          />
          <Step
            y={876}
            planned
            title="Monitor the portfolio"
            sub="Performance and news since purchase"
          />
          <Step y={952} planned title="Suggest rebalancing" sub="Planned" />

          {/* Built flow */}
          <Arrow y1={68} y2={92} />
          <Arrow y1={144} y2={168} />
          <Arrow y1={220} y2={244} />
          <Arrow y1={388} y2={420} />
          <Arrow y1={472} y2={496} />
          <Arrow y1={548} y2={572} />
          <Arrow y1={624} y2={648} />
          <Arrow y1={700} y2={724} />
          <Arrow y1={776} y2={800} />

          {/* Planned flow */}
          <Arrow y1={852} y2={876} planned />
          <Arrow y1={928} y2={952} planned />

          {/* Loop A: critic asks the research agent to revise one company, once */}
          <path
            d="M430 604 H520 V316 H456"
            fill="none"
            stroke="#6e6e73"
            strokeWidth={1.25}
            strokeDasharray="4 3"
            markerEnd="url(#arch-arrow-muted)"
          />
          <text
            transform="translate(536 460) rotate(-90)"
            textAnchor="middle"
            fontSize={11}
            fill="#333333"
          >
            Revise one company (once)
          </text>

          {/* Loop B: critic asks the portfolio step to revise weights */}
          <path
            d="M430 588 H472 V522 H436"
            fill="none"
            stroke="#6e6e73"
            strokeWidth={1.25}
            strokeDasharray="4 3"
            markerEnd="url(#arch-arrow-muted)"
          />
          <text
            transform="translate(486 555) rotate(-90)"
            textAnchor="middle"
            fontSize={11}
            fill="#333333"
          >
            Revise weights
          </text>

          {/* Loop C: planned feedback from monitoring to data collection */}
          <path
            d="M130 978 H90 V118 H124"
            fill="none"
            stroke="#7a7a7a"
            strokeWidth={1.25}
            strokeDasharray="4 3"
            markerEnd="url(#arch-arrow-muted)"
          />
          <text
            transform="translate(76 548) rotate(-90)"
            textAnchor="middle"
            fontSize={11}
            fill="#6e6e73"
          >
            Planned: new data starts the next run
          </text>
        </svg>
      </div>
      <figcaption className="arch-caption">
        Solid boxes are built. Dashed boxes are planned.
      </figcaption>
    </figure>
  );
}
