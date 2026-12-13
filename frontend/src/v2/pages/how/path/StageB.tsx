// Stages 5 to 8: the rating gates, filter and size, the checks, and the decision. Answers come from rules.ts and the
// recorded values; the token only walks the route those answers give.
import { useEffect, useState } from "react";
import {
  CASH,
  CHECK_VIEWS,
  DECISION,
  LIMITS,
  PORTFOLIO_SWING,
  PURCHASE,
  SLICES,
  purchaseOf,
  sizingOf,
  walkOf,
  correlationWords,
} from "./pathData";
import { motion } from "./Motion";
import { Who } from "../shared";
import { pct, usd, usdWhole, type Company } from "../data";
import { Bars } from "./Visuals";
import type { Stance } from "../rules";

export interface StageProps {
  item: Company;
  symbol: string;
  animate: boolean;
}

const EXIT_NAME: Record<Stance, string> = {
  AVOID: "avoid",
  HOLD: "hold",
  BUY: "buy",
};

// ---------- 5. Apply the rating rules ----------

export function StageRules({ item, animate }: StageProps) {
  const walk = walkOf(item);
  const exit = EXIT_NAME[walk.stance];
  const route = [...walk.visited.map((index) => `g${index + 1}`), exit];
  const [reached, setReached] = useState(animate ? 0 : route.length - 1);
  useEffect(() => {
    if (!animate || reached >= route.length - 1) return undefined;
    const timer = window.setTimeout(() => setReached((n) => n + 1), 650);
    return () => window.clearTimeout(timer);
  }, [animate, reached, route.length]);
  const at = route[reached];
  const done = reached >= route.length - 1;

  const gate = (key: string) => {
    const index = Number(key.slice(1)) - 1;
    const data = walk.gates[index];
    const visited = walk.visited.includes(index);
    if (!data) return null;
    const answered = visited && route.indexOf(key) <= reached;
    return (
      <div
        className={`path-gate${visited ? "" : " is-skipped"}`}
        style={{ gridArea: key }}
      >
        <p className="path-gate-question">{data.question}</p>
        {answered ? (
          <p className="path-gate-answer">
            <strong>{data.answer ? "Yes" : "No"}</strong>
            <span>{data.note}</span>
          </p>
        ) : (
          <p className="path-gate-answer is-waiting">
            {visited ? "…" : "Not asked"}
          </p>
        )}
        {at === key ? (
          <span className="path-token is-gate">{item.symbol}</span>
        ) : null}
      </div>
    );
  };
  const exitBox = (
    key: "avoid" | "hold" | "buy",
    label: string,
    sign: string,
  ) => (
    <div
      className={`path-exit is-${key}${done && exit === key ? " is-taken" : ""}${done && exit !== key ? " is-passed" : ""}`}
      style={{ gridArea: key }}
    >
      <span className="path-exit-mark" aria-hidden="true">
        {sign}
      </span>
      <span className="path-exit-word">{label}</span>
      {at === key ? (
        <span className="path-token is-gate">{item.symbol}</span>
      ) : null}
    </div>
  );
  return (
    <div className="path-rules">
      <div className="path-gates">
        {gate("g1")}
        <span className="path-arrow" style={{ gridArea: "a1" }}>
          No →
        </span>
        {gate("g2")}
        <span className="path-arrow" style={{ gridArea: "a2" }}>
          Yes →
        </span>
        {gate("g3")}
        <span className="path-arrow" style={{ gridArea: "a3" }}>
          Yes →
        </span>
        {exitBox("buy", "Buy", "●")}
        <span className="path-arrow is-down" style={{ gridArea: "d1" }}>
          ↓ Yes
        </span>
        <span className="path-arrow is-down" style={{ gridArea: "d2" }}>
          ↓ No
        </span>
        <span className="path-arrow is-down" style={{ gridArea: "d3" }}>
          ↓ No
        </span>
        {exitBox("avoid", "Avoid", "◆")}
        {exitBox("hold", "Hold", "■")}
      </div>
      <p className="path-rule-reason">{walk.reason}</p>
    </div>
  );
}

