/**
 * Following what comes after the line (onward.ts's parts): each fix, or the clock, into the walk or the train followed
 * now, and what Where am I? and the card say of it. Loaded with Ride mode alone, not with the page.
 */
import { boardSaid } from "./boardSaid.ts";
import { haversineM, type LonLat } from "./geo.ts";
import { t } from "./i18n.ts";
import { ARRIVED_SAID, inSentence, offThreshold, OFF_SURE_M, POOR_FIX_M, snap, type RideEvent, type RideFix, type Verbosity } from "./navigate.ts";
import { onBoardWhere, takeBikeOffRack, AT_STOP_M, ROUGH_FIX_M, STALE_MS, type OnBoardLeg } from "./onBoard.ts";
import { aheadOnLeg, beyondLeg, clearOffM, offLeg, onBoardStart, pastBoarding, onBoardStep, TRAIN_MS } from "./onBoardStep.ts";
import { clearOfTrack, OFF_BUS_MS, OFF_TRAIN_START, offStep, PAST_STOP_SPEED_MS, SPEED_OVER_MS, TRAIN_SPEED_MS } from "./offTrain.ts";
import { CARRIED_SPEED_MS } from "./stationQuiet.ts";
import { nextWalkTurn, walkAhead, walkStart, walkStep, walkTurnLine } from "./walkCues.ts";
import { formatDistance, spokenDistance } from "./format.ts";
import { arrivalClock } from "./arrival.ts";
import { BRIEF_M, walkToText } from "./rideTrip.ts";
import { STATION_QUIET_M, WALK_DONE_M, type MissedStop, type OnwardPart, type OnwardState, type Stray } from "./onward.ts";

/**
 * ...or this near its end as the crow flies, for a walker off its line (a door set back) or on a fix too rough to place
 * them on it: on the line, a turn or more can be left within it (the ride test, 2026-12-24: "You have arrived" 45 m early).
 */
export const WALK_END_M = 40;
/** Or, by a turn or crossing, this near its end along it: never with a crossing ahead, or a turn not yet said. Our default, unmeasured. */
export const WALK_TURN_DONE_M = 10;
/** With a turn or crossing ahead, a rough fix ends no walk this soon after a good one. Our default, unmeasured. */
export const WALK_ROUGH_MS = 15_000;
/** Walking up to a train's station, no fix for GONE_IN_MS with the last good one this near its door: gone in. Our defaults, unmeasured. */
const GONE_IN_M = 60;
const GONE_IN_MS = 60_000;
/** Off a train or bus, a good fix farther than this from its stop and from the way on is not where the plan has the rider. Our default, unmeasured. */
export const MISSED_M = 400;
/** And for this long, before it is said. Our default, unmeasured. */
export const MISSED_MS = 15_000;
/** "Get off here" stays on the card this long, or till this far along the walk after it (our defaults, unmeasured). */
export const GET_OFF_SHOWN_MS = 60_000;
export const OFF_WALKED_M = 20;
/**
 * ...or standing still, within WALK_STILL_M, this near its end for this long, whatever is left of the line: a back door,
 * or a line that goes round to one (our defaults, unmeasured).
 */
export const WALK_STILL_MS = 30_000;
export const WALK_STILL_M = 10;
/**
 * A walk not seen to end (its GPS lost on the way down to a platform, a door off its line) is taken as walked once its
 * planned time has gone this many times over, plus WALK_SLACK_S: the train after it is then followed, or the ride may
 * pause at the end as usual.
 */
export const WALK_TIME_FACTOR = 1.5;
export const WALK_SLACK_S = 180;

function begin(parts: readonly OnwardPart[], index: number, now: number): OnwardState {
  const part = parts[index];
  return { index, since: now, walk: part?.kind === "walk" ? walkStart() : null, board: part?.kind === "transit" ? onBoardStart(now) : null };
}

export function onwardStart(parts: readonly OnwardPart[], now: number): OnwardState {
  return begin(parts, 0, now);
}

/** A kept state followed again after a page closed: the train not seen boarded waits for a fix before the timetable (`resumedAt`). */
export function onwardResumed(state: OnwardState | null, now: number): OnwardState | null {
  return state?.board ? { ...state, board: { ...state.board, resumedAt: now } } : state;
}

