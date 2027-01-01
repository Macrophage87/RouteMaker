/**
 * A route planned for possible ice or snow (the owner, 2026-12-06: "Tell people that the route is adjusted for possible
 * ice on this route and give a chance to override", "it's a card that says that it's adjusted for potential black
 * ice/snowy conditions, etc. You can toggle it off before starting a ride", "That penalty will change by probability
 * of winter weather"). The ride's weather (lib/rideWeather.ts winterLevel) says how likely ice or snow is; the plan is
 * then asked with that level (`ice`), which prices steep descents and bridges in the route choice
 * (routemaker/ice_spots.py), and the card (IceCard.tsx) says so and how strongly, with one control: full, reduced, off.
 *
 * The level is held, not followed: the adjusted route is another line, whose own weather could read a step lower and
 * send the plan back and forth. So within WINTER_HOLD_MS a level only rises, and it is held for the area the plan
 * starts in, so a plan somewhere warm the same afternoon is not adjusted. OUR DEFAULT: three hours, a one-degree area.
 */
import { pathLengthM, type LonLat } from "./geo.ts";
import type { WinterLevel } from "./rideWeather.ts";

export const WINTER_HOLD_MS = 3 * 3600 * 1000;

export interface WinterHeld {
  level: WinterLevel;
  /** When the weather last said so, milliseconds. */
  at: number;
  /** The area the plan started in (`areaOf`). */
  area: string;
  /** The start the weather was read for: a set start time, "now" leaving now. Another start is read afresh. */
  ride: string;
}

/** The one-degree square a plan starts in; "" with no start. */
export function areaOf(start: LonLat | undefined): string {
  return start ? `${Math.round(start[0])},${Math.round(start[1])}` : "";
}

/**
 * How much of the adjusting the rider keeps (the owner, 2026-12-06: "the opportunity to turn it off or reduce it"):
 * all of it, half of it (the plan asked one level down, which halves every price), or none.
 */
export type IceMode = "full" | "reduced" | "off";
/** The level a plan is asked with: the weather's three, and "slight", which only a reduced "possible" is. */
export type IceLevel = WinterLevel | "slight";
const LESS: Record<WinterLevel, IceLevel> = { expected: "likely", likely: "possible", possible: "slight" };

/**
 * The level a plan starting at `start` is asked with, on every ride type (the owner, 2026-12-06: "Why not bikeshare?
 * People still ride in winter.", "Can runs and walks be done?"): a ride, a share bike, a run, a walk, and a trip's bike
 * legs and walks. Undefined where it is not adjusted, or the level has lapsed.
 */
export function iceLevelFor(held: WinterHeld | null, mode: IceMode, start: LonLat | undefined, nowMs: number): IceLevel | undefined {
  if (!held || mode === "off" || held.area !== areaOf(start) || nowMs - held.at >= WINTER_HOLD_MS) return undefined;
  return mode === "reduced" ? LESS[held.level] : held.level;
}

const RANK: Record<IceLevel, number> = { slight: 0, possible: 1, likely: 2, expected: 3 };

/**
 * Whether a saved route's own answer, shown as saved, should offer to be planned again for ice (the owner, 2026-12-11:
 * "Can't we have it work when a ride is loaded and ask if there's a winter penalty. It can use the same vias and
 * adjust."): a level is held for its start (`level`, iceLevelFor) and the saved answer was not priced for at least it
 * (no `ice`, `applied` false, or a lower level).
 */
export function savedNeedsIce(ice: { level: IceLevel; applied?: boolean } | null | undefined, level: IceLevel | undefined): boolean {
  if (!level) return false;
  if (!ice || ice.applied === false) return true;
  return RANK[ice.level] < RANK[level];
}

/**
 * Whether an opened file's route should offer to be planned for ice (the owner, 2026-12-11: "Offer it even if gpx
 * locked"): a level is held and the route shown follows the file, by the rules or exactly (`follows_file`), whose line
 * is never priced for ice. The ice card's Full or Reduced then plans the file's own points as a plan, not followed.
 */
export function fileNeedsIce(route: { follows_file?: boolean } | null | undefined, level: IceLevel | undefined): boolean {
  return level !== undefined && route?.follows_file === true;
}

/**
 * A plan at least this long, in a straight line through its points, asks about ice before it starts (IceFirstDialog.tsx):
 * about 10 miles. A shorter one is soon planned again. Our default, unmeasured.
 */
export const ICE_FIRST_M = 16_000;

/** A long plan waits this long for the weather, then goes ahead (our default, unmeasured). */
export const ICE_FIRST_WAIT_MS = 4_000;

/** What `ask` answers within `ms`; null where it fails or is late. */
export function soonOrNull<T>(ask: Promise<T>, ms: number): Promise<T | null> {
  return Promise.race([ask.catch(() => null), new Promise<null>((done) => setTimeout(done, ms, null))]);
}

/** The line to read the weather along before a plan starts, back to the start on a loop; null where the plan is short. */
export function iceFirstLine(points: readonly LonLat[], loop: boolean): LonLat[] | null {
  const line = loop && points.length > 1 ? [...points, points[0]] : [...points];
  return pathLengthM(line) >= ICE_FIRST_M ? line : null;
}
