/**
 * A share bike's planned docks watched with live counts (Stephen, 2026-12-12: yes to watching the docks on a
 * Bikeshare or Bikeshare + 🚶🚆🚌 ride). Every DOCK_WATCH_MS, only while its leg is under way:
 *
 * - On the walk to the pick-up dock: no bike of the planned kind there now (classic or e-bike), and the trip is
 *   planned again from where the rider is (App.tsx), so the server picks a dock that has one: "No classic bikes at
 *   X now: changed to Y." Where nothing better is found, the first half alone is said.
 * - On the share bike, riding to the drop-off dock: no free slot there now, and the ride goes to the closest dock
 *   with room, as the dock button's Closest dock does (lib/rideDock.ts findDock): "No free slots at X now."
 *
 * Each dock is told of once (no nagging); one that has bikes or room again before then is never told of. An
 * e-bike taken or left outside a dock has no dock to watch. A count that cannot be had (no answer, the feed down,
 * the dock not found, its counts unknown) is skipped silently, as is a closed dock (the counts say nothing of it).
 *
 * The counts are GET /api/bikeshare/docks's, the map's own (lib/bikeshareDocks.ts); the server keeps the operator's
 * feed for 60 s (src/core/gbfs.py), so a look more often would see the same counts.
 *
 * Plain data in, plain data out, so node --test runs all of it.
 */
import { docksPath, type DockInfo, type DocksAnswer } from "./bikeshareDocks.ts";
import type { Bike } from "./dials.ts";
import { haversineM, type LonLat } from "./geo.ts";
import { t } from "./i18n.ts";

/** How often the dock is looked at: the server's feed cache is 60 s. */
export const DOCK_WATCH_MS = 60_000;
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

/** Whether the dock is out of what the leg needs now: no bike of the kind to take, or no slot to return to. Unknown: false. */
export function dockOut(found: DockInfo | null, leg: DockLeg, bike: Bike): boolean {
  if (!found || found.closed) return false;
  const n = leg === "dropoff" ? found.docks : bike === "ebike" ? found.ebikes : found.classic;
  return n === 0;
}

/** The small box asked for around the planned dock, at the map's dock zoom. */
export function watchPath(dock: WatchedDock): string | null {
  const [lon, lat] = dock.at;
  return docksPath({ west: lon - 0.003, south: lat - 0.002, east: lon + 0.003, north: lat + 0.002 }, 15, ["cabi"]);
}

/**
 * One look at the planned dock: true when it is out now and not told of before (`told`, which this adds it to);
 * false otherwise, a failed look included.
 */
export async function dockRunOut(
  leg: DockLeg,
  dock: WatchedDock,
  bike: Bike,
  told: Set<string>,
  docks: (path: string) => Promise<DocksAnswer | null>,
): Promise<boolean> {
  const key = dockKey(leg, dock);
  if (told.has(key)) return false;
  const path = watchPath(dock);
  const answer = path ? await docks(path).catch(() => null) : null;
  if (!answer || (answer.availability !== "live" && answer.availability !== "stale")) return false;
  if (told.has(key) || !dockOut(findWatched(dock, answer.docks), leg, bike)) return false;
  told.add(key);
  return true;
}

/** "No classic bikes at 15th & P St NW now." */
export function pickupOutSaid(dock: string, bike: Bike): string {
  return bike === "ebike" ? t("No e-bikes at {dock} now.", { dock }) : t("No classic bikes at {dock} now.", { dock });
}

/** One sentence, as the ride's start note's toast shows only the first: "No classic bikes at X now: changed to Y." */
export function pickupChangedSaid(dock: string, bike: Bike, place: string): string {
  return bike === "ebike"
    ? t("No e-bikes at {dock} now: changed to {place}.", { dock, place })
    : t("No classic bikes at {dock} now: changed to {place}.", { dock, place });
}

/** "No free slots at 15th & P St NW now." */
export function dropoffFullSaid(dock: string): string {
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
