/**
 * Turn-by-turn on foot (Stephen, 2026-11-02: "turn by turn directions for walking"). A walk the API routed on foot
 * carries its turns (core/walk_turns.py: the movement, the street, the point), and Ride follows the walk as it follows
 * a ride: the same cue words in the rider's language (navigate.ts turnWords, cueSpoken), the same distances, the same
 * voice. The walk is a line of its own (a RideModel with only its turns), stepped with navigate.ts `step` but never
 * re-planned and never "off route": a walker cuts corners and crosses where they like, and the cues pick up again
 * where they rejoin the line. One going well away from it is told once which way it is (`footStep`). Its end is the trip's own (the dock, the station, the destination), said by the trip.
 *
 * The walks: the walk to the first dock or station before the line (rideTrip.ts approach), and the walks after it
 * (rideTrip.ts onward: from a dock to the destination or a station, and from the stop where the transit ends).
 */
import type { WalkTurn } from "./api.ts";
import type { LonLat } from "./geo.ts";
import { formatDistance, spokenDistance } from "./format.ts";
import { t } from "./i18n.ts";
import {
  compassWord,
  CROSS_UNNAMED,
  crossingWords,
  crossWords,
  inSentence,
  lineAlong,
  nearPoints,
  offThreshold,
  pointAt,
  POOR_FIX_M,
  saysNothing,
  startState,
  step,
  turnWords,
  WALK_NOW_M,
  wayBack,
  wayWords,
  withoutFullStop,
  type Cue,
  type RideEvent,
  type RideFix,
  type RideModel,
  type RideState,
  type Verbosity,
} from "./navigate.ts";

/** A walk as the plan gives it: its line, its turns (none from an older API) and where it goes, by name. */
export interface WalkPath {
  coordinates: LonLat[];
  turns: readonly WalkTurn[];
  to: string | null;
}

/** A turn further than this from the walk's line is not on it (an older API's straight line): not said. */
const ON_LINE_M = 25;
/** Passes of the line this much farther from a turn than the nearest are the same spot: a corner passed twice, not a leg beside it. */
const SAME_SPOT_M = 2;
/** The line's bend is read over this far either side of a turn. */
const BEND_SPAN_M = 10;
/**
 * On a walk out of a station after a train (`fromStation`), a turn this near its start is not said (Stephen,
 * 2026-11-08: leaving the station, "In 0 ft (0 m), left."): the router's first bend off the entrance, which the exit's
 * own words cover. Our default.
 */
export const START_TURN_M = 15;

/** A turn and a crossing this near each other are one cue ("Right, then cross M Street at the signal."). Our default, unmeasured. */
export const WITH_CROSSING_M = 10;

/** A turn and a crossing told as one: `then`, the second's words; `untilM`, its place, which the cue stays up to. */
interface WalkCue extends Cue {
  walkThen?: { words: string; untilM: number; crossing: boolean };
}

/** "Right." and "Cross M Street at the signal." as one; a crossing with a warning after it keeps its sentences whole. */
function withThen(first: string, then: string): string {
  const lead = withoutFullStop(first);
  if (/[.!?。።।۔] ?\S/.test(lead)) return `${first} ${then}`;
  return lead + t(", then {turn}", { turn: then.charAt(0).toLowerCase() + then.slice(1) });
}

/** The first of the walk's turns and crossings not yet passed at `atM`, and whether a crossing is still to be made in it. */
export function walkAhead(model: Pick<RideModel, "cues">, atM: number): { cue: Cue; crossing: boolean } | null {
  const cue = model.cues.find((c: WalkCue) => c.kind === "turn" && (c.walkThen?.untilM ?? c.atM) > atM) as WalkCue | undefined;
  return cue ? { cue, crossing: cue.walkThen?.crossing || (!cue.movement && cue.atM > atM) } : null;
}

/** The line's bend at `m`, degrees: right is plus. */
function bendAt(line: Pick<RideModel, "coordinates" | "along">, m: number): number {
  const [a, b, c] = [pointAt(line, m - BEND_SPAN_M), pointAt(line, m), pointAt(line, m + BEND_SPAN_M)];
  const kx = Math.cos((b[1] * Math.PI) / 180);
  const before = Math.atan2((b[0] - a[0]) * kx, b[1] - a[1]);
  const after = Math.atan2((c[0] - b[0]) * kx, c[1] - b[1]);
  return ((((after - before) * 180) / Math.PI + 540) % 360) - 180;
}