// ---------- 6. Filter and size ----------

const SEGMENT_TONES = ["#5e5e5e", "#7a7a7a", "#8f8f8f", "#a6a6a6", "#c4c4c4"];

export function StageSize({ item, symbol, animate }: StageProps) {
  const sizing = sizingOf(symbol);
  const followed = item.weight > 0;
  const followedAmount = item.amount !== null ? Number(item.amount) : 0;
  const total = SLICES.reduce((sum, slice) => sum + slice.weight, 0) + CASH;
  const others = SLICES.filter((slice) => slice.symbol !== symbol);
  const othersWeight = others.reduce((sum, slice) => sum + slice.weight, 0);
  // Segments in bar order: the followed company first, then the other holdings, then cash. Each one's left edge is
  // the running total, so the labels sit on their own slices.
  const ordered = [
    ...(followed ? [{ symbol, name: item.name, weight: item.weight }] : []),
    ...others,
  ];
  let running = 0;
  const placed = ordered.map((slice) => {
    const left = running;
    running += slice.weight / total;
    return { ...slice, left, width: slice.weight / total };
  });
  const largest = SLICES.reduce((best, slice) =>
    slice.weight > best.weight ? slice : best,
  );
  const largestPlaced = placed.find((slice) => slice.symbol === largest.symbol);
  const correlationText = correlationWords(sizing.correlation);
  return (
    <div className="path-size">
      <div className="path-budget-top">
        <p className="path-caption">
          {usdWhole(LIMITS.capital)} divided by the real weights of all holdings
          and cash
        </p>
        {followed ? (
          <span className="path-budget-note is-followed">
            {item.name}: {pct(item.weight)} of the money, {usd(followedAmount)}
          </span>
        ) : (
          <span className="path-budget-note is-stopped">
            Stopped at the filter: no weight.
          </span>
        )}
      </div>
      <div
        className="path-budget"
        role="img"
        aria-label="Holdings and cash as shares of the money"
      >
        {placed.map((slice, index) => {
          const isFollowed = followed && slice.symbol === symbol;
          const seg = isFollowed
            ? motion(animate, 0.2, "grow")
            : motion(animate, 0.3 + index * 0.05, "grow");
          return (
            <span
              key={slice.symbol}
              className={`path-segment${isFollowed ? " is-followed" : ""} ${seg.className}`.trim()}
              style={{
                width: `${slice.width * 100}%`,
                background: isFollowed
                  ? undefined
                  : SEGMENT_TONES[index % SEGMENT_TONES.length],
                ...seg.style,
              }}
              title={`${slice.name} ${pct(slice.weight)}`}
            />
          );
        })}
        <span
          className={`path-segment is-cash ${motion(animate, 1, "grow").className}`.trim()}
          style={{
            width: `${(CASH / total) * 100}%`,
            ...motion(animate, 1, "grow").style,
          }}
        />
        {largestPlaced && largest.symbol !== symbol ? (
          <span
            className="path-slice-label"
            style={{
              left: `${(largestPlaced.left + largestPlaced.width / 2) * 100}%`,
            }}
          >
            {largest.name} {pct(largest.weight)}
          </span>
        ) : null}
      </div>
      <div className="path-budget-foot">
        <span>
          Other {others.length} holdings: <strong>{pct(othersWeight)}</strong>
        </span>
        <span>
          Cash: <strong>{pct(CASH)}</strong>, about{" "}
          {usdWhole(CASH * LIMITS.capital)}
        </span>
      </div>
      <div className="path-compare">
        <div className="path-compare-block">
          <p className="path-caption">Expected yearly swing</p>
          <Bars
            animate={animate}
            start={1.2}
            scale={Math.max(sizing.swing, PORTFOLIO_SWING)}
            rows={[
              {
                label: item.name,
                value: sizing.swing,
                text: pct(sizing.swing),
                tone: "amber",
              },
              {
                label: "Portfolio",
                value: PORTFOLIO_SWING,
                text: pct(PORTFOLIO_SWING),
              },
            ]}
          />
        </div>
        <div className="path-compare-block">
          <p className="path-caption">Moves with SPY (correlation)</p>
          <div
            className="path-dotline"
            aria-label="Correlation with SPY of all 20 companies"
          >
            <span className="path-dotline-axis" />
            {sizing.group.map((row) => (
              <span
                key={row.symbol}
                className={`path-dotdot${row.symbol === symbol ? " is-followed" : ""}`}
                style={{ left: `${((row.correlation + 1) / 2) * 100}%` }}
                title={row.symbol}
              />
            ))}
          </div>
          <div className="path-dotline-scale">
            <span>-1 opposite</span>
            <span>0 no link</span>
            <span>+1 with SPY</span>
          </div>
          <p className="path-small">
            {item.name}:{" "}
            <strong className="path-inline-value">
              {sizing.correlation.toFixed(2)}
            </strong>
            , so it {correlationText}.
          </p>
        </div>
      </div>
    </div>
  );
}

