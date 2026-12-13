// Scene 5: the system as a clickable diagram. Boxes are buttons. Lines are routed so that none crosses a box or
// another line. Agents do not call each other: the workflow calls each agent, and Claude serves all three.
import { useEffect, useState } from "react";
import { ComponentTable } from "./components";
import { Who, useReducedMotion } from "./shared";
import type { SceneProps, WhoKind } from "./model";

export type NodeId =
  | "browser"
  | "server"
  | "workflow"
  | "analyst"
  | "portfolio"
  | "critic"
  | "claude"
  | "postgres"
  | "sources";

interface Node {
  id: NodeId;
  label: string;
  /** Centre in diagram units (1000 wide, 520 high). */
  x: number;
  y: number;
  what: string;
  why: string;
  who: WhoKind[];
}

export const BOX_W = 170;
export const BOX_H = 100;

export const NODES: Node[] = [
  {
    id: "browser",
    label: "Browser",
    x: 95,
    y: 260,
    what: "Shows the pages you use: the run, the research board, the portfolios and the price charts.",
    why: "A web page needs no install and shows a run as it happens. TypeScript checks the page code before it runs.",
    who: ["you"],
  },
  {
    id: "server",
    label: "Server (FastAPI)",
    x: 290,
    y: 260,
    what: "Answers the browser, starts runs, and reads prices and results from the database.",
    why: "The maths and the AI tools are written in Python, so the server is too. FastAPI exposes them with little code.",
    who: ["python"],
  },
  {
    id: "workflow",
    label: "Workflow (LangGraph)",
    x: 485,
    y: 260,
    what: "Runs the three agents in order, reads the stored evidence, and saves a checkpoint after each step.",
    why: "A saved checkpoint lets a run wait for your approval and then continue. The order of steps is written in one place.",
    who: ["python"],
  },
  {
    id: "analyst",
    label: "Research Analyst",
    x: 680,
    y: 70,
    what: "Judges four areas, each with a reason and sources. News is judged by the AI alone. Python re-checks growth, and fixed number rules override the AI on price trend and market.",
    why: "Reading filings and headlines is language work. Each company is judged on its own evidence.",
    who: ["ai"],
  },
  {
    id: "portfolio",
    label: "Portfolio & Risk Manager",
    x: 680,
    y: 260,
    what: "Finds the lowest-risk split of the money inside the risk profile's limits. The AI only writes the explanation.",
    why: "The weights must be exact and checkable, so code calculates them. A language model is not used for the maths.",
    who: ["python", "ai"],
  },
  {
    id: "critic",
    label: "Critic & Reporter",
    x: 680,
    y: 440,
    what: "Runs five checks on the research and the portfolio, and can send work back once. Python adds the limits check and assembles the report.",
    why: "A second look catches claims that the cited sources do not support, before you see the result.",
    who: ["ai", "python"],
  },
  {
    id: "claude",
    label: "Claude (Anthropic API)",
    x: 885,
    y: 260,
    what: "The language model that the three agents use. Every paid call is stored with its tokens and cost.",
    why: "Strong at reading long filings and writing short, cited judgements. LiteLLM is kept as a fallback.",
    who: ["ai"],
  },
  {
    id: "postgres",
    label: "PostgreSQL with pgvector",
    x: 290,
    y: 440,
    what: "Stores the prices, the filing passages (as vectors, so they can be searched), the runs and the usage record.",
    why: "One database keeps the evidence and the results together. pgvector finds the filing passages that match a question.",
    who: ["data"],
  },
  {
    id: "sources",
    label: "SEC, Finnhub and Yahoo",
    x: 95,
    y: 440,
    what: "SEC filings and their figures (XBRL), Finnhub company news, and Yahoo daily and minute prices.",
    why: "Public sources, with a date on every item, so a run can use only the data up to the research date.",
    who: ["data"],
  },
];

/** A line between two boxes. Points run from the first box's centre to the second, with any corners in between. */
export interface Edge {
  a: NodeId;
  b: NodeId;
  points: [number, number][];
}

