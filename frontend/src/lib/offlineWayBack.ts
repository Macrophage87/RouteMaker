/**
 * Off-grid riding in Ride (Stephen, 2026-11-12): the road network within a mile of the route, fetched with the
 * route's kept map (POST /api/offline/network), and, when a re-plan fails for want of a signal, the way back to the
 * planned line found on the phone (lib/offlineRouter.ts), made a route Ride rides like the server's way back: its
 * turns as cues, joined to the planned route where it meets it (lib/rejoin.ts joinRoutes). Said as approximate.
 *
 * Privacy: the request carries the route's line, as a route plan does; nothing about the rider. The network is kept
 * in memory for the ride only.
 */
import type { DescriptionEntry, RouteResponse, StressSpan } from "./api.ts";
import type { LonLat } from "./geo.ts";
import { METRES_PER_MILE } from "./format.ts";
import { turnWords } from "./navigate.ts";
import { EDGE_FIELDS, offlineWayBack, readableGraph, type CorridorGraph, type OfflineSpan, type OfflineWayBack, type OfflineWeights } from "./offlineRouter.ts";
import { continueWords, joinRoutes } from "./rejoin.ts";
import { thinForMatch } from "./gpxMatch.ts";
import { turnsOf } from "./turnPrices.ts";

/** The network and the ride's prices for it, as the API answers. */
export interface OfflineNetwork {
  graph: CorridorGraph;
  levelFactor: number[];
}

/** Riding speed offline, about 11 mph, and walking, about 3 mph. Our defaults, unmeasured; only the choice between ways uses them. */
export const OFFLINE_SPEED_MPS = 5;
export const OFFLINE_WALK_MPS = 1.3;
/** An unpaved stretch at this share of the paved speed. Our default, unmeasured. */
export const OFFLINE_UNPAVED_FACTOR = 0.8;

/** At most this many points of the route's line are sent: the server simplifies it anyway (core/offline_network.py SIMPLIFY_DEG), and a mile's
 * width either side hides the rest. Our default, unmeasured. */
export const OFFLINE_LINE_POINTS = 1500;
/** A busy server (429 or 503 with a Retry-After of at most OFFLINE_RETRY_MAX_S) is asked again after its wait, at
 * most this many times. Its slot is taken, as when the ride's own stress tiles are drawn at Start ride (about 10 s in
 * all), or its read of a new area ran too long (about 45 s). A longer wait (the per-minute count) is not waited out.
 * Our defaults. */
export const OFFLINE_RETRIES = 5;
export const OFFLINE_RETRY_MAX_S = 5;

/** The network around `line`, or null (no signal, not built yet, refused). Never throws. */
export async function fetchOfflineNetwork(
  line: readonly LonLat[],
  ride: { preset: string; stress?: number | null; carrying?: string | null },
  fetcher: typeof fetch = fetch,
  wait: (s: number) => Promise<void> = (s) => new Promise((done) => setTimeout(done, s * 1000)),
  wanted: () => boolean = () => true,
): Promise<OfflineNetwork | null> {
  try {
    const request = JSON.stringify({ line: thinForMatch(line, OFFLINE_LINE_POINTS), preset: ride.preset, stress: ride.stress ?? null, carrying: ride.carrying ?? null });
    let answer = await fetcher("/api/offline/network", { method: "POST", headers: { "Content-Type": "application/json" }, body: request });
    // Busy (the server fetches a few at a time), or its read ran too long: asked again after its Retry-After. Not built: not.
    for (let tries = 0; tries < OFFLINE_RETRIES && (answer.status === 429 || answer.status === 503); tries++) {
      const header = answer.headers.get("Retry-After")?.trim() ?? "";
      const after = Number(header);
      if (!header || !Number.isFinite(after) || after < 0 || after > OFFLINE_RETRY_MAX_S) break;
      await wait(after);
      if (!wanted()) return null;
      answer = await fetcher("/api/offline/network", { method: "POST", headers: { "Content-Type": "application/json" }, body: request });
    }
    if (!answer.ok) return null;
    const { turns, ...graph } = (await answer.json()) as Omit<CorridorGraph, "turns"> & { level_factor?: number[]; turns?: unknown };
    const levelFactor = graph.level_factor;
    if (!readableGraph(graph) || !Array.isArray(levelFactor)) return null;
    const priced = turnsOf(turns, graph.edges, EDGE_FIELDS, graph.nodes.length / 2);
    return { graph: { ...graph, ...(priced ? { turns: priced } : {}) }, levelFactor };
  } catch {
    return null;
  }
}

