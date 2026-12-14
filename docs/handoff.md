# Handoff — Agent of Odds

## Current state (2026-12-13)

- **Run it:** `podman start aoo-postgres`, then `uv run --locked python -m backend.app.v2 --port 8770`, and open http://localhost:8770/. Build the website with `npm run build` in `frontend/`. Database revision: 0007.
- **Working:** Google sign-in, live runs on 20 companies, rule-based ratings, approval and paper portfolio valued at stored prices, price charts, usage and cost tracking, several independent portfolios per user ([FEAT-0012](feats/FEAT-0012-multiple-portfolios.md)), and a 13-screen presentation with 7 detail screens inside the website ([FEAT-0013](feats/FEAT-0013-presentation-redesign.md)).
- **Cloud backup:** laptop database to Neon, daily while the app runs, or by hand: `uv run --locked python -m backend.app.v2.cloud_backup`. Needs `AOO_CLOUD_DATABASE_URL` in `.env`. The app never reads the cloud copy.
- **Panel demo:** open `/how-it-works`, press the play button, move with the arrow keys. Screen 10 opens a new empty portfolio for the live part and can replay a recorded run if the network or AI fails.
- **Model:** Claude Haiku 5.5 through the Anthropic API until the owner says otherwise (`config/model_v2.toml`). Tell the owner before each live call.
- **Research dates:** cutoff 2026-12-09, purchase 2026-12-10, set by hand in `config/model_v2.toml`, then run `ingest`.
- **Tests:** run `backend/tests/test_*.py` by module name; do not run two test processes at once, they share one test database.
- **Next:** check chart polling with the US market open; owner decision on ratings influencing weights; Phase 5 (amount and time frame); Phase 7 (value over time, rebalancing).

Earlier checkpoints below are history.

## Current checkpoint: v2 Phase 3 done, 2026-12-09

- **Last task:** Phase 3, Google login ([FEAT-0004 closeout](feats/FEAT-0004-google-login.md)). 370 tests OK; Astra SHIP.
- **Run:** same steps as below, but open **http://localhost:8770/** (`127.0.0.1` is now refused). `.env` needs `AOO_SESSION_SECRET` (generated), plus `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` and ideally `AOO_ALLOWED_EMAILS` to enable sign-in.
- **Blocker for the live check:** the owner's Google Cloud OAuth client (steps in FEAT-0004).
- **Next:** Phase 4 (research skills, full Critic, report).

## Earlier checkpoint: v2 Phase 2 done, 2026-12-09