export const EDGES: Edge[] = [
  {
    a: "browser",
    b: "server",
    points: [
      [95, 260],
      [290, 260],
    ],
  },
  {
    a: "server",
    b: "workflow",
    points: [
      [290, 260],
      [485, 260],
    ],
  },
  {
    a: "workflow",
    b: "analyst",
    points: [
      [485, 260],
      [680, 70],
    ],
  },
  {
    a: "workflow",
    b: "portfolio",
    points: [
      [485, 260],
      [680, 260],
    ],
  },
  {
    a: "workflow",
    b: "critic",
    points: [
      [485, 260],
      [680, 440],
    ],
  },
  {
    a: "analyst",
    b: "claude",
    points: [
      [680, 70],
      [885, 70],
      [885, 260],
    ],
  },
  {
    a: "portfolio",
    b: "claude",
    points: [
      [680, 260],
      [885, 260],
    ],
  },
  {
    a: "critic",
    b: "claude",
    points: [
      [680, 440],
      [885, 440],
      [885, 260],
    ],
  },
  {
    a: "workflow",
    b: "postgres",
    points: [
      [485, 260],
      [485, 440],
      [290, 440],
    ],
  },
  {
    a: "postgres",
    b: "server",
    points: [
      [290, 440],
      [290, 260],
    ],
  },
  {
    a: "sources",
    b: "postgres",
    points: [
      [95, 440],
      [290, 440],
    ],
  },
];

interface Hop {
  from: NodeId;
  to: NodeId;
  text: string;
}

const PATH_RUN: Hop[] = [
  {
    from: "browser",
    to: "server",
    text: "You press Start. The browser sends the run request to the server.",
  },
  {
    from: "server",
    to: "workflow",
    text: "The server starts the LangGraph workflow. It saves a checkpoint after each step.",
  },
  {
    from: "workflow",
    to: "postgres",
    text: "The workflow reads the stored filings and prices for each company.",
  },
  {
    from: "workflow",
    to: "analyst",
    text: "The Research Analyst judges each company in four areas.",
  },
  {
    from: "analyst",
    to: "claude",
    text: "Claude returns one judgement and one reason per area. It does not choose the rating.",
  },
  {
    from: "workflow",
    to: "portfolio",
    text: "Python's optimiser sets the weights inside the limits.",
  },
  {
    from: "portfolio",
    to: "claude",
    text: "Claude writes the explanation for each weight. It does not change the weights.",
  },
  {
    from: "workflow",
    to: "critic",
    text: "The Critic runs five checks; Python adds the limits check.",
  },
  {
    from: "critic",
    to: "workflow",
    text: "Python assembles the report from the saved results. The run pauses until you approve it.",
  },
];

const PATH_PRICES: Hop[] = [
  {
    from: "sources",
    to: "postgres",
    text: "Yahoo prices are fetched every minute while the US market is open, and stored.",
  },
  {
    from: "postgres",
    to: "server",
    text: "The server reads the latest stored prices.",
  },
  {
    from: "server",
    to: "browser",
    text: "The price chart in your browser is updated.",
  },
];

const PATHS = { run: PATH_RUN, prices: PATH_PRICES } as const;
type PathName = keyof typeof PATHS;

export const NODE_BY_ID: Record<NodeId, Node> = Object.fromEntries(
  NODES.map((node) => [node.id, node]),
) as Record<NodeId, Node>;

/** The edge joining two boxes, and whether it must be walked in reverse to run from a to b. */
function edgeBetween(
  a: NodeId,
  b: NodeId,
): { index: number; reversed: boolean } {
  const index = EDGES.findIndex(
    (edge) => (edge.a === a && edge.b === b) || (edge.a === b && edge.b === a),
  );
  const edge = EDGES[index];
  return { index, reversed: edge ? edge.a !== a : false };
}

function neighbours(id: NodeId): NodeId[] {
  return EDGES.flatMap((edge) =>
    edge.a === id ? [edge.b] : edge.b === id ? [edge.a] : [],
  );
}

function pathD(points: [number, number][], reversed: boolean): string {
  const list = reversed ? [...points].reverse() : points;
  return list
    .map(([x, y], index) => `${index === 0 ? "M" : "L"}${x} ${y}`)
    .join(" ");
}

const pct = (value: number, span: number) => `${(value / span) * 100}%`;

