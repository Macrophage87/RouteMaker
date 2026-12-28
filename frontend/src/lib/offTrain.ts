/**
 * Off the train or bus, up on the street: when the ride after it may start by itself (RideMode restAuto). The stop
 * counts as reached 150 m before it (lib/onBoard.ts AT_STOP_M), so a ride started at the first fix near it was planned
 * from a moving train. Only fixes say it, never the clock: a few sure ones in a row that go no faster than a rider, or,
 * where the fixes stay rough between tall buildings, about a minute of those. Clear of the train's track, faster ones
 * will do: a rider who sets off at 18 mph; off a bus or ferry, which has no track to be clear of, those well past the stop,
 * though no faster than 20 mph, as a bus may have gone on with them. By the stop, and still on a train's track, only a
 * walker's pace: a train rolls up to its platform no faster than a rider.
 */
import { haversineM, type LonLat } from "./geo.ts";
import { OFF_FIXES, OFF_MS, OFF_SURE_M, POOR_FIX_M, lineAlong, snap, type RideFix } from "./navigate.ts";
import { STATION_QUIET_M } from "./onward.ts";
import type { OnBoardLeg } from "./onBoard.ts";
import { CARRIED_SPEED_MS } from "./stationQuiet.ts";

/** Faster than this (about 15 mph) is still on the train or bus. Our default, unmeasured. */
export const TRAIN_SPEED_MS = 6.7;
/** Well past a bus's or ferry's stop, faster than this (about 20 mph) may be the bus gone on with the rider. Our default, unmeasured. */
export const PAST_STOP_SPEED_MS = 8.9;
/**
 * Off a bus or train, its walk, or the ride after it, begins at walking pace (WALK_PACE_MS) within OFF_BUS_M of the stop, or
 * after OFF_BUS_MS at that pace (put down elsewhere, or another car's door): not on one slowing for its stop, or held at a
 * light or signal before it. Our defaults, unmeasured.
 */
export const WALK_PACE_MS = 2.5;
export const OFF_BUS_M = 15;
export const OFF_BUS_MS = 20_000;
/** At a bus's or ferry's stop the doors may still be shut: this long. Our default, unmeasured. */
const AT_BUS_STOP_MS = 30_000;
/** It stood there: at walking pace this long, on sure fixes. Our default, unmeasured. */
const STOOD_MS = 10_000;
/** A bus may stop past where its stop is mapped, or a fix come only then: it was at it if its way there went by this near. Our default, unmeasured. */
const PASSED_STOP_M = 30;
/** Fixes that stay rough (worse than OFF_SURE_M, POOR_FIX_M or better) this long will do. Our default, unmeasured. */
export const OFF_ROUGH_MS = 60_000;
/** No fix for this long: the fixes before say nothing of now, and the count starts again. Our default, unmeasured. */
export const OFF_GAP_MS = 30_000;
/** How far apart the two fixes are that a speed is worked out from, where they have none of their own. Our default, unmeasured. */
export const SPEED_OVER_MS = 10_000;

/** This far to the side of the train's track, a sure fix is not on it (a station's other tracks, the fix's own error). Our default, unmeasured. */
export const CLEAR_TRACK_M = 60;
/** Past the track's end, how it was heading is taken from its last this much. Our default, unmeasured. */
const HEADING_OVER_M = 200;

/** Whether a fix is off the train's track (to the stop to get off), to its side by more than it may be out; ahead of its end the train may have gone on. */
export function clearOfTrack(track: LonLat[] | null, fix: RideFix): boolean {
  if (!track || !(fix.accuracyM <= POOR_FIX_M)) return false;
  const line = { coordinates: track, along: lineAlong(track) };
  const at = snap(line, fix.point);
  if (!at || at.offM <= CLEAR_TRACK_M + (fix.accuracyM > OFF_SURE_M ? fix.accuracyM : 0)) return false;
  const lengthM = line.along[line.along.length - 1];
  if (at.alongM < lengthM - 1) return true;
  const end = track[track.length - 1];
  const back = track[Math.max(0, line.along.findIndex((m) => m > lengthM - HEADING_OVER_M) - 1)];
  // Within 60 degrees of straight on: no nearer the place they came from than the square of both, less the two's product.
  return haversineM(back, fix.point) ** 2 < haversineM(back, end) ** 2 + at.offM ** 2 + haversineM(back, end) * at.offM;
}

/** What fixes must be to be a rider's, off this train, bus or ferry: no faster than `most`, for at least `forMs`; or than `rough`, over OFF_ROUGH_MS. */
export interface OffRule {
  most: number;
  forMs: number;
  rough?: number;
  /** The fix is at the stop to get off. */
  atStop?: boolean;
  /** The fix is past this stop, a bus's or ferry's. */
  past?: LonLat;
}

/**
 * The rule for this fix, off this train, bus or ferry; `seen`, `stood`: OffTrain's. By the stop to get off (STATION_QUIET_M), a walker's pace, as it goes
 * no faster than a rider itself on the way in; clear of a train's track, or past a bus's stop, or well past any, a rider's.
 * Short of the stop, held at a light or a signal, nobody is off yet: the longest. By a train's stop a rider's pace that long
 * will do too (rough fixes are seldom all a walker's), but not by a fix good to OFF_BUS_M on its track, short of the stop: a streetcar
 * rolls that slowly from light to light. A bus has no track, and its streets may
 * turn on the way, so anywhere by its stop but at it or past it is short of it; and past it only once it was at it, as a bus
 * may go round the block and come to its stop from beyond. Once it stood at it, a rider's pace will do there and short of it:
 * they may ride back along the street.
 */
