/**
 * The quiet circle: a ride that starts at a train's stop. A station has many ways out, and the plan made at its door
 * was one of them, so within STATION_QUIET_M (about 800 ft) of the stop the rider is not told they are off the route,
 * and no new route is looked for; the turns, the arrival and the rider's own Reroute go on as always. Out of the circle
 * and off the line, one new route is planned and nothing is said of it; from there on the ride is any ride.
 *
 * A rider carried past the stop is not off the train: no route is of any use there, so the quiet goes on at train
 * speed, and for a while after it, as the train stops at the stations on the way. Only for a train that sets off with
 * the rider still on it: once they have ridden, or left the circle no faster than a bike, a fast descent is no train.
 * Where such a quiet ends, the train may only have stood long, so it may set off again from there.
 *
 * After trains only: a bus or ferry leaves the rider on the street, with no exits to choose from.
 */
import { haversineM, type LonLat } from "./geo.ts";
import { OFF_FIXES, OFF_SURE_M, POOR_FIX_M, offThreshold, type RideEvent, type RideFix, type RideState } from "./navigate.ts";
import { STALE_MS } from "./onBoard.ts";
import { STATION_QUIET_M, type OnwardPart, type OnwardState } from "./onward.ts";
import type { RideTrip } from "./rideTrip.ts";

/** Off a train, quiet this long at most while no good fix comes. Our default: time to climb out of a deep station. */
export const STATION_QUIET_MS = 5 * 60_000;
/** Faster than this (about 35 mph) is a train, not a bike. Our default, unmeasured. */
export const CARRIED_SPEED_MS = 15.6;
/** The quiet lasts this long after train speed was last seen: a train slows down and stands at a station. Our default, unmeasured. */
export const CARRIED_MS = 90_000;
/** Faster than a walk (about 6 mph): riding, or a train setting off. Our default, unmeasured. */
const MOVING_SPEED_MS = 2.5;
/** Faster than most ride (about 20 mph): out of the circle at this, the train may be gathering speed. Our default, unmeasured. */
const GATHERING_SPEED_MS = 9;
/** Moving this long without train speed is riding: a train takes less to gather it. Our default, unmeasured. */
export const RIDDEN_MS = 45_000;
/** Sure fixes further apart than this are not in a row. Our default, unmeasured. */
const ROW_GAP_MS = 30_000;
/** How far apart the two fixes are that a speed is worked out from, where they have none of their own. Our default, unmeasured. */
const SPEED_OVER_MS = 5_000;

/** The stop a ride came from, kept with the ride (lib/rideResume.ts): where, when the ride from it began, whether its circle has been left, and its name. */
export interface FromStation {
  point: LonLat;
  at: number;
  left?: boolean;
  name?: string;
}

export interface StationQuiet {
  station: FromStation | null;
  quiet: boolean;
  /** Where the train may yet set off from with the rider on it; null once they have ridden off. */
  aboard: LonLat | null;
  /** Sure fixes in a row faster than a walk: since when, the last one and its speed, and how many of the latest at train speed. */
  run: { since: number; last: number; speed: number; fast: number } | null;
  /** When train speed was last seen; null: not carried. */
  carriedAt: number | null;
  /** The fix a speed is counted from. */
  from: { point: LonLat; accuracyM: number; at: number } | null;
}

export function stationQuietStart(station: FromStation | null): StationQuiet {
  return { station, quiet: !!station && !station.left, aboard: station && !station.left ? station.point : null, run: null, carriedAt: null, from: null };
}

/** The station a ride begins at after the trains before it (a trip that starts with a train): the last one's stop to get off; null after a bus or ferry. */
export function stationOfParts(parts: readonly OnwardPart[], at: number): FromStation | null {
  const last = parts.filter((part) => part.kind === "transit").at(-1);
  return last?.kind === "transit" && !last.leg.bus && !last.leg.ferry ? { point: last.leg.stops[last.leg.stops.length - 1].point, at } : null;
}

/** One fix. The quiet ending (`quiet` true, then false) is the moment for the one new route. */
export function stationQuietStep(state: StationQuiet, fix: RideFix): StationQuiet {
  if (!state.station || !(fix.accuracyM <= POOR_FIX_M)) return state;
  const here = { point: fix.point, accuracyM: fix.accuracyM, at: fix.at };
  const seconds = state.from ? (fix.at - state.from.at) / 1000 : 0;
  const apart = state.from !== null && seconds * 1000 >= SPEED_OVER_MS;
  const speed = fix.speedMs ?? (apart ? Math.max(0, haversineM(state.from!.point, fix.point) - state.from!.accuracyM - fix.accuracyM) / seconds : null);
  const sure = fix.accuracyM <= OFF_SURE_M;
  let { aboard, run, carriedAt } = state;
  if (sure && speed !== null) {
    const row = run && fix.at - run.last <= ROW_GAP_MS ? run : null;
    run = speed > MOVING_SPEED_MS ? { since: row?.since ?? fix.at, last: fix.at, speed, fast: speed > CARRIED_SPEED_MS ? (row?.fast ?? 0) + 1 : 0 } : null;
  }
  const gathering = run !== null && fix.at - run.last <= ROW_GAP_MS && run.speed > GATHERING_SPEED_MS;
  if (aboard && run && run.fast >= OFF_FIXES) carriedAt = run.last;
  else if (aboard && carriedAt === null && ((run && run.last - run.since >= RIDDEN_MS) || (sure && !gathering && haversineM(fix.point, aboard) > STATION_QUIET_M))) aboard = null;
  let carried = carriedAt !== null && fix.at - carriedAt < CARRIED_MS;
  // The quiet of a train ends on a sure fix, as the circle's does: the new route is planned from it.
  if (carriedAt !== null && !carried) {
    if (!sure) carried = true;
    else {
      carriedAt = null;
      aboard = fix.point;
      run = null;
    }
  }
  const onTrain = carried || (aboard !== null && gathering);
  const left = state.station.left || (sure && !onTrain && haversineM(fix.point, state.station.point) > STATION_QUIET_M);
  return {
    station: left && !state.station.left ? { ...state.station, left: true } : state.station,
    // On a rough fix the quiet does not end.
    quiet: !left || onTrain || (state.quiet && !sure),
    aboard,
    run,
    carriedAt,
    from: state.from === null || apart ? here : state.from,
  };
}

