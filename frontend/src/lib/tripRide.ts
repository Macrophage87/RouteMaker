/**
 * A trip's fixes followed on the ride screen: the walk before the line, the line's own step (navigate.ts), and its end
 * said as the plan's finish. What the trip is comes from rideTrip.ts; this loads with Ride mode alone, not with the page.
 */
import { haversineM, type LonLat } from "./geo.ts";
import { ARRIVE_M, END_HELD_MS, POOR_FIX_M, START_M, WINDOW_AHEAD_M, cueSpoken, offThreshold, snap, startState, step, type RideEvent, type RideFix, type RideModel, type RideState, type Verbosity } from "./navigate.ts";
import { AT_STOP_M, ROUGH_FIX_M, type OnBoardLeg } from "./onBoard.ts";
import { PAST_STOP_SPEED_MS } from "./offTrain.ts";
import { pastBoarding } from "./onBoardStep.ts";
import { STATION_QUIET_M, WALK_DONE_M } from "./onward.ts";
import { boardSaid, finishSaid } from "./boardSaid.ts";
import { CARRIED_SPEED_MS } from "./stationQuiet.ts";
import { approachStartSaid, withFinish, type RideApproach, type RideTrip } from "./rideTrip.ts";
import { DOCKED_M } from "./rideDock.ts";
import { footStep, walkStart, walkStep } from "./walkCues.ts";

/**
 * Whether this fix is at the line's start: START_M from it, or, with the walk to it routed, WALK_DONE_M, straight or
 * along the walk (`walkedM`), or the fix's own accuracy: START_M as the crow flies was a block early round a corner.
 */
function atStart(approach: Pick<RideApproach, "at" | "walk" | "parts">, fix: Pick<RideFix, "point" | "accuracyM">, walkedM: number | null = null): boolean {
  if (fix.accuracyM > POOR_FIX_M) return false;
  const routed = !!approach.walk || approach.parts?.[approach.parts.length - 1]?.kind === "walk";
  const m = haversineM(fix.point, approach.at);
  return m <= (routed ? Math.min(START_M, Math.max(WALK_DONE_M, fix.accuracyM)) : START_M) || (!!approach.walk && walkedM !== null && walkedM >= approach.walk.lengthM - WALK_DONE_M && m <= START_M);
}

/** How far along the line this fix is, on it; null off it. */
function alongLine(model: Pick<RideModel, "coordinates" | "along">, fix: Pick<RideFix, "point" | "accuracyM">): number | null {
  const found = snap(model, fix.point);
  return found !== null && found.offM <= offThreshold(fix.accuracyM) ? found.alongM : null;
}

/**
 * The walk before the line: whether this fix has reached the line's start (`atStart`), or is riding the line well along
 * it (a bike taken somewhere else). Poor fixes never end the walk.
 */
export function approachReached(model: Pick<RideModel, "coordinates" | "along">, approach: Pick<RideApproach, "at" | "walk" | "parts">, fix: Pick<RideFix, "point" | "accuracyM">, walkedM: number | null = null): boolean {
  if (fix.accuracyM > POOR_FIX_M) return false;
  if (atStart(approach, fix, walkedM)) return true;
  // The dock skipped (a bike taken at another dock, or GPS that never came within START_M of it): on the
  // line at least WINDOW_AHEAD_M along it, the walk is over and the cues take up from there, the ones
  // already passed dropped (navigate.ts step). Nearer the start, a walk beside the line stays a walk.
  return (alongLine(model, fix) ?? 0) >= WINDOW_AHEAD_M;
}

/**
 * On the share bike: this fast (7 mph, above any walking pace) for RIDING_FIXES good fixes in a row over RIDING_HOLD_MS,
 * as one fix's speed jumps; or off the dock and OFF_DOCK_M along the line at OFF_DOCK_MS (4.5 mph) on average.
 * Our defaults, unmeasured.
 */
