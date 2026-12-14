// Pure layout for the company tiles: where each of the 20 tiles sits, how big it is and what it says, per main screen.
import type { BoardRow } from "../data";
import {
  FOCUS,
  focusShort,
  HOLDING_MIN,
  STANCE_WORD,
  holdings,
  unfunded,
} from "./facts";
import { MAIN_IDS } from "./ids";

export type Tone = "buy" | "hold" | "avoid" | "focus" | "amber" | "plain";

export interface TileSpec {
  symbol: string;
  x: number;
  y: number;
  w: number;
  h: number;
  shown: boolean;
  tone: Tone;
  /** 0 hides the label. */
  fontSize: number;
  /** Second line of the label, or null. */
  sub: string | null;
}

export interface Rect {
  x: number;
  y: number;
  w: number;
  h: number;
}

interface Place {
  x: number;
  y: number;
  w: number;
  h: number;
}

interface Look {
  shown: boolean;
  tone: Tone;
  fontSize: number;
  sub?: string | null;
}

const TREEMAP: Rect = { x: 80, y: 200, w: 832, h: 560 };

function toneOf(stance: string): Tone {
  if (stance === "BUY") return "buy";
  if (stance === "HOLD") return "hold";
  if (stance === "AVOID") return "avoid";
  return "plain";
}

function tile(row: BoardRow, place: Place, look: Look): TileSpec {
  return {
    symbol: row.symbol,
    x: place.x,
    y: place.y,
    w: place.w,
    h: place.h,
    shown: look.shown,
    tone: look.tone,
    fontSize: look.fontSize,
    sub: look.sub ?? null,
  };
}

/** Position of cell i in a grid of `cols` columns. */
export function gridCell(
  index: number,
  cols: number,
  x: number,
  y: number,
  w: number,
  h: number,
  gap: number,
): Place {
  return {
    x: x + (index % cols) * (w + gap),
    y: y + Math.floor(index / cols) * (h + gap),
    w,
    h,
  };
}

function worst(areas: number[], side: number): number {
  const sum = areas.reduce((total, area) => total + area, 0);
  if (sum <= 0) return Infinity;
  let result = 0;
  for (const area of areas) {
    const a = Math.max(
      (side * side * area) / (sum * sum),
      (sum * sum) / (side * side * area),
    );
    result = Math.max(result, a);
  }
  return result;
}

/** Lays one row of areas along the shorter side of the box and shrinks the box. */
function layRow(
  row: { key: string; area: number }[],
  box: Rect,
  out: Map<string, Rect>,
): void {
  const sum = row.reduce((total, cell) => total + cell.area, 0);
  let offset = 0;
  if (box.w >= box.h) {
    const thickness = sum / box.h;
    for (const cell of row) {
      const length = cell.area / thickness;
      out.set(cell.key, {
        x: box.x,
        y: box.y + offset,
        w: thickness,
        h: length,
      });
      offset += length;
    }
    box.x += thickness;
    box.w -= thickness;
  } else {
    const thickness = sum / box.w;
    for (const cell of row) {
      const length = cell.area / thickness;
      out.set(cell.key, {
        x: box.x + offset,
        y: box.y,
        w: length,
        h: thickness,
      });
      offset += length;
    }
    box.y += thickness;
    box.h -= thickness;
  }
}

/** Squarified treemap: values are scaled to fill the rectangle; returns each key's rectangle. */
export function squarify(
  items: { key: string; value: number }[],
  rect: Rect,
): Map<string, Rect> {
  const out = new Map<string, Rect>();
  const total = items.reduce((sum, item) => sum + item.value, 0);
  if (total <= 0) return out;
  const scale = (rect.w * rect.h) / total;
  const queue = items
    .map((item) => ({ key: item.key, area: item.value * scale }))
    .sort((a, b) => b.area - a.area);
  const box = { ...rect };
  let next = 0;
  while (next < queue.length) {
    const side = Math.min(box.w, box.h);
    const row: { key: string; area: number }[] = [];
    while (next < queue.length) {
      const cell = queue[next];
      if (!cell) break;
      const trial = [...row, cell].map((c) => c.area);
      if (
        row.length > 0 &&
        worst(trial, side) >
          worst(
            row.map((c) => c.area),
            side,
          )
      )
        break;
      row.push(cell);
      next += 1;
    }
    layRow(row, box, out);
  }
  return out;
}

function fontForTreemap(place: Place): number {
  if (place.w < 62 || place.h < 48) return 0;
  return Math.min(44, Math.max(17, Math.sqrt(place.w * place.h) / 6));
}

function titleTiles(board: BoardRow[]): TileSpec[] {
  return board.map((row, i) =>
    tile(row, gridCell(i, 5, 872, 84, 120, 120, 12), {
      shown: true,
      tone: toneOf(row.stance),
      fontSize: 24,
      sub: STANCE_WORD[row.stance] ?? null,
    }),
  );
}

function focusPlace(): Place {
  return { x: 80, y: 290, w: 250, h: 250 };
}

function problemTiles(board: BoardRow[]): TileSpec[] {
  let queue = 0;
  return board.map((row) => {
    if (row.symbol === FOCUS) {
      return tile(row, focusPlace(), {
        shown: true,
        tone: "focus",
        fontSize: 54,
        sub: focusShort,
      });
    }
    const place = {
      x: 80 + (queue % 5) * 52,
      y: 690 + Math.floor(queue / 5) * 34,
      w: 42,
      h: 26,
    };
    queue += 1;
    return tile(row, place, { shown: true, tone: "plain", fontSize: 0 });
  });
}

function roleTiles(board: BoardRow[]): TileSpec[] {
  return board.map((row, i) =>
    tile(row, gridCell(i, 20, 56, 790, 66, 52, 8), {
      shown: false,
      tone: "plain",
      fontSize: 18,
    }),
  );
}

