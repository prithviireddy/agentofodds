# FEAT-0012: Multiple independent portfolios

Status: done (2026-12-13)

Authorization/scope basis: owner request 2026-12-13, for demonstrating the full journey to the project guide

## Outcome

A user can keep several portfolios side by side, like watchlists. Each has its own name, research runs, approvals, paper holdings and value. A new one starts empty and guides the viewer from the first choice to a tracked portfolio.

## Rules

1. Migration 0007, additive: `portfolios(portfolio_id, user_id, name, created_at, archived_at)` and `runs.portfolio_id`. Existing runs move into one portfolio per user called "My portfolio".
2. Runs, approvals and the portfolio value belong to one portfolio. Another user's portfolio looks missing (404).
3. One run at a time per portfolio. Different portfolios can run at the same time.
4. Names are 1 to 40 characters and unique per user, at most 20 portfolios. Deleting hides the portfolio and keeps its records. The last one cannot be deleted, nor one with a run in progress.
5. Shared across portfolios: the 20 companies, prices, research data dates and the monthly AI budget.
6. An empty portfolio shows the journey in four steps: choose companies and risk, watch the agents, approve, track the value. The steps tick off as they happen. `/portfolios/new` creates one and opens it, for the panel demonstration.

Out of scope: different starting amounts, comparing portfolios side by side, sharing.

## Closeout evidence

- 749 backend tests OK, including migration 0007 and ownership between users.
- Migration 0007 ran on the real database after a backup: 12 signed-in runs moved into "My portfolio", its value unchanged at $99,483.07; 12 runs without an owner were left alone.
- Live check on the real site: new portfolio "Panel demo", 5 companies on Claude Haiku 5.5, approved and valued. 52 seconds, 11 AI calls, $0.0274 (estimate $0.017 to $0.030). Two answers were asked again after failing validation and the Critic sent the work back once, so calls can exceed the 7 planned; the run page now says so correctly.
