// "Sources behind a claim": four claims on the left, the source text for the chosen one on the right.
import { useState } from "react";
import type { ReactNode } from "react";
import type { DetailProps } from "../deck/contract";
import { companyView } from "./detailData";
import { pct } from "../data";

const APPLE = companyView("AAPL");

interface Claim {
  title: string;
  source: string;
  quote: ReactNode;
  /** A longer quote is set smaller so it fits the panel. */
  long?: boolean;
}

const CLAIMS: Claim[] = [
  {
    title: "R&D rose 32% on AI investment",
    source: "Annual report (10-K), filed 3 Nov 2026",
    long: true,
    quote: (
      <>
        “R&D expense increased during 2026 compared to 2025 primarily due to
        higher infrastructure-related costs, including{" "}
        <mark className="dd-mark">investments in artificial intelligence</mark>,
        and headcount-related expenses.”
        <span className="dd-source-sub">
          Research and development: $45,765 million, up{" "}
          <mark className="dd-mark">32%</mark>.
        </span>
      </>
    ),
  },
  {
    title: "Morgan Stanley raised its target to $373",
    source: "News, Yahoo, 9 Dec 2026",
    quote: (
      <>
        “
        <mark className="dd-mark">
          Morgan Stanley Raises Its Apple Target to $373
        </mark>
        . Is It Still Too Low?”
      </>
    ),
  },
  {
    title: "The close is above both averages",
    source: "Daily prices, up to 9 Dec 2026",
    quote: (
      <>
        Last close <mark className="dd-mark">${APPLE.close.toFixed(2)}</mark>
        <br />
        50-day average ${APPLE.sma50.toFixed(2)}
        <br />
        200-day average ${APPLE.sma200.toFixed(2)}
      </>
    ),
  },
  {
    title: "The 12-month return beats SPY",
    source: "Daily prices, Apple and SPY",
    quote: (
      <>
        Apple <mark className="dd-mark">{signedPercent(APPLE.return12m)}</mark>
        <br />
        SPY {signedPercent(APPLE.benchmark12m)}
        <br />
        The 20 companies {signedPercent(APPLE.universeReturn12m)}
      </>
    ),
  },
];

function signedPercent(value: number): string {
  return `${value < 0 ? "−" : "+"}${pct(Math.abs(value))}`;
}

export function SourcesDetail(_props: DetailProps) {
  const [chosen, setChosen] = useState(0);
  const claim = CLAIMS[chosen] ?? CLAIMS[0];

  return (
    <div className="dd-screen">
      <h1 className="dd-title">Every claim has a source</h1>
      {CLAIMS.map((item, index) => (
        <button
          key={item.title}
          type="button"
          className="dd-claim"
          style={{ top: 200 + index * 154 }}
          aria-pressed={index === chosen}
          onClick={() => setChosen(index)}
        >
          {item.title}
        </button>
      ))}
      <div className="dd-source" aria-live="polite">
        <p className="dd-source-line">{claim?.source}</p>
        <p className={`dd-source-quote${claim?.long ? " is-long" : ""}`}>
          {claim?.quote}
        </p>
      </div>
    </div>
  );
}