export const RIDING_MS = 3.1;
const RIDING_FIXES = 3;
const RIDING_HOLD_MS = 5_000;
export const OFF_DOCK_M = 50;
const OFF_DOCK_MS = 2;
/** This far from the dock, any way, the bike is ridden however slowly: a red light by the dock keeps the average low (not on a train passing it, `onTrain`). Our default, unmeasured. */
const GONE_FROM_DOCK_M = 250;
/** Faster than this (27 mph) at two fixes in a row, as one jumps, is a train or a car, and so is any speed for TOO_FAST_HOLD_MS after it: a train slows and starts at a bike's. Our defaults, unmeasured. */
const TOO_FAST_MS = 12;
const TOO_FAST_HOLD_MS = 120_000;
/** Fixes further apart than this are not in a row. */
const RIDING_GAP_MS = 15_000;

/** The last good fix, and the first and count of those at riding speed in a row up to it. */
export interface RidingPace {
  point: LonLat;
  at: number;
  from: { point: LonLat; at: number } | null;
  fixes: number;
  /** The last good fix was faster than a bike (TOO_FAST_MS). */
  fast?: boolean;
  /** The last fix faster than a bike, and the one before it too. */
  tooFastAt?: number;
}

/** Too fast for a bike lately. */
const onTrain = (pace: Pick<RidingPace, "at" | "tooFastAt"> | null): boolean => pace?.tooFastAt !== undefined && pace.at - pace.tooFastAt < TOO_FAST_HOLD_MS;

/** A good fix into the pace: its own speed, or the ground covered since the last where the phone gives none. */
export function ridingStep(pace: RidingPace | null, fix: RideFix): RidingPace {
  const ms = pace ? fix.at - pace.at : Infinity;
  const known = ms > 0 && ms <= RIDING_GAP_MS;
  const speed = fix.speedMs !== null && fix.speedMs >= 0 ? fix.speedMs : pace && known ? haversineM(pace.point, fix.point) / (ms / 1000) : 0;
  const fast = speed > TOO_FAST_MS;
  const tooFastAt = fast && known && pace?.fast ? fix.at : pace?.tooFastAt;
  const here = { point: fix.point, at: fix.at, ...(fast ? { fast } : {}), ...(tooFastAt === undefined ? {} : { tooFastAt }) };
  if (fast || speed < RIDING_MS || onTrain({ at: fix.at, tooFastAt })) return { ...here, from: null, fixes: 0 };
  return pace?.from && known ? { ...here, from: pace.from, fixes: pace.fixes + 1 } : { ...here, from: { point: fix.point, at: fix.at }, fixes: 1 };
}

/** Riding by its pace: fast for long enough, and really gone somewhere (a stopped phone's speed jumps too). */
export function atRidingPace(pace: RidingPace | null | undefined): boolean {
  if (!pace?.from || pace.fixes < RIDING_FIXES) return false;
  const ms = pace.at - pace.from.at;
  return ms >= RIDING_HOLD_MS && haversineM(pace.from.point, pace.point) >= (RIDING_MS * ms) / 2000;
}

/** Arrived, then this far (300 ft) from the drop-off on foot: the bike is docked. Our default, unmeasured. */
export const WALKED_OFF_M = 91;
/** After arriving at the drop-off: ridden away from it (another dock looked for), or left on foot. */
export interface DockLeave {
  pace: RidingPace;
  rode: boolean;
  left: boolean;
}

export function dockLeaveStep(was: DockLeave | null, fix: RideFix, dock: LonLat, offM = WALKED_OFF_M): DockLeave {
  const pace = ridingStep(was?.pace ?? null, fix);
  const awayM = haversineM(fix.point, dock);
  const rode = atRidingPace(pace) || (!!was?.rode && awayM > DOCKED_M);
  return { pace, rode, left: !!was?.left || (!rode && awayM > offM) };
}

/**
 * Ride mode's own state around the line's (navigate.ts RideState): whether the rider is still walking to
 * the dock, whether the walk has been said, and the last good fix, kept after arrival too (the line's
 * state stops taking fixes once arrived), for Ride the rest.
 */
