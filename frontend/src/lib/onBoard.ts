/**
 * Stop by stop on transit (Stephen, 2026-11-02: "stop by stop directions for transit"). Once the ride to a boarding
 * ends, the ride screen follows the train or bus: the stops left, the next one, and "Next stop: Union Station. Get off
 * there." once the train has left the stop before the rider's, then "Get off here". A bus says to press the stop button.
 *
 * Where the rider is comes from the phone's location, rough fixes too: underground the phone often finds itself by
 * Wi-Fi (Stephen, 2026-11-02: "I often see the location, I believe through wifi"), a few hundred feet out, and Metro
 * stations are half a mile and more apart, so a fix up to ROUGH_FIX_M counts here (turn-by-turn wants POOR_FIX_M).
 * With no fix for STALE_MS, the timetable says where the train should be: the step's scheduled seconds between stops,
 * from when the rider boarded (or, never seen boarding, from the planned wait after reaching the stop). The stops
 * only ever move on, never back, but where the timetable alone had moved them and the fixes then show a later train.
 */
import type { TransitStep, TransitStop } from "./api.ts";
import { formatDuration } from "./format.ts";
import { formatDurationSpoken } from "./spokenFigures.ts";
import { haversineM, type LonLat } from "./geo.ts";
import { t } from "./i18n.ts";
import { METRO_LINES, PENN_COLOUR } from "./railStations.ts";
import { clockOf, wallClockAt, wallClockOf } from "./departure.ts";
import { TRANSIT_COLOUR } from "./transit.ts";
import { lineAlong, POOR_FIX_M, snap, type RideFix } from "./navigate.ts";

/** The roughest fix that places the rider among the stops: a Wi-Fi fix underground. */
export const ROUGH_FIX_M = 500;
/** No usable fix for this long: the timetable places the train. */
export const STALE_MS = 90_000;
/** Farther than this (or the fix's own accuracy) from the boarding stop and on the line: on board. */
export const BOARDED_M = 400;
/** A stop is reached within this of it along the line (or half the fix's accuracy, if more). */
export const AT_STOP_M = 150;
/** Farther than this (or twice the fix's accuracy) from the line: the fix is not on this ride. */
export const OFF_LINE_M = 600;
/**
 * By the timetable, a stop is left this long after its scheduled time (the doors open and close). Our default, unmeasured.
 * "Next stop" waits for the stop before the rider's to be left (Stephen, 2026-11-14: "It also says next stop early ... one
 * stop early"): said on the way into that stop, it sounded like the stop coming up, and a bus's stop button pressed then
 * stops the bus there.
 */
export const DWELL_S = 20;

/** A transit step to follow: its stops (boarding first, the stop to get off last), its line and way. */
export interface OnBoardLeg {
  stops: TransitStop[];
  /** "Red Line", "bus B10": as the card's badge. */
  line: string;
  /** The trains that make the ride, any of them: each line and where it is signed to (one, the planned way, from an older API). */
  trains?: { line: string; toward: string | null }[];
  /** The step's own departure ("7:42 am"), where the plan names one: shown when the plan's countdown is another step's. */
  departs?: string | null;
  /** A bus taking the bike: it goes on the front rack. */
  rack?: boolean;
  toward: string | null;
  bus: boolean;
  /** The step's system, by name ("Metro", "Metrobus"): whose live arrivals at the stop are this leg's (lib/stationTimes.ts). */
  system?: string | null;
  /** A commuter train (MARC, VRE): only some take a bike, so the plan's own departure is shown, never the next one live. */
  commuter?: boolean;
  /** A ferry: its docks are no stations with exits to name. */
  ferry?: boolean;
  /** From reaching the stop to the planned departure (seconds): the way into the station (`onwardOf`) and the wait, for the timetable's guess at when the rider boarded. */
  waitS: number;
  /** A frequent service's minutes between departures; null for a timed one (its departure says when). */
  everyMin?: number | null;
  /** The line's track from the stop boarded to the one to get off (the feed's shapes.txt), where the API sent one; else none. */
  track?: LonLat[] | null;
  /** The plan's seconds from the stop to get off to the trip's end (the walks, waits and rides after it); null: not known. */
  afterS?: number | null;
  /** The train to change to at the stop to get off ("Red Line", lib/onward.ts); absent where no other follows there. */
  change?: string;
}

