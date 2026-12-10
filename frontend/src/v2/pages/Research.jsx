import { useState } from "react";
import {
  SKILL_LABELS,
  SKILL_ORDER,
  cardsInOrder,
  companyName,
  dateLabel,
  exclusionLine,
  formatMetric,
  heldRows,
  metricLabel,
  money,
  percent,
  toolValues,
} from "../format.js";
import {
  Button,
  Citations,
  EmptyState,
  Stance,
  Tile,
  PageHeader,
} from "../ui.jsx";
import "../styles/research.css";

// Key figures per tool. Keys are shown in this order; keys the tool did not return are omitted.
const KEY_FIGURES = [
  {
    kind: "fundamentals",
    title: "Fundamentals",
    keys: [
      "latest_period_end",
      "filed",
      "revenue_latest",
      "revenue_growth",
      "net_income_latest",
      "net_margin",
      "operating_cash_flow_latest",
      "debt_to_equity",
      "long_term_debt_latest",
      "equity_latest",
    ],
  },
  {
    kind: "technicals",
    title: "Technicals",
    keys: [
      "last_close",
      "sma_50",
      "sma_200",
      "return_1m",
      "return_3m",
      "return_6m",
      "return_12m",
      "annualised_volatility",
      "max_drawdown",
    ],
  },
  {
    kind: "market",
    title: "Market context",
    keys: [
      "benchmark_return_12m",
      "excess_return_vs_benchmark",
      "excess_return_vs_universe",
      "beta",
      "correlation",
    ],
  },
];

const DATE_KEYS = new Set(["latest_period_end", "filed"]);

/** Companies that the eligibility step excluded, with their reason codes. */
function excludedReasons(run, symbol) {
  const excluded = run?.eligibility?.excluded ?? run?.report?.excluded ?? {};
  return excluded[symbol] ?? null;
}

/** The first finding of a card, in skill order. */
function firstFindingText(card) {
  const findings = [...(card.findings ?? [])].sort(
    (a, b) => SKILL_ORDER.indexOf(a.skill) - SKILL_ORDER.indexOf(b.skill),
  );
  return findings[0]?.text ?? "";
}

/** Holding line for a card: weight, not held, or excluded. */
function holdingLine(run, card) {
  const reasons = excludedReasons(run, card.symbol);
  if (reasons?.length) {
    return `Excluded: ${exclusionLine(card.symbol, companyName(run, card.symbol), reasons)}`;
  }
  const row = heldRows(run).find((item) => item.symbol === card.symbol);
  if (row?.held) return `${percent(row.weight)} of portfolio`;
  return "Not held";
}

/** Grid of all researched companies with a search filter. */
function ResearchGrid({ run }) {
  const [query, setQuery] = useState("");
  const cards = cardsInOrder(run);
  const needle = query.trim().toLowerCase();
  const visible = needle
    ? cards.filter((card) =>
        [card.symbol, card.name, card.sector]
          .filter(Boolean)
          .some((text) => String(text).toLowerCase().includes(needle)),
      )
    : cards;

  return (
    <>
      <Tile tone="white">
        <PageHeader
          title="Research"
          lead={`${cards.length} companies, each researched with fundamentals, news, technicals and market context. Data up to 31 Dec 2025.`}
        />
        <div className="research-search">
          <label className="search-label" htmlFor="research-search">
            Find a company
          </label>
          <input
            id="research-search"
            className="search-input"
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Symbol, name or sector"
            autoComplete="off"
          />
        </div>
      </Tile>
      <Tile tone="parchment">
        {visible.length === 0 ? (
          <p className="muted">No companies match “{query.trim()}”.</p>
        ) : (
          <ul className="company-grid">
            {visible.map((card) => (
              <li key={card.symbol}>
                <a className="company-card" href={`#/research/${card.symbol}`}>
                  <h3 className="company-symbol">{card.symbol}</h3>
                  <p className="company-name">{card.name}</p>
                  {card.sector ? (
                    <p className="caption muted">{card.sector}</p>
                  ) : null}
                  <p className="company-stance">
                    <Stance stance={card.stance} confidence={card.confidence} />
                  </p>
                  <p className="company-line">{holdingLine(run, card)}</p>
                  <p className="company-finding">{firstFindingText(card)}</p>
                </a>
              </li>
            ))}
          </ul>
        )}
      </Tile>
    </>
  );
}

/** One group of key figures. Missing tool or missing keys are handled as the plan specifies. */
function KeyFigureGroup({ run, symbol, group }) {
  const values = toolValues(run, group.kind, symbol);
  const rows = values
    ? group.keys.filter(
        (key) => values[key] !== undefined && values[key] !== null,
      )
    : [];
  const unavailable =
    group.kind === "fundamentals" && Array.isArray(values?.unavailable)
      ? values.unavailable
      : [];

  return (
    <section className="key-group">
      <h3>{group.title}</h3>
      {rows.length === 0 ? (
        <p className="caption">Not available for this company.</p>
      ) : (
        <dl className="key-list">
          {rows.map((key) => (
            <div key={key} className="key-row">
              <dt>{metricLabel(key)}</dt>
              <dd>
                {DATE_KEYS.has(key)
                  ? dateLabel(values[key])
                  : formatMetric(key, values[key])}
              </dd>
            </div>
          ))}
        </dl>
      )}
      {unavailable.length > 0 ? (
        <p className="caption key-unavailable">
          Not reported: {unavailable.map(metricLabel).join(", ")}
        </p>
      ) : null}
    </section>
  );
}

