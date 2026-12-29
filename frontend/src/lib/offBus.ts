/**
 * Off a bus or ferry, up on the street: when the ride or walk after it may start (RideMode restAuto, onwardFollow.ts).
 * A bus halts at lights as it does at stops, and both go no faster than a rider for a while, so neither where it stands
 * nor its pace tells: what comes after a halt does. Pulled up to the stop from a light, it halts again and the count
 * begins again; gone on, it is soon faster than a rider. A rider let off stands or walks on where the bus would not, or
 * goes MOVED_M on from it at their own pace, away from the stop or by it, let off at it or well short of it. Going by the
 * stop with no halt since at a bus's speed is none of it (`halted` "no"), however slowly it then goes.
 */
import { haversineM, type LonLat } from "./geo.ts";
import { OFF_SURE_M, POOR_FIX_M, lineAlong, snap, type RideFix } from "./navigate.ts";
import type { OnBoardLeg } from "./onBoard.ts";
import { OFF_BUS_M, OFF_GAP_MS, OFF_ROUGH_MS, PAST_STOP_SPEED_MS, TRAIN_SPEED_MS, WALK_PACE_MS, trackLine, type OffTrain } from "./offTrain.ts";

/** Seen this long at walking pace, it halted. This one and those below: our defaults, unmeasured. */
const HALT_S = 5;
/** A walker's pace by rough fixes, whose speeds are too. Not by a ferry's: it comes in at a walk. */
const ROUGH_WALK_MS = 3.2;
/** Its stop is where it halts this near it; or up to PAST_STOP_M past it, once gone by it. */
const SHORT_STOP_M = 30;
const PAST_STOP_M = 60;
/** Standing or walking this long at the stop, or this long just short of it, is a rider's. */
const STANDS_MS = 2;
const STOOD_AT_MS = 30_000;
const STOOD_SHORT_MS = 60_000;
/** So does a bus held at a light there. The ride after it is only made ready then (`ready`); standing longer than a light holds one, it starts. */
const STOOD_LONG_MS = 120_000;
/** So is going this far from the halt and from the stop, no faster than TRAIN_SPEED_MS; from a halt past the stop, this far
 * from the stop: a bus held at the light there may go round to a bay beside it... */
const MOVED_M = 40;
const MOVED_PAST_M = 70;
/** ...and starts by itself only this far from the stop: such a loop is seldom wider. */
const MOVED_CLEAR_M = 100;
/** ...or, gone back by the stop, this far from it: a bus that came round to it halts there. */
const MOVED_BACK_M = 25;
/** ...or, where it stood at the stop as long as a rider does, this far will do. */
const MOVED_ON_M = 20;
/** ...let off no farther than this from the stop. */
const LET_OFF_M = 350;
/** Far past the stop, a fast rider's pace this long. */
const FAR_M = 250;
const FAR_MS = 8_000;
/** Where the fixes have no speed of their own, it is worked out over this long, or longer on rough ones. */
const PACE_S = 5;

export interface OffBus {
  /** Since where and when they have gone no faster than a walk. */
  slow?: { point: LonLat; at: number };
  /** It was seen to halt at its last stop, or a little short of it; "no": it went by at speed. Left out, the fixes do not tell. */
  halted?: "at" | "short" | "no";
  /** Its way went by that stop. */
  passed?: boolean;
  /** The last place it halted at, how far from the stop, and whether it has gone by the stop since, or halted at it; halted past it, whether it has come back by it; `long`: it stood there for STOOD_AT_MS. */
  halt?: { point: LonLat; at: number; stopM: number; by: boolean; past: boolean; back?: boolean; long?: boolean } | null;
  /** Standing or walking since it was at the stop: since when. */
  atSince?: number | null;
  /** The speed, evened out, and the fix the next is worked out from. */
  ms?: number | null;
  from?: { point: LonLat; accuracyM: number; at: number };
  last?: { point: LonLat; at: number };
  /** No faster than a rider since, by the stop or off every train and bus; than a fast one since. */
  rider?: number | null;
  fast?: number | null;
  /** Maybe off it: the ride after it is planned and shown under "Get off here", and nothing of it is said. Till at a bus's speed again. */
  ready?: boolean;
  /** Clearly off it: the ride after it may start by itself. */
  sure?: boolean;
}

const passedM = (from: LonLat, to: LonLat, place: LonLat): number => snap({ coordinates: [from, to], along: lineAlong([from, to]) }, place)?.offM ?? haversineM(to, place);

