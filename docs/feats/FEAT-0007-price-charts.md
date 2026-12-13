# FEAT-0007: Price charts with near-live candles

Status: implemented (live-market check pending)

Authorization/scope basis: owner request 2026-12-13; approved 2026-12-13 with 1-minute fetching

Owning platform chapters: [03 data and persistence](../platform/03-data-and-persistence.md), [06 interface](../platform/06-interface.md)

Related ADR: [ADR-0001](../adrs/ADR-0001-v2-three-agent-stack.md)

## Problem and intended outcome

Company pages show figures but no price history. Each of the 20 companies gets a trading-style candle chart: time on the x-axis, price range on the y-axis, and range buttons 1D, 1W, 1M, 3M, 1Y and Max. While the US market is open, the newest candle updates about once a minute.

## Measured source limits (2026-12-13, yfinance 1.8.0, MSFT)

| Source | Result |
| --- | --- |
| Yahoo 1-minute bars | last 8 trading days only; 390 bars per day |
| Yahoo 5-minute bars | last 60 days only |
| Yahoo hourly bars | 2 years returned |
| Yahoo daily bars | back to 1986 (10,267 bars) |
| Yahoo 1-minute, all 20 companies | 0.5 seconds |
| Finnhub free quote | current price only, 60 calls per minute |
| Finnhub free candles | HTTP 403, not on the free plan |

The market was closed during this check, so Yahoo's delay behind the live market is not measured. yfinance is an unofficial client and can be throttled or break.

## Scope

1. **Storage.** Additive migration 0004: `price_bars(symbol, interval, ts, open, high, low, close, volume)`, primary key `(symbol, interval, ts)`, intervals `1m`, `5m`, `1d`. Writes are upserts, so refetching a bar corrects it and never duplicates it. Timestamps are UTC.
2. **Backfill.** 1-minute bars for 8 days, 5-minute bars for 60 days, and full daily history. Runs in the background at server start and after each close, or by hand with `python -m backend.app.v2.prices`.
3. **Poller.** One background task in the FastAPI server. Every 60 seconds, while the US market is open, it fetches recent 1-minute bars for all 20 companies. The interval is configurable as `price_poll_seconds`. On errors it backs off, and the chart keeps showing stored data.
4. **API.** `GET /api/v2/prices/{symbol}?range=1d|1w|1m|3m|1y|max` returns candles, the last bar's time, whether the market is open, and the range's change from Python. Unknown symbol 404, unknown range 422. Requires sign-in.
5. **Chart.** On a new Prices page (`#/prices`, works without a run, company chosen by symbol or name) and on each company page, using TradingView Lightweight Charts (new npm dependency, Apache 2.0, TradingView attribution must be shown). Times are in New York time. The browser asks our server every 60 seconds while the market is open and the tab is visible; it never calls Yahoo.

| Button | Candle size | Built from |
| --- | --- | --- |
| 1D | 5 minutes | 1m bars |
| 1W | 30 minutes | 1m bars |
| 1M | 1 hour | 5m bars |
| 3M | 1 day | 1d bars |
| 1Y | 1 day | 1d bars |
| Max | 1 month | 1d bars |

Candles are aggregated in Python: first open, highest high, lowest low, last close, summed volume. 1D means the latest trading session, so it is not empty at weekends. Intraday buckets start at the 09:30 New York open.

While the market is open, today's data in every range comes from 1-minute bars. After the close, the stored daily bar (which includes the closing auction) wins. Prices are split-adjusted and not dividend-adjusted. The 1D change is measured from the previous close; other ranges from the first candle's open.

## Scroll back through history (owner request 2026-12-13)

Scrolling or zooming out towards the left edge loads older candles of the same size and adds them without moving the view. The range buttons set the candle size and the starting view; they no longer limit what can be seen.

| Button | Candle | How far back |
| --- | --- | --- |
| 1D, 1W | 5 and 30 minutes | 60 days from Yahoo, then whatever we have stored since |
| 1M | 1 hour | about 2 years |
| 3M, 1Y | 1 day | the company's full history |
| Max | 1 month | already complete |

`GET /api/v2/prices/{symbol}/history?range=…&before=…` returns the page of candles before a given candle, whole sessions only, and says when there is nothing older. Hourly bars are a new stored interval (`1h`, migration 0006) with a 2-year backfill.

## Boundaries

- The charts are display only. Agents, optimiser, Critic and paper book keep using the frozen snapshot for the configured cutoff, so a run stays reproducible. The chart marks the research cutoff date so the two are not confused.
- Out of scope: intraday trading, indicators, websockets, companies outside the 20, portfolio value over time (Phase 7).

## Acceptance criteria

- Every range shows correctly ordered candles for all 20 companies; a hand-checked aggregate matches its source bars.
- Running the backfill twice leaves the same row count.
- Restarting the server after a gap of up to 8 days fills the missing minutes.
- With Yahoo failing, the chart still shows stored candles and the time of the last update.
- No scheduled Yahoo polling while the market is closed, apart from the startup and after-close refreshes. The browser may still read our own API every 5 minutes so the chart resumes at the open.
- Desktop and 390px screenshots have no sideways scroll or console errors.

## Verification route

Offline unit tests (aggregation, session and holiday handling, upsert, poller with a fake source), API tests, frontend build, Playwright screenshots, then one live check during US market hours.

## Closeout evidence

- Migration 0004 applied; backfill stored 383,604 bars for 20 companies in 30 seconds (1-minute 62,322, 5-minute 92,474, daily 228,808).
- Compared with Yahoo's own 5m, 30m, 1h, 1d and 1mo candles for all 20 companies (2026-12-13): 1D, 1W, 3M and 1Y, 36,640 prices, none off by more than 0.1%; 1M, 11,440 prices, one off (HD open, 0.74%); Max, 35,932 prices, 210 off by at most 0.55%, the worst from 4-decimal rounding of sub-cent 1970s prices.
- Playwright at 1366, 900 and 390px: no sideways scroll, no console errors, keyboard company search works. A simulated open market updated the chart, kept it through a failed refresh and recovered.
- Scroll-back: migration 0006 and 69,720 hourly bars. MSFT walked to the oldest candle in every range with ordered, unique candles; 55,776 hourly prices for four companies compared with Yahoo, none off by more than 0.5%. Dragging back on the real site works without errors.
- Pending: polling with the real market open (next session 2026-12-14, 20:00 IST).
