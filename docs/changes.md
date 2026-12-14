# Agent of Odds change log

Updated: 2026-12-08. This file records dated changes; [platform documentation](platform/README.md) owns current contracts. Add new entries at the top and preserve previous outcomes without presenting them as fresh verification.

## 2026-12-14 — Cloud backup of the laptop database

- The laptop PostgreSQL stays the app's only database. A copy goes to Neon (free plan, Singapore) when the app is running and the last good backup is more than 24 hours old, or by hand with `uv run --locked python -m backend.app.v2.cloud_backup` (`--status` shows the last one).
- The restore is one transaction, so a failed or interrupted backup leaves the previous copy intact. An empty laptop database is refused. The password is passed only through the process environment.
- Live checks: two full backups (about 215 s, 14 tables, 462,176 rows) matched the laptop by row count and content hash; a backup stopped halfway left nothing behind and the cloud copy unchanged. 791 backend tests OK.
- Considered and dropped: running the app directly on the cloud database. Each new connection took about 0.6 s, and the app would depend on the network during the demo.

## 2026-12-13 — Presentation redesigned

- The presentation is now 13 screens on a fixed stage that scales like a slide, so text cannot overlap at any window size. The same 20 company tiles carry the story; blue is the AI, white is Python, amber is you ([FEAT-0013](feats/FEAT-0013-presentation-redesign.md)).
- Seven detail screens open from Questions, including the full journey of one company and how the money is split.
- The font is stored in the site, so it works offline.

## 2026-12-13 — Presentation inside the website, and multiple portfolios

- **Presentation:** "How it works" is now a 16-screen interactive presentation for the panel, driven by a real recorded run. It follows one company from choice to purchase, and has a live rating-rule tester and a replay of the run ([FEAT-0011](feats/FEAT-0011-interactive-how-it-works.md)).
- **Portfolios:** each user can keep several named portfolios with their own runs, approvals and holdings. Migration 0007 moved existing signed-in runs into "My portfolio" ([FEAT-0012](feats/FEAT-0012-multiple-portfolios.md)).
- **Speed:** latest quotes are cached for 15 seconds and read in bulk, so pages no longer wait for the price refresh after a restart.

## 2026-12-13 — Trading dashboard, live runs, ratings, charts and usage tracking

- **Dashboard:** new desktop design from an owner-approved mockup, true black by default with a light theme. The research board fills in while a run is going ([FEAT-0009](feats/FEAT-0009-dashboard-and-live-runs.md)). The v2 website is now React in strict TypeScript.
- **Ratings:** the analyst judges four areas; Python derives Buy, Hold or Avoid by written rules and checks growth, price trend and market itself ([FEAT-0010](feats/FEAT-0010-ratings.md)).
- **Price charts:** candles for all 20 companies from stored Yahoo prices, refreshed every minute while the US market is open, with scroll-back through older prices ([FEAT-0007](feats/FEAT-0007-price-charts.md)).
- **LLM usage:** every paid call is stored with tokens and estimated cost, with a cost estimate before each run ([FEAT-0008](feats/FEAT-0008-llm-usage.md)).
- **Model provider:** Anthropic API first, LiteLLM as fallback; currently Claude Haiku 5.5.
- **Correction:** the 2026-12-10 purchase prices had been loaded while that session was still open. They were reloaded, and the app now refuses a purchase day whose session is not complete. The portfolio approved on 11 Dec keeps its recorded prices.

## 2026-12-11 — Latest data and company selection delivered

- Research now uses data up to 9 Dec 2026 (cutoff and fill date set in `config/model_v2.toml`); the paper book buys at the 10 Dec 2026 close. All 20 companies, SPY and news were refreshed live.
- Runs can cover chosen companies only: a picker with search by name, sector filters and sector-level checkboxes. 267 tests OK; a live Haiku run on five chosen companies completed ([FEAT-0006](feats/FEAT-0006-latest-data-and-company-selection.md)).

## 2026-12-11 — Phase 6 UI redesign delivered

- The v2 frontend was rebuilt to the owning visual reference ([frontend/DESIGN.md](../frontend/DESIGN.md)) and the Phase-1 deck's modules. The earlier green theme, which did not follow DESIGN.md, is gone.
- Pages: Overview, Research (company grid and company pages with key figures, findings, readable citations and cited news), Portfolio (allocation, risk by holding, paper book), a printable Report, and How it works with an architecture diagram of the built workflow (planned parts dashed).
- Frontend only. Build and prettier pass; Playwright screenshots of every page at 1366px and 390px show no console errors and no sideways scrolling.

