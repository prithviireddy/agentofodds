// Stages 1 to 4: choose, collect, find the evidence, judge. Each stage shows the recorded values as drawn pictures.
import {
  pct,
  signedPct,
  usd,
  usdBillions,
  usdWhole,
  type Company,
} from "../data";
import { Mark, Bars, Change, HeadlineList, PriceChart } from "./Visuals";
import {
  LIMITS,
  WALL,
  headlinesOf,
  lanesOf,
  passageOf,
  passagesRetrieved,
  priceOf,
  readablePassage,
  secOf,
} from "./pathData";
import { motion } from "./Motion";

export interface StageProps {
  item: Company;
  symbol: string;
  animate: boolean;
}

// ---------- 1. You choose ----------

export function StageChoose({ symbol, animate }: StageProps) {
  const m = motion(animate, 0.1);
  return (
    <div className="path-choose path-two">
      <div className="path-wall" aria-label="The 20 companies">
        <p className="path-caption">20 companies in the run</p>
        <ul className="path-tiles">
          {WALL.map((row, index) => {
            const followed = row.symbol === symbol;
            const tile = motion(animate, 0.1 + index * 0.03);
            return (
              <li
                key={row.symbol}
                className={`path-tile${followed ? " is-followed" : ""} ${tile.className}`.trim()}
                style={tile.style}
              >
                {row.symbol}
              </li>
            );
          })}
        </ul>
      </div>
      <div className={`path-profile ${m.className}`.trim()} style={m.style}>
        <p className="path-caption">Moderate profile</p>
        <p className="path-limit">
          <span className="path-limit-value">
            at most {pct(LIMITS.maxAsset, 0)}
          </span>
          <span className="path-limit-name">in one company</span>
        </p>
        <p className="path-limit">
          <span className="path-limit-value">
            {pct(LIMITS.minCash, 0)} to {pct(LIMITS.maxCash, 0)}
          </span>
          <span className="path-limit-name">in cash</span>
        </p>
        <p className="path-limit">
          <span className="path-limit-value">{usdWhole(LIMITS.capital)}</span>
          <span className="path-limit-name">to invest, as paper money</span>
        </p>
      </div>
    </div>
  );
}

// ---------- 2. Collect the data ----------

/**
 * Three parallel streams, one row each, joined by a spine into one LIN box. Each stream flows on its own into the
 * company; none feeds the next.
 */
export function StageCollect({ item, symbol, animate }: StageProps) {
  const sec = secOf(item);
  const price = priceOf(item, symbol);
  const headlines = headlinesOf(symbol);
  const rowA = motion(animate, 0, "rise");
  const rowB = motion(animate, 0.9, "rise");
  const rowC = motion(animate, 1.8, "rise");
  const target = motion(animate, 2.5, "rise");
  const joinA = motion(animate, 0.5, "grow");
  const joinB = motion(animate, 1.4, "grow");
  const joinC = motion(animate, 2.3, "grow");
  const sma = [
    { name: "50-day average", value: price.sma50 },
    { name: "200-day average", value: price.sma200 },
  ];
  return (
    <div className="path-collect">
      <div
        className={`path-srow path-srow-a ${rowA.className}`.trim()}
        style={rowA.style}
      >
        <p className="path-srow-label">SEC figures</p>
        <div className="path-srow-body">
          <div className="path-group">
            <p className="path-stream-head">
              Revenue <Change growth={sec.revenue.growth} />
            </p>
            <Bars
              animate={animate}
              start={0.3}
              rows={[
                {
                  label: sec.priorYear,
                  value: sec.revenue.prior,
                  text: usdBillions(sec.revenue.prior),
                },
                {
                  label: sec.latestYear,
                  value: sec.revenue.latest,
                  text: usdBillions(sec.revenue.latest),
                },
              ]}
            />
          </div>
          <div className="path-group">
            <p className="path-stream-head">Net income</p>
            <Bars
              animate={animate}
              start={0.6}
              rows={[
                {
                  label: sec.priorYear,
                  value: sec.netIncome.prior,
                  text: usdBillions(sec.netIncome.prior),
                },
                {
                  label: sec.latestYear,
                  value: sec.netIncome.latest,
                  text: usdBillions(sec.netIncome.latest),
                },
              ]}
            />
          </div>
        </div>
      </div>
      <span
        className={`path-tick is-top ${joinA.className}`.trim()}
        style={joinA.style}
        aria-hidden="true"
      />
      <div
        className={`path-srow path-srow-b ${rowB.className}`.trim()}
        style={rowB.style}
      >
        <p className="path-srow-label">
          <span>
            News <span className="path-count">{item.news_count}</span> headlines
          </span>
        </p>
        <div className="path-srow-body">
          <HeadlineList items={headlines} shown={3} animate={animate} />
        </div>
      </div>
      <span
        className={`path-tick is-mid ${joinB.className}`.trim()}
        style={joinB.style}
        aria-hidden="true"
      />
      <div
        className={`path-srow path-srow-c ${rowC.className}`.trim()}
        style={rowC.style}
      >
        <p className="path-srow-label">
          <span>Prices, one year</span>
          <span className="path-last">
            Last price <strong>{usd(price.lastClose)}</strong>
          </span>
        </p>
        <div className="path-srow-body">
          <PriceChart
            points={price.points}
            min={price.min}
            max={price.max}
            levels={sma}
            inline
            height={66}
            dates
            animate={animate}
          />
        </div>
      </div>
      <span
        className={`path-tick is-bottom ${joinC.className}`.trim()}
        style={joinC.style}
        aria-hidden="true"
      />
      <span className="path-spine" aria-hidden="true" />
      <div
        className={`path-target ${target.className}`.trim()}
        style={target.style}
      >
        <span className="path-target-ticker">{symbol}</span>
        <span className="path-target-name">{item.name}</span>
      </div>
    </div>
  );
}