/** One fix; `near`: it is by the stop to get off, or past it (rideTrip.ts restNear). A fix worse than POOR_FIX_M counts for nothing. */
export function offBusStep(leg: Pick<OnBoardLeg, "stops" | "track" | "ferry">, was: OffTrain, fix: RideFix, near: boolean, away = false): OffTrain {
  if (!(fix.accuracyM <= POOR_FIX_M)) return was;
  const acc = Math.max(0, fix.accuracyM);
  const { point, at } = fix;
  const gone = !was.last || at < was.last.at || at - was.last.at > OFF_GAP_MS;
  const s: OffTrain = gone ? { run: null, off: false, halted: was.halted, passed: was.passed } : was;
  const stop = leg.stops[leg.stops.length - 1].point;
  const stopM = haversineM(stop, point);
  const line = trackLine(leg.track ?? leg.stops.map((x) => x.point));
  const beyond = (place: LonLat) => (snap(line, place)?.alongM ?? 0) >= line.along[line.along.length - 1] - 1;
  const past = beyond(point);

  const paceS = s.from ? (at - s.from.at) / 1000 : 0;
  const apart = paceS >= Math.max(PACE_S, acc / 2.5);
  const overM = s.from ? haversineM(s.from.point, point) : 0;
  const measured = fix.speedMs ?? (apart ? Math.max(0, overM - acc / 4) / paceS : null);
  // One wrong speed says little: evened out with those of the seconds before.
  const ms = measured === null ? (s.ms ?? null) : fix.speedMs === null || s.ms == null ? measured : measured + (s.ms - measured) * 0.5 ** ((at - s.last!.at) / 1000);
  const from = !s.from || apart ? { point, accuracyM: acc, at } : s.from;

  // Standing or walking, by the ground covered too, half of what the fix may be out by allowed for.
  const slowS = s.slow ? (at - s.slow.at) / 1000 : -1;
  const slowly = fix.speedMs === null ? !apart || (overM - acc / 2) / paceS <= WALK_PACE_MS : acc > OFF_SURE_M && !leg.ferry ? ms! <= ROUGH_WALK_MS : fix.speedMs <= WALK_PACE_MS;
  const still = slowS >= 0 && slowly && haversineM(s.slow!.point, point) <= WALK_PACE_MS * slowS + acc / 2;
  const slow = still ? s.slow! : { point, at };
  const went = !!s.last && passedM(s.last.point, point, stop) <= SHORT_STOP_M + acc / 2;
  // Round the block it comes to its stop from beyond: only one that went by it is past it.
  const passed = !!s.passed || went;
  const atStop = stopM <= Math.max(OFF_BUS_M, acc);
  const isAt = (place: LonLat, placeM = haversineM(stop, place)) => placeM <= Math.max(OFF_BUS_M, acc) || (passed && placeM <= PAST_STOP_M && beyond(place));
  const atIt = isAt(point, stopM);
  const halts = still && slowS >= (fix.speedMs === null ? Math.max(HALT_S, acc / 2) : HALT_S);
  const tooFast = ms !== null && ms > TRAIN_SPEED_MS;
  const setsOff = (fix.speedMs ?? 0) <= TRAIN_SPEED_MS;
  let halt = tooFast ? null : (s.halt ?? null);
  // One stood at as long as a rider does stays: setting off from there at a walk is no new halt.
  if (halts && halt?.at !== slow.at && !halt?.long) halt = { point: slow.point, at: slow.at, stopM: haversineM(stop, slow.point), by: atIt, past: past && !atStop };
  else if (halt && !halt.by && (went || (halts && atIt))) halt = { ...halt, by: true };
  if (halt?.past && !halt.back && s.last && haversineM(halt.point, point) >= OFF_BUS_M && passedM(s.last.point, point, stop) <= Math.max(OFF_BUS_M, acc)) halt = { ...halt, back: true };
  const short = stopM <= SHORT_STOP_M;
  const seen = halts && (atIt || short) ? (atIt ? "at" : "short") : undefined;
  const halted = s.halted === "at" ? "at" : (seen ?? s.halted ?? (passed && past && tooFast && stopM > Math.max(SHORT_STOP_M, acc) ? "no" : undefined));

  const rider = tooFast || !(near || away) ? null : (s.rider ?? at);
  const fast = ms !== null && ms > PAST_STOP_SPEED_MS ? null : (s.fast ?? at);
  const stoodMs = still ? at - slow.at : 0;
  // Counted from its coming to the stop, creeping up to it or not; walked away from there it goes on.
  const atSince = still ? (s.atSince ?? (!atIt ? null : isAt(slow.point) ? slow.at : at)) : null;
  if (halt && !halt.long && atSince !== null && at - atSince >= STOOD_AT_MS) halt = { ...halt, long: true };
  const movedM = Math.max(halt?.long ? MOVED_ON_M : MOVED_M, 2 * acc);
  const awayM = halt?.past && !halt.long ? Math.max(halt.back ? MOVED_BACK_M : MOVED_PAST_M, 2 * acc) : movedM;
  const letOff = !!halt && halted !== "no" && setsOff && halt.stopM <= LET_OFF_M && haversineM(halt.point, point) >= movedM && stopM >= (halt.by ? awayM : halt.stopM + awayM);
  const clear = letOff && (!halt?.past || !!halt.back || stopM >= Math.max(halt.stopM <= SHORT_STOP_M ? MOVED_PAST_M : MOVED_CLEAR_M, 2 * acc));
  const stands = fix.speedMs === null || ms === null || ms <= STANDS_MS;
  const stood = stands && ((atSince !== null && at - atSince >= STOOD_AT_MS) || (short && stoodMs >= STOOD_SHORT_MS));
  const walked = stood && fix.speedMs !== null && haversineM(slow.point, point) >= Math.max(MOVED_M, 2 * acc);
  const stoodLong = stands && ((atSince !== null && at - atSince >= STOOD_LONG_MS) || (short && stoodMs >= STOOD_LONG_MS));
  const far = stopM > FAR_M && acc <= OFF_SURE_M;
  const sped = far && (halted === "at" || halted === "short") && fast !== null && at - fast >= FAR_MS;
  const sure = near && ((!!s.sure && !tooFast) || clear || walked || stoodLong || sped);
  const ready = sure || (near && ((!!s.ready && !tooFast) || letOff || stood));
  // Never seen to halt by it: offered only, after a walker's minute, or, gone well past it, a rider's few seconds, else their minute.
  const offered = far && passed && halted !== "no" && rider !== null && at - rider >= FAR_MS;
  const off = ready || (s.off && !tooFast) || (near && offered) || ((far || !near || stoodMs >= OFF_ROUGH_MS) && rider !== null && at - rider >= OFF_ROUGH_MS);
  return { run: null, off, ready, sure, slow, halted, passed, halt, atSince, ms, from, last: { point, at }, rider, fast };
}
