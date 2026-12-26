/**
 * Off-grid riding (Stephen, 2026-11-12: "the one mile would be a default, with a whole region pack an optional
 * download"): a way back to the planned line found on the phone, with no signal, over the road network around the
 * route. The network (`CorridorGraph`) comes from the server with the route's kept map; this file only reads it.
 *
 * It is an approximation of the server's routing, and Ride says so ("Offline way back"): each stretch costs its riding
 * time times the ride's own weight for its stress level (`OfflineWeights`, sent by the server for the ride's type and
 * dials, so the levels are priced as the server's graded stress prices them), and, on a downloaded map, what each
 * movement through a junction costs by the server's own junction model (lib/turnPrices.ts). No signal waits, live
 * closures or alternatives.
 *
 * Privacy: the network is map data for an area, kept as the corridor's tiles are (lib/corridor.ts). Nothing here
 * keeps or sends a position.
 */
import { haversineM, type LonLat } from "./geo.ts";
import type { TurnMovement } from "./navigate.ts";
import { priceSeconds, type TurnPrices } from "./turnPrices.ts";

/** The network's format version this file reads. */
export const CORRIDOR_GRAPH_VERSION = 1;

/** Coordinates are whole numbers of this many degrees (about 4 in at DC's latitude). */
export const GRAPH_DEG = 1e-6;

/** Values in each edge's group of `EDGE_FIELDS` in `CorridorGraph.edges`. */
export const EDGE_FIELDS = 6;

/** Edge flags. */
export const EDGE_ONEWAY = 1; // ridden from its first node to its second only
export const EDGE_WALK = 2; // walk the bike (steps, a dismount path)
export const EDGE_UNPAVED = 4;
/** A sidewalk or crosswalk ridden as one (pipeline/offline_network.py ridden_sidewalk): drawn as grey concrete, as an
 * online route's `sidewalk` span is. A network built before it has none. */
export const EDGE_SIDEWALK = 8;

/**
 * The road network around a route, as the server sends it (JSON).
 * - `nodes`: [lon, lat] pairs in whole `GRAPH_DEG`, flat: node i is nodes[2i], nodes[2i+1].
 * - `edges`: groups of EDGE_FIELDS: from node, to node, length in metres, stress level times 2 (2 = LTS 1, 7 = 3.5,
 *   9 = 4.5, 10 = Avoid), flags (EDGE_*), name index into `names` (-1 for none).
 * - `shapes`: per edge, the points between its two nodes, flat whole `GRAPH_DEG` [lon, lat] pairs, or 0 for none.
 *
 * A kept region pack is held in typed arrays instead (lib/packReader.ts): lengths in whole tenths of a metre, and in
 * place of `shapes`, every edge's points in one list, edge e's from shapeAt[e] to shapeAt[e + 1].
 */
export interface CorridorGraph {
  v: number;
  nodes: ArrayLike<number>;
  edges: ArrayLike<number>;
  shapes?: (number[] | 0)[];
  points?: Int32Array;
  shapeAt?: Int32Array;
  names: string[];
  /** What the junctions cost (lib/turnPrices.ts): a map of squares only. */
  turns?: TurnPrices;
}

/**
 * The ride's prices (the server works them out from the ride type and dials): riding speed on a paved stretch, the
 * factor on an unpaved one's speed, walking speed, and by stress level times 2 (index 2 to 10) the multiple of a
 * stretch's time it costs (1 adds nothing; graded stress makes LTS 3 and 4 several times their time). After the levels
 * come the junctions' prices (lib/turnPrices.ts `priceSeconds`); a list kept from before them has none.
 */
export interface OfflineWeights {
  speedMps: number;
  unpavedSpeedFactor: number;
  walkMps: number;
  levelFactor: number[];
}

/** How far the rider may be from a road in the network for a way back to start there (about 500 ft). Our default, unmeasured. */
export const START_SNAP_M = 150;
/** A node this close to the planned line ahead is on it: a way back may end there (about 65 ft). Our default, unmeasured. */
export const JOIN_SNAP_M = 20;
/** The way back joins the line at least this far past the rider's progress, as the server's way back does (lib/rejoin.ts REJOIN_AHEAD_M). */
export const JOIN_AHEAD_M = 100;
/** Only the planned line this far past JOIN_AHEAD_M is looked at for a join, so the search stays quick on
 * a long route. Our default, unmeasured. */
export const JOIN_WINDOW_M = 8000;
/** A road this close to a stretch the rider marked closed is closed too (about 50 ft). Our default, unmeasured. */
export const CLOSED_NEAR_M = 15;
/** The cell size of the grid the planned line's segments are put in to find the nodes on it. Our default. */
const JOIN_CELL_M = 50;
/**
 * A join further along the planned line is worth this share of the time it saves riding the line: under 1, so of two
 * ways back that cost the same less the line they skip, the one that rejoins sooner wins. Our default, unmeasured.
 */
export const JOIN_SAVED_SHARE = 0.8;
/** A change of direction at a junction this large or more is a turn said (degrees). Our default, unmeasured. */
export const TURN_DEG = 30;
/** Above this a turn is left or right, below it bear left or right; above UTURN_DEG a U-turn. Our defaults, unmeasured. */
export const SHARP_DEG = 60;
export const UTURN_DEG = 160;

