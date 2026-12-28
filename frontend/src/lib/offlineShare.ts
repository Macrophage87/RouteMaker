/**
 * A Bikeshare trip planned on the phone (Stephen, 2026-12-28, "yes" to: "the phone plans the walk to a dock, the ride, and
 * the walk from the last dock. If that dock is empty or full, you'd pick the next nearest one"): over the kept fallback
 * maps (lib/offlinePlan.ts) and the docks kept with them (lib/offlinePlaces.ts).
 *
 * Docks are picked as core/bikeshare.py picks them where it has no counts: at each end the few that cost least by the
 * walk plus the riding they add, then the quickest pair. The walks are found on the map, so a dock across a river is as
 * far as the bridge makes it; only the ride is estimated to pick the pair. One system for the whole trip, a
 * dock at each end, the counts unknown and said so. One rider, no stops.
 */
import type { BikeshareOption, BikeshareOptionEnd, BikesharePlan, BikeshareStop, BikeshareWalk, RouteResponse, WalkTurn } from "./api.ts";
import type { Bike, Dials } from "./dials.ts";
import { formatDuration } from "./format.ts";
import { haversineM, type LonLat } from "./geo.ts";
import { t } from "./i18n.ts";
import type { KeptDock } from "./offlinePlaces.ts";
import { offlineRoute, type CorridorGraph, type OfflinePath } from "./offlineRouter.ts";

/** core/bikeshare.py's own figures. */
const WALK_MPS = 4.8 / 3.6;
const SEARCH_RADIUS_M = 3000;
const DOCKS_EACH_END = 3;
/** The nearest docks in a straight line whose walks are found, to pick those from. Our default, unmeasured. */
const DOCKS_WALKED = 6;
const MIN_RIDE_M = 50;
const DETOUR = 1.3;
const DOCK_S = 90;
const ON_THE_WAY_M = 50;
/** core/presets.py BIKESHARE_BIKES. */
export const SHARE_MPS: Record<Bike, number> = { classic: 13 / 3.6, ebike: 20 / 3.6 };

export type ShareDials = Partial<Pick<Dials, "bike" | "pickupStation" | "dropoffStation" | "avoidStations">>;

const walkS = (m: number) => (m * DETOUR) / WALK_MPS;
const addedM = (dock: LonLat, point: LonLat, other: LonLat) => Math.max(0, haversineM(dock, other) - haversineM(point, other));

interface Pair {
  from: KeptDock;
  to: KeptDock;
  s: number;
}

/**
 * The pairs of docks to try, quickest first; none where an end has no dock in reach. `toStart` and `fromEnd`: the seconds
 * to walk to a dock and on from one, Infinity for no way.
 */
export function dockPairs(
  start: LonLat,
  end: LonLat,
  docks: readonly KeptDock[],
  dials: ShareDials,
  toStart: (dock: KeptDock) => number = (dock) => walkS(haversineM(start, dock.at)),
  fromEnd: (dock: KeptDock) => number = (dock) => walkS(haversineM(dock.at, end)),
): Pair[] {
  const bike = dials.bike ?? "classic";
  const avoid = new Set(dials.avoidStations);
  const usable = docks.filter((d) => !avoid.has(d.id) && (bike === "ebike" ? d.system.ebikes : d.system.classic));
  const near = (list: readonly KeptDock[], at: LonLat) => list.map((dock) => ({ dock, m: haversineM(at, dock.at) })).sort((a, b) => a.m - b.m);
  // The system local to the start.
  const first = near(usable, start)[0];
  if (!first) return [];
  const local = usable.filter((d) => d.system.id === first.dock.system.id);
  /** The docks near `at` in walking reach, the shortest walk first. */
  const walkable = (at: LonLat, seconds: (dock: KeptDock) => number) =>
    near(local, at)
      .filter(({ m }) => m <= SEARCH_RADIUS_M)
      .slice(0, DOCKS_WALKED)
      .map(({ dock }) => ({ dock, s: seconds(dock) }))
      .filter(({ s }) => s <= walkS(SEARCH_RADIUS_M))
      .sort((a, b) => a.s - b.s);
  const best = (at: LonLat, other: LonLat, chosen: string | undefined, seconds: (dock: KeptDock) => number): KeptDock[] =>
    chosen
      ? local.filter((d) => d.id === chosen)
      : walkable(at, seconds)
          .map(({ dock, s }) => ({ dock, s: s + walkS(addedM(dock.at, at, other)) }))
          .sort((a, b) => a.s - b.s)
          .slice(0, DOCKS_EACH_END)
          .map(({ dock }) => dock);
  // At a dock that is not working: the closest other one (core/bikeshare.py closest_start).
  const starts = avoid.size && !dials.pickupStation ? walkable(start, toStart).slice(0, 1).map(({ dock }) => dock) : best(start, end, dials.pickupStation, toStart);
  const ends = best(end, start, dials.dropoffStation, fromEnd);
  const pairs: Pair[] = [];
  for (const from of starts) {
    for (const to of ends) {
      const rideM = haversineM(from.at, to.at);
      if (from.id === to.id || rideM < MIN_RIDE_M) continue;
      const s = toStart(from) + DOCK_S + (rideM * DETOUR) / SHARE_MPS[bike] + fromEnd(to);
      if (s < Infinity) pairs.push({ from, to, s });
    }
  }
  return pairs.sort((a, b) => a.s - b.s);
}

