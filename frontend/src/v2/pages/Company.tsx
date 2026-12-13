import { useEffect, useRef, useState, type ReactNode } from "react";
import PriceChart from "../components/PriceChart";
import { ApiError, getPortfolio, getRun } from "../api";
import {
  ARROW,
  AREAS,
  dateLabel,
  direction,
  readable,
  signedPercent,
  type Direction,
} from "../format";
import {
  Button,
  Citations,
  EmptyState,
  Judgement,
  Notice,
  Rating,
  Region,
} from "../ui";
import type { PageCommonProps } from "../appTypes";
import { isNewsSource } from "../types";
import type {
  Card,
  Figures,
  PortfolioResponse,
  RunView,
  Skill,
} from "../types";
import "../styles/company.css";

/** A run and the card the run holds for this company. */
interface Found {
  run: RunView;
  card: Card;
}

interface PortfolioLookup {
  symbol: string | null;
  status: "loading" | "done";
  data: PortfolioResponse | null;
  error: string | null;
}

interface ResearchLookup {
  symbol: string | null;
  status: "idle" | "searching" | "done";
  found: Found | null;
}

export interface CompanyProps extends Pick<
  PageCommonProps,
  | "universe"
  | "companies"
  | "watch"
  | "runs"
  | "theme"
  | "onSignedOut"
  | "portfolioId"
> {
  symbol: string | null;
}

interface AreaSpec {
  label: string;
  key: keyof Figures;
  signed: boolean;
}

interface AreaRegionProps {
  run: RunView;
  card: Card;
  symbol: string;
  area: { key: Skill; label: string };
  hasAreas: boolean;
}

interface AgentsViewProps {
  run: RunView;
  card: Card;
  day: string | null;
  name: string;
  symbol: string;
}

// Company page: chart, the latest agents' view, and the four research areas with their evidence.

const MAX_RUN_LOOKUPS = 6;

// The key figure shown under each area, taken from run.figures[SYM]. Never computed here.
const AREA_FIGURE: Record<Skill, AreaSpec> = {
  fundamentals: {
    label: "Revenue growth",
    key: "revenue_growth",
    signed: true,
  },
  news: { label: "News items", key: "news_count", signed: false },
  technicals: { label: "12-month return", key: "return_12m", signed: true },
  market_context: {
    label: "Versus SPY",
    key: "excess_return_vs_benchmark",
    signed: true,
  },
};

// Findings are stored under the skill name; the backend also uses "market" for market_context.
const SKILL_ALIASES: Partial<Record<Skill, string[]>> = {
  market_context: ["market_context", "market"],
};

/** Latest run that has a card for the symbol. Holding run first, then newest runs; at most MAX_RUN_LOOKUPS calls. */
async function findResearch(
  symbol: string,
  runIds: string[],
  onSignedOut: () => void,
  isCurrent: () => boolean,
): Promise<Found | null> {
  let calls = 0;
  for (const id of runIds) {
    if (calls >= MAX_RUN_LOOKUPS || !isCurrent()) break;
    calls += 1;
    let run: RunView;
    try {
      run = await getRun(id);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        onSignedOut();
        return null;
      }
      continue;
    }
    const card = run.cards[symbol];
    if (card) return { run, card };
  }
  return null;
}

/** Figure line text: signed percent or plain count; a dash when the API sent nothing. */
function figureValue(
  figures: Figures | null | undefined,
  areaKey: Skill,
): { text: string; dir: Direction } {
  const spec = AREA_FIGURE[areaKey];
  const raw = figures?.[spec.key];
  if (raw === null || raw === undefined) return { text: "—", dir: "flat" };
  if (!spec.signed) return { text: String(raw), dir: "flat" };
  const dir = direction(raw);
  return { text: signedPercent(raw, 1), dir };
}

interface FindingsForProps {
  run: RunView;
  card: Card;
  areaKey: Skill;
}

function FindingsFor({ run, card, areaKey }: FindingsForProps) {
  const skills = SKILL_ALIASES[areaKey] ?? [areaKey];
  const findings = (card.findings ?? []).filter((item) =>
    skills.includes(item.skill),
  );
  if (findings.length === 0) {
    return <p className="co-empty">No findings recorded for this area.</p>;
  }
  return (
    <div className="co-findings">
      {findings.map((finding, position) => (
        <div key={position} className="co-finding">
          <p>{finding.text}</p>
          <Citations ids={finding.citations ?? []} sources={run.sources} />
        </div>
      ))}
    </div>
  );
}

/** Cited news links from the run's sources, keyed news:SYM:... */
interface NewsLinksProps {
  run: RunView;
  symbol: string;
}