/** Company page: header, holding, key figures, findings, risks, cited news and previous/next links. */
function CompanyDetail({ run, card, order }) {
  const symbol = card.symbol;
  const row = heldRows(run).find((item) => item.symbol === symbol);
  const reasons = excludedReasons(run, symbol);
  const findings = card.findings ?? [];
  const newsItems = Object.entries(run.sources ?? {})
    .filter(([key]) => key.startsWith(`news:${symbol}:`))
    .map(([, source]) => source);
  const index = order.indexOf(symbol);
  const previous = index > 0 ? cardOf(run, order[index - 1]) : null;
  const next =
    index >= 0 && index < order.length - 1
      ? cardOf(run, order[index + 1])
      : null;

  return (
    <>
      <Tile tone="white">
        <nav aria-label="Breadcrumb">
          <ol className="breadcrumb">
            <li>
              <a href="#/research">Research</a>
            </li>
            <li aria-current="page">{symbol}</li>
          </ol>
        </nav>
        <header className="page-header company-header">
          <h1 tabIndex={-1}>{card.name}</h1>
          <p className="caption muted">
            {symbol}
            {card.sector ? `, ${card.sector}` : ""}
          </p>
        </header>
        <p className="company-stance-large">
          <Stance stance={card.stance} confidence={card.confidence} />
        </p>
        {row?.held ? (
          <p className="holding-line">
            Weight {percent(row.weight)}, {money(row.amount)}
          </p>
        ) : null}
        {reasons?.length ? (
          <p className="holding-line">
            Excluded from the portfolio:{" "}
            {exclusionLine(symbol, companyName(run, symbol), reasons)}
          </p>
        ) : row && !row.held ? (
          <p className="holding-line muted">Not held in the portfolio.</p>
        ) : null}
        {row?.held && row.reason ? (
          <p className="holding-reason">{row.reason}</p>
        ) : null}
      </Tile>

      <Tile tone="dark">
        <h2 className="section-title">Key figures</h2>
        <div className="key-figures">
          {KEY_FIGURES.map((group) => (
            <KeyFigureGroup
              key={group.kind}
              run={run}
              symbol={symbol}
              group={group}
            />
          ))}
        </div>
      </Tile>

      <Tile tone="white">
        <h2 className="section-title">Findings</h2>
        {SKILL_ORDER.map((skill) => {
          const items = findings.filter((finding) => finding.skill === skill);
          return (
            <section key={skill} className="findings-section">
              <h3>{SKILL_LABELS[skill]}</h3>
              {items.length === 0 ? (
                <p className="muted">{SKILL_LABELS[skill]} skill not used</p>
              ) : (
                items.map((finding, position) => (
                  <div key={position} className="finding">
                    <p>{finding.text}</p>
                    <Citations
                      ids={finding.citations ?? []}
                      sources={run.sources}
                    />
                  </div>
                ))
              )}
            </section>
          );
        })}
      </Tile>

      <Tile tone="parchment">
        <div className="two-col">
          <section>
            <h2 className="section-title">Risks</h2>
            <RiskList items={card.risks} />
          </section>
          <section>
            <h2 className="section-title">Limitations</h2>
            <RiskList items={card.limitations} />
          </section>
        </div>
      </Tile>

      {newsItems.length > 0 ? (
        <Tile tone="white">
          <h2 className="section-title">News the analyst cited</h2>
          <ul className="news-list">
            {newsItems.map((item, position) => (
              <li key={item.url ?? position}>
                {item.url ? (
                  <a href={item.url} target="_blank" rel="noopener noreferrer">
                    {item.headline}
                  </a>
                ) : (
                  <span>{item.headline}</span>
                )}
                <span className="muted news-meta">
                  {[item.publisher, dateLabel(item.published)]
                    .filter(Boolean)
                    .join(", ")}
                </span>
              </li>
            ))}
          </ul>
        </Tile>
      ) : null}

      <Tile tone="parchment">
        <nav aria-label="Companies" className="company-steps">
          {previous ? (
            <Button kind="link" href={`#/research/${previous.symbol}`}>
              Previous: {previous.name} ({previous.symbol})
            </Button>
          ) : (
            <span />
          )}
          {next ? (
            <Button kind="link" href={`#/research/${next.symbol}`}>
              Next: {next.name} ({next.symbol})
            </Button>
          ) : null}
        </nav>
      </Tile>
    </>
  );
}

function RiskList({ items }) {
  if (!Array.isArray(items) || items.length === 0) {
    return <p className="muted">None listed.</p>;
  }
  return (
    <ul className="risk-list">
      {items.map((item, position) => (
        <li key={position}>{item}</li>
      ))}
    </ul>
  );
}

function cardOf(run, symbol) {
  const card = cardsInOrder(run).find((item) => item.symbol === symbol);
  return card ?? { symbol, name: symbol };
}

export default function Research({ run, route }) {
  if (!run) {
    return (
      <Tile tone="white">
        <EmptyState
          title="No research yet"
          body="Start a run to research all 20 companies."
          action={
            <Button kind="primary" href="#/">
              Start a run
            </Button>
          }
        />
      </Tile>
    );
  }

  if (!route?.symbol) {
    return <ResearchGrid run={run} />;
  }

  const card = run.cards?.[route.symbol] ? cardOf(run, route.symbol) : null;
  if (!card) {
    return (
      <Tile tone="white">
        <EmptyState
          title="Company not found"
          body={`This run has no research for ${route.symbol}.`}
          action={
            <Button kind="secondary" href="#/research">
              Back to research
            </Button>
          }
        />
      </Tile>
    );
  }

  const order = cardsInOrder(run).map((item) => item.symbol);
  return <CompanyDetail run={run} card={card} order={order} />;
}
