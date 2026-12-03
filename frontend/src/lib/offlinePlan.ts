/**
 * Go with no signal (Stephen, 2026-12-03, the brainstorm's item 7: "Definitely like 7"): with a map for no signal kept
 * on the phone (lib/regionPack.ts), a new route is planned on the phone when the planner cannot be reached, over the
 * kept area's road network (lib/offlineRouter.ts offlineRoute), and shown as an "Offline route". It is never offered
 * while the planner answers: the phone's router has no junction prices, signal waits, turn prices or closures, so it is
 * rougher than the server's. Go asks the server again, quietly, once there is a signal, and the server's route replaces
 * it; a ride on it is planned again on the server as the signal comes back (RideMode's rough way back).
 *
 * No new control: Go behaves as it does with a signal, and one line says the route is the phone's.
 *
 * Privacy: map data only. The plan's points stay on the phone; nothing is kept or sent.
 */
import type { DescriptionEntry, RouteResponse, StressSpan } from "./api.ts";
import type { Dials } from "./dials.ts";
import { offersStopsAndTurns, startDials } from "./dials.ts";
import { METRES_PER_MILE } from "./format.ts";
import type { LonLat } from "./geo.ts";
import { t } from "./i18n.ts";
import { turnWords } from "./navigate.ts";
import { offlineRoute, type CorridorGraph, type OfflinePath, type OfflineSpan } from "./offlineRouter.ts";
import { OFFLINE_SPEED_MPS, OFFLINE_UNPAVED_FACTOR, OFFLINE_WALK_MPS } from "./offlineWayBack.ts";
import type { PresetId } from "./presets.ts";
import { covers, keptPacks, openPack, packFor, storedAreas, type OpenedPack, type PackStore } from "./regionPack.ts";
import { continueWords } from "./rejoin.ts";
import type { StressMetres } from "./stressBar.ts";

/** The one line Go shows with a route planned on the phone. */
export const OFFLINE_ROUTE_SAID = t("Offline route, planned on this phone. It does not know closures or traffic lights; it is planned again when there is a signal.");

/** While an offline route is shown, the planner is asked again this often (our default, unmeasured), and when the phone says it is back online. */
export const OFFLINE_RECHECK_MS = 60_000;

/**
 * Whether a plan can be planned on the phone: a bike of the rider's own (not on foot, a run, a share bike or transit,
 * which need the server's stations and timetables), from place to place (not a loop or a set distance, which the
 * server shapes).
 */
export function offlinePlannable(preset: PresetId, dials: Pick<Dials, "loop" | "targetDistanceM">, points: readonly LonLat[]): boolean {
  return offersStopsAndTurns(preset) && preset !== "mass-ride" && !dials.loop && dials.targetDistanceM == null && points.length >= 2;
}

/** The kept pack that holds every point of the plan, by the areas last listed; null when none does (or none is kept). */
export function packForPlan(points: readonly LonLat[]): string | null {
  const id = packFor(points[0]);
  if (!id) return null;
  const areas = storedAreas();
  // Areas not known (kept before they were listed): the search itself says whether the points are on its roads.
  if (!areas || !areas.areas[id]) return id;
  return points.every((p) => covers(id, p, areas)) ? id : null;
}

// One pack held at a time, opened the first time a plan needs it, let go once the planner answers again.
let held: { id: string; open: Promise<OpenedPack | null> } | null = null;

function opened(id: string, store?: PackStore): Promise<OpenedPack | null> {
  if (held?.id !== id) {
    const mine = { id, open: openPack(id, store) };
    held = mine;
    void mine.open.then((pack) => {
      if (!pack && held === mine) held = null;
    });
  }
  return held.open;
}

/** The kept pack covering `near` (the only one kept where none is known to), opened once and held, as a plan holds it;
 * null where none is kept. For a place search with no signal (lib/offlineSearch.ts). */
export function openKeptPack(near: LonLat | null | undefined, store?: PackStore): Promise<OpenedPack | null> | null {
  const id = packFor(near) ?? (keptPacks().length ? keptPacks()[0].id : null);
  return id ? opened(id, store) : null;
}

/** Let the held pack go (the planner answered): a phone with a signal never holds one in memory. */
export function releaseOfflinePack(): void {
  held = null;
  last = null;
}

// The last route planned, by its points, so asking again with no signal does not search again.
let last: { key: string; route: RouteResponse } | null = null;

function tierOf(level2: number): { tier: number; half: boolean } {
  const capped = Math.max(2, Math.min(10, level2));
  return { tier: Math.floor(capped / 2), half: capped % 2 === 1 && capped < 10 };
}

function entry(fromM: number, toM: number, street: string | null, tier: number, turn: DescriptionEntry["turn"], text: string): DescriptionEntry {
  return { kind: "stretch", from_m: fromM, to_m: toM, from_mi: fromM / METRES_PER_MILE, to_mi: toM / METRES_PER_MILE, street, tier, facility: null, turn, text };
}

