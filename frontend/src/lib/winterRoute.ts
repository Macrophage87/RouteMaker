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
import type { RouteResponse } from "./api.ts";
import type { LonLat } from "./geo.ts";
import { runs, twoPointsOnly, type PresetId } from "./presets.ts";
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

/** The ride types a plan is adjusted on: a bike ride planned as one route (not a run, a transit trip or a share bike's). */
export function iceApplies(preset: PresetId): boolean {
  return !runs(preset) && !twoPointsOnly(preset);
}

/**
 * How much of the adjusting the rider keeps (the owner, 2026-12-06: "the opportunity to turn it off or reduce it"):
 * all of it, half of it (the plan asked one level down, which halves every price), or none.
 */
export type IceMode = "full" | "reduced" | "off";
/** The level a plan is asked with: the weather's three, and "slight", which only a reduced "possible" is. */
export type IceLevel = WinterLevel | "slight";
const LESS: Record<WinterLevel, IceLevel> = { expected: "likely", likely: "possible", possible: "slight" };

/** The level a plan of `preset` starting at `start` is asked with; undefined where it is not adjusted, or the level has lapsed. */
export function iceLevelFor(held: WinterHeld | null, mode: IceMode, preset: PresetId, start: LonLat | undefined, nowMs: number): IceLevel | undefined {
  if (!held || mode === "off" || !iceApplies(preset) || held.area !== areaOf(start) || nowMs - held.at >= WINTER_HOLD_MS) return undefined;
  return mode === "reduced" ? LESS[held.level] : held.level;
}

/** How many steep descents, bridges and riders' current reports (lib/rideWinter.ts) an adjusted route still rides; null where the answer was not planned for ice. */
export function iceCounts(route: Pick<RouteResponse, "ice"> | null): { descents: number; bridges: number; reports: number } | null {
  const spots = route?.ice?.spots;
  if (!spots) return null;
  const count = (kind: string) => spots.filter((s) => s.kind === kind && (kind !== "report" || s.level != null)).length;
  return { descents: count("descent"), bridges: count("bridge"), reports: count("report") };
}
