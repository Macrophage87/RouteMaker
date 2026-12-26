/**
 * What the movements through a map's junctions cost, for the phone's search (lib/offlineRouter.ts). The server works
 * them out with its own junction model when it cuts the squares (pipeline/offline_junctions.py) and each square carries
 * them in `turns` (pipeline/offline_squares.py); this file joins the squares' as lib/joinSquares.ts joins their roads.
 * A map without them prices no junction, as before.
 *
 * Here and in the search an edge ridden one way is one number: edge * 2, + 1 when ridden backward.
 */

import { FEET_PER_METRE } from "./format.ts";

/** A square's `turns`, as its file has them. */
export interface SquareTurns {
  at: number[];
  moves: number[];
  prices: number[];
  own: number[][];
}

/** The joined map's. The movements in by one edge: from start[k] to start[k + 1] in `out` and `price`, k = slotAt[edge ridden] - 1. */
export interface TurnPrices {
  /** By edge ridden: 0 where it ends at a junction whose every movement is free, else its place in `start` + 1. */
  slotAt: Int32Array;
  start: Int32Array;
  out: Int32Array;
  price: Uint16Array;
}

/** A movement is in * ENDS + out (pipeline/offline_squares.py). */
const ENDS = 32;
/** A price is this many times its steps of STEP_FT feet, + its extra: halves of a red junction, or AVOID. */
const EXTRAS = 4;
const STEP_FT = 50;
/** Prices are whole numbers under this. */
const PRICES = 1024;
const AVOID = 3;

/** Where a ride's junction prices stand in its list of prices, after the levels' (core/offline_network.py `level_factors`). */
const WEIGHT_AT = 11;

/** The seconds of quiet riding each price costs this ride, or null where the server sent the ride no junction prices. */
export function priceSeconds(levelFactor: readonly number[], speedMps: number): Float64Array | null {
  const [weight, redS, avoidS] = levelFactor.slice(WEIGHT_AT);
  if (![weight, redS, avoidS].every((n) => Number.isFinite(n) && n >= 0)) return null;
  const perStep = (weight * STEP_FT) / FEET_PER_METRE / Math.max(speedMps, 0.1);
  return Float64Array.from({ length: PRICES }, (_, price) => {
    const extra = price % EXTRAS;
    return ((price - extra) / EXTRAS) * perStep + (extra === AVOID ? avoidS : (extra * redS) / 2);
  });
}

function squareTurns(turns: unknown): SquareTurns | null {
  const t = turns as SquareTurns | null | undefined;
  return t && [t.at, t.moves, t.prices, t.own].every(Array.isArray) && t.moves.length === t.prices.length ? t : null;
}

/** Joins the squares' movements, one square at a time. */
export class TurnJoiner {
  private readonly found: Int32Array[] = []; // edge in, edge out, price
  private readonly border = new Map<number, { ends: number[]; moves: number[]; prices: number[] }>();

  /**
   * A square's. `edges`: its edges in the joined map from `firstEdge` on, `fields` numbers each. `shared`: how many of
   * its nodes are other squares' too. `nodeAt`: each of its nodes' place in the joined map.
   */
  add(turns: unknown, edges: Int32Array, fields: number, firstEdge: number, shared: number, nodeAt: Int32Array): void {
    const t = squareTurns(turns);
    if (!t) return;
    // Each priced node's stretch ends, in the order the square's edges have them: the edge ridden to the node.
    const ends = new Map<number, number[]>();
    let node = 0;
    for (let i = 0; i < t.at.length; i += 2) {
      node += t.at[i];
      if (nodeAt[node] !== undefined) ends.set(nodeAt[node], []);
    }
    for (let at = 0, e = firstEdge; at < edges.length; at += fields, e++) {
      ends.get(edges[at])?.push(e * 2 + 1);
      ends.get(edges[at + 1])?.push(e * 2);
    }
    const found: number[] = [];
    node = 0;
    for (let i = 0, move = 0; i < t.at.length; i += 2) {
      node += t.at[i];
      const to = move + t.at[i + 1];
      const here = ends.get(nodeAt[node]);
      if (here && node < shared) {
        // Its movements join stretches of several squares: placed once all are read, and taken from one of them.
        const known = this.border.get(nodeAt[node]) ?? { ends: [], moves: t.moves.slice(move, to), prices: t.prices.slice(move, to) };
        t.own[i / 2]?.forEach((number, k) => {
          if (number >= 0 && here[k] !== undefined) known.ends[number] = here[k];
        });
        this.border.set(nodeAt[node], known);
      } else if (here) addMoves(found, here, t.moves, t.prices, move, to);
      move = to;
    }
    this.found.push(Int32Array.from(found));
  }

  /** The joined map's `edgeCount` edges' movements; undefined where none is priced. */
  done(edges: Int32Array, fields: number): TurnPrices | undefined {
    const rest: number[] = [];
    for (const { ends, moves, prices } of this.border.values()) addMoves(rest, ends, moves, prices, 0, moves.length);
    const all = [...this.found, Int32Array.from(rest)];
    const count = all.reduce((sum, part) => sum + part.length / 3, 0);
    if (!count) return undefined;
    const edgeCount = edges.length / fields;
    const nodeOf = (ridden: number) => edges[(ridden >> 1) * fields + (ridden & 1 ? 0 : 1)];
    const priced = new Set<number>();
    for (const part of all) for (let i = 0; i < part.length; i += 3) priced.add(nodeOf(part[i]));
    const slotAt = new Int32Array(edgeCount * 2);
    let slots = 0;
    for (let ridden = 0; ridden < slotAt.length; ridden++) if (priced.has(nodeOf(ridden))) slotAt[ridden] = ++slots;
    const start = new Int32Array(slots + 1);
    for (const part of all) for (let i = 0; i < part.length; i += 3) start[slotAt[part[i]]]++;
    for (let k = 0; k < slots; k++) start[k + 1] += start[k];
    const next = start.slice();
    const out = new Int32Array(count);
    const price = new Uint16Array(count);
    for (const part of all) {
      for (let i = 0; i < part.length; i += 3) {
        const at = next[slotAt[part[i]] - 1]++;
        out[at] = part[i + 1];
        price[at] = part[i + 2];
      }
    }
    return { slotAt, start, out, price };
  }
}

function addMoves(found: number[], ends: readonly number[], moves: readonly number[], prices: readonly number[], from: number, to: number): void {
  for (let i = from; i < to; i++) {
    const came = ends[Math.floor(moves[i] / ENDS)];
    const left = ends[moves[i] % ENDS];
    // An end in a square not opened: that stretch is not in the map either.
    if (came === undefined || left === undefined || !(prices[i] >= 0 && prices[i] < PRICES)) continue;
    found.push(came, left ^ 1, prices[i]);
  }
}