/** A turn on the offline way back: how far along it, which way, and onto what (null: unnamed). */
export interface OfflineTurn {
  atM: number;
  movement: TurnMovement;
  street: string | null;
}

/** The way back found offline: its line, length, turns, the street it starts on, and where it joins the planned line. */
export interface OfflineWayBack {
  line: LonLat[];
  distanceM: number;
  /** Seconds at the ride's speeds, before the stress weights. */
  durationS: number;
  turns: OfflineTurn[];
  startStreet: string | null;
  /** The way to set off, degrees from north, over its first FIRST_TURN_M or more: Ride says "Head east on …". */
  startBearingDeg: number;
  /** Along the planned line, the metres at which the way back meets it. */
  joinAtM: number;
  /** The worst stress level ridden (times 2, as the network's). */
  worstLevel2: number;
  /** Its stretches at one level, surface and kind, in metres along it: each drawn in its own colour. */
  spans: OfflineSpan[];
}

/** The edges leaving node n: out[at[n]] to out[at[n + 1] - 1], each edge index * 2 + 0 when ridden forward, + 1 when backward. */
interface Adjacent {
  at: Int32Array;
  out: Int32Array;
}

const adjacency = new WeakMap<CorridorGraph, Adjacent>();

function adjacent(g: CorridorGraph): Adjacent {
  const known = adjacency.get(g);
  if (known) return known;
  const nodeCount = g.nodes.length / 2;
  const at = new Int32Array(nodeCount + 1);
  const each = (take: (node: number, directed: number) => void) => {
    for (let e = 0; e < g.edges.length / EDGE_FIELDS; e++) {
      const i = e * EDGE_FIELDS;
      take(g.edges[i], e * 2);
      if (!(g.edges[i + 4] & EDGE_ONEWAY)) take(g.edges[i + 1], e * 2 + 1);
    }
  };
  each((n) => at[n + 1]++);
  for (let n = 0; n < nodeCount; n++) at[n + 1] += at[n];
  const next = at.slice();
  const out = new Int32Array(at[nodeCount]);
  each((n, directed) => (out[next[n]++] = directed));
  const made = { at, out };
  adjacency.set(g, made);
  return made;
}

/** Whether a network is one this file reads. */
export function readableGraph(g: unknown): g is CorridorGraph {
  const x = g as CorridorGraph | null;
  return (
    !!x &&
    x.v === CORRIDOR_GRAPH_VERSION &&
    (Array.isArray(x.nodes) || x.nodes instanceof Int32Array) &&
    (Array.isArray(x.edges) || x.edges instanceof Int32Array) &&
    Array.isArray(x.names) &&
    x.nodes.length % 2 === 0 &&
    x.edges.length % EDGE_FIELDS === 0
  );
}

function nodeAt(g: CorridorGraph, n: number): LonLat {
  return [g.nodes[n * 2] * GRAPH_DEG, g.nodes[n * 2 + 1] * GRAPH_DEG];
}

/** Each point between an edge's two nodes, in order, in whole GRAPH_DEG. */
function shapePoints(g: CorridorGraph, e: number, take: (x: number, y: number) => void): void {
  const pts = g.points ?? g.shapes?.[e];
  if (!pts) return;
  const end = g.shapeAt ? g.shapeAt[e + 1] : pts.length;
  for (let i = g.shapeAt ? g.shapeAt[e] : 0; i + 1 < end; i += 2) take(pts[i], pts[i + 1]);
}

/** An edge's points from its first node to its second. */
function edgePoints(g: CorridorGraph, e: number): LonLat[] {
  const at = e * EDGE_FIELDS;
  const pts: LonLat[] = [nodeAt(g, g.edges[at])];
  shapePoints(g, e, (x, y) => pts.push([x * GRAPH_DEG, y * GRAPH_DEG]));
  pts.push(nodeAt(g, g.edges[at + 1]));
  return pts;
}

/** Seconds to ride (or walk) an edge, and that times its level's weight: the search's cost. */
function edgeCost(g: CorridorGraph, w: OfflineWeights, e: number, fraction = 1): { s: number; cost: number } {
  const at = e * EDGE_FIELDS;
  const lengthM = (g.points ? g.edges[at + 2] / 10 : g.edges[at + 2]) * fraction;
  const level2 = g.edges[at + 3];
  const flags = g.edges[at + 4];
  const speed = flags & EDGE_WALK ? w.walkMps : flags & EDGE_UNPAVED ? w.speedMps * w.unpavedSpeedFactor : w.speedMps;
  const s = lengthM / Math.max(speed, 0.1);
  const factor = w.levelFactor[level2] ?? w.levelFactor[w.levelFactor.length - 1] ?? 1;
  return { s, cost: s * Math.max(factor, 1) };
}

/** Local metres east and north of `origin`, for nearest-point work over a few miles. */
function toXY(origin: LonLat, p: LonLat): [number, number] {
  const k = Math.cos((origin[1] * Math.PI) / 180);
  return [(p[0] - origin[0]) * 111_195 * k, (p[1] - origin[1]) * 111_195];
}