// ---------- 3. Find the evidence ----------

const LIT = [5, 17, 26, 33, 41, 50, 58, 66];

export function StageEvidence({ item, symbol, animate }: StageProps) {
  const passages = passagesRetrieved(symbol);
  const { cited } = passageOf(item);
  const readable = readablePassage(
    item.findings.flatMap((finding) => finding.sources),
  );
  return (
    <div className="path-evidence">
      <div className="path-strip-wrap">
        <p className="path-caption">
          The stored 10-K, split into passages.{" "}
          <span className="path-count">{passages}</span> retrieved for{" "}
          {item.name}.
        </p>
        <div
          className="path-strip"
          role="img"
          aria-label="A filing as small blocks; retrieved passages lit"
        >
          {Array.from({ length: 72 }, (_, index) => {
            const lit = LIT.indexOf(index);
            const isLit = lit >= 0 && lit < passages;
            const isOpen = lit === 0;
            const block = isLit
              ? motion(animate, 0.3 + lit * 0.12, "grow")
              : { className: "", style: undefined };
            return (
              <span
                key={index}
                className={`path-block${isLit ? " is-lit" : ""}${isOpen ? " is-open" : ""} ${block.className}`.trim()}
                style={block.style}
              />
            );
          })}
        </div>
        <p className="path-small">
          Amber blocks are the passages the search retrieved.
        </p>
      </div>
      <div
        className={`path-passage ${motion(animate, 1.2).className}`.trim()}
        style={motion(animate, 1.2).style}
      >
        <p className="path-caption">The passage that opened</p>
        {readable ? (
          <>
            <p className="path-origin">{readable.origin}</p>
            <p className="path-quote">{readable.text}</p>
            <p className="path-small">
              Cited passages in the findings: {cited}. Passage text is an
              excerpt.
            </p>
          </>
        ) : (
          <p className="path-quote">
            No filing passage was cited for {item.name}. Its fundamentals used
            the SEC figures.
          </p>
        )}
      </div>
    </div>
  );
}

// ---------- 4. Judge four areas ----------

function EvidenceFor({
  lane,
  item,
  symbol,
  animate,
}: {
  lane: number;
  item: Company;
  symbol: string;
  animate: boolean;
}) {
  const price = priceOf(item, symbol);
  const sec = secOf(item);
  if (lane === 0) {
    return (
      <Bars
        animate={animate}
        start={0.1}
        rows={[
          {
            label: sec.priorYear,
            value: sec.revenue.prior,
            text: usdBillions(sec.revenue.prior),
          },
          {
            label: sec.latestYear,
            value: sec.revenue.latest,
            text: usdBillions(sec.revenue.latest),
          },
        ]}
      />
    );
  }
  if (lane === 1) {
    return (
      <p className="path-mini-value">
        <span className="path-count">{item.news_count}</span> headlines
      </p>
    );
  }
  if (lane === 2) {
    return (
      <div className="path-mini-price">
        <PriceChart
          points={price.points}
          min={price.min}
          max={price.max}
          levels={[]}
          height={56}
          plain
          animate={animate}
        />
        <span className="path-mini-value">{usd(price.lastClose)}</span>
      </div>
    );
  }
  const benchmark = item.market.benchmark_return_12m;
  return (
    <Bars
      animate={animate}
      start={0.1}
      scale={Math.max(
        Math.abs(item.technicals.return_12m),
        Math.abs(benchmark),
      )}
      rows={[
        {
          label: "Company",
          value: item.technicals.return_12m,
          text: signedPct(item.technicals.return_12m),
          tone: item.technicals.return_12m >= 0 ? "up" : "down",
        },
        { label: "SPY", value: benchmark, text: signedPct(benchmark) },
      ]}
    />
  );
}

export function StageJudge({ item, symbol, animate }: StageProps) {
  const lanes = lanesOf(item);
  return (
    <div className="path-judge">
      {lanes.map((lane, index) => {
        const start = index * 0.45;
        const ev = motion(animate, start, "rise");
        const claude = motion(animate, start + 0.3, "rise");
        const python = motion(animate, start + 0.6, "rise");
        const mark = motion(animate, start + 0.9, "rise");
        // Python re-checks the areas that can be settled with numbers; News is the AI's judgement alone.
        const rechecked = lane.name !== "News";
        return (
          <div key={lane.name} className="path-lane">
            <div className="path-lane-main">
              <div className="path-lane-head">
                <span className="path-lane-name">{lane.name}</span>
                <span className={mark.className} style={mark.style}>
                  <Mark judgement={lane.judgement} />
                </span>
              </div>
              <div
                className={`path-lane-evidence ${ev.className}`.trim()}
                style={ev.style}
              >
                <EvidenceFor
                  lane={index}
                  item={item}
                  symbol={symbol}
                  animate={animate}
                />
              </div>
              <div className="path-lane-chain">
                <span
                  className={`path-lane-arrow ${ev.className}`.trim()}
                  style={ev.style}
                  aria-hidden="true"
                >
                  →
                </span>
                <div className="path-chain-stack">
                  <span
                    className={`path-claude ${claude.className}`.trim()}
                    style={claude.style}
                  >
                    Claude
                  </span>
                  {rechecked ? (
                    <span
                      className={`path-python ${python.className}`.trim()}
                      style={python.style}
                    >
                      Python re-checks
                    </span>
                  ) : null}
                </div>
              </div>
              <p
                className={`path-lane-reason ${mark.className}`.trim()}
                style={mark.style}
              >
                {lane.why}
              </p>
            </div>
          </div>
        );
      })}
    </div>
  );
}