/** A part followed from now, those before it left out: the rider is there already (tripRide.ts goneIn). */
export const onwardFrom = begin;

/** Whether a part is still being followed (the ride screen keeps awake and never pauses at the end for it). */
export function onwardActive(parts: readonly OnwardPart[], state: OnwardState | null): boolean {
  return !!state && state.index < parts.length;
}

/** Whether a walk's planned time has gone WALK_TIME_FACTOR times over, plus WALK_SLACK_S. */
export function walkOverdue(parts: readonly OnwardPart[], state: OnwardState | null, now: number): boolean {
  const part = state ? parts[state.index] : undefined;
  return part?.kind === "walk" && part.seconds !== null && now - state!.since >= (part.seconds * WALK_TIME_FACTOR + WALK_SLACK_S) * 1000;
}

/**
 * Whether a place is on the train or bus after a walk, boarded at another of its stops: past its first stop, not past its
 * last, and away from the walk's own line (which may run back along the bus's street to the stop).
 */
function onNextLeg(walk: OnwardPart, next: OnwardPart | undefined, point: LonLat): boolean {
  if (walk.kind !== "walk" || next?.kind !== "transit") return false;
  return pastBoarding(next.leg, point) && (snap(walk.model, point)?.offM ?? Infinity) > AT_STOP_M;
}

/**
 * The train or bus whose stop to get off a good fix says the rider missed, or got off before: off the ride they are
 * followed on, or, that ride taken as done, away from its stop and from the walk or the train after it (`onNextLeg` too). `past`: beyond
 * the stop, not short of it. After the last part, only that, and only carried past: Ride the rest plans from wherever a rider off it is. A rough
 * fix (Wi-Fi underground) says it only of a stop passed, by more than it may be out. Carried off at a train's or bus's speed
 * (the other line, the other way), the stop passed is the last one the ride followed had them at.
 */
function missedStop(parts: readonly OnwardPart[], state: OnwardState, fix: RideFix, wentBy: boolean): MissedStop | null {
  const part = parts[state.index];
  const outByM = fix.accuracyM > POOR_FIX_M ? fix.accuracyM : 0;
  const leg = part?.kind === "transit" ? part.leg : null;
  const riding = !!leg && state.board?.boardedAt != null;
  // Slowing for its stations, it is the same train.
  const carriedAt = (ms: number) => (fix.speedMs ?? 0) > ms || (!!state.missed?.past && state.missed.index === (part ? state.index : state.index - 1));
  if (leg && outByM === 0 && offLeg(leg, fix.point) && !(riding && beyondLeg(leg, fix.point))) {
    const at = leg.stops[riding ? state.board!.at : 0];
    if (carriedAt(riding || leg.bus || leg.ferry ? PAST_STOP_SPEED_MS : CARRIED_SPEED_MS)) return { index: state.index, name: at.name, past: true };
  }
  const index = riding ? state.index : state.index - 1;
  const ridden = parts[index];
  if (ridden?.kind !== "transit") return null;
  const stop = ridden.leg.stops[ridden.leg.stops.length - 1];
  if (haversineM(fix.point, stop.point) <= MISSED_M + outByM) return null;
  const past = beyondLeg(ridden.leg, fix.point);
  if (!past && (!part || outByM > 0)) return null;
  if (!part && (outByM === 0 || ridden.leg.bus || ridden.leg.ferry) && !wentBy && !carriedAt(PAST_STOP_SPEED_MS)) return null;
  if (leg && (riding ? !offLeg(leg, fix.point, outByM) : onTheNext(leg, fix.point, outByM))) return null;
  if (part?.kind === "walk" && ((snap(part.model, fix.point)?.offM ?? Infinity) <= MISSED_M + outByM || onNextLeg(part, parts[state.index + 1], fix.point))) return null;
  return { index, name: stop.name, past };
}

/**
 * On another line's train by rough fixes alone (Wi-Fi in the stations): one whose whole circle is off the ride's track, where
 * a train could be by then, and a second farther from the track by more than both may be out. A wrong hotspot is not
 * where a train could be, or the next fix is no farther on; any fix back on the ride begins again.
 */