/** The nearest point of a polyline to `p`: its distance, and its distance along the polyline. */
function nearestOn(points: readonly LonLat[], p: LonLat): { distM: number; alongM: number; totalM: number } {
  let best = { distM: Infinity, alongM: 0 };
  let along = 0;
  for (let i = 0; i + 1 < points.length; i++) {
    const [ax, ay] = toXY(p, points[i]);
    const [bx, by] = toXY(p, points[i + 1]);
    const dx = bx - ax;
    const dy = by - ay;
    const len2 = dx * dx + dy * dy;
    const t = len2 > 0 ? Math.max(0, Math.min(1, -(ax * dx + ay * dy) / len2)) : 0;
    const x = ax + t * dx;
    const y = ay + t * dy;
    const d = Math.hypot(x, y);
    const segM = Math.sqrt(len2);
    if (d < best.distM) best = { distM: d, alongM: along + t * segM };
    along += segM;
  }
  return { ...best, totalM: along };
}

/** The planned line's cumulative metres at each point. */
function measure(line: readonly LonLat[]): number[] {
  const at = [0];
  for (let i = 1; i < line.length; i++) at.push(at[i - 1] + haversineM(line[i - 1], line[i]));
  return at;
}

/**
 * The planned line's segments from `fromM` to `toM`, in a grid of JOIN_CELL_M cells (local metres about `origin`), so a
 * node is checked only against the segments near it, not every segment of the route.
 */
function lineGrid(line: readonly LonLat[], measured: number[], fromM: number, toM: number, origin: LonLat): { cells: Map<string, number[]>; xy: (p: LonLat) => [number, number] } {
  const k = Math.cos((origin[1] * Math.PI) / 180);
  const xy = (p: LonLat): [number, number] => [(p[0] - origin[0]) * 111_195 * k, (p[1] - origin[1]) * 111_195];
  const cells = new Map<string, number[]>();
  for (let i = 0; i + 1 < line.length; i++) {
    if (measured[i + 1] < fromM) continue;
    if (measured[i] > toM) break;
    const [ax, ay] = xy(line[i]);
    const [bx, by] = xy(line[i + 1]);
    const pad = JOIN_SNAP_M;
    for (let cx = Math.floor((Math.min(ax, bx) - pad) / JOIN_CELL_M); cx <= Math.floor((Math.max(ax, bx) + pad) / JOIN_CELL_M); cx++) {
      for (let cy = Math.floor((Math.min(ay, by) - pad) / JOIN_CELL_M); cy <= Math.floor((Math.max(ay, by) + pad) / JOIN_CELL_M); cy++) {
        const key = `${cx},${cy}`;
        const list = cells.get(key);
        if (list) list.push(i);
        else cells.set(key, [i]);
      }
    }
  }
  return { cells, xy };
}

/** Where a node meets the planned line between `fromM` and `toM`, within JOIN_SNAP_M, or null. */
function joinAlong(line: readonly LonLat[], measured: number[], fromM: number, toM: number, grid: ReturnType<typeof lineGrid>, p: LonLat): number | null {
  const [x, y] = grid.xy(p);
  const near = grid.cells.get(`${Math.floor(x / JOIN_CELL_M)},${Math.floor(y / JOIN_CELL_M)}`);
  if (!near) return null;
  let best: { d: number; at: number } | null = null;
  for (const i of near) {
    const on = nearestOn([line[i], line[i + 1]], p);
    const at = measured[i] + on.alongM;
    if (at < fromM || at > toM || on.distM > JOIN_SNAP_M) continue;
    if (!best || on.distM < best.d) best = { d: on.distM, at };
  }
  return best ? best.at : null;
}

/** Whether edge `e`'s nodes and shape points all lie more than `m` metres from `p` on one side (a quick refusal). */
function edgeFarFrom(g: CorridorGraph, e: number, p: LonLat, m: number): boolean {
  const dLat = m / 111_195 / GRAPH_DEG;
  const dLon = dLat / Math.max(Math.cos((p[1] * Math.PI) / 180), 0.01);
  const px = p[0] / GRAPH_DEG;
  const py = p[1] / GRAPH_DEG;
  let minX = Infinity;
  let maxX = -Infinity;
  let minY = Infinity;
  let maxY = -Infinity;
  const take = (x: number, y: number) => {
    if (x < minX) minX = x;
    if (x > maxX) maxX = x;
    if (y < minY) minY = y;
    if (y > maxY) maxY = y;
  };
  const at = e * EDGE_FIELDS;
  for (const n of [g.edges[at], g.edges[at + 1]]) take(g.nodes[n * 2], g.nodes[n * 2 + 1]);
  shapePoints(g, e, take);
  return minX > px + dLon || maxX < px - dLon || minY > py + dLat || maxY < py - dLat;
}

/**
 * What a rider's closed stretches (`closed`, lib/roadClosed.ts) shut. The first and last CLOSED_NEAR_M of each are left
 * out, so a cross street just before or after it stays a way round.
 */
