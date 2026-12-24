/**
 * After the line (Stephen, 2026-11-02: turn by turn on foot and stop by stop on transit): what a Bikeshare or transit
 * trip goes on with once its riding leg ends, followed on the ride screen in order. A walk (from the dock to the
 * destination or a station, from the stop where the transit ends) has its turns said as a ride's are
 * (lib/walkCues.ts); a train or bus has its stops followed and the stop to get off said (lib/onBoard.ts). A riding
 * leg after the transit is Ride the rest's, as before, so the list stops there.
 */
import type { TransitStep } from "./api.ts";
import { haversineM, type LonLat } from "./geo.ts";
import { t } from "./i18n.ts";
import { ARRIVED_SAID, inSentence, offThreshold, POOR_FIX_M, snap, type RideEvent, type RideFix, type RideModel, type RideState, type Verbosity } from "./navigate.ts";
import { beyondLeg, offLeg, onBoardLeg, onBoardStart, onBoardStep, onBoardWhere, AT_STOP_M, ROUGH_FIX_M, STALE_MS, type OnBoardLeg, type OnBoardState } from "./onBoard.ts";
import { askOf, type NextVehicleAsk } from "./nextVehicle.ts";
import { drawOf } from "./transit.ts";
import { nextWalkTurn, walkModel, walkStart, walkStep, walkTurnLine, type WalkPath } from "./walkCues.ts";
import { formatDistance, spokenDistance } from "./format.ts";
import { arrivalClock } from "./arrival.ts";

/**
 * A walk, with its planned seconds (null: unknown), or a train or bus. `said`: the plan's words for it, said once as it
 * begins (a change of train, a walk to a named place, and each part before the line); absent where the line's end or the walk's start says them.
 * `step`: the train or bus's place in the plan's steps (its departure's, `transit.departure.step`); `ask`: where its next one is.
 */
export type OnwardPart =
  | { kind: "walk"; model: RideModel; to: string | null; seconds: number | null; said?: string }
  | { kind: "transit"; leg: OnBoardLeg; said?: string; step?: number; ask?: NextVehicleAsk | null };

/** A walk is over with this much of it left, along it: up to WALK_END_M where the fix is rougher than this (indoors). */
export const WALK_DONE_M = 25;
/**
 * ...or this near its end as the crow flies, for a walker off its line (a door set back) or on a fix too rough to place
 * them on it: on the line, a turn or more can be left within it (the ride test, 2026-12-24: "You have arrived" 45 m early).
 */
export const WALK_END_M = 40;
/** Or, by a turn or crossing, this near its end along it: never with a crossing ahead, or a turn not yet said. Our default, unmeasured. */
export const WALK_TURN_DONE_M = 10;
/** With a turn or crossing ahead, a rough fix ends no walk this soon after a good one. Our default, unmeasured. */
export const WALK_ROUGH_MS = 15_000;
/** Off a train or bus, a good fix farther than this from its stop and from the way on is not where the plan has the rider. Our default, unmeasured. */
export const MISSED_M = 400;
/** And for this long, before it is said. Our default, unmeasured. */
export const MISSED_MS = 15_000;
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

/** A walk as a part to follow; null for one with no line. */
export function walkPart(path: WalkPath, seconds: number | null = null, fromStation = false): OnwardPart | null {
  const model = walkModel(path, "", fromStation);
  return model ? { kind: "walk", model, to: path.to, seconds } : null;
}

/**
 * A transit plan's steps after its line, as parts to follow, up to its next riding leg (Ride the rest's). With `until`
 * (the line's place), the steps before the line instead, a ride too short to be the line left out. `words`: a step's sentence.
 */
export function onwardOf(steps: readonly TransitStep[], after: number, words: (step: TransitStep) => string = (step) => step.text, until?: number): OnwardPart[] {
  const parts: OnwardPart[] = [];
  for (let i = after + 1; i < (until ?? steps.length); i += 1) {
    const step = steps[i];
    const draw = drawOf(step);
    if (draw === "ride") {
      if (until !== undefined) continue;
      break;
    }
    if (step.mode === "walk" || step.mode === "take") {
      // Out of a station after a train: its exit is said in place of the first bend (lib/stationExit.ts).
      const before = parts[parts.length - 1];
      const part = walkPart({ coordinates: step.coordinates, turns: step.turns ?? [], to: step.to }, step.seconds, before?.kind === "transit" && !before.leg.bus);
      // After the line, its first walk is said as the line ends; a later one is, where it goes somewhere with a name.
      if (part) parts.push(until === undefined && !(parts.length > 0 && step.to) ? part : { ...part, said: words(step) });
      // A walk to a dock: the share bike's ride after it is Ride the rest's.
      if (step.mode === "take") break;
    } else if (draw === "transit") {
      // The trip's end from the stop to get off: every step after it, its wait too (as the plan's total adds them).
      const onBoard = onBoardLeg(step, steps.slice(i + 1).reduce((sum, later) => sum + later.seconds + later.wait_s, 0));
      // Followed from the station's door, so the way in is time before the train too.
      const into = steps[i - 1]?.mode === "enter" ? steps[i - 1].seconds : 0;
      const leg = onBoard && { ...onBoard, waitS: onBoard.waitS + into };
      // The first one after the line is said as the line ends (rideTrip.ts `finish`).
      const saidAlready = until === undefined && !parts.some((part) => part.kind === "transit");
      if (leg) parts.push({ kind: "transit", leg, step: i, ask: askOf(step), ...(saidAlready ? {} : { said: words(step) }) });
    }
  }
  return parts;
}