export interface OnBoardState {
  /** When following began (the rider reached the boarding stop, or the walk to it ended). */
  since: number;
  /**
   * When the train left the boarding stop: counted back by the timetable from the stop where the rider was first seen
   * on board (boarding is often first seen a stop or two on), or the timetable's guess; null while waiting. The stops'
   * `after_s` count from it.
   */
  boardedAt: number | null;
  /** The last stop reached, by its place in `stops` (0: the boarding stop). */
  at: number;
  /** The last stop left behind (the train is past it, on the way to the next), by its place; absent or -1: none yet. */
  left?: number;
  /** When `at` last moved on: a stop reached DWELL_S ago is taken as left, as no fix may come between stops underground. */
  atSince?: number | null;
  /** On board at the stop before the rider's or later: the watch is at high accuracy again (`lowPowerOnBoard`). */
  warm?: boolean;
  /** The last usable fix's time. */
  fixAt: number | null;
  /** When a fix last put the rider off this ride altogether (`offLeg`): the timetable moves nothing on meanwhile. */
  awayAt?: number | null;
  /** When the ride was resumed: the timetable waits STALE_MS from then for a fix, as none came while the page was gone. */
  resumedAt?: number;
  saidNext: boolean;
  saidOff: boolean;
  /** The stop to get off at is reached: the leg is done. */
  done: boolean;
  /** The last rough fix's place, which the next must agree with (byFix's `sure`). */
  pending?: { at: number; left?: number; boarded: boolean; alongM?: number; fixAt?: number } | null;
  /** The furthest place along the line a fix has shown, and that fix's time: where the next fix is looked for from (byFix). */
  seen?: { alongM: number; at: number } | null;
  /** Where the fixes had the rider when the timetable took over; null or absent: the stops are the fixes' own. */
  guessed?: { at: number; left: number; boarded: boolean } | null;
  /** The last fix placed found the train behind the timetable: with the next one saying so too, the timetable is put back. */
  late?: boolean;
}

/**
 * Whether the ride's watch may be low power (lib/rideWatch.ts ON_BOARD_WATCH_OPTIONS): on a train or bus, until the
 * stop before the rider's is reached (`warm`) or "Next stop" is said. From then the GPS is at high accuracy: fixes come
 * often enough to tell that stop left (bus stops a block apart leave a short gap for "Next stop" before the rider's own),
 * and it is warm for the walk or ride after, whose first turns come soon after getting off (2026-11-05 review).
 */
export function lowPowerOnBoard(onTransit: boolean, board: Pick<OnBoardState, "saidNext" | "done" | "warm"> | null | undefined): boolean {
  return onTransit && !board?.saidNext && !board?.done && !board?.warm;
}

/** A transit step as one to follow; null without at least two stops (an older API). `afterS`: the plan's seconds after it to the trip's end. */
export function onBoardLeg(step: TransitStep, afterS: number | null = null): OnBoardLeg | null {
  const stops = step.stops ?? [];
  if (stops.length < 2) return null;
  const line = step.lines.length > 0 ? step.lines.join(" / ") : (step.system ?? "");
  const trains = step.towards?.length
    ? step.towards.map((w) => ({ line: w.line, toward: w.toward }))
    : [{ line, toward: step.toward ?? null }];
  return { stops, line, trains, departs: step.departs ?? null, rack: step.mode === "bus" && step.with_bike, toward: step.toward ?? null, bus: step.mode === "bus", ferry: step.mode === "ferry", system: step.system ?? null, commuter: step.mode === "rail", waitS: step.wait_s, everyMin: step.every_min ?? null, afterS, track: (step.coordinates?.length ?? 0) > stops.length ? step.coordinates : null };
}

export function onBoardStart(now: number): OnBoardState {
  return { since: now, boardedAt: null, at: 0, fixAt: null, saidNext: false, saidOff: false, done: false };
}

/** The line a leg runs on, and how far along it each stop is. */
interface LegLine {
  coordinates: LonLat[];
  along: Float64Array;
  stopsM: ArrayLike<number>;
}

const LINES = new WeakMap<OnBoardLeg, LegLine>();

/**
 * The leg's track, each stop at its place on it, on from the stop before; or the straight lines between the stops, where
 * there is no track or a stop is not on it in its turn. Straight lines cut a curve: "Get off here", said AT_STOP_M short
 * of the stop, came 400 m short along a commuter line that bends into its station.
 */
function lineOf(leg: OnBoardLeg): LegLine {
  const known = LINES.get(leg);
  if (known) return known;
  const line = onTrack(leg) ?? straightLine(leg);
  LINES.set(leg, line);
  return line;
}

