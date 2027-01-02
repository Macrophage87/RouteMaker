/**
 * What the simulated rider does on a trip, as legs one after another: the walk to the dock or the trains before the
 * line, the line, and what follows it, from the same parts the ride screen follows (lib/rideTrip.ts, lib/onward.ts).
 * Each leg says where the rider is so many seconds into it, and which moments of it are worth skipping to. The ride
 * screen is told none of this: it finds each handoff from the fixes and the clock, as on a phone.
 */
import type { TransitStep } from "../lib/api.ts";
import { boardZone, wallClockAt } from "../lib/departure.ts";
import { haversineM, type LonLat } from "../lib/geo.ts";
import { bearingOf, moved, onLine, straightOn } from "../lib/lineTrack.ts";
import { ARRIVE_M, lineAlong, snap, type Cue, type RideModel } from "../lib/navigate.ts";
import { METRES_PER_MILE } from "../lib/format.ts";
import { AT_STOP_M, BOARDED_M, DWELL_S, type OnBoardLeg } from "../lib/onBoard.ts";
import type { OnwardPart } from "../lib/onward.ts";
import type { RideTrip } from "../lib/rideTrip.ts";
import type { SimJourney } from "../lib/simWindow.ts";

/** 12 mph, an everyday rider; 3 mph on foot; a 10-minute mile (our defaults, unmeasured). */
export const RIDE_MS = 12 * 0.44704;
export const WALK_MS = 3 * 0.44704;
const RUN_MS = METRES_PER_MILE / 600;
/** Next step lands this far before a turn, a stop or the end: 300 ft, 100 ft on foot (our defaults, unmeasured). */
export const NEXT_TURN_M = 91.44;
const NEXT_WALK_TURN_M = 30.48;
/** Where turns are closer together than that: just past the one before, once its cue has gone (navigate.ts PASSED_M). */
const PAST_TURN_M = 12;
/** The last press lands this near the end, to arrive at the next fix or two. */
const NEAR_END_M = 8;
/** Standing at a line's end before going into the station, and at a dock to take or return the bike (our defaults, unmeasured). */
const AT_END_S = 5;
const AT_DOCK_S = 20;
/** Up from a train whose way out the plan does not time (our default, unmeasured). */
const WAY_OUT_S = 60;
/** Standing on the street till the ride after the train or bus is planned: 15 s was too short after a bus (our default, unmeasured). */
const ON_STREET_S = 30;
/** Off a train longer: a street door on its track is waited at for a minute, as a train held at a signal is (lib/offTrain.ts offRule; our default). */
const OFF_TRAIN_S = 70;
/** Off a bus, this far toward the next ride's end: more than the ride screen waits for (lib/offBus.ts; our default). */
const SETS_OFF_M = 60;
/** A train is at the platform this long before it leaves (our default, unmeasured). */
const TRAIN_IN_S = 5;
/** A wait the plan does not time (our default, unmeasured). */
const WAIT_S = 300;
/** Parts this far apart have a way between them that the plan does not follow: gone in a straight line, ridden where longer than LONG_WAY_M (our defaults, unmeasured). */
const APART_M = 60;
const LONG_WAY_M = 400;
/** For tests: how far a rider who stays on past their stop is taken, at what speed (our defaults, unmeasured). */
const PAST_STOP_M = 1500;
const PAST_STOP_MS = 12;

const isTurn = (cue: Cue) => cue.kind === "turn" && cue.movement !== null;

/** Where Next step lands from `m`: before the next turn or stop, then before the end (`beforeEnd`), then at it; null once there. */
export function nextTurnM(model: Pick<RideModel, "cues" | "lengthM">, m: number, beforeM = NEXT_TURN_M, beforeEnd = true): number | null {
  if (m >= model.lengthM - ARRIVE_M) return null;
  const last = Math.max(0, model.lengthM - NEAR_END_M);
  let past = 0;
  const lands = (atM: number) => Math.min(last, Math.max(atM - beforeM, past));
  const at: number[] = [];
  for (const cue of model.cues) {
    if (!isTurn(cue) && cue.kind !== "stop") continue;
    // A jog's later turns are said with its first; one closer still to the turn or stop before was seen with it.
    if (!cue.joined && cue.atM > past) at.push(lands(cue.atM));
    past = cue.atM + PAST_TURN_M;
  }
  at.push(...(beforeEnd ? [lands(model.lengthM)] : []), last);
  return at.find((to) => to > m + 1) ?? null;
}

export interface Spot {
  point: LonLat;
  headingDeg: number;
  speedMs: number;
}

/** What the simulator's test hooks have the rider do at the next train or bus (SimRider). */
export interface Mishaps {
  missTrain: boolean;
  ridePast: boolean;
}