function closedRoads(g: CorridorGraph, closed: readonly (readonly LonLat[])[]) {
  const strips = closed
    .filter((line) => line.length > 1)
    .map((line) => {
      const at = measure(line);
      const lengthM = at[at.length - 1];
      const cut = Math.min(CLOSED_NEAR_M, lengthM / 3);
      return splitAt(splitAt(line.slice(), lengthM - cut).before, cut).after;
    });
  const near = (points: readonly LonLat[], p: LonLat) => nearestOn(points, p).distM <= CLOSED_NEAR_M;
  const known = new Map<number, boolean>();
  return {
    /** Whether an edge runs on, into or across one. */
    edge(e: number): boolean {
      let shut = known.get(e);
      if (shut === undefined) {
        shut = strips.some((strip) => {
          const reach = Math.max(...strip.map((p) => haversineM(strip[0], p))) + CLOSED_NEAR_M;
          if (edgeFarFrom(g, e, strip[0], reach)) return false;
          const pts = edgePoints(g, e);
          return pts.some((p) => near(strip, p)) || strip.some((p) => near(pts, p));
        });
        known.set(e, shut);
      }
      return shut;
    },
    /** Whether the rider, by or on one, rides through it over `pts` to their end: the way they came in stays open. */
    ahead: (pts: readonly LonLat[]) => strips.some((strip) => near(strip, pts[pts.length - 1]) || near(pts, strip[strip.length - 1])),
  };
}

/** A small binary heap of [cost, node]. */
class Heap {
  private items: [number, number][] = [];
  get size(): number {
    return this.items.length;
  }
  push(cost: number, node: number): void {
    const a = this.items;
    a.push([cost, node]);
    let i = a.length - 1;
    while (i > 0) {
      const p = (i - 1) >> 1;
      if (a[p][0] <= a[i][0]) break;
      [a[p], a[i]] = [a[i], a[p]];
      i = p;
    }
  }
  pop(): [number, number] | undefined {
    const a = this.items;
    const top = a[0];
    const last = a.pop();
    if (a.length && last) {
      a[0] = last;
      let i = 0;
      for (;;) {
        const l = i * 2 + 1;
        const r = l + 1;
        let m = i;
        if (l < a.length && a[l][0] < a[m][0]) m = l;
        if (r < a.length && a[r][0] < a[m][0]) m = r;
        if (m === i) break;
        [a[m], a[i]] = [a[i], a[m]];
        i = m;
      }
    }
    return top;
  }
}

/** An edge as ridden: edge * 2, + 1 when ridden backward (`Adjacent`). */
type Ridden = number;

/** A path the search found: the edges ridden after the first, and their riding seconds. */
interface Found {
  first: Ridden;
  legs: Ridden[];
  s: number;
}

/**
 * The cheapest ways on from `seeds` (the edge the rider is on, ridden to an end, and its cost there), each reached
 * junction told to `settle` in order of cost plus `ahead`, until it answers true.
 *
 * Where a junction's movements have prices, what it costs to go on depends on the edge ridden in, so each edge into it
 * is a place of its own; at every other junction the cheapest way in serves them all. A rider never turns round at a
 * junction: with no such rule, a ride up the side street and back would pass for a cheap right turn in place of a hard
 * crossing. So a junction next to a priced one keeps its second cheapest way in too, for going back the way the
 * cheapest came.
 */
function search(
  g: CorridorGraph,
  w: OfflineWeights,
  seeds: readonly { ridden: Ridden; cost: number }[],
  ahead: (node: number) => number,
  settle: (node: number, cost: number, onto: (out: Ridden) => number, path: () => Found) => boolean,
  shut: (edge: number) => boolean = () => false,
): void {
  const nodeCount = g.nodes.length / 2;
  const seconds = g.turns ? priceSeconds(w.levelFactor, w.speedMps) : null;
  const turns = seconds ? g.turns : undefined;
  const slots = turns ? turns.start.length - 1 : 0;
  // Places: each junction, each edge into a priced one, and each junction's second way in.
  const second = nodeCount + slots;
  const places = turns ? second + nodeCount : nodeCount;
  const cost = new Float64Array(places).fill(Infinity);
  const via = new Int32Array(places).fill(-1); // the edge ridden in
  const from = new Int32Array(places).fill(-1); // the place before it
  const heap = new Heap();
  const { at: outAt, out } = adjacent(g);
  const endOf = (d: Ridden) => g.edges[(d >> 1) * EDGE_FIELDS + (d & 1 ? 0 : 1)];
  const slotOf = (d: Ridden) => (turns ? turns.slotAt[d] : 0);
  const put = (place: number, node: number, d: Ridden, before: number, c: number) => {
    cost[place] = c;
    via[place] = d;
    from[place] = before;
    heap.push(c + ahead(node), place);
  };
  const reach = (d: Ridden, before: number, c: number) => {
    const node = endOf(d);
    const slot = slotOf(d);
    if (slot) {
      if (c < cost[nodeCount + slot - 1]) put(nodeCount + slot - 1, node, d, before, c);
      return;
    }
    if (c < cost[node]) {
      const was = via[node];
      if (was >= 0 && was !== d && slotOf(d ^ 1) && cost[node] < cost[second + node]) put(second + node, node, was, from[node], cost[node]);
      put(node, node, d, before, c);
    } else if (via[node] !== d && slotOf(via[node] ^ 1) && c < cost[second + node]) put(second + node, node, d, before, c);
  };
  const turnS = (d: Ridden, next: Ridden): number => {
    const slot = slotOf(d);
    if (!slot || !turns || !seconds) return 0;
    for (let i = turns.start[slot - 1]; i < turns.start[slot]; i++) if (turns.out[i] === next) return seconds[turns.price[i]];
    return 0;
  };
  for (const seed of seeds) reach(seed.ridden, -1, seed.cost);
  while (heap.size) {
    const [f, place] = heap.pop() as [number, number];
    const d = via[place];
    const n = endOf(d);
    const c = cost[place];
    if (f > c + ahead(n) + 1e-9) continue;
    const path = (): Found => {
      const legs: Ridden[] = [];
      let p = place;
      for (; from[p] >= 0; p = from[p]) legs.unshift(via[p]);
      return { first: via[p], legs, s: legs.reduce((sum, leg) => sum + edgeCost(g, w, leg >> 1).s, 0) };
    };
    if (settle(n, c, (next) => (next === (d ^ 1) ? Infinity : turnS(d, next)), path)) return;
    // The second way in serves only the way back along the first.
    const only = place >= second ? via[n] ^ 1 : -1;
    for (let i = outAt[n]; i < outAt[n + 1]; i++) {
      const next = out[i];
      if (next === (d ^ 1) || (only >= 0 && next !== only) || shut(next >> 1)) continue;
      reach(next, place, c + edgeCost(g, w, next >> 1).cost + turnS(d, next));
    }
  }
}