function straightLine(leg: OnBoardLeg): LegLine {
  const coordinates = leg.stops.map((s) => s.point);
  const along = lineAlong(coordinates);
  return { coordinates, along, stopsM: along };
}

function onTrack(leg: OnBoardLeg): LegLine | null {
  if (!leg.track) return null;
  const line = { coordinates: leg.track, along: lineAlong(leg.track) };
  const stopsM: number[] = [];
  for (const stop of leg.stops) {
    const before = stopsM[stopsM.length - 1] ?? -1;
    const at = snap(line, stop.point, Math.max(0, before));
    if (!at || at.offM > AT_STOP_M || at.alongM <= before) return null;
    stopsM.push(at.alongM);
  }
  return { ...line, stopsM };
}

/** The fastest a train is taken to go between fixes, for the window a fix is looked for in (metres a second). */
export const TRAIN_MS = 30;
/** The window reaches this far ahead of where the rider was last seen, plus TRAIN_MS for every second since. */
const AHEAD_M = 1000;
/** And this far behind the last stop reached. */
const BEHIND_M = 300;
/** A place this near the window's far edge is the edge itself: the train is beyond it, not there. */
const EDGE_M = 1;

interface Placed {
  at: number;
  /** The last stop the fix is clearly past (by the same margin a stop is reached within); -1: none. */
  left: number;
  boarded: boolean;
  /** Metres along the line. */
  alongM: number;
  /** A fix good enough to act on alone; a rougher one moves the stops on only where the one before agrees. */
  sure: boolean;
}

/**
 * Where a fix puts the rider: the last stop reached and whether on board; null for a fix that says nothing here. It is
 * looked for near where the rider was (a window on from the furthest place a fix has shown, or the last stop reached if
 * further, growing with the time since), so a stray Wi-Fi fix far down the line, or on a bus's way back along the same
 * street, is not taken. The window goes with the train, not with the stops: counted from the last stop while every fix
 * began the clock again, it never reached a stop 0.8 to 2.6 miles on. And a train past its far edge snaps to the edge
 * itself, up to OFF_LINE_M short of where it is: that is no place, so the clock runs on and the window grows to it.
 */
function byFix(leg: OnBoardLeg, state: OnBoardState, fix: RideFix, now: number): Placed | null {
  const accuracy = fix.accuracyM > 0 ? fix.accuracyM : 0;
  if (accuracy > ROUGH_FIX_M) return null;
  const line = lineOf(leg);
  // From the last stop a fix knew of: the timetable may have run ahead of a late train.
  const stop = line.stopsM[state.guessed ? state.guessed.at : state.at];
  // (A state kept from before `seen`, on Resume, counts from its last stop.)
  const seen = state.seen ?? { alongM: stop, at: state.fixAt ?? state.since };
  const from = Math.max(stop, seen.alongM);
  const gapS = Math.max(0, (now - seen.at) / 1000);
  // On from the last rough fix too: the next one is to agree with it, however far on it was.
  const rough = state.pending?.alongM !== undefined && state.pending.fixAt !== undefined ? state.pending.alongM + AHEAD_M + (TRAIN_MS * Math.max(0, now - state.pending.fixAt)) / 1000 : 0;
  const edge = Math.max(from + AHEAD_M + TRAIN_MS * gapS, rough);
  const found = snap(line, fix.point, stop - BEHIND_M, edge, 15, Math.max(from, line.stopsM[state.at]));
  if (!found || found.offM > Math.max(OFF_LINE_M, 2 * accuracy)) return null;
  if (found.alongM >= edge - EDGE_M && found.offM > AT_STOP_M) return null;
  let at = 0;
  let left = -1;
  const last = leg.stops.length - 1;
  leg.stops.forEach((_, i) => {
    const m = line.stopsM[i];
    // A stop is reached within AT_STOP_M of it (half a rough fix's accuracy), never more than 40% of the way from the
    // stop before: stops a block apart are not all reached at once.
    const gap = i > 0 ? m - line.stopsM[i - 1] : Infinity;
    if (m <= found.alongM + Math.min(Math.max(AT_STOP_M, accuracy / 2), 0.4 * gap)) at = i;
    // And left once the fix is past it by the same margin, never more than 40% of the way to the next.
    const gapOn = i < last ? line.stopsM[i + 1] - m : Infinity;
    if (m < found.alongM - Math.min(Math.max(AT_STOP_M, accuracy / 2), 0.4 * gapOn)) left = i;
  });
  const boarded = at >= 1 || (haversineM(fix.point, leg.stops[0].point) > Math.max(BOARDED_M, accuracy) && found.alongM > line.stopsM[0]);
  return { at, left: Math.min(left, at), boarded, alongM: found.alongM, sure: accuracy <= AT_STOP_M };
}

