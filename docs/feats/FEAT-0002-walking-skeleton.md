# FEAT-0002: v2 walking skeleton

Status: implemented, pending owner browser check and platform-chapter fold-in

Authorization/scope basis: owner asked to "commit and start phase 1" on 2026-12-08; scope follows [ADR-0001](../adrs/ADR-0001-v2-three-agent-stack.md) Phase 1.

Owning platform chapters: [02 Architecture](../platform/02-architecture.md), [04 Research and workflow](../platform/04-research-and-workflow.md), [05 Allocation and simulation](../platform/05-allocation-and-simulation.md), [06 Interface](../platform/06-interface.md). They are updated at closeout.

Related ADR: [ADR-0001](../adrs/ADR-0001-v2-three-agent-stack.md)

## Problem and intended outcome

The v2 stack exists only on paper. Phase 1 proves the whole path works end to end before any agent is made smart: profile → research → eligibility → allocation → critic → user approval → paper book → report. It runs in the browser on fixture data. Later phases deepen each step without changing this skeleton's shape.

Example: the user picks "moderate" on the v2 page and clicks Run. They see three research cards (MSFT, JPM, JNJ), the eligibility reasons, the allocation table, the rationale and the critic's verdict. They click Approve and see the opened paper book and the report.

## Scope and exclusions