- **Done overnight** (the owner delegated decisions to the lead's recommendations): Phase 2, real data and search. See the [FEAT-0003 closeout](feats/FEAT-0003-real-data-and-search.md).
- **Run the demo:**
  1. `podman-compose up -d`
  2. `uv run --locked alembic upgrade head`
  3. `uv run --locked python -m backend.app.v2`
  4. Open http://127.0.0.1:8770/v2/.
- **Settings:** `config/model_v2.toml` defaults to the fixture AI on real snapshot data, so there is no AI cost. Set `provider = "litellm"` for live Haiku; each run makes about 15 small calls and takes about 2 minutes.
- **Live run:** the final live run ID is in the FEAT-0003 closeout. `GET /api/v2/runs/<id>` shows it.
- **Next:**
  1. Phase 3, Google OAuth login. Write the FEAT; the owner must create a Google Cloud OAuth client (Testing mode) and put `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in `.env`.
  2. Then Phases 4 to 7.
- **Not done:** an Astra review of Phase 2 (skipped to save tokens), folding into the platform chapters, and the owner's browser check.

## Earlier checkpoint: v2 Phase 0, 2026-12-08

- **Stage:** the v1 demo is set aside at local tag `v1-demo` (`3278e51`). v2 follows [ADR-0001](adrs/ADR-0001-v2-three-agent-stack.md): three agents, native RAG, FastAPI, thin LangGraph, PostgreSQL + pgvector, LiteLLM/Anthropic adapters and Yahoo Finance. AGENTS.md now says this is a college project: keep it simple and block reviews only on real breakage.
- **Last task:** V2-P0. Done: the tag, the Python 3.14 dependency check (throwaway project; repo lockfile unchanged), the LiteLLM model list, and two tiny test calls (`openai/text-embedding-3-small`, `anthropic/claude-haiku-5-5`). The plan passed independent review: Astra round 3, SHIP.
- **Containers:** Podman, not Docker (owner's choice). The rootless Podman pgvector check passed. Use port 55440, because 5432 and 55432 belong to another project's containers that must not be touched.
- **Blocker:** none.
- **Phase 1 (V2-P1):** implemented, see [FEAT-0002](feats/FEAT-0002-walking-skeleton.md). To run it: `podman-compose up -d`, then `uv run --locked alembic upgrade head`, then `uv run --locked python -m backend.app.v2`, and open http://127.0.0.1:8770/v2/. Use `config/model_v2.toml` to switch between the fixture and LiteLLM providers.
- **Workflow rule:** Opus orchestrates and Haiku subagents write all code (AGENTS.md).
- **Live Haiku run:** works technically. Haiku refuses to recommend on the synthetic fixture evidence, so a full live run needs Phase 2 data. The provider is back on `fixture`.
- **Roadmap (owner, 2026-12-08):** see the [ADR-0001 addendum](adrs/ADR-0001-v2-three-agent-stack.md#roadmap-addendum-2026-12-08) and [tasks](tasks.md): 10 companies across sectors, Phases 2 to 7 (Phase 3 is Google OAuth login), UI polish after every phase, report on screen only, monitoring with charts.
- **Next:** the owner decides on the open questions in [FEAT-0003](feats/FEAT-0003-real-data-and-search.md) (research cutoff 31 Dec 2025, split handling, costs, new libraries). Then a design review, then the Haiku plan. The Phase 3 (Google login) FEAT follows. Still pending: the owner's browser check of `/v2/`, and folding FEAT-0002 into the platform chapters.
- **Commands run:**
  - `uv run --locked --offline python -m unittest <all backend.tests modules>`: 171 OK.
  - Dependency check in the scratchpad: passed.
  - LiteLLM `/v1/models`, `/v1/embeddings` and `/v1/chat/completions`: HTTP 200.
- **Known failures:**
  - `unittest discover -s backend/tests` fails (not a package).
  - Historical `npm run check` formatting failure.
- **Uncommitted:** AGENTS.md, `.env.example`, ADR-0001 and the docs index, ledger, tasks, changes and handoff. Nothing committed or pushed. `.env` holds the owner's LiteLLM credentials and is git-ignored.

## Previous checkpoint: documentation relocation, 2026-10-26

The user requested moving the remaining old root documents into `docs/`. Last completed task: DOCS-001. Handoff/tasks/changes now live here; architecture/requirements already belong to platform chapters, and their redundant root pointers are removed. README.md and AGENTS.md remain at the root. The original eight-file history snapshot is unchanged. Base commit: `069828f`; the worktree was clean when this follow-up began.

Verification passed: seven packaging tests in checkout and extraction; 30 active Markdown files/193 links and anchors; eight byte-identical history snapshots; previously built legacy ZIP acceptance; new 140-payload ZIP with all 32 docs and no old root files; source hashes and whitespace checks. Commands: `uv run --locked --offline python -m unittest backend.tests.test_m5_demo_bundle -v`, `uv run --locked --offline python /tmp/agentofodds-doc-relocation-check.py`, and `git diff --check`. The new temporary ZIP is `/tmp/agentofodds-doc-relocation.zip`; historical evidence remains unchanged. Author review only, no new known failure.

This follow-up changes documentation paths and packaging only. At implementation closeout it was uncommitted; the user subsequently requested committing and pushing DOCS-001 to `origin/main`. The delivery commit is identified in Git history, and remote equality is checked after push. No domain/UI/fixture/dependency change, full-suite/browser rerun or live call is introduced by this Git delivery. No implementation blocker remains for DOCS-001; the next operational task is OPS-001 presentation-machine rehearsal. Prior implementation/delivery context and known product limitations follow below with their original dates.

## Previous checkpoint: Git delivery

Checkpoint: 2026-10-26, user-authorized Git delivery of FEAT-0001. Branch: `main`; implementation base commit `7c0ff8b` (`docs: record GitHub upload and verification`). The worktree was clean before the October 24 implementation. Work from the current checkout, not the historical Windows path.

The user requested committing and pushing the completed changes to `origin/main`. Implementation commit `964c87c` was pushed successfully after the user unlocked the personal SSH key and verified authentication as `prithviireddy`. The earlier public-key failure and the alternate GitHub CLI account's missing write permission no longer block delivery through SSH. Git author settings were absent, so commits use the identity from existing repository commits through command-local overrides; no global configuration was changed. This follow-up records the resolved delivery status.

Delivery review confirms the documentation and packaging scope; the six-test and bundle/link evidence below remains dated October 24. `git diff --check` and staged active-document whitespace checks passed October 26; preserved history retains original bytes. No application changes or additional test runs are introduced by this delivery. Git history identifies the implementation commit and this delivery-status follow-up.

## Current stage

M0–M5.3 and UI.1 remain complete at recorded proof/fixture scopes. The product is a local React/Vite workspace with Python research/selection/allocation, bounded checkpointed review, explicit paper approval, exact ledger and manual valuation replay. Full flows are synthetic. Independent financial/model-quality evaluation and production/live automation remain unimplemented.

The preceding completed task was [FEAT-0001](feats/FEAT-0001-documentation-foundation.md), documentation consolidation and demo-package portability. Platform authority is [docs/platform/README.md](platform/README.md). Earlier root records and the demo setup guide are preserved through [history](history/README.md). The later DOCS-001 follow-up removes the temporary root documentation/architecture pointers; AGENTS contains cross-task rules only.

## Last completed work and current verification

Implemented eight topical platform chapters, governance/templates/runbooks, concise navigation and contributor instructions, and an explicit supplemental packaging allowlist. Original schema-v1 bundles remain verifiable. The only executable changes are `backend/app/demo_bundle.py` and its tests; frontend/domain/fixtures/dependency locks and historical evidence are unchanged.

Completed checks: `uv run --locked --offline python -m unittest backend.tests.test_m5_demo_bundle -v` passed all six tests; temporary demo build/verification passed with 142 payloads and all 29 docs. Active-link/fence checks passed on 32 Markdown files and 193 local links/anchors in checkout and extracted ZIP. Eight snapshots match Git base bytes; bundle source hashes match checkout. `git diff --check` passed. Author review only; no independent panel. Full suite, React build/browser and live checks were not rerun.

Environment: Linux, uv 0.12.23, Python 3.14.4. `uv sync --locked --offline` first failed on sandbox cache permissions, then on an absent cached NumPy wheel. Authorized `uv sync --locked` downloaded/installed the existing locked NumPy 2.5.3 successfully; dependency declarations/locks are unchanged.

## Next work and limits

Next: OPS-001 presentation-machine rehearsal using [the local runbook](runbooks/local-demo.md) and [presenter walkthrough](../demo/walkthrough.md). No implementation blocker remains for FEAT-0001, and no new implementation milestone or paid inference is selected.

Known historical issue: October 1 `npm --prefix frontend run check` failed on existing `src/main.jsx` formatting. October 17 full Python tests/build passed, without a formatter/browser rerun. Broader browser/accessibility and cache-free presentation setup remain unverified. No actual user investment policy is configured.

The historical live corpus covers two MSFT documents; live price availability/corporate-action conventions are not sufficient for point-in-time evaluation. Current account entitlements and rotation of formerly exposed example credentials are unverified. Default fixture work needs no credentials. Runtime books/checkpoints are ignored local data; do not print `.env` or reset books. No server was started for this documentation task, and no old server session is presumed alive.

At the October 24 implementation checkpoint, no commit or push had occurred; the October 26 request authorizes that Git delivery. No application deployment, provider call, added provider spend or trade is involved. Historical ZIP evidence remains dated; verification used `/tmp/agentofodds-docs-demo.zip` and a separate temporary manifest. These files are local checks, not published artifacts or guaranteed long-term storage.
