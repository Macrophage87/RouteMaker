/**
 * The quiet circle: a ride that starts at a train's stop. A station has many ways out, and the plan made at its door
 * was one of them, so within STATION_QUIET_M (about 800 ft) of the stop the rider is not told they are off the route,
 * and no new route is looked for; the turns, the arrival and the rider's own Reroute go on as always. Out of the circle
 * and off the line, one new route is planned and nothing is said of it; from there on the ride is any ride.
 *
 * A rider carried past the stop is not off the train: no route is of any use there, so the quiet goes on, or comes
 * back, at train speed, and for a while after it, as the train stops at the stations on the way.
 *
 * After trains only: a bus leaves the rider on the street, with no exits to choose from.
 */
import { haversineM, type LonLat } from "./geo.ts";
import { OFF_SURE_M, POOR_FIX_M, offThreshold, type RideEvent, type RideFix, type RideState } from "./navigate.ts";
import { STATION_QUIET_M, type OnwardPart, type OnwardState } from "./onward.ts";
import type { RideTrip } from "./rideTrip.ts";

/** Faster than this (about 35 mph) is a train, not a bike. Our default, unmeasured. */
export const CARRIED_SPEED_MS = 15.6;
/** The quiet lasts this long after train speed was last seen: a train slows down and stands at a station. Our default, unmeasured. */
export const CARRIED_MS = 90_000;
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
  /** When train speed was last seen; null: not on this ride. */
  carriedAt: number | null;
  /** The fix a speed is counted from. */
  from: { point: LonLat; accuracyM: number; at: number } | null;
}

export function stationQuietStart(station: FromStation | null): StationQuiet {
  return { station, quiet: !!station && !station.left, carriedAt: null, from: null };
}

/** The station a ride begins at after the trains before it (a trip that starts with a train): the last one's stop to get off; null after a bus. */
export function stationOfParts(parts: readonly OnwardPart[], at: number): FromStation | null {
  const last = parts.filter((part) => part.kind === "transit").at(-1);
  return last?.kind === "transit" && !last.leg.bus ? { point: last.leg.stops[last.leg.stops.length - 1].point, at } : null;
}

/** One fix. The quiet ending (`quiet` true, then false) is the moment for the one new route. */
export function stationQuietStep(state: StationQuiet, fix: RideFix): StationQuiet {
  if (!state.station || !(fix.accuracyM <= POOR_FIX_M)) return state;
  const here = { point: fix.point, accuracyM: fix.accuracyM, at: fix.at };
  const seconds = state.from ? (fix.at - state.from.at) / 1000 : 0;
  const apart = state.from !== null && seconds * 1000 >= SPEED_OVER_MS;
  const speed = fix.speedMs ?? (apart ? Math.max(0, haversineM(state.from!.point, fix.point) - state.from!.accuracyM - fix.accuracyM) / seconds : 0);
  const carriedAt = speed > CARRIED_SPEED_MS ? fix.at : state.carriedAt;
  const out = haversineM(fix.point, state.station.point) > STATION_QUIET_M;
  const left = state.station.left || (out && fix.accuracyM <= OFF_SURE_M);
  return {
    station: left && !state.station.left ? { ...state.station, left: true } : state.station,
    // On a rough fix the quiet does not end: the new route is planned from a sure one.
    quiet: !left || (state.quiet && fix.accuracyM > OFF_SURE_M) || (carriedAt !== null && fix.at - carriedAt < CARRIED_MS),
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