/**
 * Whether a place is nowhere on this ride: farther than OFF_LINE_M from the whole of its track, or, with no track, from
 * the straight lines between its stops, given half the longest hop (a line bends between stops far apart). `outByM`: how
 * far out the place itself may be.
 */
export function offLeg(leg: OnBoardLeg, point: LonLat, outByM = 0): boolean {
  const line = leg.track ? { coordinates: leg.track, along: lineAlong(leg.track) } : straightLine(leg);
  const hop = leg.track ? 0 : line.along.reduce((most, m, i) => (i > 0 ? Math.max(most, m - line.along[i - 1]) : most), 0);
  const found = snap(line, point);
  return !found || found.offM > Math.max(OFF_LINE_M, hop / 2) + outByM;
}

/** Whether a place off the ride is beyond the stop to get off (the end of the line is its nearest point), not short of it. */
export function beyondLeg(leg: OnBoardLeg, point: LonLat): boolean {
  const line = lineOf(leg);
  const found = snap(line, point);
  return !!found && found.alongM >= line.stopsM[leg.stops.length - 1] - 1;
}

/** Whether a place is on this ride past its boarding stop (by AT_STOP_M), and no farther than that past the one to get off. */
export function pastBoarding(leg: OnBoardLeg, point: LonLat): boolean {
  if (offLeg(leg, point)) return false;
  const found = snap(lineOf(leg), point);
  return !!found && found.alongM > lineOf(leg).stopsM[0] + AT_STOP_M && (!beyondLeg(leg, point) || haversineM(point, leg.stops[leg.stops.length - 1].point) <= AT_STOP_M);
}

/** Where the timetable puts the train `now`: the last stop it has reached, and the last it has left (DWELL_S on). */
function byClock(leg: OnBoardLeg, boardedAt: number, now: number): { at: number; left: number } {
  const s = (now - boardedAt) / 1000;
  let at = 0;
  let left = -1;
  leg.stops.forEach((stop, i) => {
    if (stop.after_s <= s) at = i;
    if (stop.after_s + DWELL_S <= s) left = i;
  });
  return { at, left };
}

/** When the plan has the rider's train leave: the planned wait on, and for a timed one never before its own time (a rider early at the stop). */
function plannedDeparture(leg: OnBoardLeg, since: number): number {
  const waited = since + leg.waitS * 1000;
  const timed = leg.departs && !leg.everyMin ? wallClockAt(leg.departs, since) : null;
  return Math.max(waited, timed ?? 0);
}

/** The timetable's seconds from the boarding stop to a place along the line, in even running between two stops. */
function secondsAt(leg: OnBoardLeg, alongM: number): number {
  const { stopsM } = lineOf(leg);
  const i = leg.stops.findIndex((_, k) => stopsM[k] > alongM);
  if (i === 0) return 0;
  if (i < 0) return leg.stops[leg.stops.length - 1].after_s;
  const [from, to] = [leg.stops[i - 1].after_s, leg.stops[i].after_s];
  return from + ((to - from) * (alongM - stopsM[i - 1])) / (stopsM[i] - stopsM[i - 1]);
}

/**
 * A fix (or none: the clock alone, from the ride screen's timer) into the leg. `said`: what the ride says now, in
 * order, through the rider's outputs (the voice, a screen reader). A rough fix alone never brings the stop to get off
 * nearer than two stops: the next one must agree before "Next stop" or "Get off here" is said. "Next stop" waits till
 * the stop before the rider's is left (DWELL_S).
 */