function strayStep(parts: readonly OnwardPart[], state: OnwardState, fix: RideFix): { stray?: Stray; missed: MissedStop | null } {
  const part = parts[state.index];
  if (part?.kind !== "transit" || !part.leg.track || part.leg.bus || part.leg.ferry) return { missed: null };
  const here = { point: fix.point, accuracyM: Math.max(0, fix.accuracyM), at: fix.at };
  const offM = here.accuracyM > POOR_FIX_M ? clearOffM(part.leg, fix.point, here.accuracyM) : null;
  const on = state.stray?.on ?? { point: part.leg.stops[0].point, accuracyM: 0, at: state.since };
  const by = (from: typeof here) => haversineM(from.point, here.point) <= (TRAIN_MS * Math.max(0, here.at - from.at)) / 1000;
  if (offM === null) return { stray: { on: here.accuracyM <= POOR_FIX_M || by(on) ? here : on }, missed: null };
  const off = state.stray?.off;
  // The last stop fixes had them at, not one the clock alone moved them on to: the last the two lines share.
  const board = state.board;
  const at = board?.boardedAt == null ? 0 : (board.guessed?.at ?? board.at);
  if (!off) return { stray: { on, off: { ...here, offM, name: part.leg.stops[at].name, far: !by(on) } }, missed: null };
  const farther = !off.far && offM - off.offM > off.accuracyM + here.accuracyM && by(off);
  return { stray: farther ? { ...state.stray!, told: true } : state.stray, missed: farther ? { index: state.index, name: off.name, past: true } : null };
}

/** The speed from one good fix to another SPEED_OVER_MS or more on, less what the two may be out by; held till the next such. None over a gap longer than STALE_MS: part of it was the train. */
function paceStep(was: OnwardState["pace"], { point, accuracyM, at }: RideFix): OnwardState["pace"] {
  if (accuracyM > POOR_FIX_M || (was && at - was.at < SPEED_OVER_MS)) return was;
  return { point, accuracyM, at, ms: was && at - was.at <= STALE_MS ? (haversineM(was.point, point) - was.accuracyM - accuracyM) / ((at - was.at) / 1000) : 0 };
}

/** Whether a rider waiting for a train or bus after another may be on it already, or by its stop: not carried off to its side. */
function onTheNext(leg: OnBoardLeg, point: LonLat, outByM: number): boolean {
  if (offLeg(leg, point, outByM)) return false;
  return !leg.track || aheadOnLeg(leg, point, outByM) || haversineM(point, leg.stops[0].point) <= MISSED_M + outByM;
}

/** Said once of a stop missed, and on the card while it holds: what the rider can do. Nothing is planned by itself (they may still be on the train). */
export function missedSaid({ name, past }: MissedStop): string {
  return past
    ? t("You may have passed {name}. Get off and go back, or plan again.", { name })
    : t("{name} is still ahead. Plan again.", { name });
}

/**
 * A fix (or, on transit, the clock alone) into what follows the line (`followPart`), and whether the stop to get off
 * was missed: `missed`, said once for each train or bus. `wentBy`: the last bus was seen to go by its stop at speed (lib/offTrain.ts).
 */
