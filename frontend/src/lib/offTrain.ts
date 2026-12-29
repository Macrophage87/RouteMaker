/**
 * Off the train or bus, up on the street: when the ride after it may start by itself (RideMode restAuto). The stop
 * counts as reached 150 m before it (lib/onBoard.ts AT_STOP_M), so a ride started at the first fix near it was planned
 * from a moving train. Only fixes say it, never the clock: a few sure ones in a row that go no faster than a rider, or,
 * where the fixes stay rough between tall buildings, about a minute of those. Clear of the train's track, faster ones
 * will do: a rider who sets off at 18 mph. By the stop, and still on a train's track, only a walker's pace: a train rolls up to
 * its platform no faster than a rider. Off a bus or ferry, which has no track: offBus.ts.
 */
import { haversineM, type LonLat } from "./geo.ts";
import { OFF_FIXES, OFF_MS, OFF_SURE_M, POOR_FIX_M, lineAlong, snap, type RideFix } from "./navigate.ts";
import { STATION_QUIET_M } from "./onward.ts";
import { offBusStep, type OffBus } from "./offBus.ts";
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

const LINES = new WeakMap<LonLat[], { coordinates: LonLat[]; along: Float64Array }>();

/** A leg's track with its lengths, measured once. */
export function trackLine(track: LonLat[]): { coordinates: LonLat[]; along: Float64Array } {
  const line = LINES.get(track) ?? { coordinates: track, along: lineAlong(track) };
  LINES.set(track, line);
  return line;
}

/** Whether a fix is off the train's track (to the stop to get off), to its side by more than it may be out; ahead of its end the train may have gone on. */
export function clearOfTrack(track: LonLat[] | null, fix: RideFix): boolean {
  if (!track || !(fix.accuracyM <= POOR_FIX_M)) return false;
  const line = trackLine(track);
  const at = snap(line, fix.point);
  if (!at || at.offM <= CLEAR_TRACK_M + (fix.accuracyM > OFF_SURE_M ? fix.accuracyM : 0)) return false;
  const lengthM = line.along[line.along.length - 1];
  if (at.alongM < lengthM - 1) return true;
  const end = track[track.length - 1];
  const back = track[Math.max(0, line.along.findIndex((m) => m > lengthM - HEADING_OVER_M) - 1)];
  // Within 60 degrees of straight on: no nearer the place they came from than the square of both, less the two's product.
  return haversineM(back, fix.point) ** 2 < haversineM(back, end) ** 2 + at.offM ** 2 + haversineM(back, end) * at.offM;
}

/** What fixes must be to be a rider's, off this train, bus or ferry: no faster than `most`, for at least `forMs`; or than `rough`, sure or not, over `roughMs`. */
export interface OffRule {
  most: number;
  forMs: number;
  rough?: number;
  roughMs?: number;
}

/**
 * The rule for this fix. By the stop to get off (STATION_QUIET_M) a walker's pace, as a train goes no faster than a rider itself
 * on the way in; clear of a train's track, or well past any stop, a rider's. Short of a train's stop, held at a signal, nobody
 * is off yet: the longest. By it a rider's pace that long will do too (rough fixes are seldom all a walker's), but not by a fix
 * good to OFF_BUS_M on its track: a streetcar rolls that slowly from light to light.
 */
export function offRule(leg: Pick<OnBoardLeg, "track" | "stops">, fix: RideFix): OffRule {
  if (clearOfTrack(leg.track ?? null, fix)) return { most: CARRIED_SPEED_MS, forMs: OFF_MS };
  const fromStopM = haversineM(leg.stops[leg.stops.length - 1].point, fix.point);
  if (fromStopM > STATION_QUIET_M) return { most: TRAIN_SPEED_MS, forMs: OFF_MS };
  const line = trackLine(leg.track ?? []);
  const at = line.coordinates.length > 1 ? snap(line, fix.point) : null;
  const past = !!at && at.alongM >= line.along[line.along.length - 1] - 1;
  const slow = { most: WALK_PACE_MS, rough: TRAIN_SPEED_MS };
  if (fromStopM <= Math.max(OFF_BUS_M, fix.accuracyM)) return { ...slow, forMs: OFF_MS };
  if (!at || past || at.offM > OFF_BUS_M + Math.max(0, fix.accuracyM)) return { ...slow, forMs: OFF_BUS_MS };
  return { ...(fix.accuracyM <= OFF_BUS_M ? { most: WALK_PACE_MS } : slow), forMs: OFF_ROUGH_MS };
}