In scope:
- **Packages.** New code in `backend/app/llm/` (provider interface, fixture adapter, LiteLLM adapter), `backend/app/agents/` (three simple agents, profile table, eligibility, report) and `backend/app/v2/` (LangGraph graph, Postgres store, FastAPI app, fixture data loader).
- **Companies.** MSFT, JPM and JNJ, using closes and the evidence passage from `fixtures/workflow_demo.json` and fill prices from `fixtures/paper_fills.json`. Three companies instead of the plan's one, so that the per-company loop and the optimiser are actually exercised.
- **Database.** Postgres via Podman with `compose.yaml` on `127.0.0.1:55440`. The schema is managed by Alembic migrations (owner's choice, 2026-12-08), written as plain `op.create_table`/SQL with no ORM models. LangGraph's own checkpoint tables are created by its `setup()` and sit outside Alembic.
- **Frontend.** A new page at `/v2/` (Vite multi-page). The v1 page stays as it is.

Excluded (later phases):
- real SEC/Yahoo data, embeddings and pgvector retrieval;
- the Anthropic adapter;
- skills beyond one finding per company;
- risk metrics beyond volatility;
- login, monitoring and report export.

## Contracts and compatibility

**LLM interface.** `generate_json(role, system, user, schema, max_output_tokens) -> LLMResult(data, usage, model, provider)`.
- No temperature parameter. SDK retries are off.
- Invalid JSON gets one retry, then fails with `invalid_output`.
- Other errors map to `rate_limited`, `auth_error`, `provider_error` or `truncated`.
- `config/model.toml` gains a `[v2]` table: `provider = "fixture"` (default) or `"litellm"`, and `model`.
- Secrets come from `.env`; only adapters import SDKs.

**Agent 1, Research Analyst.** One call per company.
- Input: the evidence passage(s) with IDs `doc:<SYMBOL>:1`, plus a price-statistics tool result with ID `tool:prices:<SYMBOL>`.
- Output: `{company, status, stance: BUY|HOLD|AVOID, confidence: low|medium|high, findings:[{skill, text, citations[]}], risks[], limitations[]}`.
- Code rejects citations outside the supplied IDs.

**Eligibility (Python).** A company passes if its research succeeded, its stance is not AVOID and it has at least 2 returns. Excluded companies keep their reasons.

**Agent 2, Portfolio & Risk Manager.**
- Python maps the profile to a policy using the table below, then runs the v1 `solve_minimum_variance` optimiser.
- The LLM writes `{summary, holdings:[{symbol, recommendation: BUY|HOLD, reason}]}`. Its text may not contain digits.
- An infeasible profile stops the run with `policy_infeasible` and a message.

| Profile | Max weight per stock | Cash min–max |
| --- | --- | --- |
| conservative | 0.30 | 0.20–0.40 |
| moderate | 0.40 | 0.10–0.20 |
| aggressive | 0.50 | 0.00–0.10 |

**Agent 3, Critic.** `{decision: APPROVE|REVISE|REJECT, target: "research:<SYMBOL>"|"portfolio"|null, feedback}`.
- One revision is allowed. A second REVISE becomes REJECT.
- Code also checks that the weights sum and respect the bounds.

**Graph (LangGraph).** `research → eligibility → allocate → critic → (revise once) → await_approval (interrupt) → open_book → report`.
- Checkpoints go to Postgres (`PostgresSaver`); unit tests use the in-memory saver.
- Nodes call plain functions.

**Paper book.**
- The v1 `opening_plan` arithmetic is reused unchanged.
- The `paper_books` table has a unique `run_id` and a unique `proposal_id`. The proposal ID is the sha256 of the canonical proposal.
- Approval runs in one transaction. Re-approving the same proposal returns the existing book; a different proposal for a run that already has a book is refused with `approval_conflict`.
- The fixture fill is at 2025-02-03 with 0 bps fees.

**HTTP (FastAPI, `127.0.0.1:8770`).**

| Method and path | Purpose |
| --- | --- |
| `GET /api/v2/health` | Health check |
| `POST /api/v2/runs` `{profile}` | Runs the graph until approval; returns the run view |
| `GET /api/v2/runs/{id}` | Returns the run view |
| `POST /api/v2/runs/{id}/approve` `{proposal_id, approved: true}` | Approves the proposal and opens the book |

- The Host must be `127.0.0.1:<port>` and any Origin must match, as in v1 `ui.py`.
- Bodies are capped at 16 KB.
- Errors return `{error: {status, message}}`.

**Compatibility.** v1 code, tests and UI are unchanged. The v2 database is new and separate.

## Acceptance criteria

- `podman-compose up -d` starts Postgres 17 with pgvector on 55440; `uv run --locked alembic upgrade head` creates the schema; re-running it is a no-op.
- An offline end-to-end test (fixture LLM, test database) runs all three agents, the critic loop, the approval interrupt and book opening, and gets a report whose numbers equal the optimiser and ledger outputs.
- Agent tests:
  - a citation outside the supplied IDs is rejected;
  - digits in the rationale are rejected;
  - an AVOID stance is excluded with a reason;
  - the critic's REVISE reruns the target once.
- Book tests:
  - approving the same proposal twice yields one book;
  - a different proposal after a book exists returns `approval_conflict`;
  - the book reloads from Postgres with an identical journal (exact save and reload).
- An infeasible profile, forced by making two companies AVOID, returns `policy_infeasible`.
- FastAPI rejects a wrong Host or Origin (403) and an oversized body (413).
- LiteLLM adapter test with a fake HTTP response covers success, invalid JSON then retry, a 429 mapped to `rate_limited`, and no key in error text.
- The browser at `/v2/` shows research cards, eligibility, the allocation table, the rationale and the critic verdict. Approve shows the book and the report.
- One optional, owner-authorised live run with `provider = "litellm"` and `anthropic/claude-haiku-5-5`, recorded with its usage.
- The v1 suite still passes (171 tests).

## Verification route

1. Develop against the smallest tests: per-agent unit tests, then graph tests with the in-memory saver.
2. Run the DB-backed tests (migrations, book, end to end). They use `AOO_TEST_DATABASE_URL` pointing at the Podman container and are skipped with a clear message if it is unset.
3. Run the HTTP tests with FastAPI's TestClient.
4. Run the full v1 suite once, because `pyproject.toml` and the lockfile change. That dependency change is the recorded reason for a full run.
5. `npm run build` for the multi-page frontend, then a manual browser check of `/v2/`.
6. The live LiteLLM run is optional and needs explicit owner approval.

## Closeout evidence

**Process.** Per the AGENTS.md workflow, the lead (Opus) wrote the plan and Haiku subagents implemented:
- Task A: LiteLLM adapter.
- Task B: agents.
- Task C: data, store and Alembic.
- Task D: `/v2/` page.
- Task E: graph, service, API and server.
- A follow-up: readable book values.

The lead wrote the shared contract files (`backend/app/llm/port.py`, `backend/app/llm/fixture.py`, `backend/app/agents/errors.py`) before the owner tightened the rule to "all code by Haiku". The lead verified every task's results by rerunning them, which makes this author review, not independent review.

**Files.**
- New:
  - `backend/app/llm/`, `backend/app/agents/` and `backend/app/v2/` (graph, service, API, store, settings, fixture data, Alembic migrations).
  - `alembic.ini`, `compose.yaml` and `config/model_v2.toml`.
  - `frontend/v2/index.html` and `frontend/src/v2/`.
  - Tests `backend/tests/test_v2_{llm,agents,data,db,graph,api}.py`.
- Changed: `frontend/vite.config.js` (multi-page build, `/api/v2` proxy), `pyproject.toml`, `uv.lock` and `.env.example`.
- v2 settings live in `config/model_v2.toml`, because v1's `backend/app/model_probe.py` requires `config/model.toml` to match exactly. That file is unchanged.

**Checks run (2026-12-08).**
- v2 tests: `uv run --locked python -m unittest backend.tests.test_v2_llm backend.tests.test_v2_agents backend.tests.test_v2_data backend.tests.test_v2_db backend.tests.test_v2_graph backend.tests.test_v2_api` ran 82 tests, OK. The database tests ran against the `aoo_test` database in Podman.
- Full v1 suite (all non-v2 modules), rerun because the dependencies changed: 171 tests, OK.
- Frontend: `npm --prefix frontend run build` produced `dist/index.html` and `dist/v2/index.html`; prettier is clean on the v2 files.
- Database: `uv run --locked alembic upgrade head` applied revision 0001 on the dev database.
- Live server checks on `127.0.0.1:8770`:
  - Moderate profile: awaiting approval after the Critic's APPROVE.
  - Approve, then approve again: the same book is returned, and Postgres holds 1 book for the run.
  - Wrong Host header: 403.
  - `/v2/`: 200.
  - Aggressive profile: completed with cash $10,000.00 and holdings totalling $90,000.00 on $100,000 of capital.

**Notes (non-blocking under the AGENTS.md review bar).**
- Fixture volatility shows 0: with 2 returns for 3 companies the covariance matrix is singular, so a zero-variance mix exists. Real price history in Phase 2 fixes this.
- The 16 KB body limit checks only the Content-Length header, so chunked requests are not capped. This is acceptable for a server bound to localhost.
- Approval is serialised per process; the database uniqueness rules protect books across processes.
- After a research-only revision, the rationale does not receive the critic's feedback.
- An invalid profile returns 422, and `approved: false` ends the run as `not_approved`.
- The fixture research text is identical for every company.
- Starting the server runs LangGraph's checkpoint `setup()` on the dev database.

**Live Haiku runs (owner-authorised, 2026-12-08, `anthropic/claude-haiku-5-5` via LiteLLM, 5 or fewer calls each).**
- Run 1 failed with `invalid_research`: the model did not return the exact ticker for JNJ. A Haiku agent fixed the prompts and schema to require exact tickers, and added case and whitespace normalisation that still rejects other names (87 v2 tests OK).
- Run 2 (about 15 s) worked technically. Haiku correctly said the fixture evidence was "invented text for software testing" and declined to rate any company as researched successfully, so every company was excluded and the run ended with `no_candidates`. This is safe behaviour: the model refuses to recommend on fake evidence.
- A full live run therefore needs real data (Phase 2). The provider is switched back to `fixture`.

**Pending.**
- The owner's browser check of `/v2/`.
- An optional live run with `provider = "litellm"` and `anthropic/claude-haiku-5-5`, which needs owner authorisation.
- Folding the v2 behaviour into platform chapters 02, 04, 05 and 06.
- A commit, on request.