function bearing(a: LonLat, b: LonLat): number {
  const [x, y] = toXY(a, b);
  return ((Math.atan2(x, y) * 180) / Math.PI + 360) % 360;
}

/** The movement for a change of direction (degrees, positive to the right), or null where it is not a turn said. */
export function movementFor(changeDeg: number): TurnMovement | null {
  const a = Math.abs(changeDeg);
  if (a < TURN_DEG) return null;
  if (a >= UTURN_DEG) return "uturn";
  if (a < SHARP_DEG) return changeDeg > 0 ? "bear_right" : "bear_left";
  return changeDeg > 0 ? "right" : "left";
}

/**
 * The way back to the planned `line` from `rider`, over the network: the cheapest at the ride's prices to any node on
 * the line at least JOIN_AHEAD_M past `progressM`, where a join further on is worth the planned riding it saves (at
 * the ride's paved speed and LTS 1). Null when the rider is not near the network or no join is reachable, `closed`
 * (the stretches the rider marked closed) never ridden.
 */
export function offlineWayBack(
  g: CorridorGraph,
  w: OfflineWeights,
  rider: LonLat,
  line: readonly LonLat[],
  progressM: number,
  closed: readonly (readonly LonLat[])[] = [],
): OfflineWayBack | null {
  if (!readableGraph(g) || line.length < 2 || !Number.isFinite(progressM) || !rider.every(Number.isFinite)) return null;
  const edgeCount = g.edges.length / EDGE_FIELDS;
  const nodeCount = g.nodes.length / 2;
  // The start: the nearest point of the nearest edge, its cost to each end by the share of the edge left.
  let start: { e: number; distM: number; fraction: number } | null = null;
  for (let e = 0; e < edgeCount; e++) {
    if (edgeFarFrom(g, e, rider, START_SNAP_M)) continue;
    const pts = edgePoints(g, e);
    const near = nearestOn(pts, rider);
    if (near.distM <= START_SNAP_M && (!start || near.distM < start.distM)) {
      start = { e, distM: near.distM, fraction: near.totalM > 0 ? near.alongM / near.totalM : 0 };
    }
  }
  if (!start) return null;
  const measured = measure(line);
  const fromM = progressM + JOIN_AHEAD_M;
  const lineEndM = measured[measured.length - 1];
  if (fromM > lineEndM) return null;
  // Each node on the line ahead (up to JOIN_WINDOW_M on), and where: each checked only against the segments near it.
  const toM = fromM + JOIN_WINDOW_M;
  const grid = lineGrid(line, measured, fromM, toM, rider);
  const joinAt = new Map<number, number>();
  for (let n = 0; n < nodeCount; n++) {
    const at = joinAlong(line, measured, fromM, toM, grid, nodeAt(g, n));
    if (at !== null) joinAt.set(n, at);
  }
  if (!joinAt.size) return null;
  // A join further along saves riding the planned line there: worth JOIN_SAVED_SHARE of its time at the paved speed.
  const savedPerM = JOIN_SAVED_SHARE / Math.max(w.speedMps, 0.1);
  const se = start.e * EDGE_FIELDS;
  const oneway = !!(g.edges[se + 4] & EDGE_ONEWAY);
  const startPts = edgePoints(g, start.e);
  const startNear = nearestOn(startPts, rider);
  const split = splitAt(startPts, startNear.alongM);
  const behind = split.before.slice().reverse();
  const shut = closedRoads(g, closed);
  // Forward to b: the share past the rider. Back to a: the share before, unless one-way (at
  // a junction with the road closed ahead, those few feet are walked).
  const seeds: { ridden: Ridden; cost: number; s: number }[] = [];
  const seed = (ridden: Ridden, share: number) => seeds.push({ ridden, ...edgeCost(g, w, start.e, share) });
  if (!shut.ahead(split.after)) seed(start.e * 2, 1 - start.fraction);
  if ((!oneway || (closed.length > 0 && startNear.alongM <= CLOSED_NEAR_M)) && !shut.ahead(behind)) seed(start.e * 2 + 1, start.fraction);
  const { at: outAt, out } = adjacent(g);
  // Stops once nothing cheaper can be found: a join's score is at least its cost less the most a join may save (the
  // whole window), so once the cheapest junction left costs that much more than the best join, none can beat it.
  const mostSaved = (Math.min(toM, lineEndM) - fromM) * savedPerM;
  let best: { score: number; node: number; path: Found } | null = null;
  search(
    g,
    w,
    seeds,
    () => 0,
    (n, c, onto, path) => {
      const joinedAt = joinAt.get(n);
      if (joinedAt !== undefined) {
        // With the turn onto the line there, where the line goes on over the network.
        let turn = Infinity;
        for (let i = outAt[n]; i < outAt[n + 1]; i++) {
          const next = joinAt.get(g.edges[(out[i] >> 1) * EDGE_FIELDS + (out[i] & 1 ? 0 : 1)]);
          if (next !== undefined && next > joinedAt) turn = Math.min(turn, onto(out[i]));
        }
        const score = c + (turn < Infinity ? turn : 0) - (joinedAt - fromM) * savedPerM;
        if (!best || score < best.score) best = { score, node: n, path: path() };
      }
      return !!best && c - mostSaved > best.score;
    },
    shut.edge,
  );
  const joined = best as { score: number; node: number; path: Found } | null;
  if (!joined) return null;
  const { first, legs, s: legsS } = joined.path;
  // The first stretch: from the rider along the start edge to the node the search set out from.
  const firstPts = first & 1 ? behind : split.after;
  const pieces: Piece[] = [{ pts: [rider, ...firstPts], e: start.e }];
  for (const leg of legs) pieces.push(ridden(g, leg));
  const path = pathOf(g, pieces);
  return {
    ...path,
    durationS: (seeds.find((x) => x.ridden === first)?.s ?? 0) + legsS + startNear.distM / Math.max(w.speedMps, 0.1),
    joinAtM: joinAt.get(joined.node) as number,
  };
}