/** Fixes in a row at no more than TRAIN_SPEED_MS: when they began and how many were sure; `from`: the one the speed is counted from. */
interface Run {
  from: { point: LonLat; accuracyM: number; at: number };
  since: number;
  last: number;
  /** The least time any fix of it called for: seen at the stop, they may walk back along the track. */
  forMs: number;
  sure: number;
  sureSince: number | null;
}

export interface OffTrain extends OffBus {
  run: Run | null;
  /** Off it, as far as pace tells. False again once at train speed. */
  off: boolean;
}

export const OFF_TRAIN_START: OffTrain = { run: null, off: false };

/** Whether the ride after this train, bus or ferry may start by itself: off a bus or ferry by what came after a halt (offBus.ts); `off` alone only offers it. */
export function offForSure(leg: Pick<OnBoardLeg, "bus" | "ferry">, { off, sure }: OffTrain): boolean {
  return leg.bus || leg.ferry ? !!sure : off;
}

/** One fix; `near`: it is by the stop to get off, or past it (rideTrip.ts restNear); the rest: offRule. A fix worse than POOR_FIX_M counts for nothing. */
export function offTrainStep(state: OffTrain, fix: RideFix, near: boolean, { most, forMs, rough = most, roughMs = OFF_ROUGH_MS }: OffRule = { most: TRAIN_SPEED_MS, forMs: OFF_MS }): OffTrain {
  if (!(fix.accuracyM <= POOR_FIX_M)) return state;
  const sure = fix.accuracyM <= OFF_SURE_M;
  const { run } = state;
  const here = { point: fix.point, accuracyM: fix.accuracyM, at: fix.at };
  const start = (): OffTrain => ({ off: false, run: near ? { from: here, since: fix.at, last: fix.at, forMs, sure: sure ? 1 : 0, sureSince: sure ? fix.at : null } : null });
  if (!near || !run || fix.at - run.last > OFF_GAP_MS || fix.at < run.last) return start();
  const overS = (fix.at - run.from.at) / 1000;
  // No speed of its own (some browsers): how far the fixes have got over a few seconds, less what they may be out by.
  const wentM = haversineM(run.from.point, fix.point) - run.from.accuracyM - fix.accuracyM;
  const paceMs = Math.max(fix.speedMs ?? 0, overS > 0 ? wentM / overS : 0);
  if (paceMs > Math.max(most, rough)) return start();
  // Too fast for the short count: that begins again; the long one goes on.
  const kept = paceMs > most ? { ...run, forMs, sure: 0, sureSince: null } : run;
  const next: Run = { ...kept, from: overS * 1000 >= SPEED_OVER_MS ? here : run.from, last: fix.at, forMs: Math.min(kept.forMs, forMs), sure: kept.sure + (sure ? 1 : 0), sureSince: kept.sureSince ?? (sure ? fix.at : null) };
  const off = state.off || (next.sure >= OFF_FIXES && next.sureSince !== null && sure && fix.at - next.sureSince >= next.forMs) || fix.at - next.since >= roughMs;
  return { run: next, off };
}

/** One fix off a train, bus or ferry; `near` as in offTrainStep, `away`: off every train and bus still to come; `brief`: offBusStep. */
export function offStep(leg: Pick<OnBoardLeg, "bus" | "ferry" | "track" | "stops">, state: OffTrain, fix: RideFix, near: boolean, away = false, brief = false): OffTrain {
  return leg.bus || leg.ferry ? offBusStep(leg, state, fix, near, away, brief) : offTrainStep(state, fix, near || away, near ? offRule(leg, fix) : { most: TRAIN_SPEED_MS, forMs: OFF_ROUGH_MS });
}
