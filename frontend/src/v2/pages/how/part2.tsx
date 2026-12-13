// Part 2, the big picture: the hand-over from station to station (4), and the mapping from the seven Phase-1 roles
// to the three agents. The system diagram is in diagram.tsx (scene 5).
import { Fragment } from "react";
import type { SceneProps, WhoKind } from "./model";
import { Who } from "./shared";

interface Station {
  name: string;
  who: WhoKind[];
  python: string;
  ai: string;
}

const STATIONS: Station[] = [
  {
    name: "Research Analyst",
    who: ["ai", "data"],
    python:
      "Collects the evidence and re-checks growth, price trend and market with fixed rules.",
    ai: "Judges four areas and gives a reason for each, with sources.",
  },
  {
    name: "Portfolio & Risk Manager",
    who: ["python", "ai"],
    python:
      "Works out the risk of each company and the lowest-risk split inside the limits.",
    ai: "Explains each weight in plain words. It does not change a weight.",
  },
  {
    name: "Critic & Reporter",
    who: ["ai", "python"],
    python: "Checks the limits and assembles the report.",
    ai: "Checks the work in five ways and can send it back once.",
  },
];

/** The word on each arrow. The arrow after the last agent leads to your approval. */
const PASSES = ["Evidence and ratings", "Portfolio", "Approval"];

const ROLE_MAP: { role: string; agent: string }[] = [
  { role: "Fundamental analyst", agent: "Research Analyst" },
  { role: "Technical analyst", agent: "Research Analyst" },
  { role: "News analyst", agent: "Research Analyst" },
  { role: "Market research", agent: "Research Analyst" },
  { role: "Risk assessment", agent: "Portfolio & Risk Manager" },
  { role: "Portfolio optimisation", agent: "Portfolio & Risk Manager" },
  { role: "Critic", agent: "Critic & Reporter" },
];

/** Scene 4: three agents in a row, then your approval. Equal columns; each arrow sits in its own gap. */
export function AgentsScene(_props: SceneProps) {
  return (
    <div className="how-handover">
      <div className="how-stations">
        {STATIONS.map((station, index) => (
          <Fragment key={station.name}>
            <article className="how-station">
              <h3>{station.name}</h3>
              <div className="how-station-split">
                <Who kind="python" />
                <p>{station.python}</p>
              </div>
              <div className="how-station-split">
                <Who kind="ai" />
                <p>{station.ai}</p>
              </div>
            </article>
            <div className="how-pass">
              <span className="how-pass-word">{PASSES[index]}</span>
              <span className="how-pass-line" aria-hidden="true" />
            </div>
          </Fragment>
        ))}
        <article className="how-station is-you">
          <h3>You approve</h3>
          <div className="how-station-split">
            <Who kind="you" />
            <p>
              The run pauses at a checkpoint. Nothing is bought without your
              approval.
            </p>
          </div>
        </article>
      </div>
      <div className="how-rolemap">
        <p className="how-rolemap-title">
          Phase 1 proposed seven roles. Here is where each went.
        </p>
        <ul>
          {ROLE_MAP.map((item) => (
            <li key={item.role}>
              <span>{item.role}</span>
              <span className="how-rolemap-agent">{item.agent}</span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