/** One stretch of a path found: its points in the riding direction, and the network's edge it rides. */
interface Piece {
  pts: LonLat[];
  e: number;
}

function ridden(g: CorridorGraph, leg: Ridden): Piece {
  const pts = edgePoints(g, leg >> 1);
  return { pts: leg & 1 ? pts.reverse() : pts, e: leg >> 1 };
}

/** A path's line, turns, way to set off and worst level, from its stretches in order (the first starting at the rider). */
function pathOf(g: CorridorGraph, pieces: Piece[]): Omit<OfflineWayBack, "durationS" | "joinAtM"> & { spans: OfflineSpan[] } {
  const line: LonLat[] = pieces[0].pts.slice();
  for (const piece of pieces.slice(1)) line.push(...piece.pts.slice(1));
  // Where the rider sets off: the first piece, or the edge after it where that piece is under FIRST_TURN_M (the rider
  // is on a junction, so its turn is the way they set off, not a turn said).
  const opening = pieces.length > 1 && pathM(pieces[0].pts) < FIRST_TURN_M ? pieces[1] : pieces[0];
  const openPts = distinct(opening === pieces[0] ? opening.pts : [...pieces[0].pts, ...opening.pts]);
  const startBearingDeg = bearing(openPts[0], openPts[Math.min(openPts.length - 1, 1)]);
  // Turns: at each node between two edges, where the street changes or the direction turns by TURN_DEG or more.
  const turns: OfflineTurn[] = [];
  const spans: OfflineSpan[] = [];
  const spanOf = (piece: Piece, fromM: number, toM: number) => {
    const at = piece.e * EDGE_FIELDS;
    const level2 = g.edges[at + 3];
    const unpaved = !!(g.edges[at + 4] & EDGE_UNPAVED);
    const sidewalk = !!(g.edges[at + 4] & EDGE_SIDEWALK);
    const last = spans[spans.length - 1];
    if (last && last.level2 === level2 && last.unpaved === unpaved && !!last.sidewalk === sidewalk) last.toM = toM;
    else if (toM > fromM) spans.push({ fromM, toM, level2, unpaved, ...(sidewalk ? { sidewalk } : {}) });
  };
  // A stretch ridden for under half a metre (the rider standing on the junction its edge sets out from) is not ridden:
  // its level is not the path's worst. Our default.
  const ridden = (piece: Piece) => pathM(piece.pts) >= 0.5;
  let atM = pathM(pieces[0].pts);
  spanOf(pieces[0], 0, atM);
  let worst = ridden(pieces[0]) ? g.edges[pieces[0].e * EDGE_FIELDS + 3] : -1;
  for (let i = 1; i < pieces.length; i++) {
    const prev = pieces[i - 1];
    const cur = pieces[i];
    const curM = pathM(cur.pts);
    if (ridden(cur)) worst = Math.max(worst, g.edges[cur.e * EDGE_FIELDS + 3]);
    spanOf(cur, atM, atM + curM);
    // No turn said within FIRST_TURN_M of the rider: there the way in is the rider's own, not the network's (a rider
    // standing on a junction would hear a turn the start edge's direction made up). Nor onto the last few feet of a
    // path that ends partway along an edge it already rode (the same edge: no junction there).
    if (atM < FIRST_TURN_M || cur.e === prev.e) {
      atM += curM;
      continue;
    }
    const inPts = distinct(prev.pts);
    const outPts = distinct(cur.pts);
    const p0 = inPts[Math.max(0, inPts.length - 2)];
    const p1 = inPts[inPts.length - 1];
    const q1 = outPts[Math.min(1, outPts.length - 1)];
    let change = bearing(p1, q1) - bearing(p0, p1);
    if (change > 180) change -= 360;
    if (change < -180) change += 360;
    const prevName = nameOf(g, prev.e);
    const curName = nameOf(g, cur.e);
    const movement = movementFor(change) ?? (prevName !== curName && curName ? (change >= 0 ? "bear_right" : "bear_left") : null);
    if (movement) turns.push({ atM, movement, street: curName });
    atM += curM;
  }
  const distanceM = pathM(line);
  return {
    line,
    distanceM,
    turns,
    startStreet: nameOf(g, opening.e),
    startBearingDeg,
    worstLevel2: worst >= 0 ? worst : g.edges[pieces[0].e * EDGE_FIELDS + 3],
    spans: spans.length ? spans : [{ fromM: 0, toM: distanceM, level2: g.edges[pieces[0].e * EDGE_FIELDS + 3], unpaved: !!(g.edges[pieces[0].e * EDGE_FIELDS + 4] & EDGE_UNPAVED) }],
  };
}

