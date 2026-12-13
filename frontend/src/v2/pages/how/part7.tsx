// Part 7, results and next steps: what we measured (14), and what is built and what is planned as one path (15).
import { AUTOMATED_TESTS, RUN, count } from "./data";
import type { SceneProps } from "./model";

const MEASURES: { figure: string; label: string }[] = [
  { figure: "54 s", label: "to research 20 companies" },
  { figure: "24", label: "AI calls in the run" },
  { figure: "$1.26", label: "on Claude Sonnet 5.5, in total" },
  {
    figure: "19 of 20",
    label: "ratings unchanged when the research was repeated",
  },
  { figure: count(RUN.stats.price_bars), label: "price candles stored" },
  { figure: count(RUN.stats.filing_passages), label: "filing passages stored" },
  { figure: count(AUTOMATED_TESTS), label: "automated tests" },
];

/** Scene 14: the measurements, as a ruled list of large figures. */
export function ResultsScene(_props: SceneProps) {
  return (
    <div className="how-measures">
      {MEASURES.map((item) => (
        <div key={item.label} className="how-measure">
          <p className="how-measure-figure">{item.figure}</p>
          <p className="how-measure-label">{item.label}</p>
        </div>
      ))}
      <p className="how-small how-measures-note">
        Recorded 13 Dec 2026, Claude Sonnet 5.5.
      </p>
    </div>
  );
}

interface Milestone {
  label: string;
  built: boolean;
}

/** Built milestones, then today, then planned ones: one line of the project's path. */
const PATH: Milestone[] = [
  { label: "Research from filings, news and prices", built: true },
  { label: "Ratings from fixed rules", built: true },
  { label: "Portfolio inside the limits", built: true },
  { label: "Critic checks and report", built: true },
  { label: "Charts, usage and sign-in", built: true },
  { label: "Several portfolios", built: true },
  { label: "Amount and time frame", built: false },
  { label: "Value over time", built: false },
  { label: "Rebalancing", built: false },
  { label: "Ratings set the weights", built: false },
];

const TODAY_AFTER = PATH.filter((item) => item.built).length;

/** Scene 15: the path from what is built to what is planned. Dots are spaced across the full width; one "Planned" tag covers the dashed part. */
export function BuiltScene(_props: SceneProps) {
  const last = PATH.length - 1;
  const at = (index: number) => (index / last) * 100;
  const todayAt = ((TODAY_AFTER - 1 + TODAY_AFTER) / 2 / last) * 100;
  const plannedFrom = at(TODAY_AFTER);
  return (
    <div className="how-roadmap">
      <div className="how-track">
        <span className="how-track-built" style={{ width: `${todayAt}%` }} />
        <span
          className="how-track-planned"
          style={{ left: `${todayAt}%`, width: `${100 - todayAt}%` }}
        />
        <p
          className="how-planned-tag"
          style={{ left: `${(plannedFrom + 100) / 2}%` }}
        >
          Planned
        </p>
        <p className="how-today-tag" style={{ left: `${todayAt}%` }}>
          Today
        </p>
        <ol className="how-roadmap-line">
          {PATH.map((item, index) => (
            <li
              key={item.label}
              className={`${item.built ? "is-built" : "is-planned"}${index % 2 === 0 ? " is-above" : " is-below"}${
                index === 0
                  ? " is-start"
                  : index === last
                    ? " is-finish"
                    : " is-mid"
              }`}
              style={{ left: `${at(index)}%` }}
            >
              <span className="how-roadmap-dot" aria-hidden="true" />
              <span className="how-roadmap-label">{item.label}</span>
            </li>
          ))}
        </ol>
      </div>
      <p className="how-limits-line">
        Practice money only, 20 US companies, research dates set by hand, and
        free price data.
      </p>
    </div>
  );
}

/** Scene 16: the questions, with a link back to the scene that starts each part. */
export function QuestionsScene({ onGo }: SceneProps) {
  const links: [string, string][] = [
    ["Part 1: The problem", "team"],
    ["Part 2: The big picture", "agents"],
    ["Part 3: Follow one company", "company"],
    ["Part 4: Inside each agent", "analyst"],
    ["Part 5: Why you can trust it", "rules"],
    ["Part 6: Live demo", "demo"],
    ["Part 7: Results and next steps", "results"],
  ];
  return (
    <div className="how-questions">
      <p className="how-questions-lead">
        Thank you. Choose a part to go back to it.
      </p>
      <div className="how-back-links">
        {links.map(([label, id]) => (
          <button
            key={id}
            type="button"
            className="how-button"
            onClick={() => onGo(id)}
          >
            {label}
          </button>
        ))}
      </div>
    </div>
  );
}