function pointAt(line: readonly LonLat[], atM: number): LonLat {
  let along = 0;
  for (let i = 1; i < line.length; i++) {
    along += haversineM(line[i - 1], line[i]);
    if (along >= atM) return line[i];
  }
  return line[line.length - 1];
}

/** A walk over the kept map, to `to` itself; null where there is no way on foot. */
export function walkOn(graph: CorridorGraph, from: LonLat, to: LonLat, name: string): BikeshareWalk | null {
  const path = offlineRoute(graph, { speedMps: WALK_MPS, unpavedSpeedFactor: 1, walkMps: WALK_MPS, levelFactor: Array(11).fill(1), onFoot: true }, from, to);
  if (!path) return null;
  const lastM = haversineM(path.line[path.line.length - 1], to);
  const turns = path.turns.map((turn): WalkTurn => ({ movement: turn.movement, street: turn.street, point: pointAt(path.line, turn.atM) }));
  return { geometry: { type: "LineString", coordinates: [...path.line, to] }, distance_m: path.distanceM + lastM, duration_s: path.durationS + lastM / WALK_MPS, to: name, turns };
}

const minutes = (s: number) => Math.max(1, Math.round(s / 60));
const stopOf = (dock: KeptDock): BikeshareStop => ({ kind: "dock", name: dock.name, lon: dock.at[0], lat: dock.at[1], station_id: dock.id, availability: "unknown", bikes_available: null, classic_available: null, ebikes_available: null, docks_available: null });

/**
 * The trip over one network: `ride` finds the way between two docks at the ride type's prices, and `made` makes it a
 * route. Null where no pair of docks can be walked to and ridden between.
 */
