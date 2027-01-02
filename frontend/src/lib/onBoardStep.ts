/**
 * Following a train or bus (lib/onBoard.ts): each fix, or the clock where none comes, moves the rider along its stops,
 * and says "Next stop" and "Get off here". Loaded with Ride mode alone, not with the page.
 */
import { platformSaid } from "./boardSaid.ts";
import { boardZone, phoneTime, stationNow, wallClockAt } from "./departure.ts";
import { haversineM, type LonLat } from "./geo.ts";
import { t } from "./i18n.ts";
import { lineAlong, POOR_FIX_M, snap, type RideFix } from "./navigate.ts";
import { CLEAR_TRACK_M, TRAIN_SPEED_MS, trackLine } from "./offTrain.ts";
import { AT_STOP_M, BOARDED_M, DWELL_S, LEFT_BUS_M, OFF_LINE_M, ROUGH_FIX_M, STALE_MS, type OnBoardLeg, type OnBoardState } from "./onBoard.ts";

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
  const line = trackLine(leg.track);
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
  // Nor is its near edge, for a fix farther back.
  if (stop > BEHIND_M && found.alongM <= stop - BEHIND_M + EDGE_M && found.offM > AT_STOP_M) return null;
  let at = 0;
  let left = -1;
  const last = leg.stops.length - 1;
  leg.stops.forEach((_, i) => {
    const m = line.stopsM[i];
    // A stop is reached within AT_STOP_M of it (half a rough fix's accuracy), never more than 40% of the way from the
    // stop before: stops a block apart are not all reached at once.
    const gap = i > 0 ? m - line.stopsM[i - 1] : Infinity;
    if (m <= found.alongM + Math.min(Math.max(AT_STOP_M, accuracy / 2), 0.4 * gap)) at = i;
    // And left once the fix is past it by the same margin (a bus by its own length), never more than 40% of the way to the next.
    const gapOn = i < last ? line.stopsM[i + 1] - m : Infinity;
    if (m < found.alongM - Math.min(Math.max(leg.bus ? LEFT_BUS_M : AT_STOP_M, accuracy / 2), 0.4 * gapOn)) left = i;
  });
  // On board once along the line more than to its side: a train carried past the change goes 400 m from there another way.
  // Nearer the stop, a ferry's own line, or a train's or bus's at its speed, says so too.
  const onM = found.alongM - line.stopsM[0];
  const sideM = leg.track ? found.offM : 0;
  const moving = accuracy <= POOR_FIX_M && found.offM <= CLEAR_TRACK_M && (leg.ferry || (fix.speedMs ?? 0) > TRAIN_SPEED_MS);
  const boarded = onM > sideM && (at >= 1 || (onM > AT_STOP_M && (moving || haversineM(fix.point, leg.stops[0].point) > Math.max(BOARDED_M, accuracy))));
  return { at, left: Math.min(left, at), boarded, alongM: found.alongM, sure: accuracy <= AT_STOP_M };
}

/** Whether a good fix is on the ride's way well behind the last stop reached: not on it, however the timetable goes (said to be on board by mistake). */
function behindLeg(leg: OnBoardLeg, state: OnBoardState, fix: RideFix): boolean {
  if (!(fix.accuracyM <= POOR_FIX_M)) return false;
  const line = lineOf(leg);
  const found = snap(line, fix.point);
  return !!found && found.offM <= OFF_LINE_M && found.alongM < line.stopsM[state.guessed ? state.guessed.at : state.at] - BEHIND_M;
}

/**
 * Whether a place is nowhere on this ride: farther than OFF_LINE_M from the whole of its track, or, with no track, from
 * the straight lines between its stops, given half the longest hop (a line bends between stops far apart). `outByM`: how
 * far out the place itself may be.
 */
export function offLeg(leg: OnBoardLeg, point: LonLat, outByM = 0): boolean {
  const line = leg.track ? trackLine(leg.track) : straightLine(leg);
  const hop = leg.track ? 0 : line.along.reduce((most, m, i) => (i > 0 ? Math.max(most, m - line.along[i - 1]) : most), 0);
  const found = snap(line, point);
  return !found || found.offM > Math.max(OFF_LINE_M, hop / 2) + outByM;
}