export function offRule(leg: Pick<OnBoardLeg, "bus" | "ferry" | "track" | "stops">, fix: RideFix, { seen, stood }: Pick<OffTrain, "seen" | "stood"> = {}): OffRule {
  const rail = !leg.bus && !leg.ferry;
  if (rail && clearOfTrack(leg.track ?? null, fix)) return { most: CARRIED_SPEED_MS, forMs: OFF_MS };
  const stop = leg.stops[leg.stops.length - 1].point;
  const fromStopM = haversineM(stop, fix.point);
  if (fromStopM > STATION_QUIET_M) return { most: !rail && fix.accuracyM <= OFF_SURE_M ? PAST_STOP_SPEED_MS : TRAIN_SPEED_MS, forMs: OFF_MS };
  const slow = { most: WALK_PACE_MS, ...(rail ? { rough: TRAIN_SPEED_MS } : {}) };
  const left = !rail && stood ? { most: TRAIN_SPEED_MS, forMs: AT_BUS_STOP_MS } : null;
  if (fromStopM <= Math.max(OFF_BUS_M, fix.accuracyM)) return left ? { ...left, atStop: true } : { ...slow, forMs: rail ? OFF_MS : AT_BUS_STOP_MS, atStop: true };
  const coordinates = leg.track ?? (rail ? [] : leg.stops.map((stop) => stop.point));
  const along = lineAlong(coordinates);
  const at = coordinates.length > 1 ? snap({ coordinates, along }, fix.point) : null;
  if (!at) return { ...slow, forMs: OFF_BUS_MS };
  if (at.alongM >= along[along.length - 1] - 1) return { ...slow, ...(rail || !seen ? {} : { most: TRAIN_SPEED_MS }), forMs: rail || seen ? OFF_BUS_MS : OFF_ROUGH_MS, ...(rail ? {} : { past: stop }) };
  if (left && fix.accuracyM <= OFF_SURE_M) return left;
  if (leg.track && at.offM > OFF_BUS_M + Math.max(0, fix.accuracyM)) return { ...slow, forMs: OFF_BUS_MS };
  return { ...(fix.accuracyM <= OFF_BUS_M ? { most: WALK_PACE_MS } : slow), forMs: OFF_ROUGH_MS };
}

/** Fixes in a row at no more than TRAIN_SPEED_MS: when they began and how many were sure; `from`: the one the speed is counted from. */
interface Run {
  from: { point: LonLat; accuracyM: number; at: number };
  since: number;
  last: number;
  /** The least time any fix of it called for: seen at the stop, they may walk back along the street. */
  forMs: number;
  sure: number;
  sureSince: number | null;
}

export interface OffTrain {
  run: Run | null;
  /** Off it: the ride may start. False again once at train speed. */
  off: boolean;
  /** A fix had it at the stop to get off, or its way past went by it. */
  seen?: boolean;
  /** It stood there (STOOD_MS). */
  stood?: boolean;
}

export const OFF_TRAIN_START: OffTrain = { run: null, off: false };

/** How near a place the way from one fix to the next went. */
function passedM(from: LonLat, to: LonLat, place: LonLat): number {
  const coordinates = [from, to];
  return snap({ coordinates, along: lineAlong(coordinates) }, place)?.offM ?? Infinity;
}

/** One fix; `near`: it is by the stop to get off, or past it (rideTrip.ts restNear); `most` and `forMs`: offRule. A fix worse than POOR_FIX_M counts for nothing. */
export function offTrainStep(state: OffTrain, fix: RideFix, near: boolean, { most, forMs, rough = most, atStop, past }: OffRule = { most: TRAIN_SPEED_MS, forMs: OFF_MS }): OffTrain {
  if (!(fix.accuracyM <= POOR_FIX_M)) return state;
  const sure = fix.accuracyM <= OFF_SURE_M;
  const { run } = state;
  const seen = !!state.seen || !!atStop || (!!past && !!run && passedM(run.from.point, fix.point, past) <= PASSED_STOP_M);
  const here = { point: fix.point, accuracyM: fix.accuracyM, at: fix.at };
  const start = (): OffTrain => ({ off: false, seen, stood: state.stood, run: near ? { from: here, since: fix.at, last: fix.at, forMs, sure: sure ? 1 : 0, sureSince: sure ? fix.at : null } : null });
  if (!near || !run || fix.at - run.last > OFF_GAP_MS || fix.at < run.last) return start();
  // No speed of its own (some browsers): how far the fixes have got over a few seconds, less what they may be out by.
  const seconds = (fix.at - run.from.at) / 1000;
  const wentM = haversineM(run.from.point, fix.point) - run.from.accuracyM - fix.accuracyM;
  const paceMs = Math.max(fix.speedMs ?? 0, seconds > 0 ? wentM / seconds : 0);
  if (paceMs > Math.max(most, rough)) return start();
  // Too fast for the short count, or a bus creeping up to its stop from short of it: that begins again; the long one goes on.
  const kept = paceMs > most || (forMs === AT_BUS_STOP_MS && run.forMs > forMs) ? { ...run, forMs, sure: 0, sureSince: null } : run;
  const next: Run = { ...kept, from: seconds * 1000 >= SPEED_OVER_MS ? here : run.from, last: fix.at, forMs: Math.min(kept.forMs, forMs), sure: kept.sure + (sure ? 1 : 0), sureSince: kept.sureSince ?? (sure ? fix.at : null) };
  const off = state.off || (next.sure >= OFF_FIXES && next.sureSince !== null && sure && fix.at - next.sureSince >= next.forMs) || fix.at - next.since >= OFF_ROUGH_MS;
  const stood = state.stood || (!!atStop && next.sureSince !== null && fix.at - next.sureSince >= STOOD_MS);
  return { run: next, off, seen, stood };
}