/**
 * Where each turn is along the walk, null for one off it. A walk may double back a few feet beside itself (round to a
 * ramp, a stair's two flights), so a turn is on the leg its own point lies on, never the first leg near it (Lincoln
 * Memorial, 2026-12-24: "Left" said 38 ft in for a left on the way back). A spot passed twice: the first pass on from the turn
 * before it (the API lists them in order) that bends the turn's way, else the first on from it.
 */
function turnsAlong(line: Pick<RideModel, "coordinates" | "along">, turns: readonly WalkTurn[]): (number | null)[] {
  let fromM = 0;
  return turns.map((turn) => {
    const { found, best } = nearPoints(line, turn.point, -Infinity, Infinity);
    if (!found.length || best > ON_LINE_M) return null;
    const spots = found.filter((s) => s.offM <= best + SAME_SPOT_M).map((s) => s.alongM);
    const on = spots.filter((m) => m >= fromM);
    const side = turn.movement.endsWith("left") ? -1 : turn.movement.endsWith("right") ? 1 : 0;
    const atM = on.find((m) => side !== 0 && bendAt(line, m) * side > 0) ?? on[0] ?? spots[0];
    fromM = Math.max(fromM, atM);
    return atM;
  });
}

/**
 * The walk as a line to follow: its turns as cues, in order along it, and its end (`endText`: its words where the
 * walk is the ride screen's own line, Walk's). Null for a walk with no line.
 */
export function walkModel(path: WalkPath, endText = "", fromStation = false): RideModel | null {
  const coordinates = path.coordinates;
  if (coordinates.length < 2) return null;
  const along = lineAlong(coordinates);
  const lengthM = along[along.length - 1];
  const cues: Cue[] = [];
  const placed = turnsAlong({ coordinates, along }, path.turns);
  for (const [i, turn] of path.turns.entries()) {
    const atM = placed[i];
    if (atM === null || atM <= 0 || (fromStation && atM < START_TURN_M) || atM >= lengthM) continue;
    const crossing = turn.movement === "cross";
    cues.push({
      index: cues.length,
      kind: "turn",
      atM,
      text: walkTurnWords(turn),
      // A crossing is drawn as straight on (no turn's arrow) and said in its own words.
      movement: crossing ? null : (turn.movement as Exclude<WalkTurn["movement"], "cross">),
      street: turn.street,
      severity: null,
      tier: null,
      stop: null,
    });
  }
  cues.sort((a, b) => a.atM - b.atM);
  for (let i = 0; i + 1 < cues.length; i += 1) {
    const [first, second] = [cues[i] as WalkCue, cues[i + 1]];
    if (!first.movement === !second.movement || second.atM - first.atM > WITH_CROSSING_M) continue;
    first.walkThen = { words: second.text, untilM: second.atM, crossing: !second.movement };
    first.text = withThen(first.text, second.text);
    cues.splice(i + 1, 1);
  }
  cues.forEach((cue, index) => (cue.index = index));
  cues.push({ index: cues.length, kind: "end", atM: lengthM, text: endText, movement: null, street: null, severity: null, tier: null, stop: null });
  return { coordinates, along, lengthM, cues, stretches: [], paceMs: null, onFoot: true };
}

/** The turns a walk's step lists (the trip's steps, "3 turns"): each in the rider's language. */
export function walkTurnTexts(turns: readonly WalkTurn[] | null | undefined): string[] {
  return (turns ?? []).map(walkTurnWords);
}

/** A walk's turn, or crossing (`walkCrossingWords`), in the rider's language. */
export function walkTurnWords(turn: WalkTurn): string {
  return turn.movement === "cross" ? walkCrossingWords(turn) : turnWords(turn.movement, turn.street);
}

/**
 * A crossing on foot (Stephen, 2026-11-02: "Make sure to note crosswalks and perfer signalled crossings";
 * core/walk_pricing.py): "Cross Pratt Street at the signal.", "Cross at the crosswalk.", a busy road crossed with no
 * signal as a ride's busy crossing is said ("Busy crossing at Pratt Street, no signal."), and a slip lane's warning
 * after it.
 */
