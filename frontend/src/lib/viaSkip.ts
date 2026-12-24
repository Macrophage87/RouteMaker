/** Where a re-route counts from, and when it leaves out the next via point. Apart from navigate.ts, which the first load holds: only Ride asks. */
import { haversineM, type LonLat } from "./geo.ts";
import { OFF_MAX_M, pointAt, secondsAt, secondsBetween, snap, type RideModel } from "./navigate.ts";

/** How far along the line a rider off it may have got, for each metre they now are from their last place on it, as the crow flies. */
export const REPLAN_REACH_FACTOR = 1.5;

/**
 * Where a re-route counts from on the planned line: the rider's place on it now (the point of the line nearest `here`,
 * from `progressM` on and no further than they could have ridden beside it, REPLAN_REACH_FACTOR), else `progressM`,
 * the last place they were on it. After Keep going and a long ride beside the line, the via points they rode past are
 * behind this place (replanKept's `viasFromM`), and the planned time to the next one is counted from here
 * (viaSkipWorth), not from where they left the line.
 */
export function replanFromM(model: Pick<RideModel, "coordinates" | "along">, progressM: number, here: LonLat): number {
  if (model.coordinates.length < 2) return progressM;
  const reach = REPLAN_REACH_FACTOR * haversineM(pointAt(model, progressM), here) + OFF_MAX_M;
  const found = snap(model, here, progressM, progressM + reach, undefined, progressM);
  return found ? Math.max(progressM, found.alongM) : progressM;
}

/**
 * A re-route leaves out the next via point when its new route takes more than this (5 min) longer to reach it than the
 * planned route would have from the rider's place (Stephen, 2026-10-27: "Vias can be skipped a little more, for instance
 * if a road is closed, you shouldn't expect a 20 minute detour just to get to the other side. Those are guides. Stops
 * are where you want to end up."). Only the next one ("Sometimes people plan very indirect routes for fun, so it
 * shouldn't skip all of the vias"), never a stop.
 */
export const VIA_SKIP_EXTRA_S = 300;

/**
 * An automatic re-route (the rider left the line) leaves out a via point the rider placed only where keeping it costs
 * more than this, about the "20 minute detour" Stephen named (2026-10-27); a small wrong turn never drops one (2026-11-27:
 * "it drops via points that intentionally lengthen the route when a small reroute"). Our default, unmeasured.
 */
export const VIA_SKIP_AUTO_EXTRA_S = 900;

/**
 * How much longer the new route may take to reach the next via point before a re-route leaves it out (viaSkipWorth),
 * or null where it never does: VIA_SKIP_EXTRA_S on a re-route the rider asked for (Road closed, Re-route) and for a
 * loop's own shape point, which the rider never placed; VIA_SKIP_AUTO_EXTRA_S on an automatic one. Never for a detour,
 * a held U-turn's check, a restart, or a Calmer or Flatter press (its route is slower by choice).
 */
export function viaSkipLimitS(how: { asked: boolean; detour: boolean; check: boolean; restart: boolean; eased: boolean; shape: boolean }): number | null {
  if (how.detour || how.check || how.restart || how.eased) return null;
  return how.asked || how.shape ? VIA_SKIP_EXTRA_S : VIA_SKIP_AUTO_EXTRA_S;
}

/**
 * The via point a re-route may leave out (VIA_SKIP_EXTRA_S): the first of `kept` (replanKept's answer) where it is a
 * via point, the next point the rider heads for, with its place on the planned line; null where that is a stop or the
 * end. A via point behind a stop is not this one: the stop comes first.
 */
export function skippableVia(model: Pick<RideModel, "passes">, kept: readonly number[]): { point: number; atM: number } | null {
  if (kept.length < 2) return null;
  return model.passes?.find((p) => p.point === kept[0]) ?? null;
}

/**
 * Whether the new route's way to the via point is long enough to leave it out: from its start to the via point
 * (`freshPoint`, its place in the new plan's points) it takes more than VIA_SKIP_EXTRA_S longer than the planned route
 * from `progressM` to the same point at `viaAtM`, each by its own time along its line (secondsAt: the API's time marks,
 * hills and junction waits in place, else the route's own pace). False where either time is unknown.
 */
export function viaSkipWorth(planned: RideModel, progressM: number, viaAtM: number, fresh: RideModel, freshPoint: number, limitS = VIA_SKIP_EXTRA_S): boolean {
  const before = secondsBetween(planned, progressM, viaAtM);
  const pass = fresh.passes?.find((p) => p.point === freshPoint);
  const after = pass ? secondsAt(fresh, pass.atM) : null;
  return before !== null && after !== null && after - before > limitS;
}
