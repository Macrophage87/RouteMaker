/**
 * A share bike's planned docks watched with live counts (Stephen, 2026-12-12: yes to watching the docks on a
 * Bikeshare or Bikeshare + 🚶🚆🚌 ride). Every DOCK_WATCH_MS, only while its leg is under way:
 *
 * - On the walk to the pick-up dock: no bike of the planned kind there now (classic or e-bike), and the trip is
 *   planned again from where the rider is (App.tsx), so the server picks a dock that has one: "No classic bikes at
 *   X now: changed to Y." Where nothing better is found, the first half alone is said.
 * - On the share bike, riding to the drop-off dock: no free slot there now, and the ride goes to the dock with room
 *   nearest that one, not the rider (lib/rideDock.ts findDock's `full`): "No free slots at X now."
 *   The bike leg then ends there (`tripDockedAt`), the walk on planned again from it; where that cannot be had, the
 *   dock is a stop on the way, as the dock button's is.
 *
 * Also looked at as the walk to the pick-up starts, near it (NEAR_DOCK_M) and once at it, where the riders' own bikes then leave, and once near the drop-off
 * (DROPOFF_NEAR_M): a count is at most two minutes old at either. After arriving, the dock button stays until the
 * rider has walked off (tripRide.ts dockLeaveStep).
 *
 * A party (Stephen, 2026-12-12; lib/dials.ts `party`) wants a bike and a slot for each: a pick-up dock with fewer bikes of
 * the kind than the party, or a drop-off with fewer free slots, is as short as an empty or full one ("Only 2 classic
 * bikes available at X now.").
 *
 * Each dock is told of once (no nagging); one that has bikes or room again before then is never told of. An
 * e-bike taken or left outside a dock has no dock to watch. A count that cannot be had (no answer, the feed down or
 * stale, the dock not found, its counts unknown) is skipped silently. A closed dock has no bike and no slot.
 *
 * The counts are GET /api/bikeshare/docks's, the map's own (lib/bikeshareDocks.ts); the server keeps the operator's
 * feed for 60 s (src/core/gbfs.py), so a look more often would see the same counts.
 *
 * Plain data in, plain data out, so node --test runs all of it.
 */
import { requestRoute, type BikeshareWalk, type RouteResult, type RouteResponse } from "./api.ts";
import { docksPath, type DockInfo, type DocksAnswer } from "./bikeshareDocks.ts";
import type { Bike, Dials } from "./dials.ts";
import { formatDistance, spokenDistance } from "./format.ts";
import { haversineM, type LonLat } from "./geo.ts";
import { t } from "./i18n.ts";
import { walkPart, type OnwardPart } from "./onward.ts";
import { legDials, walkToText, type RideTrip } from "./rideTrip.ts";
import { transitOf } from "./transit.ts";

/** How often the dock is looked at: the server's feed cache is 60 s. */
export const DOCK_WATCH_MS = 60_000;
/** The pick-up dock is looked at once more this near it, so a count just gone is not missed. Our default (unmeasured). */
export const NEAR_DOCK_M = 100;
/** The drop-off looked at once more with this much of the ride left (0.25 mi): our default (unmeasured). */
export const DROPOFF_NEAR_M = 400;
/** A dock of the same name this near the planned point is the planned dock: our default (unmeasured). */
export const SAME_NAME_M = 150;
/** With no dock of that name, the nearest this near is: a dock's own point and the line's end differ by a snap. Our default (unmeasured). */
export const SAME_PLACE_M = 30;

/** A dock the ride plans to use: where it is and its name. */
export interface WatchedDock {
  at: LonLat;
  name: string;
}

/** A share bike's planned docks, each null where it is not a dock (an e-bike outside a dock), and the bike's kind. */
export interface ShareDocks {
  bike: Bike;
  pickup: WatchedDock | null;
  dropoff: WatchedDock | null;
  /** We have no counts of the system (Richmond's): its docks are not looked at, only Dock not working changes one. */
  uncounted?: boolean;
  /** The system's id, where the plan says it: a dock not looked at still has its app or live map (RideDockActions.tsx). */
  operator?: string;
}