function agentTiles(board: BoardRow[]): TileSpec[] {
  return board.map((row, i) =>
    tile(
      row,
      { x: 80 + i * 72.4, y: 760, w: 64, h: 64 },
      {
        shown: true,
        tone: "plain",
        fontSize: 18,
      },
    ),
  );
}

function systemTiles(board: BoardRow[]): TileSpec[] {
  return board.map((row, i) =>
    tile(
      row,
      { x: 80 + i * 72.4, y: 900, w: 64, h: 64 },
      {
        shown: false,
        tone: "plain",
        fontSize: 18,
      },
    ),
  );
}

function areaTiles(board: BoardRow[]): TileSpec[] {
  return board.map((row) =>
    row.symbol === FOCUS
      ? tile(row, focusPlace(), {
          shown: true,
          tone: "focus",
          fontSize: 54,
          sub: focusShort,
        })
      : tile(
          row,
          { x: 80, y: 290, w: 60, h: 60 },
          { shown: false, tone: "plain", fontSize: 16 },
        ),
  );
}

interface RatingColumn {
  x: number;
  y: number;
  w: number;
  h: number;
  cols: number;
  gap: number;
}

/** Buy in the left column, Hold in the middle, Avoid on the right; each group wraps in its own grid. */
function ratingTiles(board: BoardRow[]): TileSpec[] {
  const columns: Record<string, RatingColumn> = {
    BUY: { x: 80, y: 450, w: 136, h: 104, cols: 3, gap: 12 },
    HOLD: { x: 580, y: 450, w: 131, h: 104, cols: 4, gap: 12 },
    AVOID: { x: 1200, y: 450, w: 154, h: 104, cols: 2, gap: 12 },
  };
  const seen: Record<string, number> = {};
  return board.map((row) => {
    const column = columns[row.stance];
    const index = seen[row.stance] ?? 0;
    seen[row.stance] = index + 1;
    if (!column)
      return tile(
        row,
        { x: 0, y: 900, w: 60, h: 60 },
        { shown: false, tone: "plain", fontSize: 16 },
      );
    const place = gridCell(
      index,
      column.cols,
      column.x,
      column.y,
      column.w,
      column.h,
      column.gap,
    );
    return tile(row, place, {
      shown: true,
      tone: toneOf(row.stance),
      fontSize: 28,
    });
  });
}

/** Holdings are sized by weight in a treemap; companies with no money sit in a row below. */
function moneyTiles(board: BoardRow[]): TileSpec[] {
  const cells = squarify(
    holdings.map((row) => ({ key: row.symbol, value: row.weight })),
    TREEMAP,
  );
  const seen = new Map(unfunded.map((row, j) => [row.symbol, j]));
  return board.map((row) => {
    const place = cells.get(row.symbol);
    if (place) {
      const size = { x: place.x, y: place.y, w: place.w - 4, h: place.h - 4 };
      return tile(row, size, {
        shown: true,
        tone: toneOf(row.stance),
        fontSize: fontForTreemap(place),
        sub: `${(row.weight * 100).toFixed(1)}%`,
      });
    }
    const j = seen.get(row.symbol) ?? 0;
    return tile(
      row,
      { x: 330 + j * 96, y: 780, w: 88, h: 50 },
      {
        shown: true,
        tone: toneOf(row.stance),
        fontSize: 20,
      },
    );
  });
}

/** The Buy-rated companies that got no money are lifted out and labelled. */
function criticTiles(board: BoardRow[]): TileSpec[] {
  const gap = board.filter(
    (row) => row.stance === "BUY" && row.weight <= HOLDING_MIN,
  );
  return board.map((row) => {
    const j = gap.findIndex((g) => g.symbol === row.symbol);
    if (j >= 0) {
      return tile(
        row,
        { x: 960 + j * 190, y: 450, w: 174, h: 150 },
        {
          shown: true,
          tone: "buy",
          fontSize: 38,
          sub: `Buy, ${Math.round(row.weight * 100)}%`,
        },
      );
    }
    return tile(
      row,
      { x: 960, y: 460, w: 60, h: 60 },
      { shown: false, tone: toneOf(row.stance), fontSize: 16 },
    );
  });
}

/** On the amber decision screen only the holdings are shown, as a 4 by 5 grid. */
function decideTiles(board: BoardRow[]): TileSpec[] {
  const seen = new Map(holdings.map((row, j) => [row.symbol, j]));
  return board.map((row) => {
    const j = seen.get(row.symbol);
    const place = gridCell(j ?? 0, 4, 1076, 430, 100, 78, 10);
    return tile(row, place, {
      shown: j !== undefined,
      tone: "amber",
      fontSize: 24,
    });
  });
}

function quietTiles(board: BoardRow[]): TileSpec[] {
  return board.map((row, i) =>
    tile(row, gridCell(i, 20, 80, 860, 40, 20, 8), {
      shown: false,
      tone: "plain",
      fontSize: 0,
    }),
  );
}

/** The tile positions for one main screen, in board order. */
export function tilesFor(screen: number, board: BoardRow[]): TileSpec[] {
  const id = MAIN_IDS[screen];
  switch (id) {
    case "title":
      return titleTiles(board);
    case "problem":
      return problemTiles(board);
    case "roles":
      return roleTiles(board);
    case "agents":
      return agentTiles(board);
    case "system":
      return systemTiles(board);
    case "areas":
      return areaTiles(board);
    case "ratings":
      return ratingTiles(board);
    case "money":
      return moneyTiles(board);
    case "critic":
      return criticTiles(board);
    case "decide":
      return decideTiles(board);
    default:
      return quietTiles(board);
  }
}