## 2026-12-10 — Phase 4 research skills, Critic checklist and report delivered

- 20 companies with four skills each: fundamentals (SEC facts), news (Finnhub, December 2025), technicals, and market context vs SPY. The Critic has a six-point checklist, and there is a Report tab.
- 424 tests OK; a live Haiku run completed for all 20 companies with the Critic's approval ([FEAT-0005](feats/FEAT-0005-research-skills-critic-report.md)).

## 2026-12-09 — Phase 3 Google login delivered

- Google sign-in (Authlib, OIDC with PKCE), a signed session cookie with only the user ID, a users table (migration 0003) and per-user ownership of runs and books. Another user's run returns 404.
- The app address is now `http://localhost:8770/v2/`. 370 tests OK; independent Astra review SHIP with notes ([FEAT-0004](feats/FEAT-0004-google-login.md)).

## 2026-12-09 — Phase 2 real data and search delivered

- SEC 10-K filings, company facts and Yahoo prices for 10 companies are snapshotted in Postgres; about 1,640 filing passages are embedded and searched with pgvector.
- Live Haiku runs exposed 7 robustness gaps, all fixed by Haiku agents (see the [FEAT-0003 closeout](feats/FEAT-0003-real-data-and-search.md)). The final live run completed with the Critic's approval and an opened paper book.
- All tests OK. Done overnight under the owner's instruction to proceed on the lead's recommendations.

## 2026-12-08 — Phase 2 spec and Google login added

- Wrote [FEAT-0003](feats/FEAT-0003-real-data-and-search.md) (Phase 2: SEC filings, Yahoo prices, snapshots, pgvector search), status proposed.
- The owner added Google OAuth login as Phase 3, with per-user ownership of runs and books. Later phases shift by one (monitoring with charts is now Phase 7). Recorded in the ADR-0001 addendum and in tasks.

## 2026-12-08 — v2 roadmap decisions

- Recorded the owner's roadmap in an [ADR-0001 addendum](adrs/ADR-0001-v2-three-agent-stack.md#roadmap-addendum-2026-12-08): 10 sector-diversified companies; research and Critic/report merged into Phase 3; UI polish after every phase; login deferred; report on screen only; monitoring with charts (a charting library is added in Phase 6). Task rows V2-P2 to V2-P6 added. Documentation only.

## 2026-12-08 — v2 Phase 1 walking skeleton

- Implemented [FEAT-0002](feats/FEAT-0002-walking-skeleton.md): the provider-neutral LLM interface (fixture and LiteLLM adapters, Haiku 5.5 as the configured live model), the three agents, a Python eligibility check, the optimiser reused from v1, the LangGraph flow with its approval pause, a Postgres store with one book per run (Alembic), FastAPI on `127.0.0.1:8770` and the `/v2/` React page.
- Code was written by Haiku subagents from a lead-written plan; the lead verified and reviewed. AGENTS.md now records that workflow (Opus orchestrates, Haiku implements).
- Checks: 82 v2 tests OK, 171 v1 tests OK, frontend build OK, and a live server run (approve twice gives one book; wrong Host gives 403). No live LLM call was made in this phase.

## 2026-12-08 — v2 direction and Phase 0

