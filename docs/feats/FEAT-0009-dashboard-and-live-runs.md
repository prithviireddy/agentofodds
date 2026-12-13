# FEAT-0009: Trading dashboard and live runs

Status: implemented

Authorization/scope basis: owner approved the mockup 2026-12-13 ("build it with dark as default"); desktop only

Owning platform chapters: [03](../platform/03-data-and-persistence.md), [04](../platform/04-research-and-workflow.md), [06](../platform/06-interface.md). Visual reference: [frontend/DESIGN.md](../../frontend/DESIGN.md)

## Outcome

The site opens on a dashboard: portfolio value, candle chart marked with the purchase price and research date, watchlist, holdings and ratings. Starting a run opens a board that fills in live.

## Contracts

1. `POST /api/v2/runs` validates, saves the run and returns at once with status `running`; the graph runs in a background thread. A second run by the same user while one is running returns 409 `run_in_progress`. Runs left `running` by a server stop become `failed` (`interrupted`) at the next start.
2. `GET /api/v2/runs/{id}` adds `figures` and, for runs started in this server process, `progress` (phase, per-company state, partial cards, events, finished AI calls). Polled every second while running.
3. Research runs four companies at a time. Results stay in the chosen order, and one failure does not affect the others.
4. `GET /api/v2/runs` lists the user's runs, newest first.
5. `GET /api/v2/portfolio` values the user's latest approved book at the last stored price. Each holding's value = recorded cost × last price ÷ the stored close on the purchase date, so a later stock split cannot distort it.
6. `GET /api/v2/watchlist` returns last price, change since the previous close and a short price line for all companies.

Pages: Home, Company, Agents (board), New run, Portfolio, Report, Usage, How it works, sign-in. Out of scope: phone layouts, value-over-time chart, rebalancing.

## TypeScript (owner request 2026-12-13)

All of `frontend/src/v2` is React in TypeScript with `strict` on and no `any`. API responses are typed once in `types.ts`, written from the backend code and checked against recorded real responses. It is a conversion only: no change to look or behaviour. `npm run build` runs the type check first. The old v1 app stays JavaScript, because it is a finished demo with its own tests.

## Addresses (owner request 2026-12-13)

The website lives at `http://localhost:8770/` with real paths (`/company/MSFT`, `/agents/RUN_ID`, `/portfolio`). `/v2/...` and the old `#/` links redirect. API paths stay under `/api/v2` and the Google callback is unchanged.

## Verification route

Unit and API tests with the fixture model, Playwright at 1366 and 1600px, then one announced live 20-company run.

## Closeout evidence

- Live 20-company run (Sonnet 5.5, run-6258d7f7…): 54 seconds, 24 calls, $1.26 against an estimate of $1.34; live progress, approval and portfolio all worked. A run continues on the server if the browser or client stops.
- Portfolio value checked against a separate calculation on real data: $98,012.29.
- TypeScript types checked against 14 recorded real responses. All ten pages checked on the real app at 1440px.