/** A stretch of a path at one stress level (times 2, as the network's) and surface, in metres along it. */
export interface OfflineSpan {
  fromM: number;
  toM: number;
  level2: number;
  unpaved: boolean;
  /** A sidewalk or crosswalk ridden as one (EDGE_SIDEWALK); absent elsewhere. */
  sidewalk?: boolean;
}

// ---- Go with no signal: a new route, from a place to a place ------------------------------------------------------

/**
 * How far a place may be from a road in the network for a route planned offline to start or end there (about a
 * quarter mile): a destination such as a park or a store sits back from its road further than a rider does on a ride.
 * Our default, unmeasured.
 */
export const PLAN_SNAP_M = 400;

/** A route found on the phone, from one place to another: as a way back, with its stretches' levels. */
export interface OfflinePath extends Omit<OfflineWayBack, "joinAtM"> {
  spans: OfflineSpan[];
}

/** The nearest point of the network's nearest edge to `p`, within `maxM`: the edge, the distance and the share along it. */
function snap(g: CorridorGraph, p: LonLat, maxM: number): { e: number; distM: number; fraction: number; alongM: number } | null {
  let best: { e: number; distM: number; fraction: number; alongM: number } | null = null;
  const edgeCount = g.edges.length / EDGE_FIELDS;
  for (let e = 0; e < edgeCount; e++) {
    if (edgeFarFrom(g, e, p, best ? best.distM : maxM)) continue;
    const near = nearestOn(edgePoints(g, e), p);
    if (near.distM <= maxM && (!best || near.distM < best.distM)) {
      best = { e, distM: near.distM, fraction: near.totalM > 0 ? near.alongM / near.totalM : 0, alongM: near.alongM };
    }
  }
  return best;
}

/**
 * A route from `from` to `to` over the network, the cheapest at the ride's prices (each stretch's riding time times
 * its level's weight, and the junctions', as the way back prices them), found by A* (a straight line at the fastest speed never costs more
 * than any way there, so the first answer is the cheapest). It starts at `from` itself (the rider's place, off the
 * road perhaps) and ends on the road nearest `to`. Null where either is over PLAN_SNAP_M from the network, or no way
 * joins them (a one-way the wrong way, an island of roads).
 */
