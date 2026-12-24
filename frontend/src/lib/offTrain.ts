/**
 * Off the train or bus, up on the street: when the ride after it may start by itself (RideMode restAuto). The stop
 * counts as reached 150 m before it (lib/onBoard.ts AT_STOP_M), so a ride started at the first fix near it was planned
 * from a moving train. Only fixes say it, never the clock: a few sure ones in a row that go no faster than a rider, or,
 * where the fixes stay rough between tall buildings, about a minute of those.
 */
import { haversineM, type LonLat } from "./geo.ts";
import { OFF_FIXES, OFF_MS, OFF_SURE_M, POOR_FIX_M, type RideFix } from "./navigate.ts";

/** Faster than this (about 15 mph) is still on the train or bus. Our default, unmeasured. */
export const TRAIN_SPEED_MS = 6.7;
/** Fixes that stay rough (worse than OFF_SURE_M, POOR_FIX_M or better) this long will do. Our default, unmeasured. */
export const OFF_ROUGH_MS = 60_000;
/** No fix for this long: the fixes before say nothing of now, and the count starts again. Our default, unmeasured. */
export const OFF_GAP_MS = 30_000;
/** How far apart the two fixes are that a speed is worked out from, where they have none of their own. Our default, unmeasured. */
const SPEED_OVER_MS = 10_000;

/** Fixes in a row at no more than TRAIN_SPEED_MS: when they began and how many were sure; `from`: the one the speed is counted from. */
interface Run {
  from: { point: LonLat; accuracyM: number; at: number };
  since: number;
  last: number;
  sure: number;
  sureSince: number | null;
}

export interface OffTrain {
  run: Run | null;
  /** Off it: the ride may start. False again once at train speed. */
  off: boolean;
}

export const OFF_TRAIN_START: OffTrain = { run: null, off: false };

/** One fix; `near`: it is by the stop to get off, or past it (rideTrip.ts restNear). A fix worse than POOR_FIX_M counts for nothing. */
export function offTrainStep(state: OffTrain, fix: RideFix, near: boolean): OffTrain {
  if (!(fix.accuracyM <= POOR_FIX_M)) return state;
  const sure = fix.accuracyM <= OFF_SURE_M;
  const here = { point: fix.point, accuracyM: fix.accuracyM, at: fix.at };
  const start = (): OffTrain => ({ off: false, run: near ? { from: here, since: fix.at, last: fix.at, sure: sure ? 1 : 0, sureSince: sure ? fix.at : null } : null });
  const { run } = state;
  if (!near || !run || fix.at - run.last > OFF_GAP_MS || fix.at < run.last) return start();
  if (fix.speedMs !== null && fix.speedMs > TRAIN_SPEED_MS) return start();
  // No speed of its own (some browsers): how far the fixes have got over a few seconds, less what they may be out by.
  const seconds = (fix.at - run.from.at) / 1000;
  const wentM = haversineM(run.from.point, fix.point) - run.from.accuracyM - fix.accuracyM;
  if (seconds > 0 && wentM / seconds > TRAIN_SPEED_MS) return start();
  const next: Run = { ...run, from: seconds * 1000 >= SPEED_OVER_MS ? here : run.from, last: fix.at, sure: run.sure + (sure ? 1 : 0), sureSince: run.sureSince ?? (sure ? fix.at : null) };
  const off = state.off || (next.sure >= OFF_FIXES && next.sureSince !== null && sure && fix.at - next.sureSince >= OFF_MS) || fix.at - next.since >= OFF_ROUGH_MS;
  return { run: next, off };
}
