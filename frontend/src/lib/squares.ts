/**
 * The squares the maps for no signal are made of (lib/regionPack.ts): 0.25 degree each way, id "x_y", the same on the
 * server (pipeline/offline_packs.py). Which of them a trip, a ride or a route needs, by distance in miles.
 */
import type { LonLat } from "./geo.ts";

export const SQUARE_DEG = 0.25;
/** At most this much, compressed, is opened at once: about what a phone's memory held as one whole pack. Our default. */
export const MAX_OPEN_BYTES = 35_000_000;
/** Squares this near are opened, or only this near where the first are over MAX_OPEN_BYTES. Our defaults (38 test plans). */
export const OPEN_MILES = 10;
export const OPEN_LESS_MILES = 5;
/** A route offered its map takes the next square too where it runs this near its edge. Our default. */
export const ROUTE_EDGE_MILES = 1;

const MILES_PER_DEG = 69.09;

/** The square holding a point. */
export const squareAt = ([lon, lat]: LonLat): string => `${Math.floor(lon / SQUARE_DEG)}_${Math.floor(lat / SQUARE_DEG)}`;

export function squareXY(id: string): [number, number] {
  const [x, y] = id.split("_");
  return [Number(x), Number(y)];
}

export const isSquareId = (id: string): boolean => /^-?\d{1,4}_-?\d{1,3}$/.test(id);

/** Miles from a w x h box centered on 0,0 to the segment a-b, in miles from its center; Infinity past `limit`. */
function boxToSegment(w: number, h: number, ax: number, ay: number, bx: number, by: number, limit: number): number {
  if (Math.min(ax, bx) > w + limit || Math.max(ax, bx) < -w - limit || Math.min(ay, by) > h + limit || Math.max(ay, by) < -h - limit) return Infinity;
  const dx = bx - ax;
  const dy = by - ay;
  // Whether any of the segment is inside: its share cut by each side in turn.
  let from = 0;
  let to = 1;
  for (const [at, along, half] of [[ax, dx, w], [ay, dy, h]]) {
    if (along === 0) {
      if (Math.abs(at) > half) to = -1;
      continue;
    }
    const one = (-half - at) / along;
    const two = (half - at) / along;
    from = Math.max(from, Math.min(one, two));
    to = Math.min(to, Math.max(one, two));
  }
  if (from <= to) return 0;
  const pointToBox = (x: number, y: number) => Math.hypot(Math.max(0, Math.abs(x) - w), Math.max(0, Math.abs(y) - h));
  let best = Math.min(pointToBox(ax, ay), pointToBox(bx, by));
  const length2 = dx * dx + dy * dy;
  if (length2 > 0) {
    for (const cx of [-w, w])
      for (const cy of [-h, h]) {
        const share = Math.max(0, Math.min(1, ((cx - ax) * dx + (cy - ay) * dy) / length2));
        best = Math.min(best, Math.hypot(ax + share * dx - cx, ay + share * dy - cy));
      }
  }
  return best <= limit ? best : Infinity;
}

/** Miles from a square to the nearest of `lines` (a line of one point is that point): 0 inside it, Infinity past `limit`. */
export function milesTo(id: string, lines: readonly (readonly LonLat[])[], limit = Infinity): number {
  const [x, y] = squareXY(id);
  const [lon, lat] = [(x + 0.5) * SQUARE_DEG, (y + 0.5) * SQUARE_DEG];
  const kx = MILES_PER_DEG * Math.cos((lat * Math.PI) / 180);
  const [w, h] = [(SQUARE_DEG / 2) * kx, (SQUARE_DEG / 2) * MILES_PER_DEG];
  let best = Infinity;
  for (const line of lines) {
    for (let i = 0; i < line.length; i++) {
      const a = line[i];
      const b = line[Math.min(i + 1, line.length - 1)];
      const d = boxToSegment(w, h, (a[0] - lon) * kx, (a[1] - lat) * MILES_PER_DEG, (b[0] - lon) * kx, (b[1] - lat) * MILES_PER_DEG, Math.min(limit, best));
      if (d < best) best = d;
      if (best === 0) return 0;
    }
  }
  return best;
}

/** Whether a line passes through a square, not only along its edge. */
export function passes(id: string, line: readonly LonLat[]): boolean {
  const [x, y] = squareXY(id);
  const half = (SQUARE_DEG / 2) * 0.999;
  const at = (i: number) => [line[i][0] - (x + 0.5) * SQUARE_DEG, line[i][1] - (y + 0.5) * SQUARE_DEG] as const;
  return line.some((_, i) => i > 0 && boxToSegment(half, half, ...at(i - 1), ...at(i), 0) === 0);
}

