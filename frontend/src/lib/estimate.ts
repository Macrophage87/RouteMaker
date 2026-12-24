/**
 * Weak GPS during a ride: the next turn said as an estimate, reckoned along the line from the last good fix. On top of
 * the engine (navigate.ts, whose state keeps what it said), in a file of its own so only Ride mode loads it.
 */
import { spokenDistance } from "./format.ts";
import { t } from "./i18n.ts";
import {
  GPS_WEAK_MS,
  PASSED_M,
  cueSpoken,
  cueWords,
  inSentence,
  jogShortWords,
  phasesFor,
  type Cue,
  type Phase,
  type RideEvent,
  type RideModel,
  type RideState,
  type Verbosity,
} from "./navigate.ts";

/**
 * Weak GPS on the line (Stephen 2026-11-13, "All three, no new switches"): for this long after the last good fix the
 * ride is carried on along the line at its last speed, and the turns that fall inside it are still said, as estimates
 * ("In about 500 feet, ...", "About here: ..."). Tree cover on trails and downtown blocks are where a turn matters and
 * where the voice went quiet. After it, as before: "GPS is weak: turn cues paused." and then the list of turns. Our
 * default, unmeasured. Nothing here ever goes off route or re-plans on a guess (rough-fix rule).
 */
export const ESTIMATE_MS = 30_000;
/** No good fix for at least this long before anything is reckoned: the gap between two ordinary fixes is not weak GPS. */
export const ESTIMATE_AFTER_MS = 5_000;
/**
 * Slower than this at the last fix (rolling up to a light): nothing is carried on. About 4.5 mph: a rider braking for a
 * light sends a last fix well under it, so a stopped rider is never reckoned on toward a turn (the review of #1236).
 */
export const ESTIMATE_MIN_SPEED_MS = 2;

/** What RideMode knows that the ride state does not: whether the GPS is sending poor fixes, and the last fix's speed. */
export interface EstimateGround {
  /** Poor fixes have come since the last good one (the GPS is weak, not just quiet: a stopped rider sends none). */
  poorSeen: boolean;
  /** The last fix's own speed, m/s, where the GPS gave one; else the ride's smoothed speed is used. */
  lastSpeedMs: number | null;
  /** Nothing else holds the ride (the walk to a dock, choosing a dock, the start question). */
  free: boolean;
}

/** The speed reckoned with: the slower of the last fix's own and the smoothed one, so braking is never overshot. */
function estimateSpeed(state: Pick<RideState, "speedMs">, ground: EstimateGround): number {
  return ground.lastSpeedMs === null ? state.speedMs : Math.min(state.speedMs, ground.lastSpeedMs);
}

/** Whether a turn comes next on the line before a stop or the end: only then is anything reckoned. */
function turnNext(model: RideModel, progressM: number): boolean {
  for (const cue of model.cues) {
    if (cue.atM <= progressM - PASSED_M) continue;
    if (cue.kind === "stop" || cue.kind === "end") return false;
    if (cue.kind === "turn") return true;
  }
  return false;
}

function estimates(model: RideModel, state: Pick<RideState, "progressM" | "off" | "arrived" | "alongside" | "speedMs">, ground: EstimateGround): boolean {
  return (
    ground.poorSeen &&
    ground.free &&
    state.progressM !== null &&
    !state.off &&
    !state.arrived &&
    !state.alongside &&
    estimateSpeed(state, ground) >= ESTIMATE_MIN_SPEED_MS &&
    turnNext(model, state.progressM)
  );
}

/**
 * The weak-GPS note's delay: after the estimates where one can be said in the window (the next turn's first warning is
 * within reach at the reckoned speed), else GPS_WEAK_MS as before, so a turn far ahead never buys silence.
 */