export interface TripRide {
  ride: RideState;
  walking: boolean;
  /** At a share bike's pick-up dock, the bike not ridden off yet: nothing is off route, and no undocked time runs. */
  atDock?: boolean;
  /** At the dock: the first fix away from it since the rider was last there. */
  left?: { point: LonLat; at: number } | null;
  /** The last fix at the dock: the bike counts as undocked from then, as GPS may be lost while it is taken. */
  dockAt?: number;
  /** On foot, near the train's or bus's stop since then with a crossing still ahead (boardingStep). */
  heldSince?: number | null;
  /** By the stop the line ends at: since when within reach of it (`waits`), and when last near it (`by`). */
  atStop?: AtStop | null;
  /** The pace, for a share bike ridden off (atRidingPace). */
  pace?: RidingPace | null;
  walkSaid: boolean;
  /** `stood`: where and since when the rider has been in one place (STOOD_M) up to it, by fixes in a row. */
  lastGood: { point: LonLat; at: number; stood?: { point: LonLat; at: number } } | null;
  /** The walk to the line's start, turn by turn (the approach's `walk`): where on it the rider is. */
  walk?: RideState | null;
  /** On a train or bus before the line, which may pass over it: the line is not reached yet. Given with each fix. */
  aboard?: boolean;
  /** A train or bus before the line is still to come or being ridden: its speed is not the bike's. Given with each fix. */
  trainAhead?: boolean;
  /** While aboard: the first of the good fixes in a row at the line's start or along the line (`offBoard`). */
  reachedFrom?: { point: LonLat; at: number } | null;
  /** Walking to a share bike's dock, on the line well past it: where along it and when, taken afresh every SLOW_MS. */
  slowFrom?: { m: number; at: number; point: LonLat } | null;
}
/** A slow rider who skipped the dock: on along the line for SLOW_RIDE_MS at OFF_DOCK_MS on average. Our defaults, unmeasured. */
const SLOW_RIDE_MS = 25_000;
const SLOW_MS = 60_000;

/**
 * Off a train still counted as ridden (its last stop never seen: an exit away from it, or off a stop early): stayed at
 * the line's start this long, or gone along the line for ALONG_MS slower than a train averages with its stops. Our
 * defaults, unmeasured.
 */
const AT_START_MS = 20_000;
const ALONG_MS = 120_000;
const ALONG_MPS = [1, 7] as const;

function offBoard(approach: Pick<RideApproach, "at">, from: { point: LonLat; at: number }, fix: RideFix): boolean {
  const ms = fix.at - from.at;
  if (ms >= AT_START_MS && haversineM(from.point, approach.at) <= START_M && haversineM(fix.point, approach.at) <= START_M) return true;
  const mps = haversineM(from.point, fix.point) / (ms / 1000);
  return ms >= ALONG_MS && mps >= ALONG_MPS[0] && mps <= ALONG_MPS[1];
}

export function tripRideStart(trip: RideTrip | null, ride: RideState = startState()): TripRide {
  return { ride, walking: !!trip?.approach, walkSaid: false, lastGood: null, walk: trip?.approach?.walk ? walkStart() : null };
}

/**
 * One fix into a ride, on a trip or not: while walking to the dock, the marker moves and nothing is taken
 * as off route (the walk said at the first good fix, unless that fix is already at the dock); then
 * the line's own step (navigate.ts) takes over, its arrival said as the plan's finish. A share bike has a state between
 * the two, at the dock (`atDock`): the line's cues begin, but nothing is off route until the bike is ridden off. A bike
 * taken elsewhere is known by its pace, and "At {dock}" is then not said. `undockAt`, at the fix a share bike's ride
 * begins: since when. `notes` are said politely, as Ride mode's notes are.
 */
