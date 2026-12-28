/**
 * The rider's location fixes seen this visit, in memory only (never stored, logged or sent), so a point picked
 * near one is taken as the rider's location: the calmer route's later look keeps five minutes only where no point is
 * (lib/calmerLater.ts typedPlaces; the owner, 2026-12-19: "Longer for typed places"). Every fix the page gets is
 * noted: "Use my location" and Go's look-ups (geolocation.ts locate), a ride's watch (rideWatch.ts), a group alert's.
 */
import { haversineM, type LonLat } from "./geo.ts";
import { simNow } from "./simWindow.ts";

/** A point this near a fix is the rider's location (our default: Home's LINK_HOME_NEAR_M). */
export const SEEN_FIX_NEAR_M = 150;
/** A fix this near the last one kept is not kept again (a ride's fix each second). */
const THIN_M = 25;
/** The most kept; past it every point counts as near one (our defaults: memory, and a scan per plan). */
const MOST = 2_000;

const seen: LonLat[] = [];
let overflowed = false;
let latest: LonLat | null = null;

/** Notes a fix the page got; a simulated ride's is nobody's place. */
export function noteFix(point: LonLat): void {
  if (simNow() || !Number.isFinite(point[0]) || !Number.isFinite(point[1])) return;
  latest = [point[0], point[1]];
  const last = seen[seen.length - 1];
  if (last && haversineM(last, point) <= THIN_M) return;
  if (seen.length >= MOST) overflowed = true;
  else seen.push([point[0], point[1]]);
}

/** Whether `point` is within SEEN_FIX_NEAR_M of a fix seen this visit (a fix left out by thinning included). */
export function nearSeenFix(point: LonLat): boolean {
  return overflowed || seen.some((fix) => haversineM(fix, point) <= SEEN_FIX_NEAR_M + THIN_M);
}

/** The last fix of this visit; null for none. */
export const lastFix = (): LonLat | null => latest;

/** For tests: forget every fix. */
export function forgetFixes(): void {
  seen.length = 0;
  latest = null;
  overflowed = false;
}