export function weightsOf(network: OfflineNetwork): OfflineWeights {
  return { speedMps: OFFLINE_SPEED_MPS, unpavedSpeedFactor: OFFLINE_UNPAVED_FACTOR, walkMps: OFFLINE_WALK_MPS, levelFactor: network.levelFactor };
}

function entry(fromM: number, toM: number, street: string | null, tier: number, turn: DescriptionEntry["turn"], text: string): DescriptionEntry {
  return { kind: "stretch", from_m: fromM, to_m: toM, from_mi: fromM / METRES_PER_MILE, to_mi: toM / METRES_PER_MILE, street, tier, facility: null, turn, text };
}

/** A level times 2 (as the network's) as a route's tier and half step; Avoid (10) is tier 5. */
export function tierOf(level2: number): { tier: number; half: boolean } {
  const capped = Math.max(2, Math.min(10, level2));
  return { tier: Math.floor(capped / 2), half: capped % 2 === 1 && capped < 10 };
}

/**
 * A path's stretches as the route's stress spans, `offset` metres along the route: one per stretch, so each is drawn in
 * its own level's colour (a calm path stays calm up to the busy crossing after it; the owner's ride, 2026-12-14), a
 * ridden sidewalk as grey concrete (`sidewalk`), as the server's are.
 */
export function stressSpansOf(spans: readonly OfflineSpan[], offset = 0): StressSpan[] {
  return spans.map((s) => {
    const { tier, half } = tierOf(s.level2);
    return {
      from_m: offset + s.fromM,
      to_m: offset + s.toM,
      tier,
      facility: null,
      unpaved: s.unpaved,
      ...(half ? { half: true } : {}),
      ...(s.sidewalk ? { sidewalk: true } : {}),
    };
  });
}

/** The description of a path found on the phone, `offset` metres along the route: a stretch per turn, each at the worst
 * level of the spans it rides (not the whole path's worst). */
export function stretchesOf(path: Pick<OfflineWayBack, "turns" | "distanceM" | "startStreet" | "worstLevel2" | "spans">, offset = 0): DescriptionEntry[] {
  const ends = [...path.turns.map((turn) => turn.atM), path.distanceM];
  const tierBetween = (from: number, to: number) =>
    tierOf(path.spans.filter((s) => s.toM > from && s.fromM < to).reduce((worst, s) => Math.max(worst, s.level2), 0) || path.worstLevel2).tier;
  let street = path.startStreet;
  const out = [entry(offset, offset + ends[0], street, tierBetween(0, ends[0]), null, continueWords(street))];
  path.turns.forEach((turn, i) => {
    street = turn.street;
    out.push(
      entry(offset + ends[i], offset + ends[i + 1], street, tierBetween(ends[i], ends[i + 1]), { movement: turn.movement, onto: street, control: null, severity: null }, turnWords(turn.movement, street)),
    );
  });
  return out;
}

/** The way back as a route of its own: its line, a stretch per turn with the turn's words, and a stress span per
 * stretch of the network it rides. */
export function offlineLeg(way: OfflineWayBack, planned: RouteResponse): RouteResponse {
  return {
    ...planned,
    geometry: { type: "LineString", coordinates: way.line.map((p) => [p[0], p[1]] as LonLat) },
    distance_m: way.distanceM,
    duration_s: way.durationS,
    leg_ends: undefined,
    description: stretchesOf(way),
    stress_spans: stressSpansOf(way.spans),
    trail_levels: [],
    trail_blazes: [],
    dirt_trails: false,
    dirt_closed: false,
    turns_at_m: null,
    offline: true,
  };
}

/**
 * With no signal off the route: the way back found on the phone, joined to the planned route where it meets it, or
 * null where the rider is off the network or no join is reachable. `kept` renumbers the planned route's kept points
 * as lib/rejoin.ts wayBackRoute does. Never along `closed`, the stretches the rider marked closed (lib/roadClosed.ts).
 */
export function offlineWayBackRoute(
  network: OfflineNetwork,
  planned: RouteResponse,
  here: LonLat,
  progressM: number,
  kept: readonly number[],
  closed: readonly (readonly LonLat[])[] = [],
): RouteResponse | null {
  const way = offlineWayBack(network.graph, weightsOf(network), here, planned.geometry.coordinates as LonLat[], progressM, closed);
  if (!way) return null;
  const renumber = new Map(kept.map((old, i) => [old, i + 1] as const));
  return joinRoutes(offlineLeg(way, planned), planned, way.joinAtM, renumber);
}