export function onwardStep(
  parts: readonly OnwardPart[],
  state: OnwardState,
  now: number,
  fix: RideFix | null,
  level: Verbosity,
  wentBy = false,
): { state: OnwardState; events: RideEvent[]; said: string[]; missed?: string } {
  const jumped = goneOn(parts, state, now, fix, level);
  if (jumped) return jumped;
  // Carried past, the walk from the stop has not begun: its time does not count.
  const from = state.missed && state.walk ? { ...state, since: now } : state;
  // On the wrong train, the timetable of the right one says nothing till they are on it.
  const out = onAnother(parts, state, fix) ? { state, events: [], said: [] } : followPart(parts, from, now, fix, level);
  const again = offAgain(parts, out.state.again ?? state.again ?? [], fix);
  const due = again.filter(({ at }) => at <= now);
  // Not a stop long past (the phone locked meanwhile).
  out.said.push(...due.filter(({ at }) => now - at < STALE_MS).map(({ name }) => t("If still on board, get off at {name}.", { name })));
  const settled = again.length === 0 && (out.state.getOffAt ?? 0) > now;
  const next = { ...out.state, again: again.filter(({ at }) => at > now), ...(settled ? { getOffAt: now } : {}), missedSaid: state.missedSaid, clearSince: out.state.index === state.index ? clearSince(parts, state, now, fix) : null, pace: fix ? paceStep(state.pace, fix) : state.pace };
  if (!fix || fix.accuracyM > ROUGH_FIX_M || next.index !== state.index) return { ...out, state: next };
  // At a later stop at a rider's pace is no stop missed (`goneOn`).
  const { stray, missed: strayed } = strayStep(parts, next, fix);
  const missed = strayed ?? (next.clearSince !== null && laterStop(parts, next, fix) ? null : missedStop(parts, next, { ...fix, speedMs: fix.speedMs ?? next.pace?.ms ?? null }, wentBy));
  // Told of by such fixes, one back on the ride takes it back.
  const back = !!state.stray?.told && !!stray && !stray.off;
  next.stray = stray;
  // A rough fix that says nothing of it takes nothing back, but for one at the stop itself.
  if (!missed && !back && fix.accuracyM > POOR_FIX_M && !(state.missed && atMissed(parts, state.missed, fix))) return { ...out, state: next };
  next.missedSince = missed ? (state.missedSince ?? (strayed ? stray!.off!.at : now)) : null;
  next.missed = missed;
  if (!missed || now - next.missedSince! < MISSED_MS) return { ...out, state: next };
  if (missedNow(next)) return { ...out, state: next };
  next.missedSaid = missed;
  return { ...out, state: next, missed: missedSaid(missed) };
}

/** The stop missed and told of, while it holds: the card's first line till the rider is back at it, or on the next one. */
export function missedNow(state: OnwardState | null): MissedStop | null {
  const { missed = null, missedSaid: said } = state ?? {};
  return missed && said?.index === missed.index && said.name === missed.name ? missed : null;
}

/** Told they are on another train than the one followed, and nothing yet puts them back on it (no fix: nothing does). */
export function onAnother(parts: readonly OnwardPart[], state: OnwardState, fix: RideFix | null): boolean {
  const missed = missedNow(state);
  const part = parts[state.index];
  if (missed?.index !== state.index || part?.kind !== "transit" || missed.name === part.leg.stops[part.leg.stops.length - 1].name) return false;
  return !fix || fix.accuracyM > ROUGH_FIX_M || (!atMissed(parts, missed, fix) && offLeg(part.leg, fix.point, fix.accuracyM > POOR_FIX_M ? fix.accuracyM : 0));
}

/** The stops still to be said once more: none once a fix is not on the way to one, but at it or beyond. */
function offAgain(parts: readonly OnwardPart[], again: { name: string; at: number }[], fix: RideFix | null): { name: string; at: number }[] {
  if (!fix || fix.accuracyM > ROUGH_FIX_M) return again;
  return again.filter(({ name }) =>
    parts.every((part) => {
      const stop = part.kind === "transit" ? part.leg.stops[part.leg.stops.length - 1] : null;
      return part.kind !== "transit" || stop!.name !== name || (haversineM(fix.point, stop!.point) > Math.max(AT_STOP_M, fix.accuracyM) && !beyondLeg(part.leg, fix.point));
    }),
  );
}

function atMissed(parts: readonly OnwardPart[], missed: MissedStop, fix: RideFix): boolean {
  const part = parts[missed.index];
  const stop = part?.kind === "transit" ? part.leg.stops.find((s) => s.name === missed.name) : undefined;
  return !!stop && haversineM(fix.point, stop.point) <= Math.max(AT_STOP_M, fix.accuracyM);
}

/**
 * Since when sure fixes in a row have the rider clear of the train or bus followed (one still to board: MISSED_M from its
 * stop too), or MISSED_M from the walk, and no faster than a rider: off it early, or on their own way.
 */
