/**
 * Go with no signal, or with the planner out (lib/plannerOut.ts) (Stephen, 2026-12-03, the brainstorm's item 7: "Definitely like 7"): with a fallback map kept
 * on the phone (lib/regionPack.ts), a new route is planned on the phone when the planner cannot be reached, over the
 * kept maps' road network (lib/offlineRouter.ts offlineRoute), and shown as "Fallback mode". It is never offered
 * while the planner answers: the phone's router has no junction prices, signal waits, turn prices or closures, so it is
 * rougher than the server's. Go asks the server again, quietly, once there is a signal, and the server's route replaces
 * it; a ride on it is planned again on the server as the signal comes back (RideMode's rough way back).
 *
 * Bikeshare is planned on the phone too, over the docks kept with the maps (lib/offlineShare.ts; Stephen, 2026-12-28).
 * A transit trip is not: a kept timetable could be old "and make you miss the last train". Own bike + transit to a
 * station is planned as the ride there; any other is refused in a line (transitSaid).
 *
 * No new control: Go behaves as it does with a signal, and one line, there for as long as it is so, says "Fallback mode".
 *
 * Privacy: map data only. The plan's points stay on the phone; nothing is kept or sent.
 */
import { unanswered, type BikeshareWalk, type DescriptionEntry, type RouteResponse, type RouteResult, type StressSpan } from "./api.ts";
import type { Bike, Dials } from "./dials.ts";
import { offersStopsAndTurns, partyOf, startDials } from "./dials.ts";
import { haversineM, type LonLat } from "./geo.ts";
import { t } from "./i18n.ts";
import { offlineRoute, type CorridorGraph, type OfflinePath } from "./offlineRouter.ts";
import { placesNear } from "./offlinePlaces.ts";
import { SHARE_MPS, shareTrip, walkOn, type ShareDials } from "./offlineShare.ts";
import { OFFLINE_SPEED_MPS, OFFLINE_UNPAVED_FACTOR, OFFLINE_WALK_MPS, stressSpansOf, stretchesOf } from "./offlineWayBack.ts";
import { plannerOut, plannerReachable } from "./plannerOut.ts";
import { isTransit, usesBikeshare, type PresetId } from "./presets.ts";
import { RAIL_STATIONS } from "./railData.ts";
import { groundKey, groundsForPlan, openedGround, type Ground, type OpenedPack } from "./openPacks.ts";
import { indexedDbStore, keptPacks, type PackStore } from "./regionPack.ts";
import type { StressMetres } from "./stressBar.ts";

// Loaded from here by the map's layers and the maps' own check, not as a chunk of its own: one more splits the first load's chunks and makes it larger.
export { keepPlaces, keptDocks, keptStops } from "./offlinePlaces.ts";

/** What Go shows after "Fallback mode" for as long as a route planned on the phone is on screen. */
export const OFFLINE_ROUTE_SAID = t("Planned on this phone, without closures or traffic lights. Checking every few minutes to switch back.");
/** The same, said as it comes on. */
export const FALLBACK_ROUTE_NOTICE = `${t("Fallback mode.")} ${OFFLINE_ROUTE_SAID}`;

/** A plan on a transit ride type, refused on the phone with a map kept: what it lacks, and on the rider's own bike what it can do. */
export const TIMES_SAID = t("Train and bus times need a connection.");
export const transitSaid = (preset: PresetId, points: readonly LonLat[]): string | null => (!isTransit(preset) || !groundsForPlan(points).length ? null : preset === "bike-transit" ? `${TIMES_SAID} ${t("You can plan a ride to a station.")}` : TIMES_SAID);

/** The line under "Fallback mode" for the route on screen. */
export const fallbackSaid = (route: Pick<RouteResponse, "preset">): string => (isTransit(route.preset) ? `${TIMES_SAID} ${OFFLINE_ROUTE_SAID}` : usesBikeshare(route.preset) ? `${t("Bike and dock counts unknown")}. ${OFFLINE_ROUTE_SAID}` : OFFLINE_ROUTE_SAID);

/**
 * While a fallback route is shown, the planner is asked again this often, and when the phone says it is back online;
 * twice as long after each time our server answered but could not plan, up to OFFLINE_RECHECK_MOST_MS, so a planner in
 * trouble is not pressed (our defaults, unmeasured).
 */
export const OFFLINE_RECHECK_MS = 60_000;
export const OFFLINE_RECHECK_MOST_MS = 300_000;
/** A signal that comes and goes says "online" each time: the planner is asked at most this often (our default, unmeasured). */
export const ONLINE_GAP_MS = 5_000;