/** The paths found for each leg, as a route the app shows and rides as it does the server's. */
export function offlineRouteResponse(paths: OfflinePath[], preset: PresetId): RouteResponse {
  const coordinates: LonLat[] = [];
  const legEnds: number[] = [];
  const spans: (OfflineSpan & { offset: number })[] = [];
  const description: DescriptionEntry[] = [];
  let offset = 0;
  let durationS = 0;
  for (const path of paths) {
    const pts = coordinates.length ? path.line.slice(1) : path.line;
    coordinates.push(...pts);
    legEnds.push(coordinates.length - 1);
    for (const span of path.spans) spans.push({ ...span, offset });
    const ends = [...path.turns.map((turn) => turn.atM), path.distanceM];
    // Each stretch's level: the worst of the spans it rides.
    const tierBetween = (from: number, to: number) =>
      tierOf(path.spans.filter((s) => s.toM > from && s.fromM < to).reduce((worst, s) => Math.max(worst, s.level2), 0) || path.worstLevel2).tier;
    let street = path.startStreet;
    description.push(entry(offset, offset + ends[0], street, tierBetween(0, ends[0]), null, continueWords(street)));
    path.turns.forEach((turn, i) => {
      street = turn.street;
      description.push(
        entry(offset + ends[i], offset + ends[i + 1], street, tierBetween(ends[i], ends[i + 1]), { movement: turn.movement, onto: street, control: null, severity: null }, turnWords(turn.movement, street)),
      );
    });
    offset += path.distanceM;
    durationS += path.durationS;
  }
  const stressSpans: StressSpan[] = spans.map((s) => {
    const { tier, half } = tierOf(s.level2);
    return { from_m: s.offset + s.fromM, to_m: s.offset + s.toM, tier, facility: null, unpaved: s.unpaved, ...(half ? { half: true } : {}) };
  });
  const stressM: StressMetres = {};
  for (const s of stressSpans) {
    const key = String(s.tier) as keyof StressMetres;
    stressM[key] = (stressM[key] ?? 0) + (s.to_m - s.from_m);
  }
  return {
    preset,
    variant: "standard",
    geometry: { type: "LineString", coordinates },
    distance_m: offset,
    duration_s: durationS,
    climb_m: 0,
    descent_m: 0,
    stress_m: stressM,
    stress_spans: stressSpans,
    leg_ends: legEnds,
    description,
    attribution: ["© OpenStreetMap contributors, ODbL"],
    offline: true,
  };
}

/**
 * The plan's route found on the phone, over the kept map for no signal that holds it; null where the plan is not one
 * the phone plans (offlinePlannable), no kept map holds it, the map cannot be opened, or a leg finds no way. Never throws.
 */
export async function planOffline(
  points: readonly LonLat[],
  preset: PresetId,
  dials: Pick<Dials, "loop" | "targetDistanceM"> & Partial<Pick<Dials, "stress" | "carrying">>,
  store?: PackStore,
): Promise<RouteResponse | null> {
  try {
    if (!offlinePlannable(preset, dials, points) || !keptPacks().length) return null;
    // The kept prices are each ride type's at its starting stress and load: a slider or load moved from them is not
    // planned on the phone, rather than planned busier than the rider asked (v0.34.0 review).
    const start = startDials(preset);
    if (dials.carrying != null && dials.carrying !== start.carrying) return null;
    if (dials.stress != null && dials.stress !== start.stress) return null;
    const id = packForPlan(points);
    if (!id) return null;
    // Keyed by the map too: a newer or another kept map plans afresh.
    const kept = keptPacks().find((k) => k.id === id);
    const key = JSON.stringify([points, preset, id, kept?.buildId ?? "", kept?.sha256 ?? ""]);
    if (last?.key === key) return last.route;
    const pack = await opened(id, store);
    if (!pack) return null;
    // Priced for the ride type chosen now: a pack kept without each ride type's prices plans only for Default, whose
    // prices it holds, so a Novice ride is never planned at Default's prices (v0.34.0 review).
    const factors = pack.levelFactors?.[preset] ?? (preset === "default" ? pack.levelFactor : null);
    if (!factors) return null;
    const route = planOn(pack.graph, factors, points, preset);
    if (route) last = { key, route };
    return route;
  } catch {
    return null;
  }
}

/** The route over one network: each leg from where the last one reached the road to the next point. */
export function planOn(graph: CorridorGraph, levelFactor: number[], points: readonly LonLat[], preset: PresetId): RouteResponse | null {
  const weights = { speedMps: OFFLINE_SPEED_MPS, unpavedSpeedFactor: OFFLINE_UNPAVED_FACTOR, walkMps: OFFLINE_WALK_MPS, levelFactor };
  const paths: OfflinePath[] = [];
  let from: LonLat = points[0];
  for (let i = 1; i < points.length; i++) {
    const path = offlineRoute(graph, weights, from, points[i]);
    if (!path) return null;
    paths.push(path);
    from = path.line[path.line.length - 1];
  }
  return offlineRouteResponse(paths, preset);
}

/** For tests: forget the held pack and the last route. */
export function forgetOfflinePlan(): void {
  held = null;
  last = null;
}

/** How long the quiet check waits for the planner before calling it out of reach (our default, unmeasured). */
export const REACH_TIMEOUT_MS = 8_000;

/**
 * Whether the planner answers now (GET /healthz, never cached by the app's worker, one `SELECT 1` on the server): the
 * quiet check before an offline route is planned again, so a phone still without a signal never shows the route as
 * being planned. Never throws.
 */
export async function plannerReachable(fetcher: typeof fetch = fetch, timeoutMs: number = REACH_TIMEOUT_MS): Promise<boolean> {
  const stop = new AbortController();
  const timer = setTimeout(() => stop.abort(), timeoutMs);
  try {
    const answer = await fetcher("/healthz", { cache: "no-store", signal: stop.signal });
    return answer.ok;
  } catch {
    return false;
  } finally {
    clearTimeout(timer);
  }
}