export function onBoardStep(leg: OnBoardLeg, state: OnBoardState, now: number, fix: RideFix | null = null): { state: OnBoardState; said: string[] } {
  if (state.done) return { state, said: [] };
  const next: OnBoardState = { ...state };
  const said: string[] = [];
  const last = leg.stops.length - 1;
  // A fix counts at its own time (a low-power watch may give one cached up to its maximumAge): one older than the last
  // used, or than STALE_MS, places nothing, so the timetable takes over when no fresh one comes.
  const fixAt = fix ? Math.min(now, fix.at) : null;
  const fresh = fix !== null && fixAt !== null && now - fixAt < STALE_MS && fixAt >= (state.fixAt ?? -Infinity);
  const placed = fresh ? byFix(leg, state, fix, now) : null;
  let estimated = false;
  // A fix off this ride altogether (off early, never boarded, on the other line that goes there too), a rough one by more
  // than it may be out by: the timetable says nothing of this rider.
  if (fresh && !placed && fix.accuracyM <= ROUGH_FIX_M && offLeg(leg, fix.point, fix.accuracyM > POOR_FIX_M ? fix.accuracyM : 0)) next.awayAt = fixAt;
  if (placed) {
    next.fixAt = fixAt;
    next.awayAt = null;
    const pending = state.pending ?? null;
    const agreed = placed.sure || (pending !== null && pending.boarded === placed.boarded);
    const at = placed.sure ? placed.at : pending && agreed ? Math.min(pending.at, placed.at) : Math.min(placed.at, last - 2);
    const left = placed.sure ? placed.left : pending && agreed ? Math.min(pending.left ?? -1, placed.left) : Math.min(placed.left, last - 2);
    const guessed = state.guessed ?? null;
    // Still at the boarding stop, where only the timetable had the rider on board; or not as far as it has the train.
    const waiting = !placed.boarded && guessed !== null && !guessed.boarded;
    if (agreed) next.late = next.boardedAt !== null && (waiting || at < byClock(leg, next.boardedAt, now).at);
    if (agreed && next.late && state.late) {
      // The train is late, by two fixes in a row: the timetable counts on from where they have it.
      const known = Math.max(at, guessed ? guessed.at : next.at);
      if (guessed && (known < next.at || waiting)) {
        next.at = known;
        next.left = Math.max(left, guessed.left);
        next.atSince = now;
        next.saidNext = false;
        next.warm = known >= last - 1;
      }
      next.boardedAt = waiting ? null : now - secondsAt(leg, Math.max(placed.alongM, state.seen?.alongM ?? 0)) * 1000;
    }
    if (agreed && (!next.late || state.late)) next.guessed = null;
    const boarding = placed.boarded && agreed && next.boardedAt === null;
    if (boarding || next.boardedAt !== null) {
      next.at = Math.max(next.at, at);
      next.left = Math.max(next.left ?? -1, left);
    }
    // First seen on board some way on, often a stop or two: the train left the first stop that long before now.
    if (boarding) next.boardedAt = now - Math.max(leg.stops[Math.min(next.at, last)].after_s, secondsAt(leg, placed.alongM)) * 1000;
    // Where the rider is for sure (a rough fix with the one before it: the nearer of the two, at that one's time), once on board.
    const place = placed.sure ? { alongM: placed.alongM, at: fixAt! } : pending && agreed && pending.alongM !== undefined ? { alongM: Math.min(pending.alongM, placed.alongM), at: pending.fixAt ?? fixAt! } : null;
    if (place && next.boardedAt !== null) next.seen = { alongM: Math.max(place.alongM, state.seen?.alongM ?? 0), at: place.at };
    next.pending = placed.sure ? null : { at: placed.at, left: placed.left, boarded: placed.boarded, alongM: placed.alongM, fixAt: fixAt! };
  } else if (now - Math.max(next.fixAt ?? next.since, next.awayAt ?? 0, next.boardedAt === null ? (next.resumedAt ?? 0) : 0) >= STALE_MS) {
    // No fix that places the rider for a while (underground with no Wi-Fi): the timetable, from the boarding seen,
    // else from the planned wait at the stop, or the last fix there if later (a train missed).
    const planned = plannedDeparture(leg, next.since);
    if (next.boardedAt === null && now - planned >= STALE_MS) next.boardedAt = Math.max(planned, next.fixAt ?? 0, next.awayAt ?? 0);
    if (next.boardedAt !== null) {
      const from = { at: state.at, left: state.left ?? -1, boarded: state.boardedAt !== null };
      const clock = byClock(leg, next.boardedAt, now);
      if (clock.at > next.at) {
        next.at = clock.at;
        estimated = true;
      }
      if (clock.left > (next.left ?? -1)) {
        next.left = clock.left;
        estimated = true;
      }
      if (estimated || !from.boarded) next.guessed = state.guessed ?? from;
    }
  }
  // (A state kept from before `atSince`, on Resume, starts its count now.)
  if (next.at > state.at || (next.boardedAt !== null && (state.boardedAt === null || state.atSince == null))) next.atSince = now;
  if (next.boardedAt !== null && next.at >= last - 1) next.warm = true;
  // A stop reached DWELL_S ago is left (the doors closed), fix or none: underground no fix may come till the next stop.
  if (next.boardedAt !== null && next.atSince != null && now - next.atSince >= DWELL_S * 1000) next.left = Math.max(next.left ?? -1, next.at);
  const off = leg.stops[last].name;
  if (next.boardedAt !== null && (next.left ?? -1) >= last - 1 && !next.saidNext && next.at < last) {
    next.saidNext = true;
    const change = leg.change ? { line: leg.change } : null;
    if (estimated) said.push(t("Next stop should be {name}, by the timetable. Get off there.", { name: off }));
    else if (change && !leg.bus) said.push(t("Next stop: {name}. Change to the {line} there.", { name: off, ...change }));
    else said.push(leg.bus ? t("Next stop: {name}. Press the stop button to get off there.", { name: off }) : t("Next stop: {name}. Get off there.", { name: off }));
    // Off a bus, or by the timetable alone: the change after that line.
    if (change && (estimated || leg.bus)) said.push(t("Change to the {line} there.", change));
  }
  if (next.boardedAt !== null && next.at >= last) {
    next.done = true;
    next.saidNext = true;
    if (!next.saidOff) {
      next.saidOff = true;
      // By the timetable, and the clock stood still meanwhile (the page hidden or closed): long past, it is not said.
      const late = estimated && now - (next.boardedAt + leg.stops[last].after_s * 1000) > 2 * STALE_MS;
      if (!late) said.push(estimated ? t("{name} should be about now, by the timetable. Get off there.", { name: off }) : t("Get off here: {name}.", { name: off }));
    }
  }
  return { state: next, said };
}

