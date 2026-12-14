import "../styles/architecture.css";

// Colours come from the classes in styles/architecture.css, which read the tokens in styles/app.css.

/** One step box, 300 wide, centred on x=280. Planned steps are dashed and muted. */
interface StepProps {
  y: number;
  title: string;
  sub: string;
  planned?: boolean;
}

function Step({ y, title, sub, planned = false }: StepProps) {
  return (
    <g>
      <rect
        className={`arch-box${planned ? " is-planned" : ""}`}
        x={130}
        y={y}
        width={300}
        height={52}
        rx={8}
      />
      <text
        className={`arch-text${planned ? " arch-muted" : ""}`}
        x={280}
        y={y + 22}
        textAnchor="middle"
        fontSize={14}
        fontWeight={600}
      >
        {title}
      </text>
      <text
        className="arch-muted"
        x={280}
        y={y + 40}
        textAnchor="middle"
        fontSize={11}
      >
        {sub}
      </text>
    </g>
  );
}

/** Straight arrow from the bottom of one step to the top of the next. */
interface ArrowProps {
  y1: number;
  y2: number;
  planned?: boolean;
}

function Arrow({ y1, y2, planned = false }: ArrowProps) {
  return (
    <line
      className={`arch-line${planned ? " is-muted" : ""}`}
      x1={280}
      y1={y1}
      x2={280}
      y2={y2}
      markerEnd={planned ? "url(#arch-arrow-muted)" : "url(#arch-arrow)"}
    />
  );
}

/** Workflow diagram of a run, with the built and planned steps. compact only narrows the figure. */
export interface ArchitectureDiagramProps {
  compact?: boolean;
  cutoffLabel?: string | null;
  fillLabel?: string | null;
}

export default function ArchitectureDiagram({
  compact = false,
  cutoffLabel,
  fillLabel,
}: ArchitectureDiagramProps) {
  const collectSub = cutoffLabel
    ? `SEC filings, Finnhub news, Yahoo prices to ${cutoffLabel}`
    : "SEC filings, Finnhub news and Yahoo prices";
  const fillSub = fillLabel
    ? `Bought at the ${fillLabel} close`
    : "Bought at the next market close";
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
              <path className="arch-head" d="M0 0 L8 4 L0 8 z" />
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
              <path className="arch-head is-muted" d="M0 0 L8 4 L0 8 z" />
            </marker>
          </defs>

          {/* Step 1, with its partly built tag */}
          <Step
            y={16}
            title="Choose a risk profile"
            sub="Conservative, moderate or aggressive"
          />
          <rect
            className="arch-tag"
            x={440}
            y={31}
            width={78}
            height={18}
            rx={9}
          />
          <text
            className="arch-text"
            x={479}
            y={44}
            textAnchor="middle"
            fontSize={10}
          >
            Partly built
          </text>

          <Step y={92} title="Collect financial data" sub={collectSub} />
          <Step
            y={168}
            title="Retrieve evidence (RAG)"
            sub="pgvector search over 10-K passages"
          />

          {/* Research Analyst agent group with four skills */}
          <rect
            className="arch-group"
            x={110}
            y={244}
            width={340}
            height={144}
            rx={12}
          />
          <text
            className="arch-text"
            x={280}
            y={266}
            textAnchor="middle"
            fontSize={14}
            fontWeight={600}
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
                className="arch-box"
                x={skill.x}
                y={280}
                width={74}
                height={40}
                rx={6}
              />
              <text
                className="arch-text"
                x={skill.x + 37}
                y={304}
                textAnchor="middle"
                fontSize={skill.size}
                fontWeight={600}
              >
                {skill.label}
              </text>
            </g>
          ))}
          <text
            className="arch-muted"
            x={280}
            y={344}
            textAnchor="middle"
            fontSize={11}
          >
            One agent, four skills, cited findings
          </text>
          <text
            className="arch-muted"
            x={280}
            y={362}
            textAnchor="middle"
            fontSize={11}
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
          <Step y={724} title="Open paper book" sub={fillSub} />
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
            className="arch-line is-muted"
            d="M430 604 H520 V316 H456"
            markerEnd="url(#arch-arrow-muted)"
          />
          <text
            className="arch-text"
            transform="translate(536 460) rotate(-90)"
            textAnchor="middle"
            fontSize={11}
          >
            Revise one company (once)
          </text>

          {/* Loop B: critic asks the portfolio step to revise weights */}
          <path
            className="arch-line is-muted"
            d="M430 588 H472 V522 H436"
            markerEnd="url(#arch-arrow-muted)"
          />
          <text
            className="arch-text"
            transform="translate(486 555) rotate(-90)"
            textAnchor="middle"
            fontSize={11}
          >
            Revise weights
          </text>

          {/* Loop C: planned feedback from monitoring to data collection */}
          <path
            className="arch-line is-muted"
            d="M130 978 H90 V118 H124"
            markerEnd="url(#arch-arrow-muted)"
          />
          <text
            className="arch-muted"
            transform="translate(76 548) rotate(-90)"
            textAnchor="middle"
            fontSize={11}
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
