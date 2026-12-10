# ADR-0001: Three-agent design and v2 stack

Date: 2026-12-08

Status: accepted

Acceptance basis: owner direction in the 2026-12-08 session (three agents, native RAG, LiteLLM now / Anthropic later, Yahoo Finance, "college project, don't overengineer", "go ahead with Phase 0"); independent plan review by GPT-6 Astra (max) via codex, round 3/3 SHIP on plan v3 under the AGENTS.md review bar. Rounds 1–2 were NO-SHIP; their blockers are folded into the decision below.

Owning platform chapters: [02 Architecture](../platform/02-architecture.md), [03 Data and persistence](../platform/03-data-and-persistence.md), [04 Research and workflow](../platform/04-research-and-workflow.md), [07 Security and budget](../platform/07-security-and-budget.md). These still describe v1 and are updated as each phase ships.

Delivery FEAT: to be scoped per phase, starting with Phase 1 (walking skeleton).

## Context and decision drivers

Agent of Odds is a college major project (batch 91). The v1 demo (tag `v1-demo`, commit `3278e51`) proved the mechanics with a stdlib server, a sequential runner, SQLite/JSON, TF-IDF retrieval and scripted fixtures. The Phase-1 deck proposes FastAPI, LangGraph, PostgreSQL with a vector database, and seven agents. The owner wants to reach the deck's idea with the simplest design that works: three agents with well-defined skills and tools, and native retrieve-then-generate RAG instead of agentic RAG.

## Decision

**Agents.** Every deck role maps onto three agents. Each agent is one LLM role with a prompt, a fixed tool set and a JSON output schema. Skills are named prompt sections; tools are plain Python.

| Deck role | Home |
| --- | --- |
| Market research, fundamental, news, technical | Agent 1 Research Analyst, one call per company, four skills |
| Risk, portfolio manager | Agent 2 Portfolio & Risk Manager: the Python optimiser sets the weights; the LLM writes the rationale |
| Critic, report | Agent 3 Critic & Reporter: approve, revise once, or reject; Python renders the numbers |
| Agentic RAG | Plain retrieval step (not an agent) |
| Monitoring | Simple re-run plus drift check (last phase) |

A Python eligibility check sits between Agents 1 and 2. It is adapted from v1 `application/selection.py` and takes the list of enabled skills.

**Stack (Target).**
- Web and workflow: FastAPI on localhost, with v1's Host/Origin checks kept; a thin LangGraph graph whose nodes call plain Python services.
- Storage: one PostgreSQL with pgvector, run with rootless Podman (`podman-compose`; the owner chose Podman over Docker); Alembic migrations; exact vector search.
- Frontend: React/Vite, kept.
- Python: stays at 3.14.
- v1 code and data: kept at the tag. No v1 data is migrated.

**LLM access.**
- One small `generate_json` interface with three adapters:
  - LiteLLM: an OpenAI-compatible endpoint; set `LITELLM_BASE_URL` and `LITELLM_API_KEY` in `.env`.
  - Anthropic: the official SDK, once a key exists.
  - Fixture: recorded responses for tests.
- The interface has no temperature parameter. SDK retries are off.
- A separate `embed` interface uses `openai/text-embedding-3-small` (1536 dimensions) through LiteLLM. The index records the embedding model and refuses mismatched queries.

**Data.**
- SEC EDGAR provides filings (the RAG corpus) and company facts (fundamentals with filing dates).
- Yahoo Finance, through the unofficial `yfinance` library for educational use, provides prices, split/dividend history and current news. Every fetch is saved as a snapshot.

**Invariants kept.**
- Numbers come from Python, never from LLM text. The narrative contains no digits.
- Each run opens at most one paper book: `run_id` and `proposal_id` are both unique, and approval happens in one transaction.
- Provider SDKs are imported only in adapters.
- Secrets live only in `.env`.

## Alternatives and consequences

- **Seven separate agents**, as in the deck: more calls and handoffs, plus a merge step. The v1 fixture comparison showed no allocation benefit from splitting researchers (`evidence/m5_2_comparison.md`, fixture-only).
- **Keep the v1 runner and SQLite.** This is less work, but it doesn't match the deck and has no interrupt or graph tooling. The cost of choosing LangGraph is that interrupted nodes re-run from their start, so any node with side effects must be idempotent.
- **LangChain chat-model wrappers** instead of our own interface: these would leak SDK types into the agents and make the fixture adapter harder.
- **Consequences:** Podman becomes a prerequisite; the owner chose it over Docker on 2026-12-08. The dependency surface grows from NumPy alone to about a dozen packages; all of them installed and imported on Python 3.14 in the Phase 0 check. Usage goes through the owner's LiteLLM proxy; spend and limits are not visible to us, so live calls stay explicit and opt-in.

## Compatibility and verification

v2 uses new, separate storage. v1 stays runnable from `v1-demo`, and there was no v1 runtime data on this machine to back up. Each phase is verified with offline tests based on fixtures or recorded data, plus explicit live checks.

The round-3 review notes are carried into the phase FEATs:

