/**
 * A route planned for possible ice or snow (the owner, 2026-12-06: "Tell people that the route is adjusted for possible
 * ice on this route and give a chance to override", "it's a card that says that it's adjusted for potential black
 * ice/snowy conditions, etc. You can toggle it off before starting a ride", "That penalty will change by probability
 * of winter weather"). The ride's weather (lib/rideWeather.ts winterLevel) says how likely ice or snow is; the plan is
 * then asked with that level (`ice`), which prices steep descents and bridges in the route choice
 * (routemaker/ice_spots.py), and the card (IceCard.tsx) says so, with a switch.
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
/** A held level is marked seen again at most this often, so the same weather does not re-render the plan each minute. */
const SEEN_AGAIN_MS = 10 * 60 * 1000;
const ORDER: readonly WinterLevel[] = ["possible", "likely", "expected"];

export interface WinterHeld {
  level: WinterLevel;
  /** When the weather last said so, milliseconds. */
  at: number;
  /** The area the plan started in (`areaOf`). */
  area: string;
}

/** The one-degree square a plan starts in; "" with no start. */
export function areaOf(start: LonLat | undefined): string {
  return start ? `${Math.round(start[0])},${Math.round(start[1])}` : "";
}

/**
 * The level to hold after the weather read `now` for a plan starting in `area`: the same object where nothing changed.
 * A held level past WINTER_HOLD_MS, or for another area, is dropped first.
 */
export function holdWinter(held: WinterHeld | null, now: WinterLevel | null, area: string, nowMs: number): WinterHeld | null {
  const kept = held && held.area === area && nowMs - held.at < WINTER_HOLD_MS ? held : null;
  if (now === null) return kept;
  if (!kept || ORDER.indexOf(now) > ORDER.indexOf(kept.level)) return { level: now, at: nowMs, area };
  if (ORDER.indexOf(now) === ORDER.indexOf(kept.level) && nowMs - kept.at >= SEEN_AGAIN_MS) return { ...kept, at: nowMs };
  return kept;
}

/** The ride types a plan is adjusted on: a bike ride planned as one route (not a run, a transit trip or a share bike's). */
export function iceApplies(preset: PresetId): boolean {
  return !runs(preset) && !twoPointsOnly(preset);
}

/** The level a plan of `preset` starting at `start` is asked with; undefined where it is not adjusted. */
export function iceLevelFor(held: WinterHeld | null, off: boolean, preset: PresetId, start: LonLat | undefined): WinterLevel | undefined {
  return held && !off && iceApplies(preset) && held.area === areaOf(start) ? held.level : undefined;
}

/** How many steep descents and bridges an adjusted route still rides; null where the answer was not planned for ice. */
export function iceCounts(route: Pick<RouteResponse, "ice"> | null): { descents: number; bridges: number } | null {
  const spots = route?.ice?.spots;
  if (!spots) return null;
  return { descents: spots.filter((s) => s.kind === "descent").length, bridges: spots.filter((s) => s.kind === "bridge").length };
}
