/**
 * Standing still is not weak GPS (Stephen, 2026-11-28: "It keeps saying GPS is weak, turn cues paused when waiting at
 * lights"). Stopped at a light, a phone's GPS often sends a few rough fixes (50 m and worse: the fused location drops
 * to Wi-Fi and cell readings once the rider has not moved for a while, and they drift past the 4 m filter). Twelve
 * seconds of them brought up the weak-GPS note (lib/navigate.ts weighFix) though nothing was wrong: no turn is due
 * while the rider waits.
 *
 * A rough fix that still fits a rider standing where the last good fix was keeps the weak-GPS clock as a good fix
 * would: the last good fix had a speed and it was slow (braking or stopped), the rough fix shows no movement of its own, and the last
 * good spot lies inside its accuracy circle. For STILL_MS at most, so GPS that is really gone is said in the end even
 * at a long wait. A rider who rides off under rough GPS sends fixes with a speed, or soon leaves the circle: the clock
 * runs for them from then, and the note comes as before. Our defaults, unmeasured.
 */
import { haversineM } from "./geo.ts";
import { POOR_FIX_M, type RideFix } from "./navigate.ts";

/**
 * The last good fix slower than this (about 4.5 mph): the rider was braking for a light or stopped. With the 4 m
 * filter the last fix before a stop is often still rolling at 1-2 m/s. The beats use it too (lib/ridePause.ts
 * STOPPED_MS). The cost, a walking-pace rider under trees with speedless rough fixes, hears the note late; no estimate
 * runs below this speed either.
 */
export const STILL_LAST_SPEED_MS = 2;
/** A rough fix with a speed under this (about 1 mph), or none at all, shows no movement of its own. */
export const STILL_SPEED_MS = 0.5;
/** For this long after the last good fix at most (a long DC light is 60-120 s; the beats' own limit). */
export const STILL_MS = 180_000;
/**
 * And within this of the last good spot, however rough the fix: a speedless 1000 m cell fix would otherwise keep a rider
 * who rode off "still" for all of STILL_MS, cues paused with no word (review of v0.31.1). At 5 m/s a rider leaves it in
 * about 12 s, so the note comes about 24 s after the light at worst. Our default, unmeasured.
 */
export const STILL_RADIUS_M = 60;

/**
 * Braking for a light (Stephen, 2026-12-18: "It also still says gps is weak when stopped at a light"): with the 4 m
 * filter the last fix before a stop is sent up to 4 m short of it, often still at 2-4 m/s. A last fix under this that
 * is slower than the one before it is a rider braking, so it counts as STILL_LAST_SPEED_MS does. A rider riding on at
 * an even speed is not braking. About 9 mph; our default, unmeasured.
 */
export const STILL_BRAKING_MS = 4;

/**
 * What a rough fix is weighed against: the last good fix with a speed of its own, when (`at`, the caller's clock) the
 * last good fix of any kind came, and whether it was slower than the good fix with a speed before it (`braking`).
 */
export interface StillAnchor {
  fix: RideFix;
  at: number;
  braking: boolean;
}

/**
 * The anchor after `fix` at `at`. A good fix with a speed starts it afresh. A good fix with none (a 20-50 m Wi-Fi
 * reading, common once the rider stops) says nothing of moving: near the anchor it only renews its time, so the slow
 * speed before it still counts. Before, such a fix took the anchor's place, and the rough fixes after it, having no
 * speed to go by, brought the note. A rough fix leaves it as it is.
 */
export function stillAnchor(prev: StillAnchor | null, fix: RideFix, at: number): StillAnchor | null {
  if (!(fix.accuracyM <= POOR_FIX_M)) return prev;
  if (fix.speedMs !== null) {
    const before = prev?.fix.speedMs ?? null;
    return { fix, at, braking: before !== null && fix.speedMs < before };
  }
  if (prev && haversineM(prev.fix.point, fix.point) <= STILL_RADIUS_M) return { ...prev, at };
  return { fix, at, braking: false };
}

/**
 * Whether `fix`, a rough one at `now`, is a rider still standing where `anchor` placed them. A good fix, or no anchor
 * to go by, is never "still": weighFix decides as before.
 */
export function stillAtLight(anchor: StillAnchor | null, fix: RideFix, now: number): boolean {
  if (!anchor || !(fix.accuracyM > POOR_FIX_M)) return false;
  if (now - anchor.at > STILL_MS) return false;
  // A real speed only: with none, a rider at any speed would pass (review of #1478).
  const speed = anchor.fix.speedMs;
  if (speed === null) return false;
  if (speed >= STILL_LAST_SPEED_MS && !(anchor.braking && speed < STILL_BRAKING_MS)) return false;
  if (fix.speedMs !== null && fix.speedMs >= STILL_SPEED_MS) return false;
  return haversineM(anchor.fix.point, fix.point) <= Math.min(fix.accuracyM, STILL_RADIUS_M);
}