1. Yahoo's historical `Close` is split-adjusted. Paper fills need as-traded prices obtained by reversing the adjustment; otherwise the fill must be refused.
2. Tool results (SEC facts, technicals, news) get citation IDs, and those IDs go on the analyst's and the critic's evidence allowlists.
3. The LiteLLM proxy may retry or fall back upstream. One client request is not necessarily one provider attempt, so record upstream attempts as unknown.
4. Phases 1 and 4 add three smoke checks: a database created by migrations, one exact save-and-reload of the ledger, and v1's Host/Origin assertions run against FastAPI.

## Phase 0 evidence (2026-12-08)

- Tag `v1-demo` created locally at `3278e51` and not pushed.
- Dependency check on Python 3.14.4 in a throwaway project passed. All packages imported and a minimal LangGraph graph ran: FastAPI 0.165.2, uvicorn 0.56.0, LangGraph 1.2.25, langgraph-checkpoint-postgres 3.2.1, psycopg 3.3.10, pgvector 0.5.1, anthropic 2.18.0, openai 3.66.0, yfinance 1.8.0, Alembic 1.20.1, SQLAlchemy 2.1.10, NumPy 2.5.5.
- LiteLLM endpoint: the model list returned 341 models, of which the only embedding models are OpenAI's. Two test calls succeeded, both authorised by the owner:
  - `openai/text-embedding-3-small`: 1536 dimensions, 9 tokens.
  - `anthropic/claude-haiku-5-5`: replied "OK", 22 tokens.
- Containers: Docker Desktop is not set up in WSL, so the owner chose Podman. Podman 5.7.0 (rootless) and podman-compose are installed. A throwaway `docker.io/pgvector/pgvector:pg17` container ran PostgreSQL 17.12 with pgvector 1.0.0, a vector distance query worked, and host psycopg plus pgvector found the nearest neighbour through the published port. The container was then removed.
- Ports: 5432 and 55432 belong to another project's containers on this machine, so Agent of Odds uses 127.0.0.1:55440.

## Roadmap addendum (2026-12-08)

The owner's decisions after Phase 1 refine the scope above.

**Companies.** Ten, one per major sector:

| Ticker | Company | Sector |
| --- | --- | --- |
| MSFT | Microsoft | Technology |
| GOOGL | Alphabet | Communication services |
| AMZN | Amazon | Consumer discretionary |
| WMT | Walmart | Consumer staples |
| JPM | JPMorgan Chase | Financials |
| JNJ | Johnson & Johnson | Healthcare |
| XOM | Exxon Mobil | Energy |
| CAT | Caterpillar | Industrials |
| NEE | NextEra Energy | Utilities |
| LIN | Linde | Materials |

Stock splits (WMT in February 2024, GOOGL and AMZN in 2022) must be avoided by the choice of price window, or handled explicitly as the Yahoo note above requires.

**Phases** (updated later on 2026-12-08, when the owner added Google login as Phase 3).
1. Phase 2: real data and search (RAG).
2. Phase 3: Google OAuth login.
3. Phase 4: research skills, the full Critic and the on-screen report. This merges the earlier research and Critic/report phases.
4. Phase 5: portfolio and risk.
5. Phase 6: final UI pass.
6. Phase 7: monitoring with charts.

**Companies expanded to 20 (2026-12-10).** The owner added 10 more, so all 11 sectors are covered: AAPL (Apple), META (Meta Platforms), HD (Home Depot), PG (Procter & Gamble), V (Visa), LLY (Eli Lilly), CVX (Chevron), UNP (Union Pacific), DUK (Duke Energy), PLD (Prologis, Real Estate). SPY is downloaded as a market benchmark only; it is never traded. A live run now makes 20 research calls.

**Other decisions.**
- **UI polish after every phase.** Each phase ends with a small UI pass so the demo always looks presentable.
- **Google OAuth login is Phase 3.** The owner first deferred login, then added it.
  - Sign-in with Google, a signed HttpOnly session cookie, and a local users table (Google ID, email, name).
  - Every run and paper book gets an owner. Every lookup and approval checks it, and another user's run returns "not found".
  - The OAuth consent screen stays in Google's Testing mode, so only listed test accounts can sign in.
  - New libraries: Authlib and itsdangerous.
  - Open item: Google's redirect rules may require `localhost` instead of `127.0.0.1`. Confirm this when creating the OAuth client.
  - Review bar: this is security-sensitive code, so it gets a stricter review than the rest.
- **Report on screen only.** No PDF export.
- **News source (2026-12-10).** Finnhub company news, with a free key, for both Phase 4 research (articles up to the cutoff) and Phase 7 monitoring (articles after the purchase date). Yahoo news is current-only and is not used. See [FEAT-0005](../feats/FEAT-0005-research-skills-critic-report.md).
- **Monitoring includes charts.** Value over time and comparison with an equal-weight baseline. A React charting library is added in Phase 7; candidate Recharts, with React 19 compatibility to be checked when it is added.
- Admin console, speech and live trading stay deferred.

## Documentation impact

On delivery, update platform chapters 02, 03, 04 and 07, and the [deferred list](../deferred/README.md), which still lists LangGraph, FastAPI, PostgreSQL and embeddings as deferred. Phase FEATs link back here.
