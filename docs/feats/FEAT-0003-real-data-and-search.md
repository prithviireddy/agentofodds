# FEAT-0003: Real data and search (Phase 2)

Status: implemented (Phase 2 done; browser check by owner pending). Accepted (owner delegated decisions to the lead's recommendations on 2026-12-08: cutoff 2025-12-31, exclude splits inside the window, small authorised live costs, new libraries)

Authorization/scope basis: the owner asked on 2026-12-08 to "write the phase 2 spec". Roadmap in the [ADR-0001 addendum](../adrs/ADR-0001-v2-three-agent-stack.md#roadmap-addendum-2026-12-08). Implementation needs owner approval of this spec. Per AGENTS.md, Haiku subagents write the code from a lead plan.

Owning platform chapters: [03 Data and persistence](../platform/03-data-and-persistence.md), [04 Research and workflow](../platform/04-research-and-workflow.md), [07 Security and budget](../platform/07-security-and-budget.md)

Related ADR: [ADR-0001](../adrs/ADR-0001-v2-three-agent-stack.md)

## Problem and intended outcome

Phase 1 runs on invented data. In the live run Haiku correctly refused to recommend anything, because the evidence was labelled as test text ([FEAT-0002](FEAT-0002-walking-skeleton.md) closeout).

Phase 2 replaces the fake inputs with real public data for the 10 roadmap companies:
- each company's latest annual report (10-K) from SEC EDGAR, split into searchable passages;
- SEC company facts, stored now and used by the fundamentals skill in Phase 3;
- one year of daily prices from Yahoo Finance.

The Research Analyst then cites real 10-K passages and real price statistics, and the optimiser uses real covariance.

Example: the user picks "moderate" and runs research. The MSFT card says something like "Cloud revenue growth is the main driver (10-K 2025, Item 7)", and the citation opens the exact passage. The allocation's volatility is a real, non-zero number.

## Scope and exclusions

In scope:
- **Universe.** The 10 companies: MSFT, GOOGL, AMZN, WMT, JPM, JNJ, XOM, CAT, NEE, LIN. Config lives in `config/universe_v2.toml`.
- **Dates (accepted).**
  - Research cutoff: **2025-12-31**.
  - Prices: the year up to the cutoff, 2025-01-02 to 2025-12-31.
  - Paper fill: at the close of the first session after the cutoff, 2026-01-02.
  - Filings: the latest 10-K filed on or before the cutoff.
- **SEC ingestion.**
  - Fetch the submissions index, the 10-K document and company facts for each company.
  - Use the `SEC_USER_AGENT` from `.env` and at most 1 request per second, reusing v1's `SecClient` throttle and allowlisting pattern, extended to the 10-K document URL under `www.sec.gov/Archives/edgar/data/`.
  - Convert the HTML to text and keep three sections: Item 1 (Business), Item 1A (Risk Factors) and Item 7 (MD&A). If the headings can't be found, keep the whole text labelled `section: full`.
- **Yahoo ingestion.**
  - `yfinance` daily history with `auto_adjust=False` (Close plus Adj Close) and split/dividend actions, from the window start to the fill date.
  - No news in this phase; news comes in Phase 3.
- **Snapshots.**
  - Every raw response is saved once in Postgres table `source_snapshots`, with source, symbol, kind, request parameters, fetch time, library version, sha256 and payload.
  - Runs read only from snapshots, never live, so demos work offline and replay identically.
- **Search (RAG).**
  - Chunk with v1's chunker (180 words, 30 overlap).
  - Embed with `openai/text-embedding-3-small` (1536 dimensions) through the LiteLLM adapter, using a new `embed()` method.
  - Store in a pgvector table `passages` with symbol, filing ID, section, filed date, chunk text and index identity (model, dimensions, chunker version, corpus version).
  - Retrieval: three fixed query templates per company (business overview, main risks, revenue and profit trends), filtered by symbol and filed date on or before the cutoff. The top 5 per query by exact cosine distance are merged and deduplicated, keeping at most 8 passages. Query vectors are embedded once at ingest and stored, so runs need no live embedding calls. No query rewriting, as agentic RAG is not used.
- **Agent inputs.**
  - A new data source module, `backend/app/v2/snapshot_data.py`, with the same functions the graph already uses from `fixture_data`: `SYMBOLS`, `as_of`, `names`, `evidence`, `price_statistics` and `fill`.
  - `config/model_v2.toml` gains `data_source = "fixture" | "snapshot"`; the default stays `fixture` for tests.
  - Evidence IDs become `sec:<SYMBOL>:<accession>:<section>:<chunk>`.
- **Prices for the maths.**
  - Research and covariance use daily closes within the window.
  - Paper fills use the as-traded close. Yahoo's Close is split-adjusted for later splits, so the as-traded close is Close multiplied by the product of split ratios dated after the fill date.
  - If a split falls inside the window, that company is excluded with the reason `corporate_action_in_window`; there is no silent adjustment.
  - Availability is a proxy: a close counts as known at the session date at 22:00 UTC. This is labelled `availability: proxy` and never called verified.
- **Commands.**
  - `uv run --locked python -m backend.app.v2.ingest --live` fetches, snapshots and embeds everything (an explicit live action).
  - Without `--live` it only reports what is already snapshotted.
- **UI pass.**
  - Each citation in a research card opens a small panel with the cited passage's text, company, filing date and section.
  - The allocation shows real yearly volatility.
  - A header line reads "Data: SEC 10-K filings and Yahoo prices up to 31 Dec 2025".

Excluded (later phases):
- news, the fundamentals/technicals/market-context skills and the full Critic (Phase 3);
- amount/horizon handling and other risk numbers (Phase 4);
- monitoring and charts (Phase 6);
- 10-Q filings;
- automatic refresh;
- agentic RAG.

## Contracts and compatibility

**Dependencies to add:** `yfinance`, `pgvector` (Python) and `beautifulsoup4` (HTML to text). The Phase 0 check confirmed `yfinance` and `pgvector` import on Python 3.14; `beautifulsoup4` is pure Python.

**Migration `0002`:**
- `CREATE EXTENSION vector`.
- `source_snapshots` with a unique constraint on (source, symbol, kind, sha256).
- `passages` with an `embedding vector(1536)` column and a unique (index_identity, passage_id).
- No changes to `runs` or `paper_books`.

**Index identity.**
- A query embedder whose model or dimensions differ from the stored index fails with `index_mismatch`.
- Rebuilding means new identity rows, never overwriting old ones.

**Failures.**
- A missing snapshot for a company is a coverage gap. That company is excluded with the reason `missing_data`, and runs continue with the others.
- SEC/Yahoo errors during ingest are reported per company; ingest never retries automatically.

**Budget.** About 10 SEC filings of roughly 25,000 words in the kept sections gives about 1,500 chunks, or about 0.4M embedding tokens, once per corpus version. A run makes 1 query embedding per company and skill, so 10 in Phase 2. The chat calls are the same as Phase 1: 10 analyst, 1 rationale and 1 critic. All live calls need owner authorisation.

**Point-in-time limits (stated, not solved).**
- Filings are filtered by filed date and prices by the proxy.
- Haiku's training data may already contain 2025 knowledge. Results are a demonstration, not a backtest.
- SEC company facts can include later corrections.

**Compatibility.** Fixture mode and all Phase 1 tests keep working. The v1 code is unchanged.

## Acceptance criteria

- `ingest --live` (an owner-authorised run) snapshots 10 10-K filings, 10 company-facts files and 10 price histories. It embeds the passages and reports counts per company. Re-running it creates no duplicates.
- With `data_source = "snapshot"` and the fixture LLM, a run produces cards whose citations are real `sec:` passage IDs and a real non-zero volatility, and it completes with approval and a book.
- One owner-authorised live run with Haiku produces researched cards with at least one eligible company, a proposal and the Critic's verdict.
- Offline tests use small recorded samples committed under `fixtures/v2/`: one short 10-K excerpt, one price history and one actions file. They cover:
  - HTML-to-section extraction (including the `section: full` fallback);
  - chunk IDs;
  - snapshot deduplication;
  - split exclusion inside the window and split conversion after the fill date;
  - the availability proxy label;
  - an `index_mismatch` error;
  - retrieval filtering by symbol and cutoff (with fake embeddings);
  - a missing company becoming `missing_data`.
- The UI shows the citation passage panel and the data header line.
- All existing v2 and v1 tests still pass.

## Verification route

1. Offline unit tests per module: SEC text extraction, Yahoo parsing, snapshot store, retrieval with deterministic fake embeddings, snapshot data source.
2. Database tests on `aoo_test` (migration 0002 upgrade twice, pgvector queries).
3. Graph and API tests in snapshot mode against recorded samples.
4. Full v1 suite once, because the dependencies change.
5. `npm --prefix frontend run build`, then a manual browser check.
6. Owner-authorised live steps, recorded with counts and usage: (a) `ingest --live`; (b) one live Haiku run.

## Closeout evidence

**Process.** The lead wrote the plan; Haiku subagents implemented the code: storage and search; SEC and Yahoo sources; integration and UI; plus seven follow-up fixes found in live runs. The lead verified every task by rerunning the tests. This is author review only; no Astra round was run, to save tokens overnight at the owner's request.

**Live ingest (owner-delegated, 2026-12-09).**
- All 10 companies: their latest 10-K filed by the cutoff, SEC company facts and Yahoo history were snapshotted.
- About 1,640 passages and the 3 query vectors were embedded with `text-embedding-3-small`, using about 380k embedding tokens in total (well under 1 cent).
- Fixes found live:
  - JPM's 2025 10-K is on an older SEC submissions page, so the loader now reads up to 15 pages.
  - The XOM ticker now maps to "ExxonMobil Holdings Corp", so the historical CIK 0000034088 is pinned.

**Live Haiku runs (`anthropic/claude-haiku-5-5`, moderate profile).** Each failure found a robustness gap, and a Haiku agent fixed it:
- The output cap was too small for Haiku's thinking: raised to 6000/4000/4000.
- One company's invalid answer failed the whole run: research failures are now per company.
- Zero-weight holdings were omitted from the rationale: only held stocks need reasons, with one retry.
- The model could rate BUY against a HOLD card: the recommendation now comes from the research card.
- The Critic rejected over wording: it now reserves REVISE/REJECT for material problems, and minor issues become notes.
- Over-long text failed validation: cosmetic limits now trim instead of failing.
- A malformed Critic/Analyst answer failed the run: one retry for each.

**Final live run.** Run `run-f73efd8ba05e4c6fa80055edc6ec9ded` completed in about 106 s:
- Eight companies were researched; JPM and XOM were excluded as `research_not_successful`.
- The allocation held MSFT 19.2%, GOOGL 5.2%, AMZN 0.6%, WMT 7.2%, JNJ 33.6%, NEE 5.2% and LIN 9.0%, plus 20% cash. Annualised volatility was 10.36%.
- The Critic gave APPROVE with 3 notes. After approval, the book opened at the 2 Jan 2026 closes: cash $20,000.00 and $79,999.99 in stocks.
- An earlier run showed the Critic correctly catching a material error: a claim that JNJ had the lowest volatility, when the data says 19.6% vs LIN 19.2%.

**Checks.** All test modules (v1 and v2) are OK, and `npm --prefix frontend run build` is OK. The committed default is `provider = "fixture"` and `data_source = "snapshot"`, so the demo shows real data with no AI cost.

**Notes.**
- Research quality: most stances are HOLD with low or medium confidence. That is reasonable for 10-K-only evidence; Phase 4 adds news, fundamentals and technicals.
- The Critic report reads `notes` strictly, so runs saved before this change could fail to rebuild their report (dev database only).
- The point-in-time limits in the spec still apply.

**Pending.** The owner's browser check of `/v2/` and folding into the platform chapters.