export function tripStep(
  model: RideModel,
  trip: RideTrip | null,
  s: TripRide,
  fix: RideFix,
  level: Verbosity,
  replan = true,
): { state: TripRide; events: RideEvent[]; notes: string[]; undockAt?: number } {
  const good = fix.accuracyM <= POOR_FIX_M;
  const spot = { point: fix.point, at: fix.at };
  const stood = s.lastGood?.stood;
  const lastGood = good ? { ...spot, stood: stood && fix.at - s.lastGood!.at <= RIDING_GAP_MS && haversineM(stood.point, fix.point) <= STOOD_M ? stood : spot } : s.lastGood;
  const notes: string[] = [];
  const approach = trip?.approach ?? null;
  let walkSaid = s.walkSaid;
  const share = !!approach && !!trip?.shareBike;
  const pace = share && (s.walking || s.atDock) ? (good ? ridingStep(s.pace ?? null, fix) : (s.pace ?? null)) : null;
  const riding = !s.trainAhead && atRidingPace(pace);
  let atDock = s.atDock === true;
  let left = s.left ?? null;
  let dockAt = s.dockAt;
  let from = s.ride;
  if (s.walking && approach) {
    // Walking to a share bike's dock, the new line may pass the rider first: only a riding pace is a bike taken elsewhere.
    const walked = s.walk?.progressM ?? null;
    const toDock = share && !!trip?.shareDocks && !s.trainAhead;
    const onM = toDock && good && !onTrain(pace) ? alongLine(model, fix) : null;
    const slowFrom = !good ? (s.slowFrom ?? null) : onM === null || onM < WINDOW_AHEAD_M ? null : s.slowFrom && fix.at - s.slowFrom.at <= SLOW_MS ? s.slowFrom : { m: onM, at: fix.at, point: fix.point };
    const slowM = slowFrom ? (OFF_DOCK_MS * (fix.at - slowFrom.at)) / 1000 : 0;
    // Over the ground too: where the line meets itself, the place along it jumps under a walker.
    const slow = !!slowFrom && onM !== null && fix.at - slowFrom.at >= SLOW_RIDE_MS && onM - slowFrom.m >= slowM && haversineM(slowFrom.point, fix.point) >= slowM;
    const reached = riding || slow || (toDock ? good && atStart(approach, fix, walked) : approachReached(model, approach, fix, walked));
    const reachedFrom = !s.aboard || (good && !reached) ? null : (s.reachedFrom ?? (reached ? { point: fix.point, at: fix.at } : null));
    if (!reached || (s.aboard && !(reachedFrom && offBoard(approach, reachedFrom, fix)))) {
      // Begun at the station, maybe with no good fix there: its train is said at any.
      const first = approach.parts?.[0];
      const train = first?.kind === "transit" ? first : null;
      if ((good || train) && !walkSaid) {
        notes.push(train ? boardSaid(train, fix.at) : approachStartSaid(approach));
        walkSaid = true;
      }
      const ride = { ...s.ride, fix, goodFix: good ? fix : s.ride.goodFix };
      // The walk's turns, said as a ride's are (lib/walkCues.ts), where the plan routed it.
      const turns = approach.walk ? walkStep(approach.walk, s.walk ?? walkStart(), fix, level) : null;
      return { state: { ride, walking: true, walkSaid, lastGood, walk: turns?.state ?? s.walk ?? null, reachedFrom, slowFrom, pace }, events: turns?.events ?? [], notes };
    }
    const here = !riding && atStart(approach, fix, walked);
    if (here || !share) notes.push(approach.reached);
    // A Rebalance Ride (no docks watched) asks where to dock there, and rides on from its answer.
    atDock = here && share && !!trip?.shareDocks;
    if (atDock) dockAt = fix.at;
  } else if (atDock && approach && good) {
    const here = atStart(approach, fix);
    // Walked on along the line and back: the ride has still to begin.
    if (here && left && (from.furthestM ?? 0) > OFF_DOCK_M) from = { ...startState(), goodFix: from.goodFix };
    if (here) dockAt = fix.at;
    left = here ? null : (left ?? { point: fix.point, at: fix.at });
    const mps = left && fix.at > left.at ? haversineM(left.point, fix.point) / ((fix.at - left.at) / 1000) : 0;
    atDock = !riding && (haversineM(fix.point, approach.at) < GONE_FROM_DOCK_M || onTrain(pace)) && !(mps >= OFF_DOCK_MS && (alongLine(model, fix) ?? 0) >= OFF_DOCK_M);
  }
  if (atDock) {
    const out = step(model, from, fix, level, false);
    const { alongside: _along, ...was } = out.state;
    const on = was.off ? { ...was, off: false, offSince: null, offCount: 0 } : was;
    // Still at it or on the last steps to it, no bike yet: "Take a classic bike." alone, the line's turns once going away from it or at a riding speed.
    const away = !!left && haversineM(fix.point, approach!.at) > haversineM(left.point, approach!.at);
    const waits = !away && !((fix.speedMs ?? 0) >= RIDING_MS);
    const said = waits ? from.said : was.said;
    // Walked back along it: placed on it afresh.
    const ride = was.backAtM === undefined ? { ...on, said } : { ...startState(), fix, goodFix: was.goodFix, said };
    const events = waits ? [] : out.events.filter((e) => e.kind === "cue");
    return { state: { ride, walking: false, atDock, left, dockAt, pace, walkSaid, lastGood, walk: s.walk ?? null }, events: withFinish(events, finishSaid(trip, fix.at)), notes };
  }
  const undockAt = share && (s.walking || s.atDock) ? (dockAt ?? (riding ? pace?.from?.at : undefined) ?? fix.at) : undefined;
  if (trip?.onFoot) {
    // On foot the line is never off route nor re-planned (lib/walkCues.ts footStep's rule); its end is the trip's.
    const walked = footStep(model, s.ride, fix, level);
    const { ride, events, ...held } = boardingStep(model, trip, walked.state, walked.events, fix, s);
    return { state: { ride, walking: false, walkSaid, lastGood, walk: s.walk ?? null, ...held }, events: withFinish(events, finishSaid(trip, fix.at)), notes };
  }
  let out = step(model, from, fix, level, replan);
  // Not off route while still at the start (START_M): the ride has not moved off yet.
  if (approach && out.state.off && (out.state.progressM ?? 0) <= START_M && haversineM(fix.point, approach.at) <= START_M) {
    out = { state: { ...out.state, off: false, offSince: null, offCount: 0 }, events: out.events.filter((e) => e.kind !== "off-route") };
  }
  const { ride, events, atStop } = boardingStep(model, trip, out.state, out.events, fix, { atStop: s.atStop });
  return { state: { ride, walking: false, walkSaid, lastGood, walk: s.walk ?? null, atStop }, events: withFinish(events, finishSaid(trip, fix.at)), notes, undockAt };
}