export function shareTrip(
  graph: CorridorGraph,
  points: readonly LonLat[],
  docks: readonly KeptDock[],
  dials: ShareDials,
  ride: (from: LonLat, to: LonLat, speedMps: number) => OfflinePath | null,
  made: (path: OfflinePath) => RouteResponse,
): RouteResponse | null {
  const [start, end] = [points[0], points[points.length - 1]];
  const bike = dials.bike ?? "classic";
  const walks = new Map<string, BikeshareWalk | null>();
  const walk = (key: string, find: () => BikeshareWalk | null) => {
    if (!walks.has(key)) walks.set(key, find());
    return walks.get(key) ?? null;
  };
  const toStart = (dock: KeptDock) => walk(`>${dock.id}`, () => walkOn(graph, start, dock.at, dock.name));
  const fromEnd = (dock: KeptDock) => walk(`<${dock.id}`, () => walkOn(graph, dock.at, end, "your destination"));
  const pairs = dockPairs(start, end, docks, dials, (d) => toStart(d)?.duration_s ?? Infinity, (d) => fromEnd(d)?.duration_s ?? Infinity);
  for (const pair of pairs) {
    const { from, to } = pair;
    const walkStart = toStart(from);
    const walkEnd = fromEnd(to);
    const path = walkStart && walkEnd && ride(from.at, to.at, SHARE_MPS[bike]);
    if (!walkStart || !walkEnd || !path) continue;
    const route = made(path);
    const walk_s = walkStart.duration_s + walkEnd.duration_s;
    const total_s = walk_s + DOCK_S + route.duration_s;
    const steps = stepsOf(from.name, to.name, bike, walkStart.duration_s, route.duration_s, walkEnd.distance_m);
    // The whole way on foot, where that could be as quick.
    const direct = haversineM(start, end) / WALK_MPS <= total_s ? walkOn(graph, start, end, "your destination") : null;
    const quicker = direct && direct.duration_s <= total_s ? { distance_m: direct.distance_m, duration_s: direct.duration_s } : null;
    const optionEnd = (dock: KeptDock, at: LonLat, other: LonLat, { distance_m: walk_m, duration_s: walk_s }: BikeshareWalk): BikeshareOptionEnd => {
      const extra_m = addedM(dock.at, at, other);
      return { ...stopOf(dock), walk_m, walk_s, extra_m, on_the_way: extra_m < ON_THE_WAY_M, way_text: "" };
    };
    const options = [pair, ...pairs.filter((p) => p !== pair)].slice(0, 3).map((p, i): BikeshareOption => {
      const ride_m = i ? haversineM(p.from.at, p.to.at) * DETOUR : route.distance_m;
      const pickup = optionEnd(p.from, start, end, toStart(p.from)!);
      const dropoff = optionEnd(p.to, end, start, fromEnd(p.to)!);
      return {
        rank: i + 1,
        chosen: i === 0,
        pickup,
        dropoff,
        pickup_station: p.from.id,
        dropoff_station: p.to.id,
        ending: "dock",
        ride_m,
        total_s: i ? p.s : total_s,
        estimated: i > 0,
        cost_m: pickup.walk_m + pickup.extra_m + dropoff.walk_m + dropoff.extra_m,
        text: `${p.from.name}, ${p.to.name}, ${formatDuration(i ? p.s : total_s)}`,
      };
    });
    const plan: BikesharePlan = {
      bike,
      ending: "dock",
      start: stopOf(from),
      end: stopOf(to),
      walk_start: walkStart,
      walk_end: walkEnd,
      ride_m: route.distance_m,
      ride_s: route.duration_s,
      walk_m: walkStart.distance_m + walkEnd.distance_m,
      walk_s,
      dock_s: DOCK_S,
      total_s,
      availability: "unknown",
      // As a system with no live counts (Richmond's): its note says what to do at an empty dock, and no list of docks by count is offered.
      counts_published: false,
      operator: from.system.id,
      endings: [{ kind: "dock", offered: true, chosen: true, reason: null, reason_text: null, fee: null, fee_text: null, walk_m: walkEnd.distance_m, text: steps[1].text }],
      pricing: [],
      pricing_note: null,
      steps,
      summary: steps.map((step) => step.text).join(" "),
      notes: [t("Bike counts unknown. No bike or space there? Press Dock not working."), ...(quicker ? ["walk_instead"] : [])],
      note_kinds: ["counts", ...(quicker ? ["walk_instead"] : [])],
      walk_instead: quicker,
      // A pair asked for is answered alone, as the server does.
      options: dials.pickupStation && dials.dropoffStation ? options.slice(0, 1) : options,
      credit: from.system.name,
    };
    return { ...route, bikeshare: plan };
  }
  return null;
}

function stepsOf(from: string, to: string, bike: Bike, walkSeconds: number, rideSeconds: number, walkOnM: number): BikesharePlan["steps"] {
  const m = minutes(walkSeconds);
  return [
    { kind: "walk", text: bike === "ebike" ? t("Walk {m} min to the bikeshare dock at {place} and take an e-bike.", { m, place: from }) : t("Walk {m} min to the bikeshare dock at {place} and take a classic bike.", { m, place: from }) },
    { kind: "ride", text: t("Ride the bikeshare bike {m} min and dock it at {place}.", { m: minutes(rideSeconds), place: to }) },
    { kind: "walk", text: t("Walk {m} min.", { m: minutes(walkOnM / WALK_MPS) }) },
  ];
}