export function walkCrossingWords(turn: Pick<WalkTurn, "street" | "control" | "busy" | "slip">): string {
  const named = turn.street && !saysNothing(turn.street) ? turn.street : null;
  const road = named ? wayWords(named) : null;
  let words: string;
  if (turn.control === "signal") words = road ? t("Cross {road} at the signal.", { road }) : t("Cross at the signal.");
  else if (turn.control === "crosswalk") {
    words = road ? t("Cross {road} at the crosswalk.", { road }) : t("Cross at the crosswalk.");
    if (turn.busy) words = `${words} ${t("Busy road, no signal.")}`;
  } else if (turn.busy) words = crossingWords(named, "none");
  else words = crossWords(named ?? CROSS_UNNAMED);
  return turn.slip ? `${words} ${t("Slip lane: watch for turning cars.")}` : words;
}

export function walkStart(): RideState {
  return startState();
}

/** The way to set off is read over this much of the line, or to its first turn. Our default, unmeasured. */
const HEAD_M = 30;
/** Off the line and farther by STRAY_M than at the nearest, STRAY_MS ago or more: the walker is going the wrong way. Our defaults, unmeasured. */
const STRAY_M = 30;
const STRAY_MS = 60_000;

/**
 * One fix along a line followed on foot (a walk's, or Walk's and Run's own): its cues as a ride's are said (navigate.ts
 * step, at the rider's own pace), never off route, alongside or a re-plan. Besides them, once on the line which way it
 * sets off, and once to a walker going away from it which way it is.
 */
export function footStep(model: RideModel, before: RideState, fix: RideFix, level: Verbosity): { state: RideState; events: RideEvent[] } {
  const out = step(model, before, fix, level, false);
  // At the turn itself, its crossing with it.
  const events = out.events
    .filter((e) => e.kind === "cue")
    .map((e) => {
      const then = (e.cue as WalkCue | undefined)?.walkThen;
      return then && e.phase === "now" && e.cue?.movement ? { ...e, spoken: withThen(e.spoken, then.words) } : e;
    });
  // Off the line, a walker is never told so: the state stays on the line's last place, so the cues take up again.
  const state: RideState = out.state.off ? { ...out.state, off: false, offSince: null, offCount: 0 } : { ...out.state };
  const at = state.progressM;
  if (level === "quiet" || at === null || state.arrived || fix.accuracyM > POOR_FIX_M) return { state, events };
  const way = (spoken: string) => events.unshift({ kind: "way", spoken, urgent: false });
  const near = state.strayed;
  if (state.offM <= offThreshold(fix.accuracyM)) {
    state.strayed = undefined;
    const ahead = Math.min(HEAD_M, (model.cues.find((c) => c.atM > at)?.atM ?? at) - at);
    // A turn within a few steps says the way itself.
    if (!state.headed && ahead >= WALK_NOW_M) way(t("Head {direction}.", { direction: compassWord(pointAt(model, at), pointAt(model, at + ahead)) }));
    state.headed = true;
  } else if (!near?.said) {
    const back = wayBack(model, state);
    if (!back) return { state, events };
    const { metres, direction } = back;
    if (!near || metres <= near.metres) state.strayed = { metres, at: fix.at };
    else if (metres >= near.metres + STRAY_M && fix.at >= near.at + STRAY_MS) {
      state.strayed = { ...near, said: true };
      way(t("The planned route is {distance} to the {direction}.", { distance: spokenDistance(metres), direction }));
    }
  }
  return { state, events };
}

/** One fix into the walk (`footStep`), without its end, which the trip says in its own words. */
export function walkStep(model: RideModel, state: RideState, fix: RideFix, level: Verbosity): { state: RideState; events: RideEvent[] } {
  const out = footStep(model, state, fix, level);
  return { state: out.state, events: out.events.filter((e) => e.kind === "way" || e.cue?.kind === "turn") };
}

/** The walk's next turn, and how far: for the ride screen's line under the walk. Null before a fix, or past the last. */
export function nextWalkTurn(model: RideModel, state: RideState): { cue: Cue; metres: number } | null {
  if (state.progressM === null) return null;
  const at = state.progressM;
  const cue = model.cues.find((c) => c.kind === "turn" && ((c as WalkCue).walkThen?.untilM ?? c.atM) > at - 5);
  return cue ? { cue, metres: Math.max(0, cue.atM - at) } : null;
}

/** The ride screen's line for the walk's next turn: "In 250 ft (76 m), Left onto F St NE." */
export function walkTurnLine(model: RideModel | null, state: RideState | null): string | null {
  if (!model || !state) return null;
  const next = nextWalkTurn(model, state);
  if (!next) return null;
  return t("In {distance}, {cue}", { distance: formatDistance(next.metres), cue: inSentence(next.cue, next.cue.text) });
}