function clearSince(parts: readonly OnwardPart[], state: OnwardState, now: number, fix: RideFix | null): number | null {
  const was = state.clearSince ?? null;
  if (!fix || fix.accuracyM > OFF_SURE_M) return was;
  const part = parts[state.index];
  if (!part || (fix.speedMs ?? 0) > TRAIN_SPEED_MS) return null;
  const clear =
    part.kind === "walk"
      ? (snap(part.model, fix.point)?.offM ?? Infinity) > MISSED_M
      : (offLeg(part.leg, fix.point) || clearOfTrack(part.leg.track ?? null, fix)) && (state.board?.boardedAt != null || haversineM(fix.point, part.leg.stops[0].point) > MISSED_M);
  return clear ? (was ?? now) : null;
}

/**
 * Clear of what is followed for a while (`clearSince`) and at a later stop of the trip, however they came there (off a stop
 * early, the phone's place frozen on the way): followed on from it, getting off there or waiting for the one that leaves there.
 */
function goneOn(parts: readonly OnwardPart[], state: OnwardState, now: number, fix: RideFix | null, level: Verbosity): ReturnType<typeof followPart> | null {
  if (!fix || state.clearSince == null || now - state.clearSince < OFF_BUS_MS || clearSince(parts, state, now, fix) === null) return null;
  const later = laterStop(parts, state, fix);
  if (!later) return null;
  const { part, index } = later;
  const at = begin(parts, index, now);
  if (later.boards) return { state: at, events: [], said: [boardSaid(part, now)] };
  return followPart(parts, { ...at, board: { ...onBoardStart(now), boardedAt: now, at: part.leg.stops.length - 1 } }, now, null, level);
}

/** The ride of the trip that ends at a later stop a sure fix is at, or that `boards` there. */
function laterStop(parts: readonly OnwardPart[], state: OnwardState, fix: RideFix): { index: number; part: OnwardPart & { kind: "transit" }; boards: boolean } | null {
  if (fix.accuracyM > OFF_SURE_M) return null;
  for (let i = parts.length - 1; i >= state.index; i -= 1) {
    const part = parts[i];
    if (part.kind !== "transit") continue;
    const near = (stop: number) => haversineM(fix.point, part.leg.stops[stop].point) <= AT_STOP_M;
    if (near(part.leg.stops.length - 1)) return { index: i, part, boards: false };
    if (i > state.index && near(0)) return { index: i, part, boards: true };
  }
  return null;
}

/**
 * A fix (or, on transit, the clock alone) into the part followed now. `events`: a walk's turns, said as a ride's;
 * `said`: the transit's next stop and the stop to get off, and the arrival at the end of the last walk.
 */
