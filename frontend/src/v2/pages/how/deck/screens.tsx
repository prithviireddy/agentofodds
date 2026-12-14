// Main screens with fixed words: title, the three roles, the agents, the decision, what comes next, and the question list.
import { CAPITAL_TEXT } from "./facts";
import { BOARD } from "../data";
import { at, type ScreenProps } from "./shared";
import { DECIDE, QUESTIONS } from "./ids";

export function TitleScreen() {
  return (
    <>
      <h1 className="dk-big" style={at(74, 84)}>
        Agent
        <br />
        of Odds
      </h1>
      <p className="dk-lead" style={at(80, 420, 690)}>
        AI agents research {BOARD.length} companies and build a {CAPITAL_TEXT}{" "}
        practice portfolio. <b>You make the final decision.</b>
      </p>
      <div className="dk-credits" style={at(80, 700, 1440)}>
        <div>
          <b>
            Kanikaram Medara Yashwanth Krishna
            <br />
            Reddygari Pruthvinath Reddy
            <br />
            Mannam Mrudhula
          </b>
        </div>
        <div>
          <span className="dk-muted">Guided by</span>
          <br />
          <b>Dr. Anil Kumar</b>
        </div>
        <div>
          <span className="dk-muted">
            CSE (AI &amp; ML), CMR College of Engineering &amp; Technology,
            batch 91
          </span>
        </div>
      </div>
    </>
  );
}

export function RolesScreen() {
  return (
    <>
      <h1 className="dk-sr">Who does what: AI, Python and you</h1>
      <div
        className="dk-panel dk-ai"
        style={{ left: -1000, width: 1534, paddingLeft: 1080 }}
      >
        <h2>AI</h2>
        <p>reads the evidence and gives its judgement</p>
      </div>
      <div className="dk-panel dk-py" style={{ left: 534, width: 533 }}>
        <h2>Python</h2>
        <p>does the maths and applies fixed rules</p>
      </div>
      <div
        className="dk-panel dk-you"
        style={{ left: 1067, width: 1533, paddingRight: 1080 }}
      >
        <h2>You</h2>
        <p>approve it, or nothing is bought</p>
      </div>
    </>
  );
}

const AGENTS: { name: string; text: string; tags: [string, string][] }[] = [
  {
    name: "Research Analyst",
    text: "Reads the evidence and judges each company.",
    tags: [
      ["ai", "AI judges"],
      ["py", "Python re-checks"],
    ],
  },
  {
    name: "Portfolio & Risk Manager",
    text: "Splits the money at the lowest risk.",
    tags: [
      ["py", "Python calculates"],
      ["ai", "AI explains"],
    ],
  },
  {
    name: "Critic & Reporter",
    text: "Checks the work and writes it up.",
    tags: [
      ["ai", "AI checks"],
      ["py", "Python reports"],
    ],
  },
  { name: "You", text: "Approve or decline.", tags: [["you", "You decide"]] },
];

export function AgentsScreen() {
  return (
    <>
      <h1 className="dk-h">Three agents, then you</h1>
      {AGENTS.map((agent, i) => (
        <div
          key={agent.name}
          className="dk-col dk-agent"
          style={at(80 + i * 370, 220, 330)}
        >
          <div className="dk-agent-head">
            <h2>{agent.name}</h2>
          </div>
          <p style={{ height: 126 }}>{agent.text}</p>
          <div className="dk-agent-tags">
            {agent.tags.map(([kind, text]) => (
              <div key={text} className={`dk-tag is-large dk-${kind}`}>
                {text}
              </div>
            ))}
          </div>
        </div>
      ))}
      <svg
        className="dk-abs dk-arrow"
        style={at(80, 590)}
        width={1060}
        height={70}
        fill="none"
        stroke="currentColor"
        strokeWidth={3}
        aria-hidden="true"
      >
        <path d="M900 4 V40 H120 V8" />
        <path d="M108 20 L120 6 L132 20" />
      </svg>
      <p className="dk-note dk-abs" style={at(380, 646)}>
        Weak work is sent back once
      </p>
    </>
  );
}

export function DecideScreen({ open }: ScreenProps) {
  return (
    <>
      <div className="dk-flood" />
      <h1 className="dk-big is-dark" style={at(74, 90)}>
        Now you decide
      </h1>
      <p className="dk-lead-dark" style={at(80, 430, 760)}>
        Live: start an empty portfolio, pick five companies, watch the agents,
        then approve.
      </p>
      <div className="dk-abs dk-pair" style={at(80, 650)}>
        <a className="dk-btn is-dark" href="/portfolios/new">
          Open a new portfolio
        </a>
        <button
          type="button"
          className="dk-btn is-ring"
          onClick={() => open("replay", DECIDE)}
        >
          Replay the recorded run
        </button>
      </div>
    </>
  );
}

export function NextScreen() {
  return (
    <>
      <h1 className="dk-h">What comes next</h1>
      <div className="dk-col dk-abs" style={at(80, 250, 560)}>
        <h2>Today</h2>
        <p style={{ fontSize: 34 }}>
          Practice money
          <br />
          {BOARD.length} US companies
          <br />
          Research dates set by hand
          <br />
          Free price data
        </p>
      </div>
      <div className="dk-abs" style={at(720, 250, 800)}>
        {[
          "Choose your own amount and time frame",
          "Track the value over time",
          "Suggest when to rebalance",
          "Let ratings influence the weights",
        ].map((item) => (
          <div key={item} className="dk-next-item">
            {item}
          </div>
        ))}
      </div>
    </>
  );
}

const ASKS: [string, string][] = [
  ["system", "System architecture"],
  ["rules", "Try the rating rules"],
  ["company", "Follow one company"],
  ["sources", "Sources behind a claim"],
  ["instructions", "Instructions given to the AI"],
  ["compare", "Comparison with other systems"],
  ["split", "How money is split"],
];

export function QuestionsScreen({ open }: ScreenProps) {
  return (
    <>
      <h1 className="dk-big" style={at(74, 84)}>
        Questions
      </h1>
      <p className="dk-lead" style={at(80, 290)}>
        Thank you. Open any of these for more detail.
      </p>
      {ASKS.map(([id, label], i) => (
        <button
          key={id}
          type="button"
          className="dk-ask"
          style={at(80 + (i % 4) * 365, 440 + Math.floor(i / 4) * 150, 345)}
          onClick={() => open(id, QUESTIONS)}
        >
          {label}
        </button>
      ))}
    </>
  );
}