/** The drop-off changed on the way: the dock, the ride to it and the walk on from it. */
export interface NewDropoff {
  to: WatchedDock;
  route: RouteResponse;
  points: LonLat[];
  walk: { part: OnwardPart; metres: number } | null;
}

/** A trip's share bike under way, kept on the device with the ride left going (lib/rideResume.ts). */
export interface LeftBike {
  undockAt: number;
  dock?: NewDropoff;
  /** Docked at the changed drop-off and walked away from: kept for the walk on from it. */
  off?: true;
}

export type DockLeg = "pickup" | "dropoff";

/** Which dock is watched now: the pick-up on the walk to it, the drop-off while riding to it; none after arrival. */
export function watchedLeg(docks: ShareDocks | null | undefined, walking: boolean, arrived: boolean): DockLeg | null {
  if (!docks) return null;
  if (walking) return docks.pickup ? "pickup" : null;
  return !arrived && docks.dropoff ? "dropoff" : null;
}

/** The key a dock is told of once by. */
export function dockKey(leg: DockLeg, dock: WatchedDock): string {
  return `${leg}:${dock.name}:${dock.at[0].toFixed(4)},${dock.at[1].toFixed(4)}`;
}

/** The answer's dock that is the planned one: by its name near the planned point, else the nearest right there. */
export function findWatched(dock: WatchedDock, docks: readonly DockInfo[]): DockInfo | null {
  let named: DockInfo | null = null;
  let nearest: DockInfo | null = null;
  let namedM = SAME_NAME_M;
  let nearestM = SAME_PLACE_M;
  for (const d of docks) {
    const m = haversineM(dock.at, [d.lon, d.lat]);
    if (d.name === dock.name && m <= namedM) {
      named = d;
      namedM = m;
    }
    if (m <= nearestM) {
      nearest = d;
      nearestM = m;
    }
  }
  return named ?? nearest;
}

/** What the leg needs counted at the dock now: bikes of the kind to take, or free slots to return to; none at a closed dock, null where unknown. */
export function dockCount(found: DockInfo | null, leg: DockLeg, bike: Bike): number | null {
  if (!found) return null;
  if (found.closed) return 0;
  const n = leg === "dropoff" ? found.docks : (bike === "ebike" ? found.ebikes : found.classic) ?? found.bikes;
  return typeof n === "number" ? n : null;
}

/** Whether the dock is short of what the leg needs now: fewer bikes of the kind, or free slots, than the party. Unknown: false. */
export function dockOut(found: DockInfo | null, leg: DockLeg, bike: Bike, party = 1): boolean {
  const n = dockCount(found, leg, bike);
  return n !== null && n < Math.max(1, party);
}

/** The small box asked for around the planned dock, at the map's dock zoom. */
export function watchPath(dock: WatchedDock): string | null {
  const [lon, lat] = dock.at;
  return docksPath({ west: lon - 0.003, south: lat - 0.002, east: lon + 0.003, north: lat + 0.002 }, 15);
}

/**
 * One look at the planned dock: when it is short now for the `party` (dockOut) and not told of before (`told`, which
 * this adds it to), what is left there (0 for none); null otherwise, a failed look included. `counted`: given what is
 * there at each good look, told of or not (the card's count). `seen`: given the feed's own dock (its id, its system).
 */
export async function dockRunOut(
  leg: DockLeg,
  dock: WatchedDock,
  bike: Bike,
  told: Set<string>,
  docks: (path: string) => Promise<DocksAnswer | null>,
  party = 1,
  counted?: (n: number) => void,
  seen?: (found: DockInfo) => void,
): Promise<number | null> {
  const key = dockKey(leg, dock);
  if (told.has(key) && !counted) return null;
  const path = watchPath(dock);
  const answer = path ? await docks(path).catch(() => null) : null;
  const there = answer ? findWatched(dock, answer.docks) : null;
  if (there) seen?.(there);
  // Only live counts: a stale feed's (the operator's last word is old) could send the rider away from a dock that has bikes.
  if (!answer || answer.availability !== "live") return null;
  const n = dockCount(there, leg, bike);
  if (n !== null) counted?.(n);
  if (told.has(key) || !dockOut(there, leg, bike, party)) return null;
  told.add(key);
  return n;
}