function followPart(
  parts: readonly OnwardPart[],
  state: OnwardState,
  now: number,
  fix: RideFix | null,
  level: Verbosity,
): { state: OnwardState; events: RideEvent[]; said: string[] } {
  const part = parts[state.index];
  if (!part) return { state, events: [], said: [] };
  const following = parts[state.index + 1];
  const next = following?.kind === "transit" ? boardSaid(following, now) : following?.said;
  const begins = next ? [next] : [];
  if (part.kind === "walk") {
    // Off a train or bus, not before it slows: "Get off here" comes 150 m before the stop, and the walk's line may run beside the track.
    // Its time counts from then too: carried past, it is not over by the clock on a train still going.
    if (parts[state.index - 1]?.kind === "transit" && !state.walk?.goodFix && (fix?.speedMs ?? 0) > TRAIN_SPEED_MS) return { state: { ...state, since: now, getOffAt: now }, events: [], said: [] };
    const last = parts[state.index - 1];
    if (last?.kind === "transit" && last.leg.bus && !state.walk?.goodFix && fix && fix.accuracyM <= POOR_FIX_M) {
      const off = offStep(last.leg, state.off ?? OFF_TRAIN_START, fix, true, false, !following && part.model.lengthM <= BRIEF_M);
      if (!off.off) return { state: { ...state, since: off.slow?.at ?? now, off }, events: [], said: [] };
    }
    // From a train to a bus, not yet seen up on the street: a rough fix may be from the platform, or the next station's. One away
    // from the stop keeps the walk going (its time counts on from there), and none ends it before its planned time.
    const under = last?.kind === "transit" && !last.leg.bus && !last.leg.ferry && following?.kind === "transit" && following.leg.bus && !state.walk?.goodFix;
    if (under && fix && fix.accuracyM > POOR_FIX_M && fix.accuracyM <= ROUGH_FIX_M && haversineM(fix.point, following.leg.stops[0].point) > Math.max(AT_STOP_M, fix.accuracyM)) return { state: { ...state, since: now }, events: [], said: [] };
    const early = under && now - state.since < (part.seconds ?? 0) * 1000;
    // Followed on past the line's own arrival, 20 m short of its end: a crossing there is still to be seen made.
    const out = fix ? walkStep(part.model, { ...(state.walk ?? walkStart()), arrived: false }, fix, level) : { state: state.walk ?? walkStart(), events: [] };
    const end = part.model.coordinates[part.model.coordinates.length - 1];
    const accuracy = fix ? Math.max(0, fix.accuracyM) : Infinity;
    // On good fixes, near its end as the crow flies is not the end while it has turns or crossings to say.
    const good = accuracy <= POOR_FIX_M;
    const turnsLeft = good && nextWalkTurn(part.model, out.state) !== null;
    // Nor over while one is still ahead (the ride test, 2026-12-24: "Board bus D80" on the near curb), but by its time.
    const at = out.state.progressM;
    const leftM = part.model.lengthM - (at ?? 0);
    const ahead = at === null ? null : walkAhead(part.model, at);
    // A turn a few steps from the end, said at a fix before this one, is as good as made; a crossing never is.
    const made = !!ahead && !ahead.crossing && leftM <= WALK_TURN_DONE_M && !!state.walk?.said[ahead.cue.index]?.includes("now");
    const toGo = !!ahead && !made;
    const held = toGo && !!out.state.goodFix && now - out.state.goodFix.at < WALK_ROUGH_MS;
    // Not over while good fixes put the rider somewhere else, by its time or by the point of its line nearest them.
    const lastGood = out.state.goodFix;
    // On the next train or bus from another of its stops is not elsewhere.
    const elsewhere =
      !!lastGood &&
      now - lastGood.at < STALE_MS &&
      haversineM(lastGood.point, end) > (following ? AT_STOP_M : WALK_END_M) &&
      !onNextLeg(part, following, lastGood.point);
    const timedOut = walkOverdue(parts, state, now);
    // On a train's platform up top by another entrance: over by its time.
    const atStation = following?.kind === "transit" && !following.leg.bus && !!lastGood && haversineM(lastGood.point, following.leg.stops[0].point) <= STATION_QUIET_M;
    // Whether this fix says where along the walk they are.
    const placed = good && out.state.progressM !== null && out.state.offM <= offThreshold(accuracy);
    const doneM = turnsLeft ? WALK_TURN_DONE_M : placed ? Math.max(WALK_DONE_M, Math.min(accuracy, WALK_END_M)) : WALK_DONE_M;
    let still = state.still ?? null;
    if (following) still = null;
    else if (fix && accuracy <= AT_STOP_M) {
      if (haversineM(fix.point, end) > WALK_END_M) still = null;
      else if (!still || haversineM(fix.point, still.point) > WALK_STILL_M) still = { point: fix.point, at: now };
    }
    // A walk to a bus that starts within a rough fix's reach of the stop, or one out of a station to a dock or the finish
    // as near: such a fix says nothing before a good one (it may be from the platform).
    const reachM = Math.max(AT_STOP_M, accuracy);
    const near = at === null && haversineM(part.model.coordinates[0], end) <= reachM;
    const outOfStation = !following && last?.kind === "transit" && !last.leg.bus && !last.leg.ferry;
    const toBus = following?.kind === "transit" && following.leg.bus && nextWalkTurn(part.model, { ...out.state, progressM: 0 }) !== null;
    const unplaced = early || (near && (toBus || outOfStation));
    const goneIn = !fix && following?.kind === "transit" && !following.leg.bus && !following.leg.ferry && !!lastGood && now - lastGood.at >= GONE_IN_MS && haversineM(lastGood.point, end) <= GONE_IN_M;
    const done =
      (still !== null && !(unplaced && outOfStation) && !ahead?.crossing && now - still.at >= WALK_STILL_MS) ||
      (timedOut && atStation) ||
      goneIn ||
      (!elsewhere && (timedOut || (!toGo && at !== null && leftM <= doneM))) ||
      (!!fix && !held && !unplaced && !placed && !turnsLeft && accuracy <= AT_STOP_M && haversineM(fix.point, end) <= WALK_END_M) ||
      // At the stop the train leaves from, a rough fix too (a Wi-Fi fix on the platform).
      (!!fix && !held && !unplaced && following?.kind === "transit" && !good && accuracy <= ROUGH_FIX_M && haversineM(fix.point, following.leg.stops[0].point) <= reachM);
    if (!done) return { state: { ...state, walk: out.state, still }, events: out.events, said: [] };
    // By its time alone, nothing says they are there.
    const there = good && !toGo && haversineM(fix!.point, end) <= WALK_END_M;
    const said = state.index === parts.length - 1 && (!timedOut || there) ? [t(ARRIVED_SAID)] : [];
    // No turn of it is said with what comes next, nor after the arrival.
    // Over before a step of it was walked (the next stop is right there): the rider is still getting off.
    const getOff = gettingOff(parts, state, now) ? state.getOff : null;
    return { state: { ...begin(parts, state.index + 1, now), getOff, getOffAt: state.getOffAt }, events: [], said: [...said, ...begins] };
  }
  const out = onBoardStep(part.leg, state.board ?? onBoardStart(now), now, fix);
  if (!out.state.done) return { state: { ...state, board: out.state }, events: [], said: out.said };
  const getOff = out.said.length === 0 ? null : out.state.guessed ? "timetable" : "here";
  // By the timetable, and the clock stood still meanwhile (the phone locked): the wait for the next one began as it got in.
  const inAt = following && out.state.guessed && out.state.boardedAt !== null ? out.state.boardedAt + part.leg.stops[part.leg.stops.length - 1].after_s * 1000 : now;
  const then = begin(parts, state.index + 1, Math.min(now, inAt));
  if (then.board && out.state.guessed && !out.state.live) then.board.unsure = true;
  const stop = part.leg.stops[part.leg.stops.length - 1];
  // Or on the next train: "Get off at" stays first on the card till that one is in too, and is said once more then.
  const laterAt = getOff && out.state.later !== undefined ? out.state.later + stop.after_s * 1000 : now;
  if (then.board && laterAt > now) then.board.by = laterAt;
  return { state: { ...then, getOff, getOffAt: laterAt, again: [...(state.again ?? []), ...(laterAt > now ? [{ name: stop.name, at: laterAt }] : [])] }, events: [], said: [...out.said, ...begins] };
}

