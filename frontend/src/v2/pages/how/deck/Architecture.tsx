// Screen 5: the system. Click a part to see what it does and what it connects to.
import { useEffect, useState } from "react";
import { at, type ScreenProps } from "./shared";

type Tone = "ai" | "py" | "you" | "mix" | "";

interface Part {
  name: string;
  sub: string;
  tone: Tone;
  col: number;
  row: number;
  text: string;
}

const COLUMNS = [80, 384, 688, 992, 1296];
const ROWS = [200, 360, 520];
const BOX_W = 224;

const PARTS: Record<string, Part> = {
  web: {
    name: "Website",
    sub: "React",
    tone: "you",
    col: 0,
    row: 1,
    text: "Where you pick companies, watch the agents work and approve the portfolio.",
  },
  api: {
    name: "Server",
    sub: "FastAPI",
    tone: "py",
    col: 1,
    row: 1,
    text: "Takes requests from the website, checks who is signed in, and starts each research run.",
  },
  flow: {
    name: "Workflow",
    sub: "LangGraph",
    tone: "py",
    col: 2,
    row: 1,
    text: "Runs the agents in the right order and saves progress, so a run can pause and wait for your approval.",
  },
  an: {
    name: "Research Analyst",
    sub: "",
    tone: "mix",
    col: 3,
    row: 0,
    text: "Reads the evidence for one company and judges four areas. Python re-checks the ones that depend on numbers.",
  },
  pm: {
    name: "Portfolio & Risk Manager",
    sub: "",
    tone: "mix",
    col: 3,
    row: 1,
    text: "Python splits the money at the lowest risk within the limits. The AI explains the result in plain words.",
  },
  cr: {
    name: "Critic & Reporter",
    sub: "",
    tone: "mix",
    col: 3,
    row: 2,
    text: "Checks the research and the portfolio, and can send weak work back once. Python then puts the report together.",
  },
  ai: {
    name: "Claude",
    sub: "AI model",
    tone: "ai",
    col: 4,
    row: 1,
    text: "The AI that all three agents ask. It only sees the evidence we send it.",
  },
  db: {
    name: "Database",
    sub: "PostgreSQL",
    tone: "",
    col: 1,
    row: 2,
    text: "Stores filings, news, prices and every run. It also finds the filing passages that match a question by meaning.",
  },
  src: {
    name: "Data sources",
    sub: "SEC, Finnhub, Yahoo",
    tone: "",
    col: 0,
    row: 2,
    text: "Company filings from the SEC, news from Finnhub and share prices from Yahoo.",
  },
};

const LINKS: [string, string][] = [
  ["web", "api"],
  ["api", "flow"],
  ["flow", "an"],
  ["flow", "pm"],
  ["flow", "cr"],
  ["an", "ai"],
  ["pm", "ai"],
  ["cr", "ai"],
  ["src", "db"],
  ["api", "db"],
  ["flow", "db"],
];

function column(index: number): number {
  return COLUMNS[index] ?? 0;
}

function partX(key: string): number {
  return COLUMNS[PARTS[key]?.col ?? 0] ?? 0;
}

function partY(key: string): number {
  return ROWS[PARTS[key]?.row ?? 0] ?? 0;
}

/** The wire from a to b, routed as in the design: right edge, a step, then the left edge of b. */
function wirePath(a: string, b: string): string {
  if (a === "api" && b === "db") return `M${column(1) + BOX_W / 2} 480V520`;
  if (a === "flow" && b === "db")
    return `M${column(2) + BOX_W / 2} 480V580H${column(1) + BOX_W}`;
  const x = partX(a) + BOX_W;
  const y = partY(a) + 60;
  const u = partX(b);
  const v = partY(b) + 60;
  return `M${x} ${y}H${(x + u) / 2}V${v}H${u}`;
}

export function ArchitectureScreen({ active }: ScreenProps) {
  const [pick, setPick] = useState<string | null>(null);
  useEffect(() => {
    if (!active) setPick(null);
  }, [active]);

  const linked = new Set<string>(pick ? [pick] : []);
  if (pick) {
    for (const [a, b] of LINKS) {
      if (a === pick || b === pick) {
        linked.add(a);
        linked.add(b);
      }
    }
  }
  const selected = pick ? PARTS[pick] : undefined;

  return (
    <>
      <h1 className="dk-h">How the system fits together</h1>
      <svg
        className="dk-abs dk-wires"
        style={{ left: 0, top: 0 }}
        width={1600}
        height={900}
        aria-hidden="true"
      >
        {LINKS.map(([a, b]) => {
          const touches = pick !== null && (a === pick || b === pick);
          const cls = touches ? "is-hot" : pick ? "is-dim" : "";
          return <path key={`${a}-${b}`} className={cls} d={wirePath(a, b)} />;
        })}
      </svg>
      {Object.entries(PARTS).map(([key, part]) => {
        const classes = [
          "dk-box",
          part.tone === "mix"
            ? "is-mix"
            : part.tone === ""
              ? ""
              : `dk-${part.tone}`,
        ];
        if (pick === key) classes.push("is-sel");
        if (pick && !linked.has(key)) classes.push("is-dim");
        return (
          <button
            key={key}
            type="button"
            className={classes.filter(Boolean).join(" ")}
            aria-pressed={pick === key}
            style={at(partX(key), partY(key))}
            onClick={() => setPick(pick === key ? null : key)}
          >
            {part.name}
            {part.sub ? <small>{part.sub}</small> : null}
          </button>
        );
      })}
      <div className="dk-info" aria-live="polite">
        {selected ? (
          <>
            <h2>{selected.name}</h2>
            <p>{selected.text}</p>
          </>
        ) : (
          <>
            <h2>Select a part</h2>
            <p>See what it does and what it connects to.</p>
          </>
        )}
      </div>
    </>
  );
}
