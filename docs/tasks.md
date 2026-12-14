# Delivery index — Agent of Odds

Updated: 2026-12-08. Status: TODO / IN PROGRESS / BLOCKED / DONE / DEFERRED. DONE requires linked evidence at the stated scope. [FEAT specifications](feats/README.md) own new material delivery acceptance; this file indexes current work and historical milestones.

## Current work

| ID | Task | Status | Acceptance and evidence |
| --- | --- | --- | --- |
| DOCS-001 | Move remaining root records into docs/ and remove redundant pointers | DONE | [FEAT-0001 follow-up](feats/FEAT-0001-documentation-foundation.md#october-26-follow-up-finish-root-document-migration): seven tests in checkout/extraction, 193 links, preserved history and verified current/legacy ZIPs |
| FEAT-0001 | Consolidate platform docs, contributor rules and portable demo documentation | DONE | [Specification and completed checks](feats/FEAT-0001-documentation-foundation.md): six packaging tests, checkout/extraction links, snapshot identities and verified ZIP |
| V2-P0 | v2 Phase 0: tag v1, dependency check, LiteLLM access, stack ADR | DONE | [ADR-0001](adrs/ADR-0001-v2-three-agent-stack.md): tag `v1-demo`, Python 3.14 dependency check and two LiteLLM test calls passed; Podman pgvector check passed |
| V2-P1 | v2 Phase 1: walking skeleton (three fixture companies, three simple agents, LangGraph, FastAPI, React) | IN PROGRESS | [FEAT-0002](feats/FEAT-0002-walking-skeleton.md): 82 v2 tests and 171 v1 tests OK, live server run verified. Pending: owner browser check, optional live Haiku run, platform-chapter fold-in |
| V2-P2 | v2 Phase 2: real data and search: SEC filings and Yahoo prices for the 10 companies, saved snapshots, passage search (RAG) | DONE (owner browser check pending) | [FEAT-0003](feats/FEAT-0003-real-data-and-search.md): all 10 companies ingested, live Haiku run completed with approval and book; [roadmap](adrs/ADR-0001-v2-three-agent-stack.md#roadmap-addendum-2026-12-08) |
| V2-P3 | v2 Phase 3: Google OAuth login: sign-in, session cookie, users table, per-user ownership of runs and books | DONE | [FEAT-0004](feats/FEAT-0004-google-login.md) implemented, Astra SHIP; owner's live Google sign-in pending |
| V2-P4 | v2 Phase 4: research skills, full Critic and on-screen report (old phases 3 and 5 merged) | DONE | [FEAT-0005](feats/FEAT-0005-research-skills-critic-report.md) implemented; live Haiku run OK; browser check pending |
| V2-P5 | v2 Phase 5: portfolio and risk: amount and horizon used, real risk numbers, too-strict profile handling | TODO | FEAT to be written |
| V2-P6 | v2 Phase 6: final UI pass (step-by-step flow, loading states, laptop and phone) | DONE (owner browser check pending) | Redesign to frontend/DESIGN.md and the Phase-1 deck: Overview, Research + company pages, Portfolio, Report, How it works with the architecture diagram; build + Playwright screenshots desktop/mobile, no console errors |
| V2-P6b | Latest data and company selection (configurable cutoff, pick companies by sector or individually) | DONE | [FEAT-0006](feats/FEAT-0006-latest-data-and-company-selection.md) |
| V2-P6c | Price charts, LLM usage and pre-run cost estimate | DONE (check with the market open pending) | [FEAT-0007](feats/FEAT-0007-price-charts.md), [FEAT-0008](feats/FEAT-0008-llm-usage.md) |
| V2-P6d | Trading dashboard, live runs, rule-based ratings, TypeScript | DONE | [FEAT-0009](feats/FEAT-0009-dashboard-and-live-runs.md), [FEAT-0010](feats/FEAT-0010-ratings.md) |
| V2-P6f | Presentation inside the website, and multiple independent portfolios | DONE | [FEAT-0011](feats/FEAT-0011-interactive-how-it-works.md), [FEAT-0012](feats/FEAT-0012-multiple-portfolios.md) |
| V2-P6g | Presentation redesign | DONE | [FEAT-0013](feats/FEAT-0013-presentation-redesign.md) |
| V2-P6h | Daily backup of the laptop database to Neon | DONE | [Change log, 2026-12-14](changes.md) |
| V2-P6e | Ratings influence weights (Hold at most 10%, Buy at least 3%) | PROPOSED | Critic finding 2026-12-13: Buy-rated AMZN, PG and LLY received no weight; owner decision pending |
| V2-P7 | v2 Phase 7: monitoring with charts: revalue on later dates, value-over-time and baseline charts, rebalancing suggestions; adds a charting library | TODO | FEAT to be written |
| OPS-001 | Presentation-machine rehearsal | DEFERRED | Follow [local demo](runbooks/local-demo.md) and [walkthrough](../demo/walkthrough.md); record machine/setup, both profiles, approval/replay/recovery and actual presentation duration/limits |

The user authorized Git commit/push delivery of FEAT-0001 on October 26; its implementation status remains DONE. Commit `964c87c` was pushed to `origin/main` after the user unlocked the personal SSH key; the authentication blocker is resolved. The user subsequently authorized Git delivery of the completed DOCS-001 follow-up as well. On 2026-12-08 the owner set v1 aside (tag `v1-demo`) and selected the v2 rebuild in [ADR-0001](adrs/ADR-0001-v2-three-agent-stack.md); OPS-001 is deferred with v1. Independent financial/model-quality evaluation requires a separately agreed dataset/inference scope. The historical formatter failure remains recorded, with no frontend repair included in this documentation task.

## Completed foundation

| IDs | Delivered scope | Status and evidence |
| --- | --- | --- |
| D0, M0.1, M0.2, F0.1 | Portable context, uv/bootstrap, configurable development universe and fixture adapter | DONE; [original task records](history/2026-10-24/tasks.md) |
| M0.3–M0.5 | Narrow data/document/model access proofs | DONE at recorded proof scope; [historical details](history/2026-10-24/requirements.md) |
| M1.1–M1.3 | Policy/input contracts, minimum variance and basic hold-period comparison | DONE; [task evidence](history/2026-10-24/tasks.md) |
| M2.1–M2.2 | Lexical index and one manually checked fundamental report | DONE at two-source MSFT scope; [task evidence](history/2026-10-24/tasks.md) |
| M3.1–M3.3 | Specialists, deterministic eligibility, bounded workflow and review | DONE at fixture scope; [task evidence](history/2026-10-24/tasks.md) |
| M4.1–M4.3 | React UI, explicit paper approval, exact ledger and manual replay | DONE at local synthetic scope; [task evidence](history/2026-10-24/tasks.md) |
| M5.1 | Twenty-company fixture coverage/scaling | DONE; [audit](../evidence/m5_1_fixture_audit.json) |
| M5.2 | Controlled comparison and archive replay | DONE; [report](../evidence/m5_2_comparison.md) and [archive](../evidence/m5_2_comparison.json) |
| M5.3 | Reproducible demonstration; October 1 current-interface refresh | DONE; [original](../evidence/m5_3_verification.json) and [refresh](../evidence/m5_3_refresh_verification.json) evidence |
| UI.1 | React redesign and responsive audit | DONE; checkout-only record `evidence/frontend_redesign_audit.md` |
| Git backup | October 17 initial private GitHub upload | DONE; [historical change record](history/2026-10-24/changes.md); no automatic synchronization |

Milestone completion does not establish investment merit, broad live coverage or current provider entitlement. Current capabilities and limits are integrated in [platform/](platform/README.md); proposals live in [deferred](deferred/README.md).