export interface Leg {
  seconds: number;
  at(s: number): Spot;
  /** The next moment worth seeing after `s`, in seconds; null with none left. */
  next(s: number): number | null;
  /** In a station or on its train: fixes as Wi-Fi gives them. */
  under?: boolean;
  /** Along a line of the ride screen's: the line, and the pace on it. */
  way?: { model: RideModel; ms: number };
}

export interface LegPlan {
  section: "before" | "line" | "after";
  /** Whether it has a moment to skip to. */
  worth: boolean;
  /** Its place at the start, to know what is far apart. */
  from: LonLat;
  begin(now: number): Leg;
}
type Made = Omit<LegPlan, "section">;

const startOf = (model: Pick<RideModel, "coordinates">) => model.coordinates[0];
const endOf = (model: Pick<RideModel, "coordinates">) => model.coordinates[model.coordinates.length - 1];

export function alongLeg(model: RideModel, ms: number, beforeEnd = true): Leg {
  const beforeM = ms === RIDE_MS ? NEXT_TURN_M : NEXT_WALK_TURN_M;
  const seconds = model.lengthM / ms;
  return {
    seconds,
    way: { model, ms },
    at: (s) => ({ ...onLine(model, Math.min(model.lengthM, s * ms)), speedMs: s < seconds ? ms : 0 }),
    next: (s) => {
      const m = nextTurnM(model, s * ms, beforeM, beforeEnd);
      return m === null ? null : m / ms;
    },
  };
}

/** A walk of the trip's: its turns, and the dock, stop or door it ends at. */
const walked = (model: RideModel): Made => ({ worth: model.lengthM > ARRIVE_M, from: startOf(model), begin: () => alongLeg(model, WALK_MS, false) });

/** Off a bus and away from its stop, toward `to`; its end is worth seeing: the next ride has started. */
function setsOff(from: LonLat, to: LonLat): Made {
  const headingDeg = bearingOf(from, to);
  const seconds = SETS_OFF_M / RIDE_MS;
  return { worth: true, from, begin: () => ({ seconds, at: (s) => ({ point: moved(from, headingDeg, s * RIDE_MS), headingDeg, speedMs: RIDE_MS }), next: (s) => (s < seconds ? seconds : null) }) };
}

/** Standing there; `worth`: its end is worth seeing. */
function stand(point: LonLat, seconds: number, worth = false, under = false): Made {
  return { worth, from: point, begin: () => ({ seconds, under, at: () => ({ point, headingDeg: 0, speedMs: 0 }), next: (s) => (worth && s < seconds ? seconds : null) }) };
}

/** A way the ride screen has no line for: `line`, else straight there. */
function across(from: LonLat, to: LonLat, line: LonLat[] = [from, to]): Made[] {
  const m = haversineM(from, to);
  if (m <= APART_M) return [];
  const coordinates = line.length > 1 ? line : [from, to];
  const lengths = lineAlong(coordinates);
  const model: RideModel = { coordinates, along: lengths, lengthM: lengths[lengths.length - 1], cues: [], stretches: [], paceMs: null };
  // The ride screen says nothing of it, so there is nothing to skip to on it.
  return [{ worth: false, from, begin: () => ({ ...alongLeg(model, m > LONG_WAY_M ? RIDE_MS : WALK_MS), next: () => null }) }];
}

/** When the train or bus of this part leaves, for a rider at its stop at `now`: the plan's own, else the next after it. */
export function leavesAt(leg: Pick<OnBoardLeg, "departs" | "waitS" | "everyMin"> & Partial<Pick<OnBoardLeg, "stops">>, departure: RideTrip["departure"], now: number, missed = false): number {
  const headway = (leg.everyMin ?? 0) * 60_000;
  const times = departure ? [Date.parse(departure.departs_at), Date.parse(departure.next_at ?? "")] : [leg.departs ? (wallClockAt(leg.departs, now, boardZone(leg)) ?? NaN) : NaN];
  const coming = times.filter((at) => at > now);
  // Nothing timed is still to come: a frequent one, or the wait the plan had.
  if (coming.length === 0) coming.push(now + (leg.waitS || headway / 1000 || WAIT_S) * 1000);
  return missed ? (coming[1] ?? coming[0] + (headway || WAIT_S * 1000)) : coming[0];
}