/** The card's lines: the stops still ahead, the next one marked; and how many are left. */
export function onBoardRows(leg: OnBoardLeg, state: OnBoardState): { name: string; passed: boolean; next: boolean; off: boolean }[] {
  const last = leg.stops.length - 1;
  const boarded = state.boardedAt !== null;
  return leg.stops.map((stop, i) => ({
    name: stop.name,
    passed: boarded ? i <= state.at && i < last : false,
    next: boarded && i === state.at + 1,
    off: i === last,
  }));
}

/** The on-board card's stops ahead before the stop to get off; the rest are one "…" row (the UI review, 2026-11-05: 320 px). */
export const CARD_STOPS_AHEAD = 3;

/**
 * The on-board card's rows, each with its stop's place in the leg: the next CARD_STOPS_AHEAD stops ahead, then the stop
 * to get off; `hidden` is how many stops between them the card leaves out (shown as one "…" row).
 */
export function onBoardCardRows(leg: OnBoardLeg, state: OnBoardState, ahead: number = CARD_STOPS_AHEAD): { rows: (ReturnType<typeof onBoardRows>[number] & { index: number })[]; hidden: number } {
  const all = onBoardRows(leg, state).map((row, index) => ({ ...row, index }));
  const last = all.length - 1;
  const between = all.filter((row) => row.index > state.at && row.index < last);
  const shown = between.slice(0, ahead);
  return { rows: [...shown, all[last]], hidden: between.length - shown.length };
}

/** "3 more stops" for the card's "…" row, said to a screen reader. */
export function moreStopsText(count: number): string {
  return count === 1 ? t("1 more stop") : t("{count} more stops", { count });
}

/** "3 stops left" from where the rider is (from the boarding stop while waiting). */
export function stopsLeftText(leg: OnBoardLeg, state: Pick<OnBoardState, "at">): string {
  const left = leg.stops.length - 1 - state.at;
  return left === 1 ? t("1 stop left") : t("{count} stops left", { count: left });
}

/**
 * The seconds to the stop to get off, on board (Stephen, 2026-11-04: "When on transit, put the approximate time left
 * to arrival"): the timetable's run from the last stop reached, less the time the train has been going since by the
 * clock, but never past the next stop, which is not reached yet (a late train holds there, an early one is taken
 * from the stop the fix says). Null while waiting to board.
 */
export function onBoardSecondsLeft(leg: Pick<OnBoardLeg, "stops">, state: Pick<OnBoardState, "at" | "boardedAt">, nowMs: number): number | null {
  return onBoardSecondsTo(leg, state, nowMs, leg.stops.length - 1);
}

/**
 * The seconds to the stop at `index` (Stephen, 2026-11-04: "see if you can find the etas for each intermediate
 * station"), worked out as onBoardSecondsLeft's; 0 for one passed, null while waiting.
 */