/** Whether the ride is off its line, though nothing says so: Reroute shows, and the one new route is due as the quiet ends. */
export function awayFromLine(state: Pick<RideState, "off" | "offM" | "arrived">, accuracyM: number): boolean {
  return !state.arrived && (state.off || state.offM > offThreshold(accuracyM));
}

/**
 * A fix's outcome in the quiet, as shown and said: never off route, nor unsure of it, and without a word about either.
 * The next fix goes on from the state as it was, so a rider back on the line further along is found there as always.
 */
export function quietly(out: { state: RideState; events: RideEvent[] }): { state: RideState; events: RideEvent[] } {
  const { backAtM: _back, unsure: _unsure, unsureSince: _since, alongside: _beside, ...state } = out.state;
  return {
    state: { ...state, off: false, offSince: null, offCount: 0 },
    events: out.events.filter((e) => e.kind !== "off-route" && e.kind !== "back-on-route" && e.kind !== "alongside"),
  };
}

/**
 * Start ride pressed where the trip's trains are already behind the rider (the app opened only at the last station):
 * within STATION_QUIET_M (about 800 ft) of the last stop to get off, and not of where the trip begins. "rest": the ride
 * after it is planned from here (Ride the rest); "line": the trip's main ride itself comes after the trains, and begins.
 * Null anywhere else, and with another train still to come.
 */
export function startsPastTrains(trip: Pick<RideTrip, "rest" | "approach" | "shareBike"> | null, lineStart: LonLat | undefined, here: LonLat): "rest" | "line" | null {
  if (!trip || !lineStart) return null;
  const near = (point: LonLat | null | undefined) => !!point && haversineM(here, point) <= STATION_QUIET_M;
  const parts = trip.approach?.parts ?? [];
  const first = parts[0];
  const begins = !first ? lineStart : first.kind === "walk" ? first.model.coordinates[0] : first.leg.stops[0].point;
  if (near(begins)) return null;
  const before = parts.filter((part) => part.kind === "transit").at(-1);
  // (Not on a share bike: there is a dock to walk to first.)
  if (!trip.shareBike && before?.kind === "transit" && near(before.leg.stops[before.leg.stops.length - 1].point)) return "line";
  return trip.rest && trip.rest.metres !== null && !near(lineStart) && near(trip.rest.alight) ? "rest" : null;
}

/** Whether this step said the train or bus's next stop is the rider's: the phone buzzes with it (RideMode). */
export function nextStopNow(was: OnwardState, now: OnwardState): boolean {
  return now.index === was.index && now.board?.saidNext === true && !was.board?.saidNext;
}

/** Whether a train was the part just ended: the rider is climbing out of its station (no good fix since, `STATION_QUIET_MS`). */
function climbingOut(parts: readonly OnwardPart[], state: OnwardState | null, now: number): boolean {
  return !!state && parts[state.index - 1]?.kind === "transit" && now - state.since < STATION_QUIET_MS;
}

/**
 * Whether the GPS is expected to be weak or lost here, so no note says so (Stephen, 2026-11-04: "stop the GPS is weak
 * notifications on metrorail"; 2026-11-08: "It keeps mentioning weak GPS signal but that's expected underground"):
 * waiting for or riding a train or bus; walking out of a station after one until the first good fix up top; and
 * walking (or riding the line) down into one, once the last good fix was within STATION_QUIET_M of it. `before`: the
 * parts are those before the line, the way out of the last station its own step; `goodAt`: when the last good fix came.
 */
export function gpsQuietHere(
  parts: readonly OnwardPart[],
  state: OnwardState | null,
  line: { arrived: boolean; end: LonLat | null; before?: boolean; goodAt?: number | null },
  lastGood: LonLat | null,
  now: number = Date.now(),
): boolean {
  const near = (point: LonLat | null | undefined) => !!point && !!lastGood && haversineM(lastGood, point) <= STATION_QUIET_M;
  if (!line.arrived && !line.before) return parts[0]?.kind === "transit" && near(line.end);
  const index = state?.index ?? 0;
  const part = parts[index];
  if (!part) return !!line.before && climbingOut(parts, state, now) && (line.goodAt ?? 0) <= (state?.since ?? 0);
  if (part.kind === "transit") return true;
  // Out of the station: till the first good fix up top, for at most STATION_QUIET_MS (a walk with poor GPS all the way
  // is told so, as any walk is).
  if (climbingOut(parts, state, now) && !state?.walk?.goodFix) return true;
  const following = parts[index + 1];
  return following?.kind === "transit" && near(following.leg.stops[0]?.point ?? part.model.coordinates[part.model.coordinates.length - 1]);
}

/** Opened again this long after the train's planned arrival, "get off here" would be said on the street: it is not. */
export function arrivalLongPast(arrivesAt: number | null, now: number): boolean {
  return arrivesAt !== null && now - arrivesAt > 2 * STALE_MS;
}