/** A fix this good says whether the rider is at the stop. Our default, unmeasured. */
const SURE_FIX_M = 30;
/** Across the road from a stop is not at it, unless this near, or waited there this long (a crossing GPS never saw). Our defaults, unmeasured. */
const STOP_HERE_M = 10;
/** A crossing is marked at its near curb: over it this far on. Our default, unmeasured. */
const CROSSED_M = 10;
const CROSSING_HOLD_MS = 120_000;
/** GPS lost this near a station: gone in by it once there was time to walk there and GONE_IN_MS more, so a tunnel or an underpass on the way is not taken for it. Our defaults, unmeasured. */
const GONE_IN_M = 150;
const GONE_IN_MS = 60_000;
const WALK_MPS = 1.35;
/**
 * Within this of one place for this long, up to the last good fix, is standing: farther than AT_DOOR_M from the line's
 * end maybe a coffee, so STOOD_WAIT_MS more is waited; nearer, a wait for the elevator. Our defaults, unmeasured.
 */
const STOOD_M = 15;
const STOOD_MS = 20_000;
const AT_DOOR_M = 60;
const STOOD_WAIT_MS = 300_000;

/** Whether a crossing of the line walked is still ahead; off the line, one on its last stretch. */
function crossingAhead(model: RideModel, ride: RideState): boolean {
  const at = ride.off || ride.progressM === null ? model.lengthM - WALK_DONE_M : ride.progressM;
  return !!model.onFoot && model.cues.some((c) => c.kind === "turn" && c.movement === null && c.atM + CROSSED_M > at);
}

const endOf = (model: RideModel) => model.coordinates[model.coordinates.length - 1] as LonLat;

