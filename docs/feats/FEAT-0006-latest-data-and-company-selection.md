# FEAT-0006: Latest data and company selection

Status: implemented

Authorization/scope basis: owner request 2026-12-11 ("switch to latest"; pick companies individually or by sector; search by name)

Owning platform chapters: [03 data and persistence](../platform/03-data-and-persistence.md), [06 interface](../platform/06-interface.md)

Related ADR: [ADR-0001](../adrs/ADR-0001-v2-three-agent-stack.md) (point-in-time cutoff note is superseded by this FEAT)

## Problem and intended outcome

Runs research data fixed at 31 Dec 2025 and always cover all 20 companies. The owner wants research on the latest available data and the ability to choose which companies a run covers: one by one, or a whole sector at once, with search by symbol or company name.

Example: the user filters to "Energy" and "Utilities", ticks both sectors (XOM, CVX, NEE, DUK), adds "microsoft" by typing the name, and runs research on those 5 companies with data up to 10 Dec 2026.

## Scope and exclusions

In scope:
1. **Configurable dates.** `cutoff` and `fill_date` in `config/model_v2.toml`. The cutoff is the second-to-last completed US trading day and the fill date the last completed one (today 2026-12-11: cutoff 2026-12-09, fill 2026-12-10). The ledger requires the fill session to be after the research date (`backend/app/domain/paper.py:78`), and both closes already exist, so nothing looks ahead. Everything derives from these: price window = 364 days up to the cutoff; news = the 14 days up to the cutoff; 10-K = latest annual filing filed by the cutoff; the embedding index key includes the cutoff. Defaults stay 2025-12-31 / 2026-01-02 when the config omits them.
2. **Only the latest 10-K.** Passage search uses only each company's latest 10-K filed by the cutoff, so passages from an older and a newer filing never mix.
3. **Refresh data.** `ingest` fetches SEC, Yahoo (companies + SPY) and Finnhub news for the configured cutoff and embeds the new 10-K passages. Old snapshots stay in the database (additive); runs use the snapshots for the configured cutoff.
4. **Company selection.** `POST /api/v2/runs` accepts optional `symbols` (list). Missing = all 20 (today's behaviour). Validation: every symbol in the universe, duplicates removed, at least 2 companies, else HTTP 422 `invalid_symbols` with a plain message. The run researches and allocates only those companies.
5. **Universe endpoint.** `GET /api/v2/universe` (public: only the company list and dates) returns `{cutoff, price_window, fill_date, companies: [{symbol, name, sector}]}` so the browser never hard-codes the list or dates.
6. **Picker UI.** On the Overview start panel: search box (symbol, name or sector, case-insensitive, e.g. "microsoft" finds MSFT), sector filter chips, companies grouped by sector with a sector-level checkbox (checked / partly checked / unchecked) and per-company checkboxes, "Select all" / "Clear", a live count ("5 companies selected"), and the Run button disabled below 2 with the reason shown.
7. **Dates in the UI** come from `/api/v2/universe` (or the run's `data_info`) instead of the hard-coded "31 Dec 2025" / "2 Jan 2026" strings (landing, diagram, approval text, research lead, how-it-works table).

Out of scope: companies outside the 20 (see "Research any company" below), live intraday prices, automatic daily refresh, Phase 5 amount/horizon, Phase 7 monitoring.

## Contracts and compatibility

- Profile feasibility: with N selected companies a profile needs `N × max_asset_weight + max_cash_weight ≥ 1`; N ≥ 2 satisfies all three profiles. If AVOID stances or failed research leave too few eligible companies, the run ends `failed` with `policy_infeasible`, shown as "Too few companies passed research to build this portfolio. Select more companies."
- Old runs keep their stored state (cards, sources, report, book); they still render with their own 2025 dates.
- `fixture_data` (offline tests) keeps its synthetic dates; only snapshot data follows the configured cutoff.
- Live calls (SEC, Yahoo, Finnhub: free; embeddings via LiteLLM: about $0.05) run only when the owner runs ingest.

## Research any company (answer, not built here)

To research a company outside the 20 "on the go", the app would need, per new ticker: SEC CIK lookup and the latest 10-K (US filers only; foreign companies file 20-F), XBRL company facts, one year of Yahoo prices, two weeks of Finnhub news, embedding the 10-K passages, a sector (e.g. from the Finnhub company profile) and news aliases (from the company name). That is about 1–3 minutes and under a cent per company. The new company would also need to join the correlation matrix (re-computed per run). Known gaps: non-US filers, tickers that changed owner (like XOM), and banks/REITs with missing XBRL tags. A sensible follow-up FEAT: an "Add a company" button that runs this ingest as a background job and adds the company to the user's universe.

## Acceptance criteria

- With `cutoff = 2026-12-09` and `fill_date = 2026-12-10`, a live run's report shows cutoff 9 Dec 2026, a 12-month price window ending 9 Dec 2026, news from 25 Nov to 9 Dec 2026, 10-Ks filed by 9 Dec 2026, and the paper book bought at the 10 Dec 2026 close.
- `POST /api/v2/runs {"profile":"moderate","symbols":["XOM","CVX","MSFT"]}` researches and allocates only those three; `{"symbols":["MSFT"]}` and unknown symbols return 422.
- Picker: typing "microsoft" shows MSFT; ticking "Energy" selects XOM and CVX; unticking CVX leaves Energy partly checked; the count and the Run button follow the selection.
- No "31 Dec 2025" / "2 Jan 2026" strings remain in `frontend/src/v2` except in comments.
- Existing backend tests pass (updated where they pinned the 2025 constants); new tests cover symbol validation, subset runs and the universe endpoint.

## Verification route

Unit and API tests (`uv run --locked python -m unittest` on the affected modules), frontend build + prettier, owner-authorised live ingest for the new cutoff, one live research run on a 3–5 company selection, Playwright screenshots of the picker and the run.

## Closeout evidence

- Backend: dates derived from `cutoff`/`fill_date` in `config/model_v2.toml` (`universe.dates_for`), embedding index key includes the cutoff, passage search limited to each company's latest 10-K, `symbols` on `POST /api/v2/runs` (422 `invalid_symbols` below 2 or unknown), public `GET /api/v2/universe` (no database load), run view gains `symbols`, report data sources and limitations follow the run's companies and dates.
- Frontend: CompanyPicker (search by symbol/name/sector, sector chips, sector checkboxes with partly-checked state, Select all/Clear, live count, Run disabled below 2); all data dates come from the API.
- Tests: all `backend/tests/test_v2_*` modules, 267 tests OK (253 before). Frontend build and prettier pass.
- Live (owner-authorised 2026-12-11): `ingest --live` stored 2026 10-Ks and prices for all 20 companies (830,663 embedding tokens); `--benchmark` stored SPY 2025-12-10 to 2026-12-10; `--news` stored Finnhub news 2026-11-25 to 2026-12-09 (5 companies hit HTTP 429 and succeeded on retry after a minute).
- Live Haiku run on XOM, CVX, NEE, DUK, MSFT (moderate): all five researched, Critic APPROVE (portfolio fit: concern), weights only on the five, 20% cash; after approval the book executed at 2026-12-10 21:00 UTC; report shows cutoff 2026-12-09, price window 2025-12-10 to 2026-12-09, 10-Ks filed in 2026.
- Playwright (desktop 1366, mobile 390): "microsoft" finds MSFT; ticking Energy then unticking CVX leaves Energy partly checked; 1 selected disables Run with the reason; no sideways scroll; no console errors.
- Known limitation: every company in the live run was still HOLD with medium confidence (research prompt behaviour, not this FEAT).