function NewsLinks({ run, symbol }: NewsLinksProps) {
  const items = Object.entries(run.sources)
    .filter(([key]) => key.startsWith(`news:${symbol}:`))
    .map(([, source]) => source)
    .filter(isNewsSource);
  if (items.length === 0) return null;
  return (
    <ul className="co-news">
      {items.map((item, position) => {
        const headline = item.headline ?? item.text ?? "Untitled news item";
        return (
          <li key={item.url ?? position}>
            {item.url ? (
              <a href={item.url} target="_blank" rel="noopener noreferrer">
                {headline}
              </a>
            ) : (
              <span>{headline}</span>
            )}
            <span className="co-news-meta">
              {" "}
              {[
                item.publisher,
                item.published ? dateLabel(item.published) : null,
              ]
                .filter(Boolean)
                .join(", ")}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

function AreaRegion({ run, card, symbol, area, hasAreas }: AreaRegionProps) {
  const judgement = card.areas?.[area.key];
  const figure = figureValue(run.figures?.[symbol], area.key);
  const figureSpec = AREA_FIGURE[area.key];
  return (
    <Region
      className="co-area"
      title={area.label}
      note={hasAreas ? null : "Judgement not recorded for this run."}
    >
      <div className="co-area-body">
        {hasAreas ? (
          <p className="co-judgement">
            <Judgement value={judgement?.judgement} />
          </p>
        ) : null}
        {judgement?.why ? <p className="co-why">{judgement.why}</p> : null}
        <FindingsFor run={run} card={card} areaKey={area.key} />
        <p className="co-figure">
          <span className="co-muted">{figureSpec.label}</span>
          <span className={`co-value co-${figure.dir}`}>
            {ARROW[figure.dir] ? `${ARROW[figure.dir]} ` : ""}
            {figure.text}
          </span>
        </p>
        {area.key === "news" ? <NewsLinks run={run} symbol={symbol} /> : null}
      </div>
    </Region>
  );
}

/** Right-hand panel: rating, the serious risk, the risks and what would change the view. */
function AgentsView({ run, card, day, name, symbol }: AgentsViewProps) {
  const risks = Array.isArray(card.risks) ? card.risks : [];
  const serious = card.serious_risk?.text ? card.serious_risk : null;
  return (
    <Region className="co-view" title="Agents' view">
      <div className="co-rating">
        <Rating stance={card.stance} />
      </div>
      <p className="co-muted">
        {[
          card.confidence ? `${readable(card.confidence)} confidence` : null,
          dateLabel(day),
        ]
          .filter(Boolean)
          .join(", ")}
      </p>
      {card.rating_reason ? (
        <p className="co-reason">{card.rating_reason}</p>
      ) : null}

      <h3 className="co-subhead">What could go wrong</h3>
      {serious ? (
        <div className="co-warning">
          <p className="co-warning-label">Serious risk</p>
          <p>{serious.text}</p>
          <Citations ids={serious.citations ?? []} sources={run.sources} />
        </div>
      ) : null}
      {risks.length > 0 ? (
        <ul className="co-list">
          {risks.map((item, position) => (
            <li key={position}>{item}</li>
          ))}
        </ul>
      ) : serious ? null : (
        <p className="co-muted">None recorded for this run.</p>
      )}

      <h3 className="co-subhead">What would change the view</h3>
      <p>{card.would_change || "Not recorded for this run."}</p>

      <div className="co-research-wrap">
        <Button
          kind="secondary"
          href={`/new?symbol=${symbol}`}
          className="co-research"
        >
          Research {name}
        </Button>
      </div>
    </Region>
  );
}

export default function Company({
  symbol,
  universe,
  companies,
  watch,
  runs,
  theme,
  onSignedOut,
  portfolioId,
}: CompanyProps) {
  const signOutRef = useRef(onSignedOut);
  signOutRef.current = onSignedOut;

  // Runs are compared by their ids, so the search does not repeat when the list is only re-fetched.
  const runsList = Array.isArray(runs) ? runs : null;
  const runIds = runsList ? runsList.map((item) => item.run_id) : null;
  const runsKey = runIds ? runIds.join(",") : null;

  const [portfolio, setPortfolio] = useState<PortfolioLookup>({
    symbol: null,
    status: "loading",
    data: null,
    error: null,
  });
  const [research, setResearch] = useState<ResearchLookup>({
    symbol: null,
    status: "idle",
    found: null,
  });

  // Holding for this company (or none).
  useEffect(() => {
    let current = true;
    if (!symbol) return undefined;
    if (!portfolioId) return undefined;
    getPortfolio(portfolioId)
      .then((data) => {
        if (current)
          setPortfolio({ symbol, status: "done", data, error: null });
      })
      .catch((error) => {
        if (!current) return;
        if (error instanceof ApiError && error.status === 401) {
          signOutRef.current?.();
          return;
        }
        if (error instanceof ApiError && error.code === "no_portfolio") {
          setPortfolio({ symbol, status: "done", data: null, error: null });
          return;
        }
        setPortfolio({
          symbol,
          status: "done",
          data: null,
          error: "portfolio",
        });
      });
    return () => {
      current = false;
    };
  }, [symbol, portfolioId]);

  // Latest research for this company: holding run first, then the newest runs.
  const portfolioReady =
    portfolio.symbol === symbol && portfolio.status === "done";
  const holdingRunId = portfolio.data?.run_id ?? null;
  useEffect(() => {
    let current = true;
    if (!symbol || !portfolioReady || runIds === null) return undefined;
    setResearch({ symbol, status: "searching", found: null });
    const candidates = [holdingRunId, ...runIds].filter(
      (id, position, all): id is string =>
        Boolean(id) && all.indexOf(id) === position,
    );
    findResearch(
      symbol,
      candidates,
      () => signOutRef.current?.(),
      () => current,
    ).then((found) => {
      if (current) setResearch({ symbol, status: "done", found });
    });
    return () => {
      current = false;
    };
    // runIds is represented by runsKey so the search runs once per symbol and per change of runs.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [symbol, runsKey, portfolioReady, holdingRunId]);

  const knownCompany =
    companies?.find((item) => item.symbol === symbol) ??
    watch?.companies?.find((item) => item.symbol === symbol) ??
    null;
  const listsLoaded = Boolean(companies || watch?.companies);

  if (!symbol) {
    return (
      <EmptyState
        title="Choose a company"
        body="Pick a company from the search above to see its chart and the agents' view."
        action={
          <Button kind="secondary" href="/company">
            Pick a company
          </Button>
        }
      />
    );
  }
  if (!knownCompany && listsLoaded) {
    return (
      <EmptyState
        title={`No company has the symbol ${symbol}`}
        body="Pick a company from the search above."
        action={
          <Button kind="secondary" href="/company">
            Back to companies
          </Button>
        }
      />
    );
  }

  const name = knownCompany?.name || symbol;
  const holding =
    portfolio.symbol === symbol && portfolio.data?.holdings
      ? (portfolio.data.holdings.find((item) => item.symbol === symbol) ?? null)
      : null;
  // Stored as a decimal string, like every money value: the purchase price for the chart's bought-at line.
  const boughtAt = holding?.bought_at ?? null;

  const researchDone = research.symbol === symbol && research.status === "done";
  const found = researchDone ? research.found : null;
  const run = found?.run ?? null;
  const card = found?.card ?? null;
  const day = run
    ? String(run.report?.as_of ?? universe?.cutoff ?? "").slice(0, 10) || null
    : null;
  const hasAreas = Boolean(card?.areas);

  let viewBody: ReactNode;
  if (card && run) {
    viewBody = (
      <AgentsView run={run} card={card} day={day} name={name} symbol={symbol} />
    );
  } else {
    const searching = !researchDone;
    viewBody = (
      <Region className="co-view" title="Agents' view">
        <p className="co-muted">
          {searching
            ? "Looking up the latest research…"
            : "Not researched yet."}
        </p>
        {searching ? null : (
          <p>Run the agents to get a rating, the risks and cited evidence.</p>
        )}
        <div className="co-research-wrap">
          <Button
            kind="secondary"
            href={`/new?symbol=${symbol}`}
            className="co-research"
          >
            Research {name}
          </Button>
        </div>
      </Region>
    );
  }

  return (
    <div className="co-page">
      <h1 className="sr-only">{name}</h1>
      {portfolio.error ? (
        <Notice tone="error">
          Could not load your holding in this company. Refresh the page to try
          again.
        </Notice>
      ) : null}
      <div className="co-top">
        <div className="co-chart">
          <PriceChart
            symbol={symbol}
            name={name}
            theme={theme}
            researchDay={day}
            boughtAt={boughtAt}
            defaultRange="1m"
            onSignedOut={onSignedOut}
          />
        </div>
        {viewBody}
      </div>

      {card && run ? (
        <div className="co-areas">
          {AREAS.map((area) => (
            <AreaRegion
              key={area.key}
              run={run}
              card={card}
              symbol={symbol}
              area={area}
              hasAreas={hasAreas}
            />
          ))}
        </div>
      ) : null}
    </div>
  );
}