export function onBoardSecondsTo(leg: Pick<OnBoardLeg, "stops">, state: Pick<OnBoardState, "at" | "boardedAt">, nowMs: number, index: number): number | null {
  if (state.boardedAt === null) return null;
  const last = leg.stops.length - 1;
  const at = Math.min(Math.max(0, state.at), last);
  const reached = leg.stops[at].after_s;
  const next = leg.stops[Math.min(at + 1, last)].after_s;
  const ridden = Math.min(Math.max((nowMs - state.boardedAt) / 1000, reached), next);
  return Math.max(0, leg.stops[Math.min(Math.max(0, index), last)].after_s - ridden);
}

/**
 * Where am I? on transit (Stephen, 2026-11-04: it said "You have arrived at the end of the route" on the train): the
 * line and its way, the stop to get off and, on board, the stops and time left. `shown` as short lines, `spoken` whole.
 */
export function onBoardWhere(leg: OnBoardLeg, state: Pick<OnBoardState, "at" | "boardedAt">, nowMs: number, clock: (nowMs: number, seconds: number) => string): { shown: string[]; spoken: string } {
  const off = leg.stops[leg.stops.length - 1].name;
  const way = leg.toward && leg.toward !== off ? t("{line} toward {place}", { line: leg.line, place: leg.toward }) : leg.line;
  const getOff = t("Get off at {name}", { name: off });
  // Spoken as whole sentences, each in the language's own words and full stop, so a phone with no voice for it can
  // read them back in English (lib/i18n.ts englishOf); the time in words ("12 minutes"), not the screen's "12 min".
  const heading =
    leg.toward && leg.toward !== off
      ? `${t("{line} toward {place}.", { line: leg.line, place: leg.toward })} ${t("Get off at {name}.", { name: off })}`
      : t("{line}, get off at {name}.", { line: leg.line, name: off });
  const left = onBoardSecondsLeft(leg, state, nowMs);
  if (left === null) return { shown: [way, getOff], spoken: heading };
  const stops = stopsLeftText(leg, state);
  const time = `${formatDuration(left)} · ${clock(nowMs, left)}`;
  const said = t("{stops}, about {time}, arriving about {clock}.", { stops, time: formatDurationSpoken(left), clock: clock(nowMs, left) });
  return { shown: [`${getOff}`, `${stops} · ${time}`], spoken: `${heading} ${said}` };
}

/** The line's colour on the map: its badge's (a Metro line's, the Penn Line's), else null for the map's transit colour. */
export function lineColour(lines: readonly string[]): string | null {
  for (const line of lines) {
    const badge = lineBadge(line);
    if (badge) return badge.background;
  }
  return null;
}

/** The train or bus's way on the ride's map: the stops still ahead joined in order, the one to get off marked. */
export interface OnBoardPath {
  coordinates: LonLat[];
  /** The line's colour (lineColour); null: the map's transit colour. */
  colour: string | null;
  stops: { point: LonLat; name: string; off: boolean }[];
  /** A bus's stops are not on the base map: the stop to get off is named on the line. */
  bus: boolean;
}

/** The track from its point nearest `from` (the stop reached) on; null without a track. */
function trackFrom(track: readonly LonLat[] | null, from: LonLat): LonLat[] | null {
  if (!track || track.length < 2) return null;
  let best = 0;
  let bestM = Infinity;
  track.forEach((point, i) => {
    const m = haversineM(point, from);
    if (m < bestM) {
      bestM = m;
      best = i;
    }
  });
  const rest = track.slice(Math.min(best, track.length - 2));
  return rest.length >= 2 ? rest : null;
}

/**
 * The path drawn while waiting for the train or bus and on it (Stephen, 2026-11-04: "if you can show the path too"):
 * from the last stop reached (the boarding stop while waiting) to the stop to get off, through every stop between, so
 * a Metro line goes station to station: along the line's track where the timetable has it (Stephen, 2026-11-04: "Can't
 * you find the shape files for the routes?"), else straight from stop to stop.
 */
export function onBoardPath(leg: Pick<OnBoardLeg, "stops" | "line" | "trains" | "bus" | "track">, at: number): OnBoardPath | null {
  const last = leg.stops.length - 1;
  const from = Math.min(Math.max(0, at), Math.max(0, last - 1));
  const ahead = leg.stops.slice(from);
  if (ahead.length < 2) return null;
  return {
    coordinates: trackFrom(leg.track ?? null, ahead[0].point) ?? ahead.map((stop) => stop.point),
    colour: lineColour([...(leg.trains ?? []).map((train) => train.line), leg.line]),
    stops: ahead.map((stop, i) => ({ point: stop.point, name: stop.name, off: i === ahead.length - 1 })),
    bus: leg.bus,
  };
}