/**
 * Whether a plan can be planned on the phone: a bike of the rider's own, from place to place (not a loop or a set
 * distance, which the server shapes); Bikeshare for one rider, with no stops; or own bike + transit, with no stops, which is
 * planned only to a station (toStation). Not on foot, a run or a Rebalance Ride, which needs live counts.
 */
export function offlinePlannable(preset: PresetId, dials: Pick<Dials, "loop" | "targetDistanceM" | "party">, points: readonly LonLat[]): boolean {
  if (preset === "bikeshare") return points.length === 2 && partyOf(dials) === 1 && !dials.loop;
  if (preset === "bike-transit") return points.length === 2 && !dials.loop;
  return offersStopsAndTurns(preset) && preset !== "mass-ride" && !dials.loop && dials.targetDistanceM == null && points.length >= 2;
}

// One network held at a time, opened the first time a plan or a place search needs it, let go once the planner answers again.
let opened: { store: PackStore; ground: ReturnType<typeof openedGround> } | null = null;

/** What `ground` opens (lib/openPacks.ts), held as a plan holds it. For a place search with no signal too (lib/offlineSearch.ts). */
export function openForPlan(ground: Ground, store: PackStore = indexedDbStore): Promise<OpenedPack | null> {
  if (opened?.store !== store) opened = { store, ground: openedGround(store) };
  return opened.ground.hold(ground);
}

/** Let the held network go (the planner answered): a phone with a signal never holds one in memory. */
export function releaseOfflinePack(): void {
  opened = null;
  last = null;
}

// The last route planned, by its points, so asking again with no signal does not search again.
let last: { key: string; route: RouteResponse } | null = null;

/** The paths found for each leg, as a route the app shows and rides as it does the server's. */
export function offlineRouteResponse(paths: OfflinePath[], preset: PresetId): RouteResponse {
  const coordinates: LonLat[] = [];
  const legEnds: number[] = [];
  const stressSpans: StressSpan[] = [];
  const description: DescriptionEntry[] = [];
  let offset = 0;
  let durationS = 0;
  for (const path of paths) {
    const pts = coordinates.length ? path.line.slice(1) : path.line;
    coordinates.push(...pts);
    legEnds.push(coordinates.length - 1);
    stressSpans.push(...stressSpansOf(path.spans, offset));
    description.push(...stretchesOf(path, offset));
    offset += path.distanceM;
    durationS += path.durationS;
  }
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
    phone_plan: true,
  };
}

/**
 * The plan's route found on the phone, over the kept fallback maps that hold it (lib/openPacks.ts
 * groundsForPlan); null where the plan is not one the phone plans (offlinePlannable), no kept maps hold it, they cannot
 * be opened, or a leg finds no way. Never throws.
 */
export async function planOffline(
  points: readonly LonLat[],
  preset: PresetId,
  dials: Pick<Dials, "loop" | "targetDistanceM" | "party"> & Partial<Pick<Dials, "stress" | "carrying">> & ShareDials,
  store?: PackStore,
): Promise<RouteResponse | null> {
  try {
    if (!offlinePlannable(preset, dials, points) || !keptPacks().length) return null;
    // The kept prices are each ride type's at its starting stress and load: a slider or load moved from them is not
    // planned on the phone, rather than planned busier than the rider asked (v0.34.0 review).
    const start = startDials(preset);
    if (dials.carrying != null && dials.carrying !== start.carrying) return null;
    if (dials.stress != null && dials.stress !== start.stress) return null;
    if (preset === "bike-transit" && !(await toStation(points[1]))) return null;
    // Bikeshare: the docks within a walk of either end (lib/offlineShare.ts has the reach).
    const docks = preset === "bikeshare" ? (await placesNear(points, SHARE_MILES)).docks : null;
    if (docks && !docks.length) return null;
    const { bike, pickupStation, dropoffStation, avoidStations } = dials;
    for (const ground of groundsForPlan(points)) {
      // Keyed by the map too: a newer or another kept map plans afresh.
      const key = JSON.stringify([points, preset, groundKey(ground), docks && [bike, pickupStation, dropoffStation, avoidStations]]);
      if (last?.key === key) return last.route;
      const pack = await openForPlan(ground, store);
      // Priced for the ride type chosen now: a pack kept without each ride type's prices plans only for Default, whose
      // prices it holds, so a Novice ride is never planned at Default's prices (v0.34.0 review).
      const factors = pack && (pack.levelFactors?.[preset] ?? (preset === "default" ? pack.levelFactor : null));
      const route =
        factors &&
        (docks
          ? shareTrip(pack.graph, points, docks, dials, (from, to, speedMps) => offlineRoute(pack.graph, weightsAt(factors, speedMps), from, to), (path) => offlineRouteResponse([path], preset))
          : planOn(pack.graph, factors, points, preset));
      if (!route) continue;
      last = { key, route };
      return route;
    }
    return null;
  } catch {
    return null;
  }
}

