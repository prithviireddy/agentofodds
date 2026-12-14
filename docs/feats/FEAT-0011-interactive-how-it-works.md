# FEAT-0011: "How it works" as the project presentation

Status: done (2026-12-13); screens replaced by [FEAT-0013](FEAT-0013-presentation-redesign.md)

Authorization/scope basis: owner approved the structure 2026-12-13. It replaces a slide deck for a 15 to 20 minute panel demonstration.

## Rules

- One page, two ways to use it: **reading** (normal page with a contents list) and **presenting** (full screen, one scene at a time). Both show the same scenes.
- Public: works signed out, with no API call, no AI call and no external request apart from the font. Only the live demo scene needs sign-in and the server.
- All values come from `frontend/src/v2/data/exampleRun.json`, recorded from the real 20-company run of 2026-12-13 on Claude Sonnet 5.5. Nothing is invented. The source is stated once per part.
- Anything not built is marked **Planned**.
- One idea per scene. On screen: a short heading, at most about 40 words of prose, and one visual that does the explaining. Detail sits behind a click.
- Text must be readable from the back of a room: presenting mode body text at least 20px, headings at least 40px, at 1366x768 and 1920x1080.

## Presenting controls

Start presentation (uses the browser's full screen when allowed), Right/Space/PageDown and Left/PageUp, Home/End, number keys 1 to 7 for parts, Esc to leave. A thin progress line by part, scene number, and an optional elapsed timer (T). The address keeps the scene (`/how-it-works?scene=…`) so a reload or Back returns to it. Scenes with inner steps advance through them before moving on. Keys do nothing while typing in a field.

## Scenes (target time)

**Part 1: The problem (2 min)**
1. *Agent of Odds. Multi-agent financial research and portfolio management.* Team, guide, department, college, batch 91.
2. *One stock, too much to read.* Visual: the material behind one decision (an annual report, news, prices, financial figures) gathering around one company. Points, one at a time: information is scattered; there is too much of it; many AI tools do not show their evidence; most systems solve only one task.
3. *What existing systems miss.* The Phase-1 comparison, reduced to five rows (document research with sources, dedicated risk step, investor preferences, explainable recommendations, research to portfolio in one flow) for FinAgent, HARLF, MAMA and ours. Caption: "From our Phase-1 literature review."

**Part 2: The big picture (2 min)**
4. *Three agents, one decision.* Research Analyst, Portfolio & Risk Manager, Critic & Reporter, each with one sentence. A small note: Phase 1 proposed seven agents; their work is grouped into three with clear tools.
5. *The system.* Clickable architecture: browser (React, TypeScript), server (FastAPI), workflow (LangGraph), the three agents, Claude, PostgreSQL with pgvector, and the sources (SEC, Finnhub, Yahoo). Selecting a box shows what it does, why it was chosen, and lights up its connections. Two playable paths: "Start a run" and "Prices every minute".

**Part 3: Follow one company (4 to 5 min).** One scene with eight steps and a fixed layout: the path on top, "Goes in / What happens / Comes out" below, and a badge for who does it. A token with the ticker moves along the path. The viewer can switch between Linde (Buy), Microsoft (Hold) and Exxon Mobil (Avoid).
6. Steps: 1 You choose (You) → 2 Collect the data (Data) → 3 Find the evidence (Search) → 4 Judge four areas (AI) → 5 Apply the rating rules (Python) → 6 Filter and size (Python) → 7 Check the work (AI and Python) → 8 You decide (You). Exxon Mobil stops at step 6 and the path behind it fades, with the reason. The Critic's "send back once" loop is drawn at step 7.

**Part 4: Inside each agent (3 min)**
7. *Research Analyst.* Receives / Instructions / Returns, with the real instructions text expandable and the real answer for the chosen company.
8. *Portfolio & Risk Manager.* Python finds the lowest-risk split inside the limits; the AI only explains it. Visual: the 13 holdings and cash as bars, with the moderate limits (at most 40% in one company, 10 to 20% cash).
9. *Critic & Reporter.* The six checks with their real results, including the real concern it raised: Buy-rated companies received no money.

**Part 5: Why you can trust it (2 to 3 min)**
10. *Try the rating rules.* Four switches (positive, mixed, negative) and a serious-risk switch; the rating and its reason update at once. Presets load the three companies.
11. *Every claim has a source.* A real finding; selecting it shows the filing passage, headline or figures it came from.
12. *What the AI is not allowed to do.* Set weights, calculate figures, choose the final rating, use data after the research date, buy without approval. Each with who does it instead.

**Part 6: Live demo (4 min)**
13. *Start from zero.* Steps to show, and **Open a new portfolio** (`/portfolios/new`). Second button: **Replay the recorded run**, which fills the real research board from `calls` timing at 1x, 2x or 4x, clearly labelled "Recorded 13 Dec 2026". It is the fallback if the network or AI fails.

**Part 7: Results and future work (2 min)**
14. *What we measured.* 20 companies in 54 seconds; 24 AI calls; $1.26 on Sonnet 5.5; 19 of 20 ratings the same when repeated; 453,324 price candles and 3,596 filing passages stored; 749 automated tests.
15. *What is built, and what is next.* Built against Phase 1, then Planned: investment amount and time frame, value over time, rebalancing, ratings influencing weights. Limits stated plainly: practice money only, 20 US companies, research dates set by hand, free price data.
16. *Questions.* Links back to each part.

The component table from the earlier page moves behind "All components" in scene 5.

## Closeout evidence

- All 16 scenes (26 steps) were walked through on the running site with the arrow keys only: no page errors, no failed requests.
- A layout checker ran on every scene and step at 1366x768 and 1920x1080, dark and light, with a minimum text size of 18px. The lead looked at the main screens; not every light-theme picture was viewed by a person.
- The rating tester gives the same answer as `backend/app/agents/rating.py` for all 512 combinations.
- Facts corrected during review: the report is assembled by Python, not the AI; the AI runs five checks and Python the sixth; Python has the last word on growth, price trend and market.
- Scene content comes from one recorded run (13 Dec 2026, Claude Sonnet 5.5), labelled as recorded. The blocks in "Find the evidence" are an illustration; only the count of retrieved passages is real.
