# FEAT-0013: Presentation redesign

Status: done (2026-12-14)

Authorization/scope basis: owner rejected the FEAT-0011 design on 2026-12-13 (overlapping text, overall look) and approved a clickable mockup the same day. Replaces the FEAT-0011 scenes; its facts, recorded data and rating rules stay.

## Design

- **Fixed stage.** Every screen is drawn on a 1600 by 900 stage that is scaled as one piece to fit the window, like a slide. Nothing reflows, so text cannot overlap at any window size. Full-colour areas bleed past the stage to the window edge.
- **One object.** The same 20 company tiles stay on screen and move: title grid, queue, sorted into ratings, resized into the portfolio, the Critic's gap, the approved holdings.
- **Colour says who does it.** Blue is the AI, white is Python, amber is you. Ratings: Buy teal, Hold dark grey, Avoid red, always with the word.
- One idea per screen, large type, few words.

## Screens

Main: 1 title, 2 problem, 3 AI/Python/You, 4 three agents, 5 system (clickable), 6 four areas, 7 rating rules, 8 the split, 9 Critic, 10 now you decide (live demo), 11 measured, 12 next, 13 questions.

From Questions: system architecture, try the rating rules, follow one company (research, rating, portfolio and risk, Critic, you decide), sources behind a claim, instructions given to the AI, comparison, how money is split. Replay of the recorded run opens from screen 10.

## Rules

1. All figures come from `data/exampleRun.json` or are computed from it. The equal-split comparison (9.7% yearly swing) was computed once from the stored prices with the app's own covariance, and is recorded in that file.
2. Right, Space, PageDown and Left, PageUp move; Home goes to the title; F is full screen; Esc leaves a detail, then the presentation. Details with steps use the same keys.
3. The address keeps the screen (`?scene=`). Works signed out, with no API or AI call.
4. `/how-it-works` shows the same deck inside the page with small left arrow, right arrow and play buttons. There is no separate reading version.
5. Programmatic focus must never scroll the stage sideways (clip the viewport, do not hide overflow).

## Closeout evidence

- Real site, Playwright: 13 main screens, every detail and step, and the replay at 1280x600, 1536x730 and 1920x1080. No visible text overlaps or leaves the window, no page errors, no external requests. The lead looked at every screen at 1536x730.
- Worker checks: 36 navigation checks, and real full screen (Esc steps back instead of ending the presentation).
- The split was recomputed from the stored prices with the app's own optimiser: zero difference from the recorded weights; equal split 9.7% yearly swing, Python's split 8.0%.
- Found in integration and fixed: the detail screens' stylesheet was not loaded, which the overlap check could not detect.
- Example company changed from Linde to Apple at the owner's request, from the same recorded run; its quotes were checked against the stored filing passage and headlines.
- Figtree is stored in the repository (SIL OFL), so the site needs no internet for its font.
- Typecheck and prettier pass. No backend change, so the backend suite was not rerun (749 OK earlier the same day).
