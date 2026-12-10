# FEAT-0005: Research skills, full Critic and report (Phase 4)

Status: implemented (owner browser check pending). Accepted 2026-12-10. Owner decisions 2026-12-10: universe expanded to 20 companies (see the ADR-0001 addendum); SPY benchmark accepted; author review only, with no Astra round, accepted. News from Finnhub accepted (see the News bullet).

Authorization/scope basis: the owner asked on 2026-12-10 to "write the phase 4 spec". Roadmap in the [ADR-0001 addendum](../adrs/ADR-0001-v2-three-agent-stack.md#roadmap-addendum-2026-12-08). Implementation needs owner approval. Per AGENTS.md, Haiku subagents write the code from a lead plan.

Owning platform chapters: [04 Research and workflow](../platform/04-research-and-workflow.md), [06 Interface](../platform/06-interface.md)

Related: [ADR-0001](../adrs/ADR-0001-v2-three-agent-stack.md), [FEAT-0003](FEAT-0003-real-data-and-search.md).

## Problem and intended outcome

Today the Research Analyst sees only 10-K passages and one price-statistics tool. Most cards end up HOLD with low or medium confidence, and the Critic gives one verdict plus loose notes ([FEAT-0003 closeout](FEAT-0003-real-data-and-search.md)). The deck promises four kinds of research (fundamental, news, technical, market), a real Critic and a final report.

After Phase 4:
1. Each company card has findings from **four skills**, each backed by its own data with a citation:
   - **fundamentals**: revenue, profit, cash flow and growth from SEC company facts;
   - **news**: dated news headlines from late December 2025 (Finnhub), used to judge sentiment;
   - **technicals**: trend and momentum from daily prices;
   - **market context**: the company compared with the market (SPY) and the other companies.
2. The Critic returns a **fixed checklist** (pass or concern for each check) in addition to its verdict and notes.
3. A **Report** screen shows the whole run on one page: the summary, the allocation, the research by skill with clickable citations, the Critic's checklist, excluded companies, data sources and limitations, and the paper book.

Example: the MSFT card lists "Revenue and operating cash flow both grew year on year [fundamentals, tool:fundamentals:MSFT]", "News coverage in late December was mostly positive about its position in artificial intelligence [news, news:MSFT:…]", "Price is above its long-term average [technicals, tool:technicals:MSFT]". The citation chips show the exact numbers next to the text.

## Scope and exclusions

In scope:

**Data (new snapshots, one owner-authorised live ingest).**
- **Fundamentals.** These come from the company-facts snapshots that already exist. Python picks annual 10-K values filed on or before the cutoff for:
  - revenue (first available of `Revenues`, `RevenueFromContractWithCustomerExcludingAssessedTax`, `SalesRevenueNet`);
  - `NetIncomeLoss`;
  - `NetCashProvidedByUsedInOperatingActivities`;
  - `StockholdersEquity`;
  - `LongTermDebt` (optional).
  
  It reports the latest two fiscal years, year-on-year growth, net margin and debt-to-equity. A metric that is missing (for example, revenue for JPM) is reported as `unavailable`, never guessed. The tool ID is `tool:fundamentals:<SYM>`.
- **News: Finnhub company news (owner decision, 2026-12-10).**
  - **Source.** Finnhub `company-news` (free key, `FINNHUB_API_KEY` in `.env`), for the window from 2025-12-01 up to the cutoff.
  - **Coverage (tested 2026-12-10).** The free plan reaches back only about one year. The oldest article available was dated 2025-12-15, so the window is effectively mid- to late December 2025. Example: MSFT has 243 articles for 21–31 Dec, from CNBC, MarketWatch, Dow Jones, Benzinga, Seeking Alpha and Yahoo.
  - **Saved early.** Because the free history rolls off daily, the raw news was saved early (source `finnhub`, kind `company_news`). Runs never call Finnhub.
  - **Filtering in Python.** Only articles dated on or before the cutoff are kept, and only if the headline or summary names the company or ticker; about a quarter of articles pass. At most the 20 most recent are given to the Analyst, as date, source and headline plus a summary trimmed to 60 words.
  - **Citation.** `news:<SYM>:<id>`.
  - **What the skill does.** The Analyst judges sentiment (positive, mixed or negative) and the main themes, citing specific headlines; Python adds a count of articles kept.
  - **Missing news.** A company with no relevant articles gets a "no relevant news" limitation, not a failure.
  - **Rejected alternatives.** Yahoo news only returns the last few days (tested: 100 MSFT articles, all from 8–10 Dec 2026), so for research it would leak events after the cutoff. For Phase 7 monitoring the owner chose Finnhub as well, on 2026-12-10, for "news since you bought". SEC 8-K filings are too infrequent to measure sentiment.
- **Technicals.** Python computes these from the price window that already exists:
  - the last close versus the 50-day and 200-day averages (above or below);
  - 1-, 3- and 6-month returns;
  - maximum drawdown;
  - annualised volatility (already computed).
  
  Tool ID `tool:technicals:<SYM>`. This replaces today's `tool:prices:<SYM>`, which becomes part of it.
- **Market context.** Python compares each company with:
  - an equal-weight average of the universe;
  - **SPY** (S&P 500 ETF): one more Yahoo price snapshot for the same window, used only as a benchmark and never traded.
  
  It reports the company's return minus the benchmark's, its beta and correlation to SPY, and its sector (from `SECTORS` in `backend/app/v2/universe.py`). Tool ID `tool:market:<SYM>`.
- **Point-in-time rules.** The existing rules apply: SEC data is filtered by filing date and prices by the availability proxy. SPY gets the same split check as the companies.

**Research Analyst.**
- The prompt gets four short skill sections. Each section names its tool or evidence and says what a finding for that skill must cite.
- The card schema is unchanged (`findings[].skill` already allows the four skills).
- A new Python check:
  - every skill with data must have at least one finding that cites that skill's sources;
  - a skill without data must be named in `limitations`.
  
  Soft rule (owner decision 2026-12-10, after the design review): a missing skill does **not** fail the card. Python adds a limitation such as "news skill not used", and the Critic's `skill_coverage` check flags it. The digit ban and the citation allowlist stay.
- The 10-K passages (RAG) still serve fundamentals and market-context reasoning. Retrieval is unchanged.

**Critic & Reporter.**
- New required output field `checks`, with exactly these five entries, each `{name, result: "pass" | "concern", note}`:
  1. `evidence_support`: findings are supported by what they cite;
  2. `skill_coverage`: each card uses the skills it had data for;
  3. `stance_consistency`: stance and confidence fit the findings and risks;
  4. `risk_disclosure`: material risks are stated;
  5. `portfolio_fit`: the rationale fits the profile and the Python constraint results.
- Python adds a sixth check, `constraints`, from the existing `check_constraints`. It is pass or fail and the model cannot override it.
- The decision rules are unchanged: material problems only, at most one REVISE, otherwise notes. A "concern" does not force REVISE.

**Report.**
- `build_report` adds:
  - findings grouped by skill;
  - the tool numbers for each citation, rendered by Python with `display()`;
  - the Critic's checklist;
  - a data-sources section: 10-K filing dates, news article count and window, price window, benchmark, cutoff and the availability proxy;
  - a fixed limitations section (point-in-time and pretraining notes, "not investment advice").

**UI pass.**
- A **Report** tab beside the run view. It shows the report sections above in the existing visual style, has a skill filter for the research list, and lets you click a citation to see the passage or the tool numbers (the passage panel from Phase 2 is reused).
- The research cards show a small badge for each skill.
- On screen only: no PDF and no export.

Excluded:
- Yahoo news, and any source dated after the cutoff;
- analyst ratings and price targets;
- options or intraday data;
- agentic RAG or query rewriting;
- new risk measures for the portfolio (Phase 5);
- charts (Phase 7);
- report export.

## Contracts and compatibility

- **No migration.** New snapshots use the existing `source_snapshots` table: source `finnhub` with kind `company_news`, and Yahoo `history` for symbol `SPY`. Tool results are computed at load time from snapshots and are not stored separately.
- **Citation IDs.**
  - New: `tool:fundamentals:`, `tool:technicals:`, `tool:market:` and `news:`.
  - Removed: `tool:prices:`. Runs saved before Phase 4 still render, because their report rebuilds from their own checkpointed state.
- **Critic schema.** `checks` is required for new runs. The report treats a missing `checks` as "not recorded", so older runs don't fail. This also fixes the Phase 2 note that older runs with no `notes` failed to rebuild.
- **Fixture mode.** `fixtures/v2/` gains a small Finnhub news sample, a small company-facts sample and an SPY history, so all tests stay offline.
- **Budget.**
  - Ingest: about 100 Finnhub requests (one per 3-day slice per company, already done) and 1 Yahoo request; no embeddings.
  - A live run sends about 3k more input tokens per company; the number of calls is unchanged (20 analyst, 1 rationale, 1 critic, plus retries).
  - All live calls need owner authorisation.
- **The digit ban stays:** text from the model contains no digits, and every number on screen comes from Python.

## Acceptance criteria

- Offline unit tests with recorded samples:
  - **fundamentals:** picks 10-K annual values filed by the cutoff, ignores a later-filed amendment, and gives `unavailable` for a missing tag;
  - **news selection:** keeps the cutoff filter, the relevance filter, the maximum of 20 and the summary trim;
  - **technicals:** moving averages, returns and drawdown on a known price series;
  - **market context:** excess return, beta and correlation against a known SPY series.
- **Analyst coverage check:**
  - a card missing a skill that has data gets one retry, then fails;
  - a skill without data must be listed in limitations.
- **Critic:** output has exactly the 5 named checks; Python adds `constraints`; a missing or extra check name is invalid output (one retry).
- **Report:** has the skill grouping, citation numbers, checklist, data-sources and limitations sections; a run saved before Phase 4 still renders.
- **Fixture end to end:** with `data_source = "snapshot"` and the fixture LLM, a run completes with cards covering all four skills, a checklist, approval and a book.
- **Live (owner-authorised):**
  - `ingest --live --symbols …` snapshots SPY, with no duplicates on a re-run;
  - one live Haiku run completes with at least 14 companies researched on all four skills (or a stated limitation) and the Critic's checklist.
- All existing tests pass. Frontend build and prettier pass. The owner checks the Report tab in the browser.

## Verification route

1. Unit tests per calculator (fundamentals, technicals, market context) and for news selection.
2. Agent tests with the fixture LLM for the coverage rule and the Critic checklist.
3. Graph and API tests in snapshot mode.
4. Full suite once (prompt and tool IDs change for every run).
5. Frontend build, then a browser check.
6. Owner-authorised live ingest and one live run, recorded with counts and token usage.
7. Author review only, under the AGENTS.md bar. There is no Astra round unless the owner asks, because this change is not security-sensitive.

## Closeout evidence

**Process.** The lead wrote the plan. Four Haiku agents built it: the calculators (`research_tools.py`), the agents and report, data integration, and the Report tab. A fifth follow-up added SEC tag fallbacks and the short-ticker news rule. The lead verified the results.

**Checks (2026-12-10).**
- 424 tests OK (v1 and v2); frontend build and prettier OK.
- Fundamentals spot-checked against published annual figures, revenue and net income: MSFT FY2025, AAPL FY2025, JPM 2024, NEE 2024, CAT 2024, XOM 2024, PG FY2025. Most companies show FY2024, because their FY2025 10-Ks were filed after the cutoff.
- Beta and correlation recomputed independently and matched, for example META 1.39, MSFT 0.88, DUK −0.04 (utilities and JNJ were nearly uncorrelated with SPY in 2025).

**Deviations found on real data (approved).**
- The revenue tag is the one with the most recent period, not the first tag in the priority list. Some companies' `Revenues` tag stops in 2010–2018.
- A 400-day freshness guard rejects stale series.
- One anchor period per card.
- Fallback tags: `RegulatedAndUnregulatedOperatingRevenue` (NEE, DUK), `NetIncomeLossAvailableToCommonStockholdersBasic` (CAT), equity including noncontrolling interest (JNJ, PG, V, CAT; broader than parent-only equity), and `LongTermDebtAndCapitalLeaseObligations` (XOM, CVX).
- The only gap left is JPM long-term debt.
- One- and two-letter tickers (V, HD) match news by company name only.

**Live Haiku run (owner-authorised).** Run `run-f583ba74303443c99d79b41442bddbe8`, moderate profile, about 4.5 minutes:
- All 20 cards succeeded, and every card had findings in all four skills.
- 19 HOLD and 1 AVOID (HD, excluded).
- Critic APPROVE: 5 checks passed and `portfolio_fit` was a concern; the Python `constraints` check passed.
- 10 holdings plus 20% cash; annualised volatility 8.9%; DUK 26.4% was the largest holding.

**Notes.**
- Stances are mostly HOLD.
- The minimum-variance optimiser favours low-beta stocks; Phase 5 risk work may revisit this.
- The Report tab has not been checked in a browser.