export default function ArchitectureScene(_props: SceneProps) {
  const reduced = useReducedMotion();
  const [selected, setSelected] = useState<NodeId>("workflow");
  const [components, setComponents] = useState(false);
  const [pathName, setPathName] = useState<PathName | null>(null);
  const [hop, setHop] = useState(-1);

  const hops = pathName ? PATHS[pathName] : null;

  // Each hop lasts a moment; the token travels along its line (or jumps, with reduced motion), then the next hop starts.
  useEffect(() => {
    if (!hops || hop < 0) return undefined;
    if (!hops[hop]) return undefined;
    const next = setTimeout(() => setHop((value) => value + 1), 2000);
    return () => clearTimeout(next);
  }, [hops, hop]);

  const play = (name: PathName) => {
    setPathName(name);
    setHop(0);
  };

  const stop = () => {
    setPathName(null);
    setHop(-1);
  };

  const activeHop = hops && hop >= 0 ? hops[hop] : undefined;
  const caption = activeHop
    ? activeHop.text
    : hops
      ? "The path is complete. Press a path again to replay it."
      : "Choose a path to see how one run, or one price update, moves through the system.";
  const hopLink = activeHop ? edgeBetween(activeHop.from, activeHop.to) : null;
  const linked = new Set(neighbours(selected));
  const detail = NODE_BY_ID[selected];

  return (
    <div className="how-diagram-scene">
      <div className="how-diagram-wrap">
        <div
          className="how-diagram"
          role="group"
          aria-label="System diagram. Select a box to see what it does."
        >
          <svg
            className="how-diagram-lines"
            viewBox="0 0 1000 520"
            preserveAspectRatio="none"
            aria-hidden="true"
          >
            {EDGES.map((edge, index) => {
              const isHop = hopLink !== null && hopLink.index === index;
              const isLinked = edge.a === selected || edge.b === selected;
              const cls = isHop ? "is-hop" : isLinked ? "is-linked" : "";
              return (
                <polyline
                  key={`${edge.a}-${edge.b}`}
                  points={edge.points.map(([x, y]) => `${x},${y}`).join(" ")}
                  className={`how-edge ${cls}`.trim()}
                />
              );
            })}
            {activeHop && hopLink && hopLink.index >= 0 && !reduced ? (
              <circle
                key={`${pathName}-${hop}`}
                r="9"
                className="how-token-dot"
              >
                <animateMotion
                  dur="1.2s"
                  fill="freeze"
                  path={pathD(
                    EDGES[hopLink.index]?.points ?? [],
                    hopLink.reversed,
                  )}
                />
              </circle>
            ) : null}
            {activeHop && hopLink && hopLink.index >= 0 && reduced ? (
              <circle
                key={`${pathName}-${hop}-r`}
                r="9"
                className="how-token-dot"
                cx={NODE_BY_ID[activeHop.to].x}
                cy={NODE_BY_ID[activeHop.to].y}
              />
            ) : null}
          </svg>

          {NODES.map((node) => {
            const isSelected = node.id === selected;
            const isLinked = linked.has(node.id);
            const isEnd =
              activeHop !== undefined &&
              (activeHop.from === node.id || activeHop.to === node.id);
            const cls = [
              "how-box",
              isSelected ? "is-selected" : "",
              isLinked ? "is-linked" : "",
              isEnd ? "is-active" : "",
            ]
              .filter(Boolean)
              .join(" ");
            return (
              <button
                key={node.id}
                type="button"
                className={cls}
                style={{
                  left: pct(node.x - BOX_W / 2, 1000),
                  top: pct(node.y - BOX_H / 2, 520),
                  width: pct(BOX_W, 1000),
                  height: pct(BOX_H, 520),
                }}
                aria-pressed={isSelected}
                onClick={() => setSelected(node.id)}
              >
                {node.label}
              </button>
            );
          })}
        </div>

        <div className="how-diagram-controls">
          <button
            type="button"
            className="how-button"
            aria-pressed={pathName === "run"}
            onClick={() => play("run")}
          >
            Start a run
          </button>
          <button
            type="button"
            className="how-button"
            aria-pressed={pathName === "prices"}
            onClick={() => play("prices")}
          >
            Prices every minute
          </button>
          <button
            type="button"
            className="how-button"
            onClick={stop}
            disabled={!pathName}
          >
            Stop
          </button>
          <button
            type="button"
            className="how-button"
            aria-expanded={components}
            onClick={() => setComponents((open) => !open)}
          >
            All components
          </button>
        </div>
        <p className="how-caption" aria-live="polite">
          {caption}
        </p>
      </div>

      <aside className="how-diagram-panel" aria-label="Selected box">
        {components ? (
          <ComponentTable />
        ) : (
          <>
            <h3 className="how-panel-title">{detail?.label}</h3>
            <p className="how-who-row">
              {detail?.who.map((kind) => (
                <Who key={kind} kind={kind} />
              ))}
            </p>
            <p className="how-panel-label">What it does</p>
            <p>{detail?.what}</p>
            <p className="how-panel-label">Why we chose it</p>
            <p>{detail?.why}</p>
            <p className="how-panel-label">Connects to</p>
            <p>
              {neighbours(selected)
                .map((id) => NODE_BY_ID[id].label)
                .join(", ")}
            </p>
          </>
        )}
      </aside>
    </div>
  );
}
