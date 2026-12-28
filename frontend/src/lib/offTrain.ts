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
/** At a bus's stop on the spot, the doors may still be shut: this long, or OFF_MOVED_M from where it stood. Our defaults, unmeasured. */
const OFF_STOP_MS = 30_000;
const OFF_MOVED_M = 10;
/** Fixes that stay rough (worse than OFF_SURE_M, POOR_FIX_M or better) this long will do. Our default, unmeasured. */
export const OFF_ROUGH_MS = 60_000;
/** No fix for this long: the fixes before say nothing of now, and the count starts again. Our default, unmeasured. */
export const OFF_GAP_MS = 30_000;
/** How far apart the two fixes are that a speed is worked out from, where they have none of their own. Our default, unmeasured. */
const SPEED_OVER_MS = 10_000;

/** This far to the side of the train's track, a sure fix is not on it (a station's other tracks, the fix's own error). Our default, unmeasured. */
export const CLEAR_TRACK_M = 60;
/** Past the track's end, how it was heading is taken from its last this much. Our default, unmeasured. */
const HEADING_OVER_M = 200;

/** Whether a sure fix is off the train's track (to the stop to get off), to its side; ahead of its end the train may have gone on. */
export function clearOfTrack(track: LonLat[] | null, fix: RideFix): boolean {
  if (!track || !(fix.accuracyM <= OFF_SURE_M)) return false;
  const line = { coordinates: track, along: lineAlong(track) };
  const at = snap(line, fix.point);
  if (!at || at.offM <= CLEAR_TRACK_M) return false;
  const lengthM = line.along[line.along.length - 1];
  if (at.alongM < lengthM - 1) return true;
  const end = track[track.length - 1];
  const back = track[Math.max(0, line.along.findIndex((m) => m > lengthM - HEADING_OVER_M) - 1)];
  // Within 60 degrees of straight on: no nearer the place they came from than the square of both, less the two's product.
  return haversineM(back, fix.point) ** 2 < haversineM(back, end) ** 2 + at.offM ** 2 + haversineM(back, end) * at.offM;
}

/** A leg's track, or, with none (most buses), the straight lines between its stops. */
export const legTrack = (leg: { track?: LonLat[] | null; stops: { point: LonLat }[] }): LonLat[] => leg.track ?? leg.stops.map((stop) => stop.point);

/** Where a fix is on a train's or bus's way: on it "short" of the stop to get off (held at a light or a signal there, nobody is off yet), "past" its end, or neither. */
export function placeByStop(track: LonLat[] | null, fix: Pick<RideFix, "point" | "accuracyM">): "short" | "past" | null {
  if (!track || track.length < 2) return null;
  const line = { coordinates: track, along: lineAlong(track) };
  const at = snap(line, fix.point);
  if (!at) return null;
  const lengthM = line.along[line.along.length - 1];
  const outM = OFF_BUS_M + Math.max(0, fix.accuracyM);
  if (at.alongM >= lengthM - 1) return "past";
  return at.offM <= outM && at.alongM < lengthM - outM ? "short" : null;
}

/** What fixes must be to be a rider's, off this train, bus or ferry: no faster than `most`, for at least `forMs`, and `stillMs` without moving off. */
export interface OffRule {
  most: number;
  forMs: number;
  stillMs?: number;
}

/**
 * The rule for this fix; `stop`: where they get off. By the stop (STATION_QUIET_M), a walker's pace, as a train, bus or ferry
 * goes no faster than a rider itself on the way in, but clear of a train's track, or for longer just past a bus's stop, a
 * rider's; well past it, a rider's. Short of the stop on the track, it takes the longest.
 */
export function offRule(rail: boolean, track: LonLat[] | null, stop: LonLat, fix: RideFix): OffRule {
  if (rail && clearOfTrack(track, fix)) return { most: CARRIED_SPEED_MS, forMs: OFF_MS };
  const fromStopM = haversineM(stop, fix.point);
  if (fromStopM <= STATION_QUIET_M) {
    if (fromStopM <= Math.max(OFF_BUS_M, fix.accuracyM)) return { most: WALK_PACE_MS, forMs: OFF_MS, ...(rail ? {} : { stillMs: OFF_STOP_MS }) };
    const place = placeByStop(track, fix);
    return { most: !rail && place === "past" ? TRAIN_SPEED_MS : WALK_PACE_MS, forMs: place === "short" ? OFF_ROUGH_MS : OFF_BUS_MS };
  }
  return { most: !rail && fix.accuracyM <= OFF_SURE_M ? PAST_STOP_SPEED_MS : TRAIN_SPEED_MS, forMs: OFF_MS };
}

/** Fixes in a row at no more than TRAIN_SPEED_MS: when they began and how many were sure; `from`: the one the speed is counted from. */
interface Run {
  from: { point: LonLat; accuracyM: number; at: number };
  /** Where it began. */
  start: LonLat;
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

/** One fix; `near`: it is by the stop to get off, or past it (rideTrip.ts restNear); `most` and `forMs`: offRule. A fix worse than POOR_FIX_M counts for nothing. */
export function offTrainStep(state: OffTrain, fix: RideFix, near: boolean, { most, forMs, stillMs = 0 }: OffRule = { most: TRAIN_SPEED_MS, forMs: OFF_MS }): OffTrain {
  if (!(fix.accuracyM <= POOR_FIX_M)) return state;
  const sure = fix.accuracyM <= OFF_SURE_M;
  const here = { point: fix.point, accuracyM: fix.accuracyM, at: fix.at };
  const start = (): OffTrain => ({ off: false, run: near ? { from: here, start: fix.point, since: fix.at, last: fix.at, sure: sure ? 1 : 0, sureSince: sure ? fix.at : null } : null });
  const { run } = state;
  if (!near || !run || fix.at - run.last > OFF_GAP_MS || fix.at < run.last) return start();
  if (fix.speedMs !== null && fix.speedMs > most) return start();
  // No speed of its own (some browsers): how far the fixes have got over a few seconds, less what they may be out by.
  const seconds = (fix.at - run.from.at) / 1000;
  const wentM = haversineM(run.from.point, fix.point) - run.from.accuracyM - fix.accuracyM;
  if (seconds > 0 && wentM / seconds > most) return start();
  const next: Run = { ...run, from: seconds * 1000 >= SPEED_OVER_MS ? here : run.from, last: fix.at, sure: run.sure + (sure ? 1 : 0), sureSince: run.sureSince ?? (sure ? fix.at : null) };
  const stoodMs = haversineM(run.start, fix.point) < OFF_MOVED_M ? Math.max(forMs, stillMs) : forMs;
  const off = state.off || (next.sure >= OFF_FIXES && next.sureSince !== null && sure && fix.at - next.sureSince >= stoodMs) || fix.at - next.since >= OFF_ROUGH_MS;
  return { run: next, off };
}