/** The ride at the line's end, and its end cue said. */
export function arrivedAt(model: RideModel, ride: RideState): { ride: RideState; events: RideEvent[] } {
  const cue = model.cues.find((c) => c.kind === "end");
  const { alongside: _along, ...was } = ride;
  return {
    ride: { ...was, arrived: true, off: false, offSince: null, offCount: 0, rejoin: null },
    events: cue ? [{ kind: "cue", spoken: cueSpoken(cue, "arrive", 0), urgent: true, after: true, cue, phase: "arrive" }] : [],
  };
}

/** A stop may lie this far from where the line to it ends (a bend, a way that stops short). Our default, unmeasured. */
const BY_STOP_M = 60;
/** A rider last seen by the stop this long ago at most may be on the bus that called there. Our default, unmeasured. */
const BY_STOP_MS = 300_000;
interface AtStop {
  waits: number | null;
  by: number | null;
}

/**
 * On rough fixes the last ARRIVE_M may never show: stayed for END_HELD_MS as near the line's end, or the stop itself, as
 * the fixes tell places apart; or, seen by the stop, then faster than most ride along the way of what leaves there.
 */
function stopReached(model: RideModel, leg: OnBoardLeg, was: AtStop | null | undefined, fix: RideFix): AtStop & { reached: "waits" | "aboard" | null } {
  const { waits = null, by = null } = was ?? {};
  if (fix.accuracyM > POOR_FIX_M) return { waits, by, reached: null };
  const m = Math.min(haversineM(fix.point, endOf(model)), haversineM(fix.point, leg.stops[0].point));
  const reachM = Math.max(ARRIVE_M, fix.accuracyM);
  // One stray fix does not begin the wait again.
  const since = m <= reachM || (waits !== null && m <= reachM + ARRIVE_M) ? (waits ?? fix.at) : null;
  const near = m <= BY_STOP_M + fix.accuracyM ? fix.at : by;
  const aboard = near !== null && fix.at - near <= BY_STOP_MS && (fix.speedMs ?? 0) > PAST_STOP_SPEED_MS && onTrainFrom(model, leg, fix);
  return { waits: since, by: near, reached: aboard ? "aboard" : since !== null && m <= reachM && fix.at - since >= END_HELD_MS ? "waits" : null };
}

/**
 * The line ends where a train, bus or ferry is boarded: a good fix within WALK_DONE_M of its end is there, a first fix
 * (Start pressed at the stop) or one off the line (another way in) included; on the line, only with ARRIVE_M of it left.
 * With a road still to cross on foot, later than navigate.ts has it (a later walk's end: onwardFollow.ts).
 */
function boardingStep(model: RideModel, trip: RideTrip | null, ride: RideState, events: RideEvent[], fix: RideFix, was: Pick<TripRide, "heldSince" | "atStop">) {
  const first = trip?.onward?.[0];
  const held = was.heldSince ?? null;
  if (first?.kind !== "transit") return { ride, events, heldSince: held };
  const { reached, ...atStop } = stopReached(model, first.leg, was.atStop, fix);
  const arriving = ride.arrived && events.some((e) => e.cue?.kind === "end" && e.phase === "arrive");
  if (reached && !ride.arrived && (reached === "aboard" || !crossingAhead(model, ride))) {
    const there = arrivedAt(model, ride);
    // On it already: nothing is left to say of the stop.
    return { ride: there.ride, events: reached === "aboard" ? [] : there.events, heldSince: null, atStop };
  }
  if (fix.accuracyM > SURE_FIX_M) return { ride, events, heldSince: held, atStop };
  const m = haversineM(fix.point, endOf(model));
  const near = m <= WALK_DONE_M && (ride.off || ride.progressM === null || model.lengthM - ride.progressM <= ARRIVE_M);
  if (ride.arrived ? !arriving : !near) return { ride, events, heldSince: null, atStop };
  const since = held ?? fix.at;
  if (m > STOP_HERE_M && crossingAhead(model, ride) && fix.at - since < CROSSING_HOLD_MS) {
    if (!arriving) return { ride, events, heldSince: since, atStop };
    const end = model.cues.find((c) => c.kind === "end");
    const said = { ...ride.said };
    if (end) delete said[end.index];
    return { ride: { ...ride, arrived: false, said }, events: events.filter((e) => e.cue !== end), heldSince: since, atStop };
  }
  if (arriving) return { ride, events, heldSince: null, atStop };
  const there = arrivedAt(model, ride);
  return { ride: there.ride, events: there.events, heldSince: null, atStop };
}