/** The train or bus's path as the map's features: its line, then a point at each stop ahead. */
export function onBoardFeatures(path: OnBoardPath | null): { type: "FeatureCollection"; features: unknown[] } {
  if (!path) return { type: "FeatureCollection", features: [] };
  const colour = path.colour ?? TRANSIT_COLOUR;
  return {
    type: "FeatureCollection",
    features: [
      { type: "Feature", properties: { colour }, geometry: { type: "LineString", coordinates: path.coordinates } },
      ...path.stops.map((stop) => ({ type: "Feature", properties: { colour, off: stop.off, bus: path.bus, name: stop.name }, geometry: { type: "Point", coordinates: stop.point } })),
    ],
  };
}

/**
 * The boarding card's "Next train" (Stephen, 2026-11-03: "Line, final destination, actual destination, next train"): a
 * timed departure as the minutes to it ("7 min"; Stephen, 2026-11-03: "7 min works fine too instead of being verbose"),
 * its time when an hour or more off, "Now" once due; a frequent service as how
 * often it runs ("every 5 min"); null where the plan says neither.
 */
export function nextDepartureText(leg: Pick<OnBoardLeg, "everyMin" | "departs">, departure: { departs: string; departs_at: string } | null, nowMs: number): string | null {
  if (departure) return timeAndMinutes(departure.departs, departure.departs_at, nowMs);
  if (leg.everyMin) return t("every {min} min", { min: String(leg.everyMin) });
  // The plan's countdown is another step's: the step's own time, counted down the same way.
  if (!leg.departs) return null;
  const at = wallClockAt(leg.departs, nowMs);
  return at === null ? leg.departs : minutesOrTime(at, wallClockOf(leg.departs), nowMs);
}

/** The one after it, in case the rider can't make it (Stephen, 2026-11-03: "put the train after too"); null with none. */
export function laterDepartureText(departure: { next?: string | null; next_at?: string | null } | null, nowMs: number): string | null {
  if (!departure?.next) return null;
  return departure.next_at ? timeAndMinutes(departure.next, departure.next_at, nowMs) : wallClockOf(departure.next);
}

/** The minutes to a departure, or its time on the phone's clock (lib/departure.ts clockOf), never the API's English "8:15 am". */
function timeAndMinutes(words: string, iso: string, nowMs: number): string {
  const at = Date.parse(iso);
  if (!Number.isFinite(at)) return wallClockOf(words);
  return minutesOrTime(at, clockOf(iso), nowMs);
}

function minutesOrTime(at: number, time: string, nowMs: number): string {
  const min = Math.ceil((at - nowMs) / 60_000);
  // Due: "Now" for two minutes, then the time alone (it may have left).
  if (min <= 0) return min > -2 ? t("Now") : time;
  return min < 60 ? t("{min} min", { min: String(min) }) : time;
}


/** A line's colour for its badge (WMATA's, the Penn Line's gold), and the text colour that reads on it; null for others. */
export function lineBadge(line: string): { background: string; color: string } | null {
  const name = line.toLowerCase();
  if (/\bpenn line$/.test(name)) return { background: PENN_COLOUR, color: "#ffffff" };
  for (const style of Object.values(METRO_LINES)) {
    if (name === `${style.label.toLowerCase()} line`) {
      // White reads at 4.5:1 only on Red (6.3:1); every other line's colour takes dark text (5.7:1 and up).
      return { background: style.color, color: style.key === "red" ? "#ffffff" : "#111827" };
    }
  }
  return null;
}

/**
 * The trains grouped by where they are signed to, in first-seen order, each with its lines in order: Orange and Silver
 * to New Carrollton, Blue and Silver to Downtown Largo. A train signed to the stop the rider gets off at shows no end.
 */
export function boardingGroups(trains: readonly { line: string; toward: string | null }[], off: string): { lines: string[]; toward: string | null }[] {
  const groups: { lines: string[]; toward: string | null }[] = [];
  for (const { line, toward } of trains) {
    const end = toward && toward !== off ? toward : null;
    const group = groups.find((g) => g.toward === end);
    if (!group) groups.push({ lines: [line], toward: end });
    else if (!group.lines.includes(line)) group.lines.push(line);
  }
  return groups;
}