/** Waiting for it: into the station first, then at the stop. */
function wait(part: OnwardPart & { kind: "transit" }, from: LonLat, departure: RideTrip["departure"], mishaps: Mishaps): Made {
  const { leg } = part;
  const stop = leg.stops[0].point;
  return {
    worth: true,
    from,
    begin: (now) => {
      const missed = mishaps.missTrain;
      mishaps.missTrain = false;
      const seconds = (leavesAt(leg, departure, now, missed) - now) / 1000;
      const m = haversineM(from, stop);
      const inS = Math.min(seconds, m / WALK_MS);
      const headingDeg = bearingOf(from, stop);
      const comes = seconds - TRAIN_IN_S;
      return {
        seconds,
        under: wifi(leg),
        at: (s) => (s < inS ? { point: moved(from, headingDeg, m * (s / inS)), headingDeg, speedMs: WALK_MS } : { point: stop, headingDeg, speedMs: 0 }),
        next: (s) => (s < comes ? comes : null),
      };
    },
  };
}

/** Whether the phone finds itself by Wi-Fi there, not GPS: Metro and other city rail. */
const wifi = (leg: OnBoardLeg) => !leg.bus && !leg.ferry && !leg.commuter;

/** On the train or bus, along its track by the timetable's seconds between stops, standing at each for a moment. */
function aboard(part: OnwardPart & { kind: "transit" }, mishaps: Mishaps): Made {
  const { leg } = part;
  const { stops } = leg;
  const last = stops.length - 1;
  const coordinates = leg.track ?? stops.map((stop) => stop.point);
  const line = { coordinates, along: lineAlong(coordinates), lengthM: 0 };
  line.lengthM = line.along[line.along.length - 1];
  // Each stop's place on the track, in order: a line may pass one twice.
  let fromM = 0;
  const stopM = stops.map((stop, i) => (fromM = i === 0 ? 0 : i === last ? line.lengthM : Math.max(fromM, snap(line, stop.point, fromM)?.alongM ?? fromM)));
  /** Off a stop at `leaves`, at the next one at `gets`. */
  const hops = stops.slice(1).map((stop, i) => {
    const before = stops[i].after_s;
    const gets = Math.max(stop.after_s, before + 1);
    return { leaves: i === 0 ? before : before + Math.min(DWELL_S, (gets - before) / 5), gets, fromM: stopM[i], toM: stopM[i + 1] };
  });
  const arrives = hops[last - 1].gets;
  const spot = (s: number): Spot => {
    const hop = hops.find((h) => s < h.gets);
    if (!hop) return { ...onLine(line, line.lengthM), speedMs: 0 };
    const m = hop.fromM + (hop.toM - hop.fromM) * Math.max(0, (s - hop.leaves) / (hop.gets - hop.leaves));
    return { ...onLine(line, m), speedMs: s < hop.leaves ? 0 : (hop.toM - hop.fromM) / (hop.gets - hop.leaves) };
  };
  /** When a hop is `m` metres in, at most `share` of the way. */
  const into = (hop: (typeof hops)[number], m: number, share: number) => hop.leaves + (hop.gets - hop.leaves) * Math.min(share, m / Math.max(1, hop.toM - hop.fromM));
  return {
    worth: true,
    from: stops[0].point,
    begin: () => {
      // Asked for before boarding or any time on the way.
      let past = 0;
      const carriedOn = () => {
        if (mishaps.ridePast) past = PAST_STOP_M / PAST_STOP_MS;
        mishaps.ridePast = false;
        return past;
      };
      // Seen on board; the stop before the rider's left ("Next stop"); by the rider's own ("Get off here").
      let seen = hops[0].leaves;
      while (seen < hops[0].gets && haversineM(spot(seen).point, stops[0].point) < BOARDED_M + 30) seen += 1;
      const off = hops[last - 1];
      const moments = [seen, ...(last > 1 ? [into(off, AT_STOP_M + 50, 0.45)] : []), arrives - (off.gets - off.leaves) * Math.min(0.35, (AT_STOP_M - 20) / Math.max(1, off.toM - off.fromM))];
      return {
        // Carried on past it and brought back, where a test asks for it.
        get seconds() {
          return arrives + 2 * carriedOn();
        },
        under: wifi(leg),
        at: (s) => {
          if (s <= arrives || !carriedOn()) return spot(s);
          const out = s - arrives;
          return { ...straightOn(line, line.lengthM, PAST_STOP_MS * Math.min(out, Math.max(0, 2 * past - out))), speedMs: PAST_STOP_MS };
        },
        next: (s) => [...moments, ...(carriedOn() ? [arrives + past] : [])].find((at) => at > s + 1) ?? null,
      };
    },
  };
}