/**
 * What the card says first from "Get off here" till the rider is off (it had gone on to the exit or the next train the
 * moment it was said); null once they walk, board the next one, or are carried past. A walk after a train or bus counts
 * its time from when that slows (followPart).
 */
export function gettingOff(parts: readonly OnwardPart[], state: OnwardState | null, now: number): string[] | null {
  const ridden = state ? parts.slice(0, state.index).filter((p) => p.kind === "transit").at(-1) : undefined;
  if (!state?.getOff || ridden?.kind !== "transit") return null;
  if (now - (state.getOffAt ?? state.since) >= GET_OFF_SHOWN_MS || state.missedSince != null || (state.board?.boardedAt != null && !(state.board.guessed && now < (state.getOffAt ?? 0))) || (state.walk?.progressM ?? 0) >= OFF_WALKED_M) return null;
  const { stops, rack } = ridden.leg;
  const { name } = stops[stops.length - 1];
  return [state.getOff === "here" ? t("Get off here: {name}.", { name }) : t("Get off at {name}", { name }), ...(rack ? [takeBikeOffRack()] : [])];
}

/** A walk with no turn left to show, on the card: where it goes, or the finish, and how far. */
export function walkLeft(parts: readonly OnwardPart[], state: OnwardState): string | null {
  const part = parts[state.index];
  if (part?.kind !== "walk") return null;
  const end = part.model.coordinates[part.model.coordinates.length - 1];
  const at = state.walk?.goodFix?.point;
  // Never less than straight there: far off the line, the nearest point on it may be its end.
  const distance = formatDistance(Math.max(part.model.lengthM - (state.walk?.progressM ?? 0), at ? haversineM(at, end) : 0));
  const place = walkTo(parts, state.index);
  return place ? walkToText(place, distance, part.dock) : t("Walk {distance} to the finish.", { distance });
}

