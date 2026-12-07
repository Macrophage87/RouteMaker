/**
 * Holding the winter level (lib/winterRoute.ts says why). Its own file, loaded with the ride weather
 * (lib/rideWeather.ts hands it on), so it stays out of the first load (lib/sizeBudgetPlugin.mjs).
 */
import type { WinterLevel } from "./rideWeather.ts";
import { WINTER_HOLD_MS, type WinterHeld } from "./winterRoute.ts";

/** A held level is marked seen again at most this often, so the same weather does not re-render the plan each minute. */
const SEEN_AGAIN_MS = 10 * 60 * 1000;
const ORDER: readonly WinterLevel[] = ["possible", "likely", "expected"];

/**
 * The level to hold after the weather read `now` for a plan starting in `area`: the same object where nothing changed.
 * A held level past WINTER_HOLD_MS, or for another area or another start time (`ride`), is dropped first.
 */
export function holdWinter(held: WinterHeld | null, now: WinterLevel | null, area: string, nowMs: number, ride = "now"): WinterHeld | null {
  const kept = held && held.area === area && held.ride === ride && nowMs - held.at < WINTER_HOLD_MS ? held : null;
  if (now === null) return kept;
  if (!kept || ORDER.indexOf(now) > ORDER.indexOf(kept.level)) return { level: now, at: nowMs, area, ride };
  if (ORDER.indexOf(now) === ORDER.indexOf(kept.level) && nowMs - kept.at >= SEEN_AGAIN_MS) return { ...kept, at: nowMs };
  return kept;
}

