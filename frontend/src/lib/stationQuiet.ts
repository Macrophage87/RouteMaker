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
import { TRAIN_SPEED_MS } from "./offTrain.ts";
import { OFF_FIXES, OFF_SURE_M, POOR_FIX_M, offThreshold, type RideEvent, type RideFix, type RideState } from "./navigate.ts";
import { STALE_MS } from "./onBoard.ts";
import { STATION_QUIET_M, type OnwardPart, type OnwardState } from "./onward.ts";
import type { RideTrip } from "./rideTrip.ts";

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
  /** A bus's or ferry's stop, the ride begun by itself: its "Get off here", kept on the card till the rider is clearly off (`clearlyOff`), then emptied. No quiet circle there. */
  getOff?: string[];
  /** The nearest they came to it since that ride was asked for. */
  nearM?: number;
  /** That ride goes only to a door by the stop (rideTrip.ts RideRest `brief`): begun before the rider is seen to get off. */
  brief?: boolean;
}

/** Along the line the ride began with, or away from the stop and farther than it has been since, this far: a bus going round to its stop, or a ferry coming in, does neither. Our defaults, unmeasured. */
const CLEAR_ALONG_M = 40;
const CLEAR_AWAY_M = 150;
/** Or in one place this long, as at a cafe: a bus is held so long at no light. Our defaults, unmeasured. */
const CLEAR_STOOD_MS = 120_000;
const CLEAR_STOOD_M = 30;

/** Since the ride began: where along its line the rider was first on it, the nearest they came to the stop, and where and since when they stand. */
export interface OffAt {
  fromM: number | null;
  nearM: number;
  stood?: { point: LonLat; at: number };
  /** Gone from the stop at a bus's speed, on a ride only to a door by it: carried past it, till back near it. */
  carried?: boolean;
}
export const OFF_AT_START: OffAt = { fromM: null, nearM: Infinity };

/** One fix: whether a rider whose ride began by itself off a bus is clearly off it. `ride`: on the line it began with; null: re-planned since. */
export function clearlyOff(stop: FromStation, was: OffAt, ride: Pick<RideState, "off" | "progressM"> | null, fix: RideFix): OffAt & { off: boolean } {
  if (!(fix.accuracyM <= POOR_FIX_M)) return { ...was, off: false };
  const progressM = ride?.off ? null : (ride?.progressM ?? null);
  const fromM = progressM === null ? null : Math.min(was.fromM ?? progressM, progressM);
  const stopM = haversineM(stop.point, fix.point);
  const nearM = Math.min(was.nearM, stopM);
  const stood = was.stood && haversineM(was.stood.point, fix.point) <= CLEAR_STOOD_M ? was.stood : { point: fix.point, at: fix.at };
  const off = (fromM !== null && progressM! - fromM >= CLEAR_ALONG_M) || (stopM >= CLEAR_AWAY_M && stopM >= nearM + CLEAR_ALONG_M) || fix.at - stood.at >= CLEAR_STOOD_MS;
  // Without a speed, the pace since the last place 30 m back.
  const pace = fix.speedMs ?? (was.stood && fix.at > was.stood.at ? haversineM(was.stood.point, fix.point) / ((fix.at - was.stood.at) / 1000) : 0);
  const fast = !!stop.brief && pace > TRAIN_SPEED_MS;
  const carried = !!stop.brief && stopM >= CLEAR_AWAY_M && (!!was.carried || (fast && off));
  return { off: (off && !fast && !carried) || (!!was.carried && !carried), fromM, nearM, stood, carried };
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
  if (station?.getOff) station = null;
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
    events: hushed(out.events),
  };
}

/** Without a word of being off the route. */
export function hushed(events: readonly RideEvent[]): RideEvent[] {
  return events.filter((e) => e.kind !== "off-route" && e.kind !== "back-on-route" && e.kind !== "alongside");
}

/**
 * Start ride pressed where the trip's trains are already behind the rider (the app opened only at the last station):
 * within STATION_QUIET_M (about 800 ft) of the last stop to get off, and not of where the trip begins. "rest": the ride
 * after it is planned from here (Ride the rest); "line": the trip's main ride itself comes after the trains, and begins.
 * Null anywhere else, with another train still to come, and, for "rest", on the main ride's own line (`onLine`).
 */
export function startsPastTrains(trip: Pick<RideTrip, "rest" | "approach" | "shareBike"> | null, lineStart: LonLat | undefined, here: LonLat, onLine = false): "rest" | "line" | null {
  if (!trip || !lineStart) return null;
  const near = (point: LonLat | null | undefined) => !!point && haversineM(here, point) <= STATION_QUIET_M;
  const parts = trip.approach?.parts ?? [];
  const first = parts[0];
  const begins = !first ? lineStart : first.kind === "walk" ? first.model.coordinates[0] : first.leg.stops[0].point;
  if (near(begins)) return null;
  const before = parts.filter((part) => part.kind === "transit").at(-1);
  // (Not on a share bike: there is a dock to walk to first.)
  if (!trip.shareBike && before?.kind === "transit" && near(before.leg.stops[before.leg.stops.length - 1].point)) return "line";
  return !onLine && trip.rest && trip.rest.metres !== null && !near(lineStart) && near(trip.rest.alight) ? "rest" : null;
}

/** Whether this step said the train or bus's next stop is the rider's: the phone buzzes with it (RideMode). */
export function nextStopNow(was: OnwardState, now: OnwardState): boolean {
  return now.index === was.index && now.board?.saidNext === true && !was.board?.saidNext;
}

/** Opened again this long after the train's planned arrival, "get off here" would be said on the street: it is not. */
export function arrivalLongPast(arrivesAt: number | null, now: number): boolean {
  return arrivesAt !== null && now - arrivesAt > 2 * STALE_MS;
}