export function offlineRoute(g: CorridorGraph, w: OfflineWeights, from: LonLat, to: LonLat, snapM: number = PLAN_SNAP_M): OfflinePath | null {
  if (!readableGraph(g) || !from.every(Number.isFinite) || !to.every(Number.isFinite)) return null;
  const s = snap(g, from, snapM);
  const t = snap(g, to, snapM);
  if (!s || !t) return null;
  const edgeAt = (e: number) => e * EDGE_FIELDS;
  const ta = g.edges[edgeAt(t.e)];
  const tb = g.edges[edgeAt(t.e) + 1];
  const sOneway = !!(g.edges[edgeAt(s.e) + 4] & EDGE_ONEWAY);
  const tOneway = !!(g.edges[edgeAt(t.e) + 4] & EDGE_ONEWAY);
  const offS = s.distM / Math.max(w.speedMps, 0.1);
  // Both ends on one edge, the way there along it: a path of its own, without a search, where it is the cheapest.
  let direct: { cost: number; secs: number } | null = null;
  if (s.e === t.e && (t.fraction >= s.fraction || !sOneway)) {
    const part = edgeCost(g, w, s.e, Math.abs(t.fraction - s.fraction));
    direct = { cost: part.cost, secs: part.s };
  }
  const fastest = Math.max(w.speedMps, w.walkMps, w.speedMps * w.unpavedSpeedFactor, 0.1);
  const k = Math.cos((to[1] * Math.PI) / 180);
  const tx = to[0] / GRAPH_DEG;
  const ty = to[1] / GRAPH_DEG;
  // The least a node can still cost to the end: its straight line there at the fastest speed (less the end's snap,
  // since the path ends on the road, not at `to`).
  const ahead = (n: number) => {
    const dx = (g.nodes[n * 2] - tx) * GRAPH_DEG * 111_195 * k;
    const dy = (g.nodes[n * 2 + 1] - ty) * GRAPH_DEG * 111_195;
    return Math.max(0, Math.hypot(dx, dy) - t.distM) / fastest;
  };
  const part = (ridden: Ridden, share: number) => ({ ridden, ...edgeCost(g, w, ridden >> 1, share) });
  const seeds = [part(s.e * 2, 1 - s.fraction)];
  if (!sOneway) seeds.push(part(s.e * 2 + 1, s.fraction));
  // The end: from its edge's first node forward to the place, or from its second node back where it is not one-way.
  const ends = [{ node: ta, ...part(t.e * 2, t.fraction) }];
  if (!tOneway) ends.push({ node: tb, ...part(t.e * 2 + 1, 1 - t.fraction) });
  let best = direct ? direct.cost : Infinity;
  let bestEnd: { ridden: Ridden; s: number; path: Found } | null = null;
  search(g, w, seeds, ahead, (n, c, onto, path) => {
    if (c + ahead(n) >= best) return true;
    for (const end of ends) {
      if (end.node !== n) continue;
      const total = c + onto(end.ridden) + end.cost;
      if (total < best) {
        best = total;
        bestEnd = { ridden: end.ridden, s: end.s, path: path() };
      }
    }
    return false;
  });
  if (!Number.isFinite(best)) return null;
  const startPts = edgePoints(g, s.e);
  const startSplit = splitAt(startPts, s.alongM);
  const reached = bestEnd as { ridden: Ridden; s: number; path: Found } | null;
  if (!reached) {
    if (!direct) return null;
    // Along the one edge, from the rider's point to the end's.
    const endM = t.alongM;
    const forward = t.fraction >= s.fraction;
    const along = forward ? splitAt(startSplit.after, endM - s.alongM).before : splitAt(startSplit.before.slice().reverse(), s.alongM - endM).before;
    const path = pathOf(g, [{ pts: [from, ...along], e: s.e }]);
    return { ...path, durationS: direct.secs + offS };
  }
  const { first, legs, s: legsS } = reached.path;
  // The stretch from the rider to the end of the start's edge the search set out from.
  const firstPts = first & 1 ? startSplit.before.slice().reverse() : startSplit.after;
  const pieces: Piece[] = [{ pts: [from, ...firstPts], e: s.e }];
  for (const leg of legs) pieces.push(ridden(g, leg));
  // The last stretch: along the end's edge from the node reached to the place.
  const endPts = edgePoints(g, t.e);
  const endSplit = splitAt(endPts, t.alongM);
  pieces.push({ pts: reached.ridden & 1 ? endSplit.after.slice().reverse() : endSplit.before, e: t.e });
  const path = pathOf(g, pieces);
  return { ...path, durationS: (seeds.find((x) => x.ridden === first)?.s ?? 0) + legsS + reached.s + offS };
}

/** Under this far from the rider, a junction's turn is not said (about 30 ft). Our default, unmeasured. */
export const FIRST_TURN_M = 10;

/** The points with any within half a metre of the one before left out, so a bearing is never taken over nothing. */
function distinct(points: readonly LonLat[]): LonLat[] {
  const out: LonLat[] = [];
  for (const p of points) if (!out.length || haversineM(out[out.length - 1], p) >= 0.5) out.push(p);
  return out.length ? out : points.slice(0, 1);
}

function nameOf(g: CorridorGraph, e: number): string | null {
  const i = g.edges[e * EDGE_FIELDS + 5];
  return i >= 0 ? (g.names[i] ?? null) : null;
}

function pathM(points: readonly LonLat[]): number {
  let m = 0;
  for (let i = 1; i < points.length; i++) m += haversineM(points[i - 1], points[i]);
  return m;
}

/** A polyline split at `atM` along it: the points up to the split (ending there), and from it on (starting there). */
function splitAt(points: readonly LonLat[], atM: number): { before: LonLat[]; after: LonLat[] } {
  let along = 0;
  for (let i = 0; i + 1 < points.length; i++) {
    const seg = haversineM(points[i], points[i + 1]);
    if (along + seg >= atM) {
      const t = seg > 0 ? (atM - along) / seg : 0;
      const p: LonLat = [points[i][0] + t * (points[i + 1][0] - points[i][0]), points[i][1] + t * (points[i + 1][1] - points[i][1])];
      return { before: [...points.slice(0, i + 1), p], after: [p, ...points.slice(i + 1)] };
    }
    along += seg;
  }
  const last = points[points.length - 1];
  return { before: points.slice(), after: [last] };
}