// ---------- 7. Check the work ----------

export function StageCheck({ animate }: StageProps) {
  return (
    <div className="path-check">
      <ul className="path-check-list">
        {CHECK_VIEWS.map((check, index) => {
          const row = motion(animate, index * 0.4, "rise");
          return (
            <li
              key={check.name}
              className={`path-check-row${check.pass ? "" : " is-concern"} ${row.className}`.trim()}
              style={row.style}
            >
              <span className="path-check-name">
                {check.label}
                <span className="path-check-by">
                  <Who kind={check.by} />
                </span>
              </span>
              <span className="path-check-result">
                {check.pass ? "✓ Pass" : "! Concern"}
              </span>
              {check.pass ? null : (
                <span className="path-check-meaning">{check.meaning}</span>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

// ---------- 8. You decide ----------

export function StageDecide({ item, animate }: StageProps) {
  const purchase = purchaseOf(item);
  const approved = DECISION === "APPROVE";
  const card = motion(animate, 1.0, "rise");
  const weightMotion = motion(animate, 0.6, "grow");
  return (
    <div className="path-decide">
      <div className="path-choice" role="group" aria-label="Your decision">
        <div className="path-choice-buttons">
          <span className={`path-choice-button${approved ? " is-chosen" : ""}`}>
            {approved ? "✓ " : ""}Approve
          </span>
          <span className={`path-choice-button${approved ? "" : " is-chosen"}`}>
            Decline
          </span>
        </div>
        <div
          className={`path-weight ${weightMotion.className}`.trim()}
          style={weightMotion.style}
        >
          <p className="path-caption">
            Share of the {usdWhole(LIMITS.capital)}
          </p>
          <div className="path-weight-track" aria-hidden="true">
            <span
              className="path-weight-fill"
              style={{ width: `${item.weight * 100}%` }}
            />
          </div>
          <p className="path-value">
            {item.weight > 0 ? (
              <>
                {pct(item.weight)}, {usd(Number(item.amount))}
              </>
            ) : (
              <>0%, no weight</>
            )}
          </p>
        </div>
      </div>
      <div
        className={`path-purchase ${card.className}`.trim()}
        style={card.style}
      >
        <p className="path-caption">Paper purchase</p>
        {purchase ? (
          <>
            <p className="path-big">{purchase.shares} shares</p>
            <p className="path-value">for {usd(Number(purchase.cost))}</p>
            <p className="path-small">At the {PURCHASE} close.</p>
          </>
        ) : (
          <>
            <p className="path-big">No purchase</p>
            <p className="path-value">Weight is zero</p>
            <p className="path-small">
              {item.name} is rated Avoid, so nothing is bought.
            </p>
          </>
        )}
        <p className="path-real">
          No real money is used. This is paper trading.
        </p>
      </div>
    </div>
  );
}