/** How far round the ends docks are read from: past offlineShare.ts's 3 km. */
const SHARE_MILES = 2;
/** A destination this near a station (its marker, an entrance, or the place the search gives it) is the station. Our default. */
const AT_STATION_M = 250;

/** Whether a place is a rail station or a ferry dock: Metro's and the Penn Line's in the app, or one kept with the maps. */
async function toStation(at: LonLat): Promise<boolean> {
  const near = (p: LonLat) => haversineM(p, at) <= AT_STATION_M;
  if (RAIL_STATIONS.some((s) => near(s.point) || s.entrances.some(near))) return true;
  return (await placesNear([at], 1)).stops.some((s) => !s.bus && near([s.lon, s.lat]));
}

/** On a ride, another drop-off dock with our server out of reach: the ride there and the walk on from it (`on`; null for none), both on the phone. Null where either has no way. */
export async function dockedOffline(here: LonLat, dock: LonLat, on: LonLat | null, preset: PresetId, bike: Bike): Promise<{ route: RouteResponse; walk: BikeshareWalk | null } | null> {
  const found = await planOffline([here, dock], preset, {});
  if (!found) return null;
  // At the share bike's pace, not the rider's own bike's.
  const route = { ...found, duration_s: (found.duration_s * OFFLINE_SPEED_MPS) / SHARE_MPS[bike] };
  if (!on) return { route, walk: null };
  for (const ground of groundsForPlan([dock, on])) {
    const pack = await openForPlan(ground);
    const walk = pack && walkOn(pack.graph, dock, on, "");
    if (walk) return { route, walk };
  }
  return null;
}

const weightsAt = (levelFactor: number[], speedMps = OFFLINE_SPEED_MPS) => ({ speedMps, unpavedSpeedFactor: OFFLINE_UNPAVED_FACTOR, walkMps: OFFLINE_WALK_MPS, levelFactor });

/** The route over one network: each leg from where the last one reached the road to the next point. */
export function planOn(graph: CorridorGraph, levelFactor: number[], points: readonly LonLat[], preset: PresetId): RouteResponse | null {
  const weights = weightsAt(levelFactor);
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

/** For tests: forget the held network and the last route. */
export const forgetOfflinePlan = releaseOfflinePack;

/**
 * While the phone's route is shown: the plan asked for again quietly (`ask`) once our server answers, every
 * OFFLINE_RECHECK_MS and as the phone says it is back online, and `back` given its answer when the planner plans or
 * refuses it: our server answering does not say that routing works. Returns what stops it.
 */
export function watchPlanner(ask: () => Promise<RouteResult | null>, back: (answer: RouteResult) => void, reachable: () => Promise<boolean> = plannerReachable, everyMs: number = OFFLINE_RECHECK_MS): () => void {
  let live = true;
  let checking = false;
  let gap = everyMs;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let askedAt = -Infinity;
  const again = (inMs = gap) => {
    clearTimeout(timer);
    if (live) timer = setTimeout(() => void check(), inMs);
  };
  const check = async () => {
    if (checking) return;
    checking = true;
    const there = navigator.onLine !== false && (await reachable());
    if (there) askedAt = Date.now();
    const answer = there && live ? await ask().catch(() => null) : null;
    checking = false;
    if (!live) return;
    if (answer && (answer.ok || !(unanswered(answer.error) || plannerOut(answer.error)))) {
      gap = everyMs;
      back(answer);
    } else if (there) gap = Math.min(gap * 2, OFFLINE_RECHECK_MOST_MS);
    again();
  };
  const onOnline = () => again(Math.max(0, askedAt + Math.min(ONLINE_GAP_MS, everyMs) - Date.now()));
  window.addEventListener("online", onOnline);
  again();
  return () => {
    live = false;
    clearTimeout(timer);
    window.removeEventListener("online", onOnline);
  };
}