/** Off the line and on this train by a fix: past its first station, and not where the line goes or began. */
function onTrainFrom(model: RideModel, leg: OnBoardLeg, fix: RideFix): boolean {
  return pastBoarding(leg, fix.point) && (snap(model, fix.point)?.offM ?? Infinity) > Math.max(AT_STOP_M, fix.accuracyM);
}

/**
 * GPS gone near the station of the first train after the line (its end, or by another way than the plan's: the dock ridden
 * past), `goodAt` when it was last good: in the station by now, so the train is followed (`index`: its place after the
 * line). So too where only rough fixes come and they are at the station (Start ride pressed on the platform) or along the
 * train's way. Walking to a share bike's dock, only by the station, that dock away from it: come there another way. Null: not (yet), a bus or ferry, a crossing still ahead on foot, or a rider last seen farther out, or standing farther out until lately.
 */
export function goneIn(model: RideModel, trip: RideTrip | null, s: TripRide, goodAt: number, now: number): { ride: RideState; events: RideEvent[]; index: number } | null {
  const index = trip?.onward?.[0]?.kind === "transit" ? 0 : 1;
  const first = trip?.onward?.[index];
  if (first?.kind !== "transit" || first.leg.bus || first.leg.ferry || s.atDock || s.ride.arrived) return null;
  const { ride } = s;
  const station = first.leg.stops[0].point;
  if (s.walking && (trip?.approach?.parts || haversineM(station, model.coordinates[0] as LonLat) <= STATION_QUIET_M)) return null;
  const { fix } = ride;
  const there = (): { ride: RideState; events: RideEvent[]; index: number } => {
    const { ride: at, events } = arrivedAt(model, ride);
    // By another way, what the line's end says of its dock or its walk is behind them.
    return { ride: at, events: withFinish(events, index > 0 ? { shown: "", spoken: boardSaid(first, now) } : finishSaid(trip, now)), index };
  };
  if (fix && now - goodAt >= GONE_IN_MS && now - fix.at < GONE_IN_MS && fix.accuracyM > POOR_FIX_M && fix.accuracyM <= ROUGH_FIX_M) {
    const inside = haversineM(fix.point, station) <= STATION_QUIET_M && haversineM(fix.point, model.coordinates[0] as LonLat) > Math.max(STATION_QUIET_M, fix.accuracyM);
    if (inside || (!s.walking && onTrainFrom(model, first.leg, fix))) return there();
  }
  // On good fixes too, faster than anyone rides (a train above ground from another station of its line).
  if (fix && !s.walking && now - fix.at < GONE_IN_MS && fix.accuracyM <= POOR_FIX_M && (fix.speedMs ?? 0) > CARRIED_SPEED_MS && onTrainFrom(model, first.leg, fix)) return there();
  if (!s.lastGood) return null;
  const onLine = !ride.off && ride.progressM !== null;
  const endM = Math.max(haversineM(s.lastGood.point, endOf(model)), onLine ? model.lengthM - ride.progressM! : 0);
  const stationM = haversineM(s.lastGood.point, station);
  const m = index > 0 ? stationM : onLine ? endM : Math.min(endM, stationM);
  // Not ridePause.ts stoppedAt: a walk in is under its 4.5 mph.
  const stood = m > AT_DOOR_M && !!s.lastGood.stood && s.lastGood.at - s.lastGood.stood.at >= STOOD_MS;
  if (m > GONE_IN_M || now - Math.max(goodAt, s.lastGood.at) < GONE_IN_MS + (m / WALK_MPS) * 1000 + (stood ? STOOD_WAIT_MS : 0) || crossingAhead(model, ride)) return null;
  return there();
}
