import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import type {
  CandlestickData,
  HistogramData,
  IChartApi,
  IPriceLine,
  ISeriesApi,
  ISeriesMarkersPluginApi,
  SeriesMarker,
  Time,
  TickMarkType,
  UTCTimestamp,
} from "lightweight-charts";
import { ApiError, getPriceHistory, getPrices } from "../api";
import {
  ARROW,
  dateLabel,
  direction,
  money,
  readable,
  signedMoney,
  signedPercent,
} from "../format";
import { Button, Notice, type Theme } from "../ui";
import type {
  Candle,
  ChartHistoryResponse,
  ChartRange,
  ChartResponse,
} from "../types";
import "../styles/chart.css";

/** The lightweight-charts module, loaded on demand. */
type ChartLib = typeof import("lightweight-charts");
type TimeScale = ReturnType<IChartApi["timeScale"]>;

export interface PriceChartProps {
  symbol: string;
  name?: string | null;
  theme: Theme;
  cutoffDay?: string | null;
  researchDay?: string | null;
  boughtAt?: string | number | null;
  defaultRange?: ChartRange;
  onSignedOut?: () => void;
}

/** Palette read from the CSS tokens: canvas cannot read var(), so the colours are resolved here. */
interface Palette {
  up: string;
  down: string;
  muted: string;
  line: string;
  act: string;
  link: string;
  font: string;
}

/** The open, high, low and close of one candle. */
interface ChartBar {
  open: number;
  high: number;
  low: number;
  close: number;
}

/** True for an OHLC candle value from the chart library (a line or histogram value has no open price). */
function isChartBar(value: unknown): value is ChartBar {
  if (typeof value !== "object" || value === null) return false;
  if (!(
    "open" in value &&
    "high" in value &&
    "low" in value &&
    "close" in value
  ))
    return false;
  return (
    typeof value.open === "number" &&
    typeof value.high === "number" &&
    typeof value.low === "number" &&
    typeof value.close === "number"
  );
}

/** The candle under the crosshair (or the latest candle), for the legend. */
interface Hover {
  time: Time;
  bar: ChartBar;
}

/** What the chart last loaded for one symbol and range. A view for another key is ignored. */
type ChartView =
  | { key: string; status: "ready"; data: ChartResponse; notice: string }
  | {
      key: string;
      status: "error";
      code: string | null;
      message: string | undefined;
      notice?: string;
    }
  | { key: string; status: "empty"; notice?: string };

/** State of loading older candles for one symbol and range (shown only for that key). */
interface OlderState {
  key: string;
  loading: boolean;
  failed: boolean;
  /** True once the API says there is nothing older. */
  atStart: boolean;
  oldest: Time | null;
}

interface ChartInstance {
  lib: ChartLib;
  chart: IChartApi;
  series: ISeriesApi<"Candlestick">;
  volume: ISeriesApi<"Histogram">;
  markers: ISeriesMarkersPluginApi<Time>;
}

/** Read-only chart state for the UI check build only (VITE_UI_CHECK=1). Absent from npm run build. */
interface PriceChartProbe {
  times: () => Array<number | string>;
  timeAtX: (x: number) => number | string | null;
  visibleRange: () => { from: number; to: number } | null;
  latestHidden: () => boolean;
}

declare global {
  interface Window {
    __priceChart?: PriceChartProbe;
  }
}

// The UI check build sets VITE_UI_CHECK=1. In a normal build this is undefined and the probe code is removed.
const UI_CHECK_ENV: unknown = import.meta.env.VITE_UI_CHECK;
const UI_CHECK_BUILD = UI_CHECK_ENV === "1";

/**
 * The API sends Unix seconds for intraday candles and "YYYY-MM-DD" for daily ones. lightweight-charts types Unix
 * seconds as a nominal UTCTimestamp, so the plain number is marked once here; the value itself is unchanged.
 */
function toTime(time: number | string): Time {
  return typeof time === "number" ? (time as UTCTimestamp) : time;
}

// Display only. Every number comes from the API; the browser only formats them. Times are New York time.
const NY = "America/New_York";
const POLL_FALLBACK_SECONDS = 60;
const CLOSED_CHECK_MS = 5 * 60 * 1000;
const NO_PRICES_RETRY_MS = 60 * 1000;
const MARKER_RANGES = new Set(["1m", "3m", "1y", "max"]);
const MARKER_TEXT = "Agents researched";
const NO_PRICES_TEXT = "Prices are still loading. Try again in a minute.";
const REFRESH_FAILED_TEXT =
  "Could not refresh prices. Showing the last update.";
/** Load the next older page when the left edge is closer than this many candles to the first loaded candle. */
const EDGE_BARS = 40;
/** The newest candle counts as in view when the right edge is within this many candles of it. */
const NEWEST_TOLERANCE = 0.5;
/** Arrow keys move this many candles; plus and minus zoom by this factor. */
const KEY_STEP_BARS = 5;
const ZOOM_FACTOR = 1.25;