/**
 * How far a rough fix is from a train's track, its whole circle clear of it; null for one that may be on it (byFix's own
 * limits), or past the track's end. A track drawn with long straight pieces may be out by half the piece.
 */
export function clearOffM(leg: OnBoardLeg, point: LonLat, accuracyM: number): number | null {
  const line = trackLine(leg.track!);
  const found = snap(line, point);
  if (!found || beyondLeg(leg, point)) return null;
  const i = line.along.findIndex((m) => m >= found.alongM && m > 0);
  return found.offM > Math.max(OFF_LINE_M, 2 * accuracyM, (line.along[i] - line.along[i - 1]) / 2) ? found.offM : null;
}

/** Whether a place off the ride is beyond the stop to get off (the end of the line is its nearest point), not short of it. */
export function beyondLeg(leg: OnBoardLeg, point: LonLat): boolean {
  const line = lineOf(leg);
  const found = snap(line, point);
  return !!found && found.alongM >= line.stopsM[leg.stops.length - 1] - 1;
}

/** Whether a place is on this ride past its boarding stop, by AT_STOP_M and by more than it is to the line's side (byFix's `boarded`). */
export function aheadOnLeg(leg: OnBoardLeg, point: LonLat, outByM = 0): boolean {
  if (offLeg(leg, point, outByM)) return false;
  const found = snap(lineOf(leg), point);
  return !!found && found.alongM - lineOf(leg).stopsM[0] > Math.max(AT_STOP_M, leg.track ? found.offM : 0);
}

/** The same, and no farther than AT_STOP_M past the stop to get off. */
export function pastBoarding(leg: OnBoardLeg, point: LonLat): boolean {
  return aheadOnLeg(leg, point) && (!beyondLeg(leg, point) || haversineM(point, leg.stops[leg.stops.length - 1].point) <= AT_STOP_M);
}

/** On the way of this ride and past its first stop, by no more to its side than a street is: the rider may be on it already (asked, never taken as so). */
export function maybeAboard(leg: OnBoardLeg, point: LonLat): boolean {
  return pastBoarding(leg, point) && (snap(lineOf(leg), point)?.offM ?? Infinity) <= AT_STOP_M;
}

