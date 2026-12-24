/**
 * A ride put away on the train and opened again carries on by itself, with no Resume to press: a rider is not expected
 * to keep the app in front for a long train trip, only to find the way from the station in it. For train trips alone,
 * from the wait for the train to CARRY_ON_MS after its planned arrival; any other ride asks, as before (the Resume
 * question at load, lib/rideResume.ts, and Ride mode's pause after a long hide).
 */
import { haversineM, type LonLat } from "./geo.ts";
import { STALE_MS } from "./onBoard.ts";
import type { OnwardPart, OnwardState } from "./onward.ts";
import { rideLegOf } from "./rideTrip.ts";
import type { LeftRide } from "./rideResume.ts";
import type { FromStation } from "./stationQuiet.ts";

/** How long after the train's planned arrival a ride still carries on by itself. Our default, unmeasured. */
export const CARRY_ON_MS = 60 * 60_000;
/** A plan opened from a link goes where the ride left going does, within this: the same trip. Our default, unmeasured. */
const SAME_END_M = 100;

/** When the train ridden or waited for, or the last one ridden, gets to the rider's stop by the plan (ms); null: no train yet, or a bus. */
export function trainArrivesAt(parts: readonly OnwardPart[], state: OnwardState | null): number | null {
  if (!state) return null;
  const now = parts[state.index];
  if (now?.kind === "transit") {
    if (now.leg.bus) return null;
    return (state.board?.boardedAt ?? state.since + now.leg.waitS * 1000) + now.leg.stops[now.leg.stops.length - 1].after_s * 1000;
  }
  const last = parts.slice(0, state.index).filter((part) => part.kind === "transit").at(-1);
  // Off it: the part after it began as it was left.
  return last?.kind === "transit" && !last.leg.bus ? state.since : null;
}

/** Whether a ride put away carries on by itself at `now`: on its train trip (`parts`, `state`), or begun at a `station`. */
export function carriesOn(parts: readonly OnwardPart[], state: OnwardState | null, station: FromStation | null, now: number): boolean {
  const from = trainArrivesAt(parts, state) ?? station?.at ?? null;
  return from !== null && now - from <= CARRY_ON_MS;
}

/** The same for a ride left going as the page closed; not where the page was opened on another plan (`openedOn`, its points). */
export function leftCarriesOn(left: LeftRide, openedOn: readonly LonLat[], now: number): boolean {
  const ends = left.points[left.points.length - 1];
  // (Any of its points: a trip with stops is ridden one stop at a time.)
  if (openedOn.length > 0 && !openedOn.some((point) => haversineM(point, ends) <= SAME_END_M)) return false;
  const trip = left.wholeTrip ? rideLegOf(left.route, left.points, left.loop).trip : null;
  const past = left.past ?? null;
  const parts = (past?.before ? trip?.approach?.parts : trip?.onward) ?? [];
  // Walked to the end of a trip with no ride after its train: over.
  if (past && !past.before && past.index >= parts.length && !trip?.rest) return false;
  return carriesOn(parts, past, left.station ?? null, now);
}

/** Opened again this long after the train's planned arrival, "get off here" would be said on the street: it is not. */
export function arrivalLongPast(arrivesAt: number | null, now: number): boolean {
  return arrivesAt !== null && now - arrivesAt > 2 * STALE_MS;
}
