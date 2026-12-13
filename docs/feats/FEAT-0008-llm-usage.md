# FEAT-0008: LLM usage page

Status: implemented

Authorization/scope basis: owner request 2026-12-13; approved 2026-12-13 (live Anthropic calls are announced to the owner before they run)

Owning platform chapters: [03 data and persistence](../platform/03-data-and-persistence.md), [07 security and budget](../platform/07-security-and-budget.md)

## Problem and intended outcome

The Anthropic key has $200 of credit that renews every month, and nothing stores what each model call used. Every paid model call by the app, whatever the provider or model, is recorded as soon as it finishes and shown on a Usage page.

## Current gaps

- Adapters return input and output token counts, but agents discard them.
- When a reply is not valid JSON the adapter asks again, and only the second reply's tokens are returned. The first was billed too.
- Embedding calls only print a token total.

## Scope

1. **Storage.** Additive migration 0005, `llm_calls`: time, provider, model, purpose (analyst, rationale, critic, embedding, other), run ID and company when known, input, output, cache-read and cache-write tokens, estimated cost in USD (NULL when unknown), status, duration. No prompts, replies or keys.
2. **Recording.** Done inside the provider adapters, once per billed request, including invalid replies, refusals and cut-off replies. Requests the provider refused (rate limit, sign-in, billing) are stored with zero tokens and zero cost. A timeout or lost connection is stored as `uncertain` with unknown cost, because the provider may still have charged for it. A fallback from Anthropic to LiteLLM creates a row for each. A recording failure is logged and never fails a run.
3. **Cost.** Calculated in Python with Decimal from `config/llm_prices.toml`, a dated price table per model, and stored with the call so later price changes do not rewrite history. An unknown model shows its tokens and "cost unknown", never $0. Costs are estimates; the Anthropic Console has the billed amount.
4. **API.** `GET /api/v2/usage?range=today|7d|30d|all`, sign-in required: totals, by day, by model, by purpose, by run, and recent calls. Days are India time. Every total carries the number of calls whose cost is unknown.
5. **Page.** `#/usage`: spend and the amount left this month of the configured credit (`anthropic_budget_usd = 200`, renewing on `anthropic_budget_reset_day = 1`, Anthropic calls only), tokens, calls, a daily chart, the breakdowns and recent calls. It refreshes during a run.

6. **Estimate before a run.** `GET /api/v2/estimate?companies=N` (sign-in required) returns the expected cost, an upper figure and the number of calls. The run panel shows it beside the Run button and updates it as companies are picked. After the run, the Overview shows the actual recorded cost next to it. An unavailable estimate is shown as such and does not block the run.

   Expected = one analyst call per company, one rationale and one Critic call. Upper = that plus one Critic revision (one analyst, one rationale, one Critic call) and 15%. Token sizes come from recorded runs of the same model when there are any, otherwise from defaults. Rationale and Critic sizes grow with the number of companies. Cost uses the same price table, including Haiku's higher rate above 100,000 input tokens.

   Prompt sizes measured offline on 2026-12-13 (characters): analyst about 28,000 per company; rationale 4,280 / 8,849 / 16,075 / 25,044 and Critic 61,557 / 146,754 / 276,665 / 552,208 for 2 / 5 / 10 / 20 companies, with short fixture replies.

Out of scope: blocking runs when the budget is used up, importing billing from the Anthropic Console, and Claude Code usage, which does not use this key.

## Known limits

Tracking starts when this ships. Earlier usage of the key, such as the 2026-12-11 connection test (87 input, 9 output tokens), and use of the key outside this app are not included.

## Verification route

Offline tests with fake clients for every recording case, cost checked by hand, API tests and screenshots with sample data. One small live call to compare with the Anthropic Console announced to the owner first.

## Closeout evidence

- Migration 0005 applied. 575 backend tests OK (2026-12-13); frontend build passes. The website model is now `claude-sonnet-5-5`, with LiteLLM's `anthropic/claude-sonnet-5-5` as the fallback.
- Live run on MSFT and XOM, moderate (run-0524e39e108244278bf917313353f0e1): 23 seconds, 4 calls, all recorded with run and company, 52,104 input and 2,993 output tokens, $0.134138. The estimate shown beforehand was $0.1474, up to $0.2907. Estimates now use this run's sizes.
- Not yet compared with the Anthropic Console.