/** On it, as the rider says: looked for from the place on its way nearest this one, not from its first stop. */
export function onBoardFrom(leg: OnBoardLeg, point: LonLat, now: number): OnBoardState {
  const found = snap(lineOf(leg), point);
  return { ...onBoardStart(now), seen: found ? { alongM: found.alongM, at: now } : null };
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

/** When the plan has the rider's train leave: a timed one still ahead at its own time (a rider early at the stop, or with less to spare than planned), else the planned wait on. */
function plannedDeparture(leg: OnBoardLeg, since: number): number {
  const timed = leg.departs && !leg.everyMin ? wallClockAt(leg.departs, stationNow(since), boardZone(leg)) : null;
  return timed !== null && phoneTime(timed) >= since ? phoneTime(timed) : since + leg.waitS * 1000;
}

/**
 * Into the station: on the platform after this much of the plan's time for it, which allows for the elevator. Rather soon than
 * late: a train too early has the rider look up a stop too soon, one too late carries them past. Our default, unmeasured.
 */
const ENTER_SHARE = 0.5;
/** From one train to the platform of the next: as the plan has it (core.transit TRANSFER_S). */
const CHANGE_S = 60;
/** The slowest: this much of the plan's time into the station, or this long from train to train. A train that leaves before then may go without them. Our defaults, unmeasured. */
const ENTER_SLOW_SHARE = 1.25;
const CHANGE_SLOW_S = 150;

/** The live train a rider with no fix is taken to board: the first still there once they are on the platform, or later than the last fix at the stop. `later`: when the one a slow rider boards leaves. */
function liveTrain(leg: OnBoardLeg, state: OnBoardState): { line: string; leaves: number; later: number } | null {
  if (state.unsure && state.fixAt === null) return null;
  const down = state.unsure ? 0 : state.since + (leg.enterS ? leg.enterS * ENTER_SHARE : CHANGE_S) * 1000;
  const from = Math.max(down, state.fixAt ?? 0, state.awayAt ?? 0);
  const slow = (state.by ?? state.since) + (leg.enterS ? leg.enterS * ENTER_SLOW_SHARE : CHANGE_SLOW_S) * 1000;
  const there = (state.trains ?? []).filter(({ at }) => at + DWELL_S * 1000 >= from);
  const last = there.find(({ at }) => at + DWELL_S * 1000 >= slow) ?? there.at(-1);
  return last ? { line: there[0].line, leaves: there[0].at + DWELL_S * 1000, later: last.at + DWELL_S * 1000 } : null;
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
  // A Wi-Fi fix at a stop the timetable has well ahead may be a wrong one: the next must agree, as with a rough one.
  // One at the next station agrees: a train ahead of the timetable, in stations with one fix each.
  const was = state.pending;
  const leftAt = Math.min(state.boardedAt ?? now, was?.alongM !== undefined && was.fixAt !== undefined ? was.fixAt - secondsAt(leg, was.alongM) * 1000 : Infinity);
  const early = !!placed?.sure && fix!.accuracyM > POOR_FIX_M && state.boardedAt !== null && placed.at > state.at && leg.stops[placed.at].after_s * 1000 - (now - leftAt) > STALE_MS;
  if (placed && early) placed.sure = false;
  const behind = fresh && !placed && behindLeg(leg, state, fix);
  // Back at the boarding stop: waiting for it again.
  if (behind && haversineM(fix.point, leg.stops[0].point) <= AT_STOP_M) return { state: { ...onBoardStart(now), fixAt, saidWay: state.saidWay }, said: [] };
  let estimated = false;
  // A fix off this ride altogether (off early, never boarded, on the other line that goes there too), a rough one by more
  // than it may be out by: the timetable says nothing of this rider.
  if (behind || (fresh && !placed && fix.accuracyM <= ROUGH_FIX_M && offLeg(leg, fix.point, fix.accuracyM > POOR_FIX_M ? fix.accuracyM : 0))) next.awayAt = fixAt;
  if (placed) {
    next.fixAt = fixAt;
    next.awayAt = null;
    const pending = state.pending ?? null;
    const agreed = placed.sure || (pending !== null && pending.boarded === placed.boarded);
    const at = placed.sure ? placed.at : pending && agreed ? Math.min(pending.at, placed.at) : early ? 0 : Math.min(placed.at, last - 2);
    const left = placed.sure ? placed.left : pending && agreed ? Math.min(pending.left ?? -1, placed.left) : early ? -1 : Math.min(placed.left, last - 2);
    const guessed = state.guessed ?? null;
    // At the boarding stop, still (only the timetable had the rider on board) or again (a ride along the line and back
    // before the train came); or not as far as the timetable has the train.
    const waiting = !placed.boarded && (guessed ? !guessed.boarded : state.at === 0);
    if (agreed) next.late = next.boardedAt !== null && (waiting || at < byClock(leg, next.boardedAt, now).at);
    if (agreed && next.late && state.late) {
      // The train is late, by two fixes in a row: the timetable counts on from where they have it.
      const known = Math.max(at, guessed ? guessed.at : next.at);
      if (waiting || (guessed && known < next.at)) {
        next.at = known;
        next.left = Math.max(left, guessed?.left ?? -1);
        next.atSince = now;
        next.saidNext = false;
        next.warm = known >= last - 1;
      }
      if (waiting) next.seen = next.live = undefined;
      next.boardedAt = waiting ? null : now - secondsAt(leg, Math.max(placed.alongM, state.seen?.alongM ?? 0)) * 1000;
    }
    if (agreed && (!next.late || state.late)) next.guessed = null;
    if (agreed) next.later = next.by = undefined;
    const boarding = placed.boarded && agreed && next.boardedAt === null;
    if (boarding || next.boardedAt !== null) {
      next.at = Math.max(next.at, at);
      next.left = Math.max(next.left ?? -1, left);
    }
    // First seen on board some way on, often a stop or two: the train left the first stop that long before now.
    if (boarding) next.boardedAt = now - Math.max(leg.stops[Math.min(next.at, last)].after_s, secondsAt(leg, placed.alongM)) * 1000;
    // Where the rider is for sure (a rough fix with the one before it: the nearer of the two, at that one's time), once on board.
    const place = placed.sure ? { alongM: placed.alongM, at: fixAt! } : pending && agreed && pending.alongM !== undefined ? { alongM: Math.min(pending.alongM, placed.alongM), at: pending.fixAt ?? fixAt! } : null;
    // Ahead of the timetable, it counts on from there, as for a late train.
    if (place && next.boardedAt !== null && next.at > byClock(leg, next.boardedAt, now).at) next.boardedAt = Math.min(next.boardedAt, place.at - secondsAt(leg, place.alongM) * 1000);
    if (place && next.boardedAt !== null) next.seen = { alongM: Math.max(place.alongM, state.seen?.alongM ?? 0), at: place.at };
    next.pending = placed.sure ? null : { at: placed.at, left: placed.left, boarded: placed.boarded, alongM: placed.alongM, fixAt: fixAt! };
  } else if (now - Math.max(next.fixAt ?? next.since, next.awayAt ?? 0, next.boardedAt === null ? (next.resumedAt ?? 0) : 0) >= STALE_MS) {
    // No fix that places the rider for a while (underground with no Wi-Fi): the timetable, from the boarding seen,
    // else from the planned wait at the stop, or the last fix there if later (a train missed).
    const live = next.boardedAt === null ? liveTrain(leg, next) : null;
    const planned = live?.leaves ?? plannedDeparture(leg, next.since);
    if (next.boardedAt === null && now - planned >= STALE_MS) {
      next.boardedAt = Math.max(planned, next.fixAt ?? 0, next.awayAt ?? 0);
      if (live) next.live = live.line;
      const later = live?.later ?? planned + (next.by ?? next.since) - next.since;
      if (later > next.boardedAt) next.later = later;
    }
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
  // Counted from the last sure fix that has the train short of the stop or at it: still coming in, or its doors open.
  else if (placed?.sure && placed.left < next.at) next.atSince = now;
  if (next.boardedAt !== null && next.at >= last - 1) next.warm = true;
  // A stop reached DWELL_S ago is left (the doors closed), fix or none: underground no fix may come till the next stop.
  if (next.boardedAt !== null && next.atSince != null && now - next.atSince >= DWELL_S * 1000 && next.at > (next.left ?? -1)) {
    next.left = next.at;
    // Reached by the timetable alone, so left by it too.
    if (next.guessed) estimated = true;
  }
  const off = leg.stops[last].name;
  if (leg.enterS && !leg.bus && !leg.ferry && !next.saidWay && (next.boardedAt !== null || now - next.since >= leg.enterS * 1000)) {
    next.saidWay = true;
    if (next.boardedAt === null) said.push(platformSaid(leg));
  }
  if (next.boardedAt !== null && (next.left ?? -1) >= last - 1 && !next.saidNext && next.at < last) {
    next.saidNext = true;
    const change = leg.change ? { line: leg.change } : null;
    if (estimated) said.push(next.live ? t("Next stop should be {name}. Get off there.", { name: off }) : t("Next stop should be {name}, by the timetable. Get off there.", { name: off }));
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
      if (!late) said.push(estimated ? (next.live ? t("{name} should be about now. Get off there.", { name: off }) : t("{name} should be about now, by the timetable. Get off there.", { name: off })) : t("Get off here: {name}.", { name: off }));
      if (!late && leg.rack) said.push(t("Take your bike off the rack."));
    }
  }
  return { state: next, said };
}