export interface OnwardState {
  /** The part followed now, by its place; past the last, all done. */
  index: number;
  /** When it began. */
  since: number;
  walk: RideState | null;
  board: OnBoardState | null;
  /** Since when good fixes have the rider away from where the plan does (`missedStop`), and the train or bus whose stop it was said of, by its place. */
  missedSince?: number | null;
  missedSaid?: number;
  /** Kept to resume (lib/rideResume.ts): these are the parts before the line, not those after it. */
  before?: true;
  /** Where and since when they have stood near the last walk's end (WALK_STILL_MS); not kept over a restart. */
  still?: { point: LonLat; at: number } | null;
}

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
 * The train or bus whose stop to get off a good fix says the rider missed, or got off before: off the ride they are
 * followed on, or, that ride taken as done, away from its stop and from the walk or the train after it. `past`: beyond
 * the stop, not short of it. After the last part nothing is: Ride the rest plans from wherever the rider is.
 */
function missedStop(parts: readonly OnwardPart[], state: OnwardState, fix: RideFix): { index: number; name: string; past: boolean } | null {
  const part = parts[state.index];
  if (!part) return null;
  const riding = part.kind === "transit" && state.board?.boardedAt != null;
  const index = riding ? state.index : state.index - 1;
  const ridden = parts[index];
  if (ridden?.kind !== "transit") return null;
  const stop = ridden.leg.stops[ridden.leg.stops.length - 1];
  if (haversineM(fix.point, stop.point) <= MISSED_M) return null;
  if (part.kind === "transit" ? !offLeg(part.leg, fix.point) : (snap(part.model, fix.point)?.offM ?? Infinity) <= MISSED_M) return null;
  return { index, name: stop.name, past: beyondLeg(ridden.leg, fix.point) };
}

/** Said once of a stop missed: what the rider can do. Nothing is planned by itself (they may still be on the train). */
function missedSaid(name: string, past: boolean): string {
  return past
    ? t("{name} seems to be past. Get off and go back, or end this trip and plan again.", { name })
    : t("You are not at {name} yet. Go on to it, or end this trip and plan again.", { name });
}

/**
 * A fix (or, on transit, the clock alone) into what follows the line (`followPart`), and whether the stop to get off
 * was missed: `missed`, said once for each train or bus.
 */