/** "2 classic bikes available", "1 free slot": a count a party is short of, in the plan's own words (lib/bikeshare.ts). */
export function leftWords(left: number, bike: Bike, leg: DockLeg): string {
  if (leg === "dropoff") return left === 1 ? t("1 free slot") : t("{n} free slots", { n: left });
  if (bike === "ebike") return left === 1 ? t("1 e-bike available") : t("{n} e-bikes available", { n: left });
  return left === 1 ? t("1 classic bike available") : t("{n} classic bikes available", { n: left });
}

/** "No classic bikes at 15th & P St NW now."; for a party with some left, "Only 2 classic bikes available at X now." */
export function pickupOutSaid(dock: string, bike: Bike, left = 0): string {
  if (left > 0) return t("Only {count} at {dock} now.", { count: leftWords(left, bike, "pickup"), dock });
  return bike === "ebike" ? t("No e-bikes at {dock} now.", { dock }) : t("No classic bikes at {dock} now.", { dock });
}

/** The rider says a dock is not working (Stephen, 2026-12-25): another looked for, and what came of it. */
export const NEXT_DOCK_FINDING = t("Finding another dock.");
export const NEXT_DOCK_NONE = t("No other dock found.");
export const nextDockSaid = (place: string): string => t("Changed to {place}.", { place });

/** One sentence, as the ride's start note's toast shows only the first: "No classic bikes at X now: changed to Y." */
export function pickupChangedSaid(dock: string, bike: Bike, place: string, left = 0): string {
  if (left > 0) return t("Only {count} at {dock} now: changed to {place}.", { count: leftWords(left, bike, "pickup"), dock, place });
  return bike === "ebike"
    ? t("No e-bikes at {dock} now: changed to {place}.", { dock, place })
    : t("No classic bikes at {dock} now: changed to {place}.", { dock, place });
}

/** "No free slots at 15th & P St NW now."; for a party with some left, "Only 2 free slots at X now." */
export function dropoffFullSaid(dock: string, left = 0): string {
  if (left > 0) return t("Only {count} at {dock} now.", { count: leftWords(left, "classic", "dropoff"), dock });
  return t("No free slots at {dock} now.", { dock });
}

/**
 * The trip planned again from where the rider is starts somewhere else: the new start's name, or null where it is
 * the same dock (the counts may have changed back) or has no walk to a start.
 */
export function movedPickup(was: WatchedDock, approach: { at: LonLat; name: string | null } | null | undefined): string | null {
  if (!approach?.name) return null;
  if (approach.name === was.name || haversineM(approach.at, was.at) <= SAME_PLACE_M) return null;
  return approach.name;
}

/**
 * The walk on from a new drop-off dock, from a Walk answer (its line is the walk; its route-line step has the turns):
 * a part to follow after the bike is docked, going `to` where the planned walk went. Null where it has no line.
 */
export function walkOnFrom(route: RouteResponse, to: string | null): { part: OnwardPart; metres: number } | null {
  const plan = transitOf(route);
  const step = plan?.steps.find((s) => s.route_line) ?? null;
  const coordinates = route.geometry.coordinates as LonLat[];
  if (coordinates.length < 2) return null;
  const part = walkPart({ coordinates, turns: step?.turns ?? [], to }, route.duration_s);
  return part ? { part, metres: route.distance_m } : null;
}

/** The same, from a walk found on the phone (lib/offlinePlan.ts dockedOffline). */
export function walkOnOf(walk: BikeshareWalk, to: string | null): { part: OnwardPart; metres: number } | null {
  const part = walkPart({ coordinates: walk.geometry.coordinates, turns: walk.turns ?? [], to }, walk.duration_s);
  return part ? { part, metres: walk.distance_m } : null;
}