export function weakNoteAfterMs(
  model: RideModel,
  state: Pick<RideState, "progressM" | "off" | "arrived" | "alongside" | "speedMs">,
  ground: EstimateGround,
  level: Verbosity = "full",
): number {
  if (state.progressM === null || !estimates(model, state, ground)) return GPS_WEAK_MS;
  const progressM = state.progressM;
  const cue = model.cues.find((c) => c.atM > progressM - PASSED_M && c.kind === "turn");
  if (!cue) return GPS_WEAK_MS;
  const phases = phasesFor(level, cue, state.speedMs, model.onFoot);
  if (!phases.length) return GPS_WEAK_MS;
  const firstWarnM = Math.max(...phases.map((p) => p.withinM));
  const reachM = (estimateSpeed(state, ground) * ESTIMATE_MS) / 1000;
  return cue.atM - progressM - firstWarnM <= reachM ? Math.max(GPS_WEAK_MS, ESTIMATE_MS) : GPS_WEAK_MS;
}

/** An estimated turn's words: the same sentence, said as "about". */
export function estimatedSpoken(cue: Cue, phase: Phase, distanceM: number, first: boolean): string {
  if (phase === "now") return t("About here: {cue}", { cue: cueSpoken(cue, "now", 0) });
  const text = phase === "prepare" && !first && cue.then?.length && cue.movement ? jogShortWords(cue) : cueWords(cue, true);
  return t("In about {distance}, {cue}", { distance: spokenDistance(distanceM), cue: inSentence(cue, text) });
}

/**
 * Weak GPS (poor fixes coming), `gapMs` after the last good fix: the ride carried on along the line, and the next
 * turn's cue said as an estimate where its phase is reached. Turns only (a stop, the end and road notes wait for a real
 * fix), one sentence a call. What it says is kept apart (`estSaid`): a good fix counts its warnings as said, but never
 * its "now", so a reckoning that ran ahead still gets the real "now" at the turn, and nothing is dropped as passed on a
 * guess. Progress, off route and the re-plan are left alone: a good fix decides those.
 */
export function estimateStep(model: RideModel, state: RideState, gapMs: number, level: Verbosity, ground: EstimateGround): { state: RideState; events: RideEvent[] } {
  if (gapMs < ESTIMATE_AFTER_MS || gapMs > ESTIMATE_MS || state.progressM === null || !estimates(model, state, ground)) {
    // Nothing reckoned (past the window, stopped, off route): no reckoned place lingers for the lock-screen card.
    if (state.estM === undefined) return { state, events: [] };
    const { estM: _gone, ...rest } = state;
    return { state: rest, events: [] };
  }
  const speed = estimateSpeed(state, ground);
  const estM = Math.min(model.lengthM, state.progressM + (speed * gapMs) / 1000);
  const estSaid: Record<number, Phase[]> = { ...state.estSaid };
  const events: RideEvent[] = [];
  for (const cue of model.cues) {
    if (cue.atM <= state.progressM - PASSED_M) continue;
    if (cue.kind !== "turn") {
      // Anything else up to the turn waits for a real fix; past a stop or the end nothing is reckoned.
      if (cue.kind === "stop" || cue.kind === "end") break;
      continue;
    }
    // A jog's later turn has its "now" alone, once reckoned past the turn before it, as on good fixes (navigate.ts step).
    if (cue.joined && estM < model.cues.filter((c) => c.kind === "turn" && c.index < cue.index).pop()!.atM) break;
    const phases = phasesFor(level, cue, state.speedMs, model.onFoot);
    const done = [...(state.said[cue.index] ?? []), ...(estSaid[cue.index] ?? [])];
    if (phases.every((p) => done.includes(p.phase))) continue;
    const distance = cue.atM - estM;
    // Reckoned past it: on to the next turn, with nothing marked (a real fix decides whether it was passed).
    if (distance < -PASSED_M) continue;
    const reached = phases.filter((p) => distance <= p.withinM);
    if (!reached.length) break;
    const phase = reached[reached.length - 1];
    if (!done.includes(phase.phase)) {
      const first = done.length === 0;
      events.push({ kind: "cue", spoken: estimatedSpoken(cue, phase.phase, Math.max(0, distance), first), urgent: phase.phase === "now", ...(cue.joined ? { after: true } : {}), cue, phase: phase.phase });
    }
    estSaid[cue.index] = phases.slice(0, phases.indexOf(phase) + 1).map((p) => p.phase);
    break;
  }
  return { state: { ...state, estSaid, estM }, events };
}