/** The parts as legs, from `here`; `steps`: the plan's, for how long the way out of a station takes. */
function followed(parts: readonly OnwardPart[], here: LonLat, steps: readonly TransitStep[], departure: RideTrip["departure"], mishaps: Mishaps): { legs: Made[]; here: LonLat } {
  const legs: Made[] = [];
  parts.forEach((part, i) => {
    if (part.kind === "walk") {
      legs.push(...across(here, startOf(part.model)), walked(part.model));
      here = endOf(part.model);
      return;
    }
    const { stops } = part.leg;
    if (haversineM(here, stops[0].point) > LONG_WAY_M) {
      // Your own bike ridden to a train before the line (stepsBefore leaves that ride out of the parts).
      const ridden = i === 0 && part.step !== undefined ? steps.slice(0, part.step).flatMap((step) => step.coordinates) : [];
      legs.push(...across(here, stops[0].point, ridden));
      here = stops[0].point;
    }
    legs.push(wait(part, here, departure && departure.step === part.step ? departure : null, mishaps), aboard(part, mishaps));
    here = stops[stops.length - 1].point;
    const exit = part.step === undefined ? undefined : steps[part.step + 1];
    if (parts[i + 1]?.kind !== "transit" && !part.leg.bus && !part.leg.ferry) legs.push(stand(here, exit?.mode === "exit" ? exit.seconds : WAY_OUT_S, false, wifi(part.leg)));
  });
  return { legs, here };
}

/** The whole trip from `here` (null: from its own start, `home`). */
export function legsOf({ model, trip, steps, run }: SimJourney, here: LonLat | null, home: LonLat, mishaps: Mishaps): LegPlan[] {
  const approach = trip?.approach ?? null;
  const share = !!trip?.shareBike;
  const before: Made[] = [];
  let at = here ?? home;
  if (approach) {
    if (approach.parts) {
      const parts = followed(approach.parts, at, steps, trip?.departure ?? null, mishaps);
      before.push(...parts.legs);
      at = parts.here;
    } else if (approach.walk) {
      // Planned again on the walk: on from where they are along it.
      const on = here ? snap(approach.walk, here) : null;
      const rest = on && on.offM <= APART_M && on.alongM > 1 ? aheadOf(approach.walk, on.alongM) : approach.walk;
      before.push(...across(at, startOf(rest)), walked(rest));
      at = endOf(rest);
    }
    before.push(...across(at, approach.at), stand(approach.at, share ? AT_DOCK_S : AT_END_S));
  } else if (here) before.push(...across(here, startOf(model)));
  const after: Made[] = [];
  const end = endOf(model);
  if (trip?.onward?.length || trip?.rest) {
    const parts = followed(trip.onward ?? [], end, steps, trip.departure, mishaps);
    after.push(stand(end, share ? AT_DOCK_S : AT_END_S), ...parts.legs);
    // Off a train, up on the street where the next ride starts; off a bus, at its stop, and away from it: the next ride starts then.
    if (trip.rest) {
      const { rail, from, alight, to } = trip.rest;
      const off = (rail ? from : null) ?? alight ?? parts.here;
      after.push(stand(off, rail ? OFF_TRAIN_S : ON_STREET_S, true));
      if (!rail) after.push(setsOff(off, to));
    }
  }
  const line: Made = { worth: model.lengthM > ARRIVE_M, from: startOf(model), begin: () => alongLeg(model, trip?.onFoot ? (run ? RUN_MS : WALK_MS) : RIDE_MS) };
  const legs: LegPlan[] = [...before.map((leg) => ({ ...leg, section: "before" as const })), { ...line, section: "line" }, ...after.map((leg) => ({ ...leg, section: "after" as const }))];
  // The end of the trip is always worth getting to, however short the last walk.
  legs[legs.length - 1].worth = true;
  return legs;
}

/** A line from `m` on, its cues with it. */
function aheadOf(model: RideModel, m: number): RideModel {
  const coordinates = [onLine(model, m).point, ...model.coordinates.filter((_, i) => model.along[i] > m)];
  const lengths = lineAlong(coordinates);
  return { ...model, coordinates, along: lengths, lengthM: lengths[lengths.length - 1], cues: model.cues.filter((cue) => cue.atM > m).map((cue) => ({ ...cue, atM: cue.atM - m })) };
}

/** When the simulated clock starts: now, or the plan's own time where its first timed train can no longer be made, or is far off. */
export function startsAt(departure: { planned_at: string; spare_s: number } | null | undefined, now: number): number {
  const planned = Date.parse(departure?.planned_at ?? "");
  if (!departure || !Number.isFinite(planned)) return now;
  return now > planned + departure.spare_s * 1000 || now < planned - EARLY_MS ? planned : now;
}
/** Planned this much ahead of now, the ride starts at its planned time (our default, unmeasured). */
const EARLY_MS = 10 * 60_000;
