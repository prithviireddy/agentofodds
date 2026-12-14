# Agent of Odds visual reference

Owner-approved 2026-12-13 from a clickable mockup; the owner then asked for a true black dark theme. It replaces the earlier Apple-style reference, kept in [docs/history](../docs/history/2026-12-13/DESIGN-apple-reference.md). **Desktop only** (1200px and wider) until the owner asks for phone layouts.

## Idea

A trading workstation, not a set of cards. The page is one continuous surface split into regions by 1px rules. The memorable screen is the **research board**: one table that shows a whole run as it happens. Keep everything around it quiet.

## Tokens

| Token | Dark (default) | Light | Use |
| --- | --- | --- | --- |
| `--bg` | #000000 | #EDF1F6 | sidebar, inputs |
| `--panel` | #000000 | #FFFFFF | main surface |
| `--raise` | #1C1C1C | #E4EBF4 | selected or hovered row, active nav |
| `--line` | #2E2E2E | #D2DBE6 | rules, control borders |
| `--ink` | #F2F2F2 | #14233A | text |
| `--muted` | #A6A6A6 | #55677F | secondary text |
| `--up` / `--down` | #2BA89A / #EE6A55 | #0A7F78 / #C8402F | gains, losses, candles, Pass |
| `--act` | #F4B740 | #F4B740 | primary button, working agent, your purchase price |
| `--act-text` | #F4B740 | #8A5A00 | amber used as text |
| `--act-ink` | #1B1403 | #1B1403 | text on amber |
| `--link` | #86B8FF | #1F5FBF | links, focus ring, share bars |

- Up and down always carry an arrow, sign or word as well as colour.
- Type: Figtree 400/600/700 with tabular figures. Body 14px, small 12.5px, region headings 15px/700, page titles 22px, portfolio value 30px.
- Radius: 8px on controls only. Regions have none. No shadows, gradients, all-caps labels or monospace.
- Motion: newly filled board cells flash amber once; nothing else moves by itself. Honour reduced motion.

## Layout

Sidebar 196px (navigation, monthly AI spend at the bottom) and a main column with a 64px top bar: company search, market status, theme switch (sun icon in dark, moon icon in light) and **New research run**. Regions use 16px by 20px padding.

## Presentation

`/how-it-works` has its own look (FEAT-0013): a 1600 by 900 stage scaled as one piece, always dark, 20 company tiles that move between screens. Blue is the AI, white is Python, amber is you; Hold is dark grey there, not amber.

## Rules

- Every displayed figure comes from the API.
- Ratings: Buy is a teal circle, Hold an amber square, Avoid a red diamond, always with the word.
- Say what things are in plain words: "Expected yearly swing", not "annualised volatility".
- Empty screens say what to do next; errors say what happened and how to fix it.