/** The walk on from a new drop-off dock, asked of the planner on Walk, for now (`legDials`), the line alone. */
export function askWalkOn(from: LonLat, to: LonLat, dials: Dials): Promise<RouteResult> {
  return requestRoute([from, to], "walk", { dials: legDials({ ...dials, loop: false }, "walk"), routeOnly: true });
}

/** Where the walk after the planned drop-off goes: the first walk after the line's end, else the dock itself (no walk on). */
export function walkOnTo(trip: Pick<RideTrip, "onward">, was: WatchedDock): { at: LonLat; to: string | null } {
  const first = trip.onward?.[0];
  if (first?.kind === "walk") return { at: first.model.coordinates[first.model.coordinates.length - 1], to: first.to };
  return { at: was.at, to: null };
}

/**
 * The trip as it is once the planned drop-off is full and the bike leg ends at `dock` instead: the dock named in the
 * finish (and the boarding note), the walk on from it in place of the planned one, and the new dock watched in turn.
 * `walkWords`: a Bikeshare trip's finish, which says the walk's distance ("Walk 0.2 mi to the finish."); a transit
 * trip's keeps its own steps after the dock, but its walk's planned minutes were the other dock's: the new walk's distance.
 */
export function tripDockedAt(trip: RideTrip, was: WatchedDock, dock: WatchedDock, walk: { part: OnwardPart; metres: number } | null, walkWords: boolean): RideTrip {
  const onward = trip.onward ?? [];
  const before = t("Dock at {place}.", { place: was.name });
  const now = t("Dock at {place}.", { place: dock.name });
  const reword = (text: string, far: string) => {
    if (!text.startsWith(before)) return text;
    if (walkWords) return walk && walk.metres > 0 ? `${now} ${t("Walk {distance} to the finish.", { distance: far })}` : now;
    const rest = text.slice(before.length);
    const on = onward[0]?.kind === "walk" ? onward[0].to : null;
    if (!trip.leadWalk || !on) return `${now}${rest}`;
    return `${now}${rest.replace(trip.leadWalk, () => walkToText(on, walk && walk.metres > 0 ? far : ""))}`;
  };
  const metres = walk?.metres ?? 0;
  const finish = trip.finish ? { shown: reword(trip.finish.shown, formatDistance(metres)), spoken: reword(trip.finish.spoken, spokenDistance(metres)) } : trip.finish;
  const lead = trip.lead === undefined ? {} : { lead: reword(trip.lead, spokenDistance(metres)) };
  const after = walk ? [walk.part, ...(onward[0]?.kind === "walk" ? onward.slice(1) : onward)] : onward;
  const shareDocks = trip.shareDocks ? { ...trip.shareDocks, dropoff: dock } : trip.shareDocks;
  return { ...trip, finish, ...lead, onward: after, shareDocks, boardingNote: trip.boardingNote === before ? now : trip.boardingNote, ends: trip.ends === before ? now : trip.ends, endsAt: trip.endsAt === was.name ? dock.name : trip.endsAt };
}

/**
 * A trip taken up again on its share bike (Resume, Keep riding): no walk to the pick-up dock, the time since it was
 * undocked (null once docked again), and the ride to the changed drop-off where there is one. `route` and `points` are the leg's own.
 */
export function backOnBike(leg: { route: RouteResponse; points: LonLat[]; trip: RideTrip }, bike: LeftBike): { route: RouteResponse; points: LonLat[]; trip: RideTrip; undockedAt: number | null } {
  const { dock } = bike;
  const undockedAt = bike.off ? null : bike.undockAt;
  const trip = { ...leg.trip, approach: null };
  const was = trip.shareDocks?.dropoff;
  if (!dock || !was) return { route: leg.route, points: leg.points, trip, undockedAt };
  return { route: dock.route, points: dock.points, trip: tripDockedAt(trip, was, dock.to, dock.walk, !!trip.sharePlan), undockedAt };
}