/** Where a walk goes, by name; null: the destination. */
function walkTo(parts: readonly OnwardPart[], index: number): string | null {
  const part = parts[index];
  const following = parts[index + 1];
  return (part?.kind === "walk" ? part.to : null) ?? (following?.kind === "transit" ? following.leg.stops[0].name : null);
}

/**
 * Where am I? past the line (Stephen, 2026-11-04: on the train it said "You have arrived at the end of the route"): the
 * train or bus followed now (waiting: its line and the stop to get off; on board: the stops and time left), or the
 * walk's next turn; null once nothing is followed (the line's own answer then stands).
 */
export function onwardWhere(parts: readonly OnwardPart[], state: OnwardState | null, nowMs: number = Date.now()): { shown: string[]; spoken: string } | null {
  const current = state ?? (parts.length > 0 ? onwardStart(parts, nowMs) : null);
  if (!current || !onwardActive(parts, current)) return null;
  const part = parts[current.index];
  if (part.kind === "transit") return onBoardWhere(part.leg, current.board ?? onBoardStart(nowMs), nowMs, arrivalClock);
  const walk = current.walk ?? walkStart();
  const line = walkTurnLine(part.model, walk);
  const next = line ? nextWalkTurn(part.model, walk) : null;
  if (!line || !next) {
    // No turn left: the walk's end, named where it has a name (Stephen, 2026-11-14: Walk + 🚆🚌 "keeps saying you have
    // arrived when I haven't"; a walk to the destination has none, and fell back on the line's "You have arrived").
    const place = walkTo(parts, current.index);
    if (place) {
      return { shown: [walkToText(place, "", part.dock)], spoken: walkToText(place, "", part.dock) };
    }
    const leftM = Math.max(0, part.model.lengthM - (walk.progressM ?? 0));
    return {
      shown: [t("Walk {distance} to the finish.", { distance: formatDistance(leftM) })],
      spoken: t("Walk {distance} to the finish.", { distance: spokenDistance(leftM) }),
    };
  }
  // Said with the distance in one unit, in words ("300 feet"); the turn's own sentence ends it.
  return { shown: [line], spoken: t("In {distance}, {cue}", { distance: spokenDistance(next.metres), cue: inSentence(next.cue, next.cue.text) }) };
}

/**
 * Where am I?, asked or said by itself (back on screen, Resume): past the line, the part followed now (`onwardWhere`),
 * else the line's own answer (`line`, navigate.ts whereAmI), which says "You have arrived" once the line is done
 * (Stephen, 2026-11-14: Walk + 🚆🚌 "keeps saying you have arrived when I haven't": the answer said on coming back to the
 * screen was the line's, the walk to the station's, though the train and the walk after were still to come).
 */
export function rideWhere(
  arrived: boolean,
  parts: readonly OnwardPart[],
  state: OnwardState | null,
  line: () => { shown: string[]; spoken: string },
  nowMs: number = Date.now(),
): { shown: string[]; spoken: string } {
  return (arrived ? onwardWhere(parts, state, nowMs) : null) ?? line();
}

/** Off a train, quiet this long at most while no good fix comes. Our default: time to climb out of a deep station. */
export const STATION_QUIET_MS = 5 * 60_000;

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
  // All of them done with the last a train: up the stairs to the ride after it, or to the dock; a good fix on the way in to its stop is not the street.
  if (!part) {
    const last = parts[index - 1];
    return climbingOut(parts, state, now) && ((line.goodAt ?? 0) <= (state?.since ?? 0) || (last?.kind === "transit" && !last.leg.bus && near(last.leg.stops[last.leg.stops.length - 1].point)));
  }
  if (part.kind === "transit") return true;
  // Out of the station: till the first good fix up top, for at most STATION_QUIET_MS (a walk with poor GPS all the way
  // is told so, as any walk is).
  if (climbingOut(parts, state, now) && !state?.walk?.goodFix) return true;
  const following = parts[index + 1];
  return following?.kind === "transit" && near(following.leg.stops[0]?.point ?? part.model.coordinates[part.model.coordinates.length - 1]);
}
