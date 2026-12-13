# FEAT-0010: Ratings that follow the evidence

Status: implemented

Authorization/scope basis: owner approved the definitions 2026-12-13 ("fix the ratings")

Owning platform chapter: [04](../platform/04-research-and-workflow.md)

## Problem

The analyst was asked for BUY, HOLD or AVOID without being told what they mean, so almost every company was HOLD with medium confidence, on Haiku and on Sonnet.

## Rules

1. The model judges each area (fundamentals, news, technicals, market_context) as `positive`, `mixed`, `negative` or `no_data`, with one sentence of reasoning, using written criteria. It also reports a `serious_risk` (text with citations) or null, and what would change the view.
   Python fixes the fundamentals judgement from revenue and net income growth and a net loss (a loss or both values falling is negative; growth without a loss is positive or mixed, as the model says; growth that cannot be shown is never positive), and technicals and market_context from their tool numbers.
2. Python derives the stance:
   - **AVOID:** fundamentals negative, or a serious risk reported.
   - **BUY:** fundamentals positive, at least 3 areas positive, and no serious risk.
   - **HOLD:** everything else.
3. Python derives confidence: **high** when all four areas have data and at least 3 share the same judgement; **low** when two or more areas have no data; otherwise **medium**.
4. Older cards without these fields still display.

The rating does not change portfolio weights, except that AVOID companies are excluded, as before.

## Verification route

Offline rule tests. Then announced live analyst runs over all 20 companies, repeated, to check that ratings agree between runs and match the evidence. No target mix of ratings is set.

## Closeout evidence

- Sonnet 5.5, all 20 companies rated twice on 2026-12-13 (40 calls, $1.42): 19 of 20 stances agreed; AMZN moved between HOLD and BUY on mixed news.
- The first round showed the model calling XOM and CVX fundamentals mixed although revenue and profit both fell, so that check moved into Python. Final run: 6 BUY, 12 HOLD, 2 AVOID.
- Not yet checked on Haiku 5.5, the current model.