- The owner set the v1 demo aside and chose to rebuild toward the Phase-1 deck: three agents with defined skills and tools, native RAG, FastAPI, thin LangGraph, PostgreSQL + pgvector, LiteLLM now / Anthropic later, and Yahoo Finance. Recorded in [ADR-0001](adrs/ADR-0001-v2-three-agent-stack.md).
- AGENTS.md gains a college-project scope rule (don't overengineer) and a review bar: block only on crashes, broken app, data corruption, wrong financial numbers or leaked secrets.
- The plan went through three independent review rounds by GPT-6 Astra; round 3 returned SHIP. See the [review ledger](reviews/LEDGER.md).
- Phase 0 checks:
  - local tag `v1-demo` at `3278e51`;
  - Python 3.14 dependency check passed;
  - LiteLLM model list plus one embedding call and one chat call succeeded (both owner-authorised).
- Added `.env.example` placeholders for the LLM keys; the local `.env` is git-ignored.
- The offline v1 suite ran 171 tests, all passing; the documented `discover` command fails because `backend/tests` has no `__init__.py`, so modules were run by name.
- The owner chose Podman instead of Docker. A rootless Podman pgvector/PostgreSQL 17 check passed on port 55440. No application code changed, and nothing was committed or pushed.

## 2026-10-26 — DOCS-001 Git delivery

- User requested committing and pushing the completed root-document migration to `origin/main`. Reviewed the final scope and whitespace; retained the recorded seven-test, link, history and archive evidence without claiming new application test runs. Delivery updates only this context; application behavior remains unchanged. The delivery commit is identified in Git history and remote equality is verified after push.

## 2026-10-26 — Finish root-document migration

- At the user's request, moved current handoff, tasks and changes into `docs/` with relative links updated. Removed the redundant root architecture/requirements pointers; current contracts remain in platform chapters and all original material remains in the unchanged history snapshot. Root README/AGENTS retain discovery roles.
- Updated contributor instructions, documentation ownership/navigation and presenter source references. The demo packager builds only the current layout and verifies either complete legacy or current documentation layouts without changing schema-v1 inventory/hash semantics; partial mixtures are rejected.
- DOCS-001 verification passed: seven packaging tests in checkout and fresh extraction; 30 active Markdown files/193 local links and anchors; eight byte-identical historical snapshots; acceptance of the previously built ZIP; new 140-payload archive with 32 docs and no old root files. Source hashes and whitespace checks passed. Author review only; no new known failure.
- No domain/UI behavior, fixtures, dependencies, original evidence or historical snapshot changes. Presenter reports only gain corrected source references. No full-suite/browser rerun, live call, commit or push; this follow-up remains uncommitted.

## 2026-10-26 — User-requested Git delivery

- Committed the completed FEAT-0001 documentation and packaging changes locally on `main`, as explicitly requested by the user. Refreshed handoff to record delivery authorization and the push blocker; application behavior and dependency locks are unchanged.
- Reviewed the diff/file inventory and passed active-file whitespace checks. October 24 tests/link/bundle checks remain the implementation evidence; no full-suite or browser rerun is claimed. Missing Git author settings were resolved using the existing repository author through command-local overrides.
- Push blocked: after the sandbox SSH configuration failure, unrestricted SSH failed public-key authentication. The existing GitHub CLI login is valid but has no push permission on this repository (`permissions.push=false`). No remote update is claimed; an account with write access or the intended unlocked SSH identity is required. Global Git settings and remote configuration were preserved.
- Resolved later the same day: the user unlocked the personal SSH key and authenticated as `prithviireddy`. `git push origin main` succeeded, advancing remote `main` from `7c0ff8b` to implementation commit `964c87c`. This documentation follow-up removes the current blocker from handoff/tasks while preserving the earlier failure record. No application changes or new application-test claims.

## 2026-10-24 — Documentation foundation

- User requested a source-based repository mental model and contributor/documentation structure inspired by SaganAgents. Consolidated current product, architecture, entities, workflow, simulation, UI/API, security/budget and evaluation into `docs/platform/`.
- Separated ADRs, FEATs, runbooks, deferred options, history and review records. Added lightweight templates and behavior-based verification rules without imposing another project's tools, models, CI or architecture.
- Preserved eight original documents byte-for-byte under `docs/history/2026-10-24/`; root documentation/architecture are navigation pointers, and README/tasks/handoff now describe current state. Existing dated evidence, presenter reports and visual reference retain their roles.
- FEAT-0001 includes an explicit documentation packaging allowlist so future demo ZIPs retain the new context. Old bundle verification remains compatible. Scope excludes application/domain/UI/fixture/dependency changes.
- Verification: six packaging tests passed; 32 active Markdown files/193 local links and anchors checked in checkout and extraction; eight history snapshots match Git base; a temporary 142-payload ZIP contains all 29 docs and verifies against source hashes; `git diff --check` passed. Author review only. See [FEAT-0001](feats/FEAT-0001-documentation-foundation.md) for commands and scope.
- Encountered environment failures: sandbox uv-cache writes and an absent offline NumPy wheel; approved cache access and locked online installation resolved them. No dependency version change. No full-suite/browser rerun, live provider call, added provider spend, publication, trade, commit or push. Presentation-machine rehearsal remains next.

## Earlier history

[The preserved change log](history/2026-10-24/changes.md) contains the complete September 20–October 17 decisions, implementation notes and verification records, including the October 1 demo refresh and October 17 Git upload. Its earlier maintenance rules and provisional status statements are historical. No automatic synchronization or background maintenance is configured.