export const RANGES: { id: ChartRange; label: string; name: string }[] = [
  { id: "1d", label: "1D", name: "1 day" },
  { id: "1w", label: "1W", name: "1 week" },
  { id: "1m", label: "1M", name: "1 month" },
  { id: "3m", label: "3M", name: "3 months" },
  { id: "1y", label: "1Y", name: "1 year" },
  { id: "max", label: "Max", name: "all history" },
];

// Candle sizes from the API, in words. Unknown sizes fall back to their raw text.
const CANDLE_WORDS: Record<string, string> = {
  "1m": "1-minute",
  "5m": "5-minute",
  "15m": "15-minute",
  "30m": "30-minute",
  "1h": "1-hour",
  "1d": "daily",
  "1wk": "weekly",
  "1mo": "monthly",
};

const SIGNED_PERCENT = new Intl.NumberFormat("en-US", {
  style: "percent",
  signDisplay: "exceptZero",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

function zonedFormats(timeZone: string) {
  return {
    year: new Intl.DateTimeFormat("en-GB", { timeZone, year: "numeric" }),
    monthYear: new Intl.DateTimeFormat("en-GB", {
      timeZone,
      month: "short",
      year: "numeric",
    }),
    day: new Intl.DateTimeFormat("en-GB", {
      timeZone,
      day: "numeric",
      month: "short",
    }),
    time: new Intl.DateTimeFormat("en-GB", {
      timeZone,
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    }),
    full: new Intl.DateTimeFormat("en-GB", {
      timeZone,
      day: "numeric",
      month: "short",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    }),
    fullDay: new Intl.DateTimeFormat("en-GB", {
      timeZone,
      day: "numeric",
      month: "short",
      year: "numeric",
    }),
    dayKey: new Intl.DateTimeFormat("en-CA", {
      timeZone,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    }),
  };
}
const NY_FMT = zonedFormats(NY);
const UTC_FMT = zonedFormats("UTC");

// Day strings (YYYY-MM-DD) are plain dates and use UTC so no zone shift is possible. Integer times are UTC
// seconds, shown in New York time.
const isDayTime = (time: Time): time is string => typeof time === "string";
const formatsFor = (time: Time) => (isDayTime(time) ? UTC_FMT : NY_FMT);
const dateOf = (time: Time): Date => {
  if (typeof time === "string") return new Date(`${time}T00:00:00Z`);
  if (typeof time === "number") return new Date(time * 1000);
  // A business day object (year, month, day) is never sent by this app; it is read as UTC midnight.
  return new Date(Date.UTC(time.year, time.month - 1, time.day));
};

/** Calendar day of a candle as YYYY-MM-DD (New York day for intraday times). */
function dayKey(time: Time): string {
  return isDayTime(time) ? time : NY_FMT.dayKey.format(dateOf(time));
}

/** Crosshair and legend time, e.g. "11 Dec 2026, 15:59". */
function timeLabel(time: Time): string {
  const formats = formatsFor(time);
  return isDayTime(time)
    ? formats.fullDay.format(dateOf(time))
    : formats.full.format(dateOf(time));
}

/** "18 Sep 2026" for the oldest-available line. */
function dayText(time: Time): string {
  return formatsFor(time).fullDay.format(dateOf(time));
}

/**
 * Tick labels stay short because the chart has no room for more. Month and year ticks carry the year, so far-back
 * scrolling reads correctly; day ticks show the date and time ticks show the clock time.
 */
function tickLabel(
  time: Time,
  tickType: TickMarkType,
  marks: ChartLib["TickMarkType"],
): string {
  const formats = formatsFor(time);
  const date = dateOf(time);
  if (tickType === marks.Year) return formats.year.format(date);
  if (tickType === marks.Month) return formats.monthYear.format(date);
  if (tickType === marks.DayOfMonth) return formats.day.format(date);
  return isDayTime(time) ? formats.day.format(date) : formats.time.format(date);
}

/** "Daily candles", "5-minute candles": capitalised, since it starts the sentence. */
function candleWords(candle: string | null | undefined): string {
  if (!candle) return "Candles";
  const text = `${CANDLE_WORDS[candle] ?? readable(candle)} candles`;
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function finite(value: unknown): boolean {
  return (
    value !== null && value !== undefined && Number.isFinite(Number(value))
  );
}

function changeWord(change: number | null | undefined): string {
  const value = Number(change);
  if (!Number.isFinite(value) || value === 0) return "Unchanged";
  return value > 0 ? "Up" : "Down";
}

function toBar(candle: Candle): CandlestickData<Time> {
  return {
    time: toTime(candle.time),
    open: candle.open,
    high: candle.high,
    low: candle.low,
    close: candle.close,
  };
}

/** Orders two candle times: numbers numerically, day strings by their text (YYYY-MM-DD sorts correctly). */
function compareTime(a: number | string, b: number | string): number {
  if (typeof a === "number" && typeof b === "number") return a - b;
  const x = String(a);
  const y = String(b);
  if (x === y) return 0;
  return x < y ? -1 : 1;
}

/**
 * Merges candles by time. A candle in `updates` replaces the one with the same time; the result is strictly
 * ascending with no duplicate times.
 */
function mergeCandles(base: Candle[], updates: Candle[]): Candle[] {
  const byTime = new Map<string, Candle>();
  for (const candle of base) byTime.set(String(candle.time), candle);
  for (const candle of updates) byTime.set(String(candle.time), candle);
  return [...byTime.values()].sort((a, b) => compareTime(a.time, b.time));
}

/** Position of a candle time in the list, or -1. */
function indexOfTime(candles: Candle[], time: number | string): number {
  return candles.findIndex((candle) => compareTime(candle.time, time) === 0);
}

/** The visible logical range as plain numbers, or null when nothing is shown. */
function visibleRange(scale: TimeScale): { from: number; to: number } | null {
  const range = scale.getVisibleLogicalRange();
  return range ? { from: Number(range.from), to: Number(range.to) } : null;
}

/** "#rrggbb" with an alpha as rgba(); other colour strings are returned unchanged. */
function withAlpha(color: string, alpha: number): string {
  const match = /^#([0-9a-f]{6})$/i.exec(color);
  if (!match) return color;
  const value = parseInt(match[1] ?? "", 16);
  const r = (value >> 16) & 255;
  const g = (value >> 8) & 255;
  const b = value & 255;
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}

/** Volume bars: the candle colour at reduced strength, so they sit under the candles. */
function volumeBars(
  candles: Candle[],
  palette: Palette,
): HistogramData<Time>[] {
  return candles.map((candle) => ({
    time: toTime(candle.time),
    value: Number(candle.volume) || 0,
    color: withAlpha(
      candle.close >= candle.open ? palette.up : palette.down,
      0.35,
    ),
  }));
}

/** Whether the research day falls between the first and last candle. */
function dayInside(candles: Candle[], day: string | null): boolean {
  const first = candles[0];
  const last = candles[candles.length - 1];
  if (!day || !first || !last) return false;
  return dayKey(toTime(first.time)) <= day && day <= dayKey(toTime(last.time));
}

/** Index of the last candle on or before the day, or -1. */
function dayIndex(candles: Candle[], day: string): number {
  let found = -1;
  candles.forEach((candle, index) => {
    if (dayKey(toTime(candle.time)) <= day) found = index;
  });
  return found;
}

/** Colours and fonts from the CSS design tokens, so the chart follows the theme. Canvas cannot read var(), so the values are resolved here. */
function readTokens(): Palette {
  const style = getComputedStyle(document.documentElement);
  const read = (name: string, fallback: string): string =>
    style.getPropertyValue(name).trim() || fallback;
  return {
    up: read("--up", "#2ba89a"),
    down: read("--down", "#ee6a55"),
    muted: read("--muted", "#a6a6a6"),
    line: read("--line", "#2e2e2e"),
    act: read("--act", "#f4b740"),
    link: read("--link", "#86b8ff"),
    font:
      getComputedStyle(document.body).fontFamily ||
      "Figtree, system-ui, sans-serif",
  };
}

/**
 * Candle chart for one company, with volume bars, an optional bought-at line and a research marker.
 * The chart is created once; each symbol and range loads its own data. Older candles load as the user scrolls
 * back, one page at a time.
 * Polling runs only while the market is open and the tab is visible (closed: a light check every 5 minutes).
 */
export default function PriceChart({
  symbol,
  name,
  theme,
  cutoffDay: cutoff = null,
  researchDay = null,
  boughtAt = null,
  defaultRange = "1m",
  onSignedOut,
}: PriceChartProps) {
  const [range, setRange] = useState<ChartRange>(
    RANGES.some((item) => item.id === defaultRange) ? defaultRange : "1m",
  );
  const [view, setView] = useState<ChartView | null>(null);
  const [hover, setHover] = useState<Hover | null>(null);
  const [ready, setReady] = useState(false);
  const [libFailed, setLibFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [palette, setPalette] = useState<Palette | null>(null);
  const [older, setOlder] = useState<OlderState | null>(null);
  const [latestHidden, setLatestHidden] = useState(false);
  // Bumped whenever the loaded candles change, so the research marker is recomputed from them.
  const [dataVersion, setDataVersion] = useState(0);
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<ChartInstance | null>(null);
  const priceLineRef = useRef<IPriceLine | null>(null);
  const candlesRef = useRef<Candle[]>([]);
  const paletteRef = useRef<Palette | null>(null);
  const signedOutRef = useRef(onSignedOut);
  // Set by the load effect for the current symbol and range; cleared when that effect is cleaned up.
  const rangeListenerRef = useRef<(() => void) | null>(null);
  const resetViewRef = useRef<(() => void) | null>(null);
  const retryOlderRef = useRef<(() => void) | null>(null);

  const cutoffDay = cutoff ? String(cutoff).slice(0, 10) : null;
  const researchDayKey = researchDay ? String(researchDay).slice(0, 10) : null;
  const key = `${symbol}|${range}`;
  // A view from another symbol or range is ignored, so the page never shows stale numbers.
  const current = view?.key === key ? view : null;
  const payload = current?.status === "ready" ? current.data : null;

  useEffect(() => {
    signedOutRef.current = onSignedOut;
  }, [onSignedOut]);

  // Create the chart once. lightweight-charts loads on demand so pages without a chart do not download it.
  // Nothing else subscribes to or creates objects on the chart: everything it owns is removed with it.
  useEffect(() => {
    let disposed = false;
    import("lightweight-charts")
      .then((lib: ChartLib) => {
        if (disposed || !containerRef.current) return;
        const tokens = readTokens();
        const chart = lib.createChart(containerRef.current, {
          autoSize: true,
          layout: {
            background: {
              type: lib.ColorType.Solid,
              color: "rgba(0, 0, 0, 0)",
            },
            textColor: tokens.muted,
            fontFamily: tokens.font,
            attributionLogo: true,
          },
          grid: {
            vertLines: { visible: false },
            horzLines: { color: tokens.line },
          },
          rightPriceScale: {
            borderVisible: false,
            scaleMargins: { top: 0.06, bottom: 0.3 },
          },
          timeScale: {
            borderVisible: false,
            timeVisible: true,
            secondsVisible: false,
            tickMarkFormatter: (time: Time, tickType: TickMarkType) =>
              tickLabel(time, tickType, lib.TickMarkType),
          },
          localization: {
            timeFormatter: timeLabel,
            priceFormatter: money,
          },
        });
        const series = chart.addSeries(lib.CandlestickSeries, {
          upColor: tokens.up,
          downColor: tokens.down,
          borderUpColor: tokens.up,
          borderDownColor: tokens.down,
          wickUpColor: tokens.up,
          wickDownColor: tokens.down,
          // Hidden until the market opens: the last 1-minute trade differs slightly from the official close.
          priceLineVisible: false,
          lastValueVisible: false,
        });
        // Volume sits on its own scale in the bottom strip of the chart, with no axis labels.
        const volume = chart.addSeries(lib.HistogramSeries, {
          priceScaleId: "volume",
          priceLineVisible: false,
          lastValueVisible: false,
        });
        chart.priceScale("volume").applyOptions({
          scaleMargins: { top: 0.8, bottom: 0 },
          borderVisible: false,
          visible: false,
        });
        const markers = lib.createSeriesMarkers(series, []);
        chart.subscribeCrosshairMove((param) => {
          const bar =
            param.time === undefined || !param.point
              ? undefined
              : param.seriesData.get(series);
          setHover(
            isChartBar(bar) && param.time !== undefined
              ? { time: param.time, bar }
              : null,
          );
        });
        // Scrolling or zooming: flag when the newest candle leaves the view, and let the load effect decide whether
        // the left edge needs the next page. Subscribed once here, so it is removed together with the chart.
        chart.timeScale().subscribeVisibleLogicalRangeChange(() => {
          const visible = visibleRange(chart.timeScale());
          const last = candlesRef.current.length - 1;
          setLatestHidden(
            visible !== null &&
              last >= 0 &&
              visible.to < last - NEWEST_TOLERANCE,
          );
          rangeListenerRef.current?.();
        });
        chartRef.current = { lib, chart, series, volume, markers };
        if (UI_CHECK_BUILD) {
          window.__priceChart = {
            times: () => candlesRef.current.map((candle) => candle.time),
            timeAtX: (x) => {
              const logical = chart.timeScale().coordinateToLogical(x);
              if (logical === null) return null;
              return (
                candlesRef.current[Math.round(Number(logical))]?.time ?? null
              );
            },
            visibleRange: () => visibleRange(chart.timeScale()),
            latestHidden: () => {
              const visible = visibleRange(chart.timeScale());
              const last = candlesRef.current.length - 1;
              return (
                visible !== null &&
                last >= 0 &&
                visible.to < last - NEWEST_TOLERANCE
              );
            },
          };
        }
        paletteRef.current = tokens;
        setPalette(tokens);
        setReady(true);
      })
      .catch(() => {
        if (!disposed) setLibFailed(true);
      });
    return () => {
      disposed = true;
      // Only the chart itself is removed here. Effects that ran earlier on this chart (the bought-at line) do not
      // touch it on unmount, so no call reaches a removed series.
      if (UI_CHECK_BUILD) delete window.__priceChart;
      chartRef.current?.chart.remove();
      chartRef.current = null;
      priceLineRef.current = null;
    };
  }, []);

  // Theme switch: the CSS variables change with data-theme, so read them again. The App sets the attribute in its
  // own effect, which runs after this one, so the read waits one frame.
  useEffect(() => {
    if (!ready) return undefined;
    const frame = requestAnimationFrame(() => setPalette(readTokens()));
    return () => cancelAnimationFrame(frame);
  }, [ready, theme]);

  // Apply the palette to the chart, the series and the bought-at line. Volume bars are rebuilt from the candles.
  useEffect(() => {
    const instance = chartRef.current;
    if (!ready || !instance || !palette) return;
    const { chart, series, volume } = instance;
    paletteRef.current = palette;
    chart.applyOptions({
      layout: { textColor: palette.muted, fontFamily: palette.font },
      grid: { horzLines: { color: palette.line } },
    });
    series.applyOptions({
      upColor: palette.up,
      downColor: palette.down,
      borderUpColor: palette.up,
      borderDownColor: palette.down,
      wickUpColor: palette.up,
      wickDownColor: palette.down,
    });
    if (candlesRef.current.length) {
      volume.setData(volumeBars(candlesRef.current, palette));
    }
    priceLineRef.current?.applyOptions({ color: palette.act });
  }, [ready, palette]);

  // Bought-at line: a dashed amber price line for held companies only. It replaces the previous line by an explicit
  // remove, not by a cleanup: on unmount the chart is removed (disposing its lines), so no removal may run then.
  useEffect(() => {
    const instance = chartRef.current;
    if (!ready || !instance) return;
    if (priceLineRef.current) {
      instance.series.removePriceLine(priceLineRef.current);
      priceLineRef.current = null;
    }
    const price = Number(boughtAt);
    if (
      boughtAt === null ||
      boughtAt === undefined ||
      !Number.isFinite(price)
    ) {
      return;
    }
    priceLineRef.current = instance.series.createPriceLine({
      price,
      color: palette?.act ?? "#f4b740",
      lineWidth: 1,
      lineStyle: instance.lib.LineStyle.Dashed,
      axisLabelVisible: true,
      title: `You bought at ${price.toFixed(2)}`,
    });
    // The palette is applied by its own effect; only the price matters here.
  }, [ready, boughtAt]);

  // Load and refresh the candles for the current symbol and range, and page in older candles as the user scrolls.
  useEffect(() => {
    const instance = chartRef.current;
    if (!ready || !instance) return undefined;
    const { chart, series, volume } = instance;
    const scale = chart.timeScale();
    let active = true;
    let inFlight = false;
    let olderInFlight = false;
    let olderFailed = false;
    let hasMore: boolean | null = null;
    let loadedOnce = false;
    let loaded: Candle[] = [];
    // The first candle of the range's own window: pressing the active range button returns to that view.
    let initialStart: number | string | null = null;
    let olderUi: Omit<OlderState, "key"> = {
      loading: false,
      failed: false,
      atStart: false,
      oldest: null,
    };
    let timer: number | undefined = undefined;
    let lastData: ChartResponse | null = null;

    setHover(null);
    setOlder(null);
    setLatestHidden(false);
    series.setData([]);
    volume.setData([]);
    candlesRef.current = [];
    setDataVersion((n) => n + 1);

    // Replaces everything on the chart with the given candles (ascending, unique), keeping the store in step.
    const showData = (next: Candle[]) => {
      loaded = next;
      candlesRef.current = next;
      series.setData(next.map(toBar));
      volume.setData(volumeBars(next, paletteRef.current ?? readTokens()));
      setDataVersion((n) => n + 1);
    };

    const pushOlder = () => setOlder({ key, ...olderUi });

    const fetchOlder = async () => {
      const first = loaded[0];
      if (
        !active ||
        olderInFlight ||
        olderFailed ||
        hasMore === false ||
        !first
      )
        return;
      olderInFlight = true;
      olderUi = { ...olderUi, loading: true, failed: false };
      pushOlder();
      let page: ChartHistoryResponse | null = null;
      let failure: unknown = null;
      try {
        page = await getPriceHistory(symbol, range, first.time);
      } catch (error) {
        failure = error;
      }
      olderInFlight = false;
      if (!active) return;

      if (page === null) {
        if (failure instanceof ApiError && failure.status === 401) {
          signedOutRef.current?.();
          return;
        }
        // Stop automatic paging until the user presses Try again; the chart stays usable.
        olderFailed = true;
        olderUi = { ...olderUi, loading: false, failed: true };
        pushOlder();
        return;
      }

      const end = page.has_more === false || page.candles.length === 0;
      hasMore = !end;
      olderUi = {
        loading: false,
        failed: false,
        atStart: end,
        oldest:
          page.oldest_available === null ? null : toTime(page.oldest_available),
      };
      if (page.candles.length) {
        const before = visibleRange(scale);
        const countBefore = loaded.length;
        showData(mergeCandles(page.candles, loaded));
        const added = loaded.length - countBefore;
        // Older candles go on the left; move the view by the same count so the picture does not jump.
        if (before && added > 0) {
          scale.setVisibleLogicalRange({
            from: before.from + added,
            to: before.to + added,
          });
        }
      }
      pushOlder();
      maybeLoadOlder();
    };

    // Asks for the next page when the left edge is near the first loaded candle. One request at a time.
    const maybeLoadOlder = () => {
      if (!active || olderInFlight || olderFailed || hasMore === false) return;
      if (loaded.length === 0) return;
      const visible = visibleRange(scale);
      if (visible === null || visible.from < EDGE_BARS) void fetchOlder();
    };
    rangeListenerRef.current = maybeLoadOlder;
    retryOlderRef.current = () => {
      if (!active) return;
      olderFailed = false;
      void fetchOlder();
    };
    resetViewRef.current = () => {
      if (!active || initialStart === null || loaded.length === 0) return;
      const start = indexOfTime(loaded, initialStart);
      scale.setVisibleLogicalRange({
        from: Math.max(start, 0),
        to: loaded.length - 1,
      });
    };

    const delayFor = (data: ChartResponse | null): number =>
      data?.market_open
        ? (data.poll_seconds || POLL_FALLBACK_SECONDS) * 1000
        : CLOSED_CHECK_MS;

    const schedule = (delay: number) => {
      clearTimeout(timer);
      timer = setTimeout(tick, delay);
    };

    const load = async () => {
      if (!active || inFlight) return;
      inFlight = true;
      let data: ChartResponse | null = null;
      let failure: unknown = null;
      try {
        data = await getPrices(symbol, range);
      } catch (error) {
        failure = error;
      }
      inFlight = false;
      if (!active) return;

      if (failure) {
        if (failure instanceof ApiError && failure.status === 401) {
          signedOutRef.current?.();
          return;
        }
        const code = failure instanceof ApiError ? failure.code : null;
        if (loadedOnce) {
          // Keep the chart the user is looking at and say the refresh failed.
          setView((prev) =>
            prev ? { ...prev, notice: REFRESH_FAILED_TEXT } : prev,
          );
        } else {
          series.setData([]);
          volume.setData([]);
          candlesRef.current = [];
          setView({
            key,
            status: "error",
            code,
            message: failure instanceof Error ? failure.message : undefined,
          });
        }
        schedule(
          code === "no_prices" ? NO_PRICES_RETRY_MS : delayFor(lastData),
        );
        return;
      }

      if (!Array.isArray(data?.candles) || data.candles.length === 0) {
        // A refresh that comes back empty keeps the history already on the chart.
        if (loadedOnce) {
          schedule(NO_PRICES_RETRY_MS);
          return;
        }
        series.setData([]);
        volume.setData([]);
        candlesRef.current = [];
        setView({ key, status: "empty" });
        schedule(NO_PRICES_RETRY_MS);
        return;
      }

      const candles = data.candles;
      if (!loadedOnce) {
        // First load of this symbol and range: show the range, fit it, then fetch the first older page in the background.
        showData(mergeCandles([], candles));
        initialStart = loaded[0]?.time ?? null;
        scale.fitContent();
        loadedOnce = true;
        lastData = data;
        setView({ key, status: "ready", data, notice: "" });
        schedule(delayFor(data));
        void fetchOlder();
        return;
      }

      // Refresh: merge the newest candles in, keeping every older page. Follow the newest candle only when the user
      // is already there; otherwise keep the view where it is.
      const visible = visibleRange(scale);
      const last = loaded.length - 1;
      const wasAtNewest =
        visible === null || visible.to >= last - NEWEST_TOLERANCE;
      const oldFirst = loaded[0]?.time ?? null;
      showData(mergeCandles(loaded, candles));
      if (wasAtNewest) {
        scale.scrollToRealTime();
      } else if (visible && oldFirst !== null) {
        const shift = Math.max(indexOfTime(loaded, oldFirst), 0);
        scale.setVisibleLogicalRange({
          from: visible.from + shift,
          to: visible.to + shift,
        });
      }
      lastData = data;
      setView({ key, status: "ready", data, notice: "" });
      schedule(delayFor(data));
    };

    // Only refresh while the tab is visible. A hidden tab stops the timer; becoming visible refetches.
    const tick = () => {
      if (document.visibilityState === "visible") load();
    };
    const onVisible = () => {
      if (document.visibilityState === "visible") {
        clearTimeout(timer);
        load();
      }
    };
    document.addEventListener("visibilitychange", onVisible);
    load();

    return () => {
      active = false;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisible);
      // Drop the handlers of this symbol and range; responses still in flight are ignored by `active`.
      rangeListenerRef.current = null;
      resetViewRef.current = null;
      retryOlderRef.current = null;
    };
  }, [ready, symbol, range, attempt]);

  // Last-price line and axis label: shown only while the market is open.
  const marketOpen = Boolean(payload?.market_open);
  useEffect(() => {
    const instance = chartRef.current;
    if (!ready || !instance) return;
    instance.series.applyOptions({
      priceLineVisible: marketOpen,
      lastValueVisible: marketOpen,
    });
  }, [ready, marketOpen]);

  // Research marker: on the candle of the research day (or the last candle before it), for 1M and longer only.
  // It is computed from every loaded candle, so an older page that holds the day gets the marker too.
  useEffect(() => {
    const instance = chartRef.current;
    if (!ready || !instance) return;
    const candles = candlesRef.current;
    let list: SeriesMarker<Time>[] = [];
    if (
      MARKER_RANGES.has(range) &&
      researchDayKey &&
      dayInside(candles, researchDayKey)
    ) {
      const index = dayIndex(candles, researchDayKey);
      const marked = index >= 0 ? candles[index] : undefined;
      if (marked) {
        list = [
          {
            time: toTime(marked.time),
            position: "aboveBar",
            shape: "arrowDown",
            color: palette?.link ?? "#86b8ff",
            text: MARKER_TEXT,
          },
        ];
      }
    }
    instance.markers.setMarkers(list);
  }, [ready, dataVersion, range, researchDayKey, palette]);

  const rangeName = RANGES.find((item) => item.id === range)?.name;
  const label = name ?? symbol;
  const changeShown = payload && finite(payload.change);
  const word = changeWord(payload?.change);
  const basis =
    payload?.change_basis === "previous close"
      ? "since previous close"
      : "over this range";
  const percentShown = payload && finite(payload.change_pct);

  const summaryLabel = payload
    ? `${label} (${symbol}), ${rangeName} range. Last price ${money(payload.last_price)}${
        changeShown
          ? `, ${word}, ${signedMoney(Number(payload.change))}${
              percentShown
                ? ` (${SIGNED_PERCENT.format(Number(payload.change_pct))})`
                : ""
            }, ${basis}`
          : ""
      }.`
    : `${label} (${symbol}), ${rangeName} range. No prices loaded.`;

  const last = payload?.candles?.[payload.candles.length - 1];
  // The crosshair candle while hovering; otherwise the latest candle.
  const legend: Hover | null = payload
    ? (hover ?? (last ? { time: toTime(last.time), bar: last } : null))
    : null;
  const legendBar = legend?.bar;

  const lastAt = payload?.last_bar_at ? new Date(payload.last_bar_at) : null;
  const lastAtValid = lastAt !== null && !Number.isNaN(lastAt.getTime());
  const cutoffShown =
    payload && cutoffDay && dayInside(payload.candles, cutoffDay);
  const stateIsEmpty = current?.status === "empty";
  const stateIsError = current?.status === "error";
  const errorCode = current?.status === "error" ? current.code : null;
  const noPricesCode = errorCode === "no_prices";

  const olderHere = older?.key === key ? older : null;
  const olderAtStart = olderHere?.atStart === true;
  const intradayWord =
    payload && CANDLE_WORDS[payload.candle]
      ? CANDLE_WORDS[payload.candle]
      : (payload?.candle ?? "");

  // Keyboard: arrows move the view, plus and minus zoom. Focus is on the chart canvas.
  const onChartKey = (event: KeyboardEvent<HTMLDivElement>) => {
    const instance = chartRef.current;
    if (!instance) return;
    const scale = instance.chart.timeScale();
    if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
      // scrollPosition() is the distance from the latest bar: going back in time lowers it.
      const shift = event.key === "ArrowLeft" ? -KEY_STEP_BARS : KEY_STEP_BARS;
      scale.scrollToPosition(scale.scrollPosition() + shift, false);
    } else if (event.key === "+" || event.key === "=" || event.key === "-") {
      const visible = visibleRange(scale);
      if (!visible) return;
      const factor = event.key === "-" ? ZOOM_FACTOR : 1 / ZOOM_FACTOR;
      const middle = (visible.from + visible.to) / 2;
      const half = ((visible.to - visible.from) / 2) * factor;
      scale.setVisibleLogicalRange({ from: middle - half, to: middle + half });
    } else {
      return;
    }
    event.preventDefault();
  };

  const goLatest = () => {
    chartRef.current?.chart.timeScale().scrollToRealTime();
  };

  return (
    <section className="chart-panel">
      <div className="chart-head">
        <div className="chart-titles">
          <h2 className="chart-title">
            {label} <span className="chart-symbol">{symbol}</span>
          </h2>
          {payload ? (
            <p className="chart-summary">
              <span className="chart-last">{money(payload.last_price)}</span>
              {changeShown ? (
                <span className={`chart-change is-${word.toLowerCase()}`}>
                  <span aria-hidden="true">
                    {ARROW[direction(payload.change)]}
                  </span>{" "}
                  <span>{money(Math.abs(Number(payload.change)))}</span>
                  {percentShown ? (
                    <span> ({signedPercent(payload.change_pct)})</span>
                  ) : null}
                </span>
              ) : null}
              {changeShown ? (
                <span className="chart-basis">{basis}</span>
              ) : null}
            </p>
          ) : null}
        </div>

        <div className="chart-ranges" role="group" aria-label="Chart range">
          {RANGES.map((item) => (
            <button
              key={item.id}
              type="button"
              className="chart-range-button"
              aria-pressed={item.id === range}
              onClick={() => {
                // The active range again returns to its starting view.
                if (item.id === range) resetViewRef.current?.();
                else setRange(item.id);
              }}
            >
              {item.label}
            </button>
          ))}
        </div>
      </div>

      <p className="chart-legend" aria-live="off">
        {legend && legendBar ? (
          <>
            <span className="chart-legend-time">
              {hover ? "" : "Latest candle, "}
              {timeLabel(legend.time)}
            </span>
            <span>Open {money(legendBar.open)}</span>
            <span>High {money(legendBar.high)}</span>
            <span>Low {money(legendBar.low)}</span>
            <span>Close {money(legendBar.close)}</span>
          </>
        ) : null}
      </p>

      {libFailed ? (
        <Notice tone="error">
          The chart could not be loaded. Reload the page to try again.
        </Notice>
      ) : null}
      {!current && !libFailed ? (
        <p className="chart-state" role="status">
          Loading prices…
        </p>
      ) : null}
      {stateIsError || stateIsEmpty ? (
        <div className="chart-state">
          <Notice tone={noPricesCode || stateIsEmpty ? "info" : "error"}>
            {noPricesCode || stateIsEmpty
              ? NO_PRICES_TEXT
              : current?.message || "Prices could not be loaded."}
          </Notice>
          <Button kind="secondary" onClick={() => setAttempt((n) => n + 1)}>
            Retry
          </Button>
        </div>
      ) : null}
      {current?.notice ? <Notice tone="info">{current.notice}</Notice> : null}
      {olderHere?.loading ? (
        <p className="chart-older" role="status">
          Loading older prices…
        </p>
      ) : null}
      {olderHere?.failed ? (
        <div className="chart-older">
          <Notice tone="error">
            Older prices could not be loaded. The chart still works.
          </Notice>
          <Button kind="secondary" onClick={() => retryOlderRef.current?.()}>
            Try again
          </Button>
        </div>
      ) : null}

      <div className="chart-frame">
        <div
          ref={containerRef}
          className="chart-canvas"
          role="img"
          tabIndex={0}
          aria-label={summaryLabel}
          onKeyDown={onChartKey}
        />
        {latestHidden && payload ? (
          <button type="button" className="chart-latest" onClick={goLatest}>
            Latest
          </button>
        ) : null}
      </div>

      {payload ? (
        <ul className="chart-meta">
          <li>
            Range low {money(payload.low)} to high {money(payload.high)}
          </li>
          <li>{candleWords(payload.candle)}</li>
          {lastAt && lastAtValid ? (
            <li>Last updated {NY_FMT.full.format(lastAt)} New York time</li>
          ) : null}
          <li>
            {payload.market_open
              ? "Market open, updates about every minute"
              : "Market closed"}
          </li>
          {olderAtStart && olderHere?.oldest ? (
            <li>Oldest available: {dayText(olderHere.oldest)}</li>
          ) : null}
          {olderAtStart && (range === "1d" || range === "1w") ? (
            <li>
              {intradayWord} prices go back about 60 days. 1M and 1Y reach
              further back.
            </li>
          ) : null}
        </ul>
      ) : null}

      {cutoffShown ? (
        <p className="chart-note">
          Agents research data up to {dateLabel(cutoffDay)}. This chart does not
          change their results.
        </p>
      ) : null}

      <p className="chart-credit">
        Charts by{" "}
        <a
          href="https://www.tradingview.com/"
          target="_blank"
          rel="noopener noreferrer"
        >
          TradingView
        </a>
      </p>
    </section>
  );
}