export function onwardStep(
  parts: readonly OnwardPart[],
  state: OnwardState,
  now: number,
  fix: RideFix | null,
  level: Verbosity,
): { state: OnwardState; events: RideEvent[]; said: string[]; missed?: string } {
  const out = followPart(parts, state, now, fix, level);
  const next = { ...out.state, missedSaid: state.missedSaid };
  if (!fix || fix.accuracyM > POOR_FIX_M || next.index !== state.index) return { ...out, state: next };
  const missed = missedStop(parts, next, fix);
  next.missedSince = missed ? (state.missedSince ?? now) : null;
  if (!missed || next.missedSaid === missed.index || now - next.missedSince! < MISSED_MS) return { ...out, state: next };
  next.missedSaid = missed.index;
  return { ...out, state: next, missed: missedSaid(missed.name, missed.past) };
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
  const next = parts[state.index + 1]?.said;
  const begins = next ? [next] : [];
  if (part.kind === "walk") {
    // Followed on past the line's own arrival, 20 m short of its end: a crossing there is still to be seen made.
    const out = fix ? walkStep(part.model, { ...(state.walk ?? walkStart()), arrived: false }, fix, level) : { state: state.walk ?? walkStart(), events: [] };
    const following = parts[state.index + 1];
    const end = part.model.coordinates[part.model.coordinates.length - 1];
    const accuracy = fix ? Math.max(0, fix.accuracyM) : Infinity;
    // On good fixes, near its end as the crow flies is not the end while it has turns or crossings to say.
    const good = accuracy <= POOR_FIX_M;
    const turnsLeft = good && nextWalkTurn(part.model, out.state) !== null;
    // Nor over while one is still ahead (the ride test, 2026-12-24: "Board bus D80" on the near curb), but by its time.
    const at = out.state.progressM;
    const leftM = part.model.lengthM - (at ?? 0);
    const ahead = at === null ? undefined : part.model.cues.find((c) => c.kind === "turn" && c.atM > at);
    // A turn a few steps from the end, said at a fix before this one, is as good as made; a crossing never is.
    const made = !!ahead?.movement && leftM <= WALK_TURN_DONE_M && !!state.walk?.said[ahead.index]?.includes("now");
    const toGo = !!ahead && !made;
    const held = toGo && !!out.state.goodFix && now - out.state.goodFix.at < WALK_ROUGH_MS;
    // Not over while good fixes put the rider somewhere else, by its time or by the point of its line nearest them.
    const lastGood = out.state.goodFix;
    const elsewhere = !!lastGood && now - lastGood.at < STALE_MS && haversineM(lastGood.point, end) > AT_STOP_M;
    const timedOut = walkOverdue(parts, state, now);
    // Whether this fix says where along the walk they are.
    const placed = good && out.state.progressM !== null && out.state.offM <= offThreshold(accuracy);
    const doneM = turnsLeft ? WALK_TURN_DONE_M : placed ? Math.max(WALK_DONE_M, Math.min(accuracy, WALK_END_M)) : WALK_DONE_M;
    let still = state.still ?? null;
    if (following) still = null;
    else if (fix && accuracy <= AT_STOP_M) {
      if (haversineM(fix.point, end) > WALK_END_M) still = null;
      else if (!still || haversineM(fix.point, still.point) > WALK_STILL_M) still = { point: fix.point, at: now };
    }
    // A walk to a bus that starts within a rough fix's reach of the stop: such a fix says nothing before a good one.
    const reachM = Math.max(AT_STOP_M, accuracy);
    const unplaced = at === null && following?.kind === "transit" && following.leg.bus && nextWalkTurn(part.model, { ...out.state, progressM: 0 }) !== null && haversineM(part.model.coordinates[0], end) <= reachM;
    const done =
      (still !== null && !(ahead && !ahead.movement) && now - still.at >= WALK_STILL_MS) ||
      (!elsewhere && (timedOut || (!toGo && at !== null && leftM <= doneM))) ||
      (!!fix && !held && !unplaced && !placed && !turnsLeft && accuracy <= AT_STOP_M && haversineM(fix.point, end) <= WALK_END_M) ||
      // At the stop the train leaves from, a rough fix too (a Wi-Fi fix on the platform).
      (!!fix && !held && !unplaced && following?.kind === "transit" && !good && accuracy <= ROUGH_FIX_M && haversineM(fix.point, following.leg.stops[0].point) <= reachM);
    if (!done) return { state: { ...state, walk: out.state, still }, events: out.events, said: [] };
    const said = state.index === parts.length - 1 && !timedOut ? [t(ARRIVED_SAID)] : [];
    // No turn of it is said with what comes next, nor after the arrival.
    return { state: begin(parts, state.index + 1, now), events: [], said: [...said, ...begins] };
  }
  const out = onBoardStep(part.leg, state.board ?? onBoardStart(now), now, fix);
  if (!out.state.done) return { state: { ...state, board: out.state }, events: [], said: out.said };
  return { state: begin(parts, state.index + 1, now), events: [], said: [...out.said, ...begins] };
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
  return place ? t("Walk to {place}{distance}.", { place, distance: `, ${distance}` }) : t("Walk {distance} to the finish.", { distance });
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
      const to = t("Walk to {place}{distance}.", { place, distance: "" });
      return { shown: [to], spoken: to };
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

/** A last good fix this near a station the trip boards at counts as going down into it. Our default. */
export const STATION_QUIET_M = 250;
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
  if (!part) return !!line.before && climbingOut(parts, state, now) && (line.goodAt ?? 0) <= (state?.since ?? 0);
  if (part.kind === "transit") return true;
  // Out of the station: till the first good fix up top, for at most STATION_QUIET_MS (a walk with poor GPS all the way
  // is told so, as any walk is).
  if (climbingOut(parts, state, now) && !state?.walk?.goodFix) return true;
  const following = parts[index + 1];
  return following?.kind === "transit" && near(following.leg.stops[0]?.point ?? part.model.coordinates[part.model.coordinates.length - 1]);
}