export type SquareSizes = ReadonlyMap<string, { bytes: number }>;

/** `ids` in order until `cap` bytes are taken (one always is). */
function upTo(ids: readonly string[], sizes: SquareSizes, cap: number): string[] {
  const out: string[] = [];
  let sum = 0;
  for (const id of ids) {
    sum += sizes.get(id)?.bytes ?? 0;
    if (sum > cap && out.length) break;
    out.push(id);
  }
  return out;
}

const totalOf = (ids: readonly string[], sizes: SquareSizes) => ids.reduce((sum, id) => sum + (sizes.get(id)?.bytes ?? 0), 0);

/** The ids by miles from `lines`, nearest first, those within `limit`. */
function byDistance(sizes: SquareSizes, lines: readonly (readonly LonLat[])[], limit: number): { id: string; miles: number }[] {
  const out: { id: string; miles: number }[] = [];
  for (const id of sizes.keys()) {
    const miles = milesTo(id, lines, limit);
    if (miles <= limit && miles < Infinity) out.push({ id, miles });
  }
  return out.sort((a, b) => a.miles - b.miles);
}

/**
 * The kept squares to open for `lines`: those within OPEN_MILES, or OPEN_LESS_MILES where they are over `cap`, or the
 * nearest of these up to it: nearest the lines, or nearest `from` (a rider part-way along a long route).
 */
export function pickSquares(sizes: SquareSizes, lines: readonly (readonly LonLat[])[], cap = MAX_OPEN_BYTES, from?: LonLat): string[] {
  const near = byDistance(sizes, lines, OPEN_MILES);
  const all = near.map((s) => s.id);
  if (totalOf(all, sizes) <= cap) return all;
  const less = near.filter((s) => s.miles <= OPEN_LESS_MILES).map((s) => s.id);
  if (totalOf(less, sizes) <= cap) return less;
  if (!from) return upTo(less, sizes, cap);
  const nearFrom = new Map(less.map((id) => [id, milesTo(id, [[from]])]));
  return upTo(less.sort((a, b) => nearFrom.get(a)! - nearFrom.get(b)!), sizes, cap);
}

/** The kept squares nearest `lines`, however far, up to `cap`: the second try, where the first found no way. */
export function moreSquares(sizes: SquareSizes, lines: readonly (readonly LonLat[])[], cap = MAX_OPEN_BYTES): string[] {
  return upTo(byDistance(sizes, lines, Infinity).map((s) => s.id), sizes, cap);
}

/**
 * The squares a route passes through, and with them the next ones where it runs within ROUTE_EDGE_MILES of their edge; in
 * the route's order.
 */
export function squaresAlong(line: readonly LonLat[]): { passed: string[]; all: string[] } {
  const passed = new Set<string>();
  const all = new Set<string>();
  const pad = ROUTE_EDGE_MILES / MILES_PER_DEG;
  let clear = "";
  for (let i = 0; i < line.length; i++) {
    const a = line[i];
    const b = line[Math.min(i + 1, line.length - 1)];
    const padX = pad / Math.cos((a[1] * Math.PI) / 180);
    const cell = (v: number) => Math.floor(v / SQUARE_DEG);
    const [x0, x1] = [cell(Math.min(a[0], b[0]) - padX), cell(Math.max(a[0], b[0]) + padX)];
    const [y0, y1] = [cell(Math.min(a[1], b[1]) - pad), cell(Math.max(a[1], b[1]) + pad)];
    // Well inside one square, as most of a line is.
    const one = x0 === x1 && y0 === y1 ? `${x0}_${y0}` : "";
    if (one && one === clear) continue;
    clear = one;
    const near: string[] = [];
    for (let x = x0; x <= x1; x++) for (let y = y0; y <= y1; y++) near.push(`${x}_${y}`);
    // A long straight stretch crosses many: the nearest its start first.
    if (near.length > 4) {
      const from = new Map(near.map((id) => [id, milesTo(id, [[a]])]));
      near.sort((p, q) => from.get(p)! - from.get(q)!);
    }
    for (const id of near) {
      if (passed.has(id)) continue;
      const miles = milesTo(id, [[a, b]], ROUTE_EDGE_MILES);
      if (miles === 0) passed.add(id);
      if (miles <= ROUTE_EDGE_MILES) all.add(id);
    }
  }
  return { passed: [...passed], all: [...all] };
}
