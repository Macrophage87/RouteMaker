/**
 * When Ride mode plans again, and what it does with re-routes that turn the rider round: the pacing of re-plans, the
 * U-turns in a row, a route that sets off back the way they came, and the via point it may leave
 * out. Loaded with Ride mode alone, not with the page.
 */
import { haversineM, type LonLat } from "./geo.ts";
import { t } from "./i18n.ts";
import { END_PART_WAY_M, LOOP_SHAPE_MIN_M, OFF_MAX_M, REPLAN_AHEAD, REPLAN_FOUND, REPLAN_NO_AHEAD, REPLAN_OFFLINE, REPLAN_REJOIN, REPLAN_REJOIN_AHEAD, REPLAN_UTURN, UTURN_SAID, bearingDeg, bearingGap, pointAt, replanPoints, secondsAt, secondsBetween, snap, type Cue, type RideModel, type RideState } from "./navigate.ts";

/** The pacing of automatic re-plans: one in flight, 30 s apart, 2 min after two failures in a row. */
export const REPLAN_GAP_MS = 30_000;
export const REPLAN_BACKOFF_MS = 120_000;

/**
 * After a new route, no automatic re-plan again until the rider has moved this far (about 165 ft) from where it was
 * asked from, or has been on its line (review RIDE-6): a new line that cannot start near a rider standing still (a car
 * park, a plaza) left them "off" again at once, and it was planned again every REPLAN_GAP_MS with an urgent "Off the
 * planned route" each time. The rider's own asks are not held.
 */
export const REPLAN_MOVED_M = 50;

/** Whether an automatic re-plan from `here` waits (REPLAN_MOVED_M): `from` is where the last new route was asked from, null once ridden on. */
export function replanHeld(from: LonLat | null, here: LonLat): boolean {
  return from !== null && haversineM(from, here) < REPLAN_MOVED_M;
}

export class ReplanGate {
  private inFlight = false;
  private lastAt: number | null = null;
  private failures = 0;

  /** Whether a re-plan may start at `now`. */
  ready(now: number): boolean {
    const gap = this.failures >= 2 ? REPLAN_BACKOFF_MS : REPLAN_GAP_MS;
    return !this.inFlight && (this.lastAt === null || now - this.lastAt >= gap);
  }

  /** Whether a re-plan may start at `now`; if so it is now in flight. */
  begin(now: number): boolean {
    if (!this.ready(now)) return false;
    this.inFlight = true;
    this.lastAt = now;
    return true;
  }

  /** The re-plan answered: `ok` resets the backoff. */
  finish(ok: boolean): void {
    this.inFlight = false;
    this.failures = ok ? 0 : this.failures + 1;
  }

  /** The `online` event: the next try need not wait out the gap. */
  online(): void {
    this.lift();
  }

  /**
   * The next try need not wait out the gap (nor the backoff's); one in flight still holds it. For a one-off re-route an
   * event calls for (a stop just reached out of order), and the `online` event.
   */
  lift(): void {
    if (!this.inFlight) this.lastAt = null;
  }

  get busy(): boolean {
    return this.inFlight;
  }
}

/**
 * Re-routes in a row that may ask for a U-turn before the next one keeps the rider's way (the owner, 2026-10-20:
 * "give two reroutes and on the third time assume that the user wants to stay on that path").
 */
export const UTURNS_BEFORE_AHEAD = 2;
/** How often a held U-turn route is checked, silently, for a way ahead (the owner: "check periodically... silently"). */
export const UTURN_RECHECK_MS = 60_000;
/** How far along a U-turn route the rider is once they have turned round as asked: the count of U-turns starts again. */
export const UTURN_TAKEN_M = 50;

/** Whether the next re-route keeps the rider's way, after `uturns` U-turn re-routes in a row they rode on past. */
export function keepsAhead(uturns: number): boolean {
  return uturns >= UTURNS_BEFORE_AHEAD;
}

/**
 * A ride's U-turn re-routes, as RideMode keeps them (moved here out of RideMode.tsx so the sequence is tested, the
 * v0.10.1 end review): how many in a row asked for a U-turn the rider rode on past, whether a U-turn route is held
 * after "No route found ahead", and when the held route was last checked for a way ahead.
 */
export interface UTurnState {
  inARow: number;
  held: boolean;
  checkedAt: number;
}

export const UTURN_START: UTurnState = { inARow: 0, held: false, checkedAt: 0 };

/** What happened: a re-route's route taken, the rider along the line, off route, or moved to the other line. */
export type UTurnEvent =
  /**
   * A re-route's route taken (a held route's silent check only when it found a way ahead). `note` is what it would
   * say without the U-turns (REPLAN_FOUND, REPLAN_REJOIN or REPLAN_REJOIN_AHEAD); `stopped`, made without a heading because the rider
   * had none (not Road closed, which turns round on purpose). `atSignal`: it sets off ahead and turns round at a
   * signal on a busy road (the answer's `turns_at_m`): counted as a U-turn, said by the route's own cue there.
   */
  | { kind: "rerouted"; turned: boolean; atSignal?: boolean; aheadOnly: boolean; stopped: boolean; note: string; now: number }
  /**
   * A fix placed on the ride's route; `onUTurnRoute`, that route is one that asked for a U-turn; `turnsAtM`, the
   * route's `turns_at_m`, so riding toward that signal is not yet turning round.
   */
  | { kind: "along"; onUTurnRoute: boolean; off: boolean; progressM: number | null; turnsAtM?: number | null }
  /** Off route, with an automatic re-plan allowed (not kept, not fixed, the gate free, a good fix). */
  | { kind: "off-route"; now: number }
  /** The rider took the other line (lib/roadClosed.ts onOtherLine). */
  | { kind: "other-line" };

export interface UTurnStep {
  state: UTurnState;
  /** For "rerouted": the note to show and say. */
  note?: string;
  /** For "off-route": re-plan out loud, check the held route silently, or nothing. */
  replan?: "ask" | "check" | null;
}

/** Whether a re-route made with `headingDeg` sets off ahead whatever turning round saves (keepsAhead). */
export function uturnAheadOnly(state: UTurnState, headingDeg: number | null): boolean {
  return headingDeg !== null && keepsAhead(state.inARow);
}

/**
 * The U-turn re-routes' next state. Each U-turn re-route counts one; a re-route that keeps ahead starts the count
 * again, and one made while stopped (no heading) leaves it as it is, so a rider who pauses between U-turns they ride
 * past is not asked again and again (the v0.10.1 end review). The third, ahead only, that still turns round says
 * REPLAN_NO_AHEAD once and is held: off route, no re-plan out loud, only a silent check each UTURN_RECHECK_MS. A way
 * back (REPLAN_REJOIN, REPLAN_REJOIN_AHEAD) is never held. Any re-route taken (Re-plan from here's too), UTURN_TAKEN_M along a U-turn
 * route, or the other line lets go of a hold.
 */
export function uturnStep(state: UTurnState, event: UTurnEvent): UTurnStep {
  switch (event.kind) {
    case "rerouted": {
      const inARow = event.turned || event.atSignal ? state.inARow + 1 : event.stopped ? state.inARow : 0;
      let note = event.note;
      if (event.turned && note === REPLAN_FOUND) note = REPLAN_UTURN;
      if (!event.turned && event.aheadOnly && note === REPLAN_FOUND) note = REPLAN_AHEAD;
      const held = event.turned && event.aheadOnly && note !== REPLAN_REJOIN && note !== REPLAN_REJOIN_AHEAD && note !== REPLAN_OFFLINE;
      return { state: { inARow, held, checkedAt: event.now }, note: held ? REPLAN_NO_AHEAD : note };
    }
    case "along":
      // UTURN_TAKEN_M along the route: the rider follows it, so the count starts again (on any route, so a count a
      // re-route made while stopped left is not carried down the next one); along the U-turn route the hold goes too.
      if (event.off || (event.progressM ?? 0) < (event.turnsAtM ?? 0) + UTURN_TAKEN_M || (state.inARow === 0 && !state.held)) return { state };
      return { state: { ...state, inARow: 0, held: event.onUTurnRoute ? false : state.held } };
    case "off-route":
      if (!state.held) return { state, replan: "ask" };
      if (event.now - state.checkedAt >= UTURN_RECHECK_MS) return { state: { ...state, checkedAt: event.now }, replan: "check" };
      return { state, replan: null };
    case "other-line":
      return { state: { ...state, held: false } };
  }
}
/** A start this far off the rider's heading is a U-turn (the API's routing.UTURN_MIN_DEG). */
export const UTURN_MIN_DEG = 120;
/** How far along the line its setting-off direction is read: past the snap to the road (routing.UTURN_READ_M). */
export const UTURN_READ_M = 25;

/** Whether a route's line sets off back against the rider's heading (degrees), as the API judges a re-route's U-turn. */
export function setsOffBack(coordinates: readonly LonLat[], headingDeg: number | null): boolean {
  if (headingDeg === null || !Number.isFinite(headingDeg) || coordinates.length < 2) return false;
  let along = 0;
  let to = coordinates[0];
  for (let i = 1; i < coordinates.length && along < UTURN_READ_M; i += 1) {
    along += haversineM(coordinates[i - 1], coordinates[i]);
    to = coordinates[i];
  }
  if (along < 1) return false;
  return bearingGap(bearingDeg(coordinates[0], to), headingDeg) >= UTURN_MIN_DEG;
}

/** The model with "Make a U-turn." as its first cue, at the start of the line: the card shows it and Ride says it at once. */
export function withUTurn(model: RideModel): RideModel {
  const uturn: Cue = { index: 0, kind: "turn", atM: 0, text: t(UTURN_SAID), movement: "uturn", street: null, severity: null, tier: null, stop: null };
  return { ...model, cues: [uturn, ...model.cues.map((cue) => ({ ...cue, index: cue.index + 1 }))] };
}

/** How far along the line a rider off it may have got, for each metre they now are from their last place on it, as the crow flies. */
export const REPLAN_REACH_FACTOR = 1.5;

/**
 * Where a re-route counts from on the planned line: the rider's place on it now (the point of the line nearest `here`,
 * from `progressM` on and no further than they could have ridden beside it, REPLAN_REACH_FACTOR), else `progressM`,
 * the last place they were on it. After Keep going and a long ride beside the line, the via points they rode past are
 * behind this place (replanKept's `viasFromM`), and the planned time to the next one is counted from here
 * (viaSkipWorth), not from where they left the line.
 */
export function replanFromM(model: Pick<RideModel, "coordinates" | "along">, progressM: number, here: LonLat): number {
  if (model.coordinates.length < 2) return progressM;
  const reach = REPLAN_REACH_FACTOR * haversineM(pointAt(model, progressM), here) + OFF_MAX_M;
  const found = snap(model, here, progressM, progressM + reach, undefined, progressM);
  return found ? Math.max(progressM, found.alongM) : progressM;
}

/**
 * A re-route leaves out the next via point when its new route takes more than this (5 min) longer to reach it than the
 * planned route would have from the rider's place (Stephen, 2026-10-27: "Vias can be skipped a little more, for instance
 * if a road is closed, you shouldn't expect a 20 minute detour just to get to the other side. Those are guides. Stops
 * are where you want to end up."). Only the next one ("Sometimes people plan very indirect routes for fun, so it
 * shouldn't skip all of the vias"), never a stop.
 */
export const VIA_SKIP_EXTRA_S = 300;

/**
 * An automatic re-route (the rider left the line) leaves out a via point the rider placed only where keeping it costs
 * more than this, about the "20 minute detour" Stephen named (2026-10-27); a small wrong turn never drops one (2026-11-27:
 * "it drops via points that intentionally lengthen the route when a small reroute"). Our default, unmeasured.
 */
export const VIA_SKIP_AUTO_EXTRA_S = 900;

/**
 * How much longer the new route may take to reach the next via point before a re-route leaves it out (viaSkipWorth),
 * or null where it never does: VIA_SKIP_EXTRA_S on a re-route the rider asked for (Road closed, Re-route) and for a
 * loop's own shape point, which the rider never placed; VIA_SKIP_AUTO_EXTRA_S on an automatic one. Never for a detour,
 * a held U-turn's check, a restart, or a Calmer or Flatter press (its route is slower by choice).
 */
export function viaSkipLimitS(how: { asked: boolean; detour: boolean; check: boolean; restart: boolean; eased: boolean; shape: boolean }): number | null {
  if (how.detour || how.check || how.restart || how.eased) return null;
  return how.asked || how.shape ? VIA_SKIP_EXTRA_S : VIA_SKIP_AUTO_EXTRA_S;
}

/**
 * The via point a re-route may leave out (VIA_SKIP_EXTRA_S): the first of `kept` (replanKept's answer) where it is a
 * via point, the next point the rider heads for, with its place on the planned line; null where that is a stop or the
 * end. A via point behind a stop is not this one: the stop comes first.
 */
export function skippableVia(model: Pick<RideModel, "passes">, kept: readonly number[]): { point: number; atM: number } | null {
  if (kept.length < 2) return null;
  return model.passes?.find((p) => p.point === kept[0]) ?? null;
}

/**
 * Whether the new route's way to the via point is long enough to leave it out: from its start to the via point
 * (`freshPoint`, its place in the new plan's points) it takes more than VIA_SKIP_EXTRA_S longer than the planned route
 * from `progressM` to the same point at `viaAtM`, each by its own time along its line (secondsAt: the API's time marks,
 * hills and junction waits in place, else the route's own pace). False where either time is unknown.
 */
export function viaSkipWorth(planned: RideModel, progressM: number, viaAtM: number, fresh: RideModel, freshPoint: number, limitS = VIA_SKIP_EXTRA_S): boolean {
  const before = secondsBetween(planned, progressM, viaAtM);
  const pass = fresh.passes?.find((p) => p.point === freshPoint);
  const after = pass ? secondsAt(fresh, pass.atM) : null;
  return before !== null && after !== null && after - before > limitS;
}

// ---- What a re-route and End ride send ----

/**
 * Points closer than this (metres) to the planned line's place for a via point are sent as they are (`viaOnLine`):
 * on the line already, so nothing changes. Our default, unmeasured.
 */
export const VIA_ON_LINE_M = 1;

/**
 * The plan's points for a re-route (by the same index), each via point where the planned line passes it (`passes`) rather than where it was put:
 * the API matches a via point to the way it sits on alone (routing.VIA_RADIUS_M, 0 m), so a via put on a parkway beside
 * its side path held every re-route on the parkway, while the planned route (made when a via matched the cheapest way
 * near it, or from a saved line) rode the path (Stephen, 2026-11-17: a re-route on Piney Branch "refused to have me go
 * on the trail"). The planned line is the way the rider chose through the point, so a re-route keeps it. A stop, the
 * end, and a point the line does not place are sent as they are; the marks (via, drawn leg) are kept (`moved`).
 */
export function viaOnLine(
  model: Pick<RideModel, "coordinates" | "along" | "passes">,
  points: readonly LonLat[],
  marks: { isVia: (p: LonLat) => boolean; moved: (from: LonLat, to: LonLat) => LonLat },
): LonLat[] {
  return points.map((point, i) => {
    const pass = marks.isVia(point) ? model.passes?.find((p) => p.point === i) : undefined;
    if (!pass || model.coordinates.length < 2) return point;
    const on = pointAt(model, pass.atM);
    return haversineM(on, point) < VIA_ON_LINE_M ? point : marks.moved(point, [on[0], on[1]]);
  });
}

/**
 * Whether a loop's re-route is sent through a shape point (`loopShapePoint`): only the end left ahead, not for a detour or
 * a restart, and not where the end ends a leg drawn by hand (lib/pointKinds.ts: a leg is drawn by its end's mark). Put
 * before such an end, the shape point made the drawn leg run from it, so half the rest of the loop was sent as one
 * straight line across whatever lay between (the hunt, round 2, R2-8); the drawn leg is then ridden as drawn.
 */
export function shapesHome(ride: { loopRide: boolean; detour: boolean; restart: boolean; keptPoints: number; endDrawn: boolean }): boolean {
  return ride.loopRide && !ride.detour && !ride.restart && ride.keptPoints === 1 && !ride.endDrawn;
}

/**
 * Where a loop's re-route is sent through to keep it a loop (the hunt, 2026-11-08, V1): the point halfway along the
 * planned line between `fromM` (the rider's place on it) and its end, the start. A loop's re-plan is planned from the
 * rider to the start, which the API does not see as a loop (its first point is not its last), so neither the loop's
 * search nor its check on the way out runs, and the router's best way home is usually the way out: the rest of the
 * loop became an out-and-back. Sent as a via point (it shapes the route, no stop), and only where nothing else is left
 * ahead but the end and the way home is LOOP_SHAPE_MIN_M or more. Null otherwise.
 */
export function loopShapePoint(model: Pick<RideModel, "coordinates" | "along" | "lengthM">, fromM: number): { atM: number; point: LonLat } | null {
  const rest = model.lengthM - fromM;
  if (!(rest >= LOOP_SHAPE_MIN_M)) return null;
  const atM = fromM + rest / 2;
  return { atM, point: pointAt(model, atM) };
}

/** The last good fix is where the rider is at End ride for this long (a minute); older, the plan keeps its start. */
export const END_FIX_MAX_AGE_MS = 60_000;
/** Less left than this (about a quarter mile), or than END_LEFT_MIN_SHARE of the route: the plan as it was (a loop never shrinks to a stub). */
export const END_LEFT_MIN_M = 400;
export const END_LEFT_MIN_SHARE = 0.1;

/**
 * The plan End ride leaves (the owner, 2026-10-16: "If you went part way it changes your start location"):
 * part way along, from the last good fix through the stops not yet passed to the end (`replanPoints`; a
 * loop's finish stays its start); "no-fix" part way with no recent good fix, so the plan keeps its start
 * and the rider is told; null at or near the start, with little left (END_LEFT_MIN_M, END_LEFT_MIN_SHARE),
 * or after arrival: the plan as it was.
 */
export function planAfterEnd(
  model: RideModel,
  state: Pick<RideState, "progressM" | "goodFix" | "arrived">,
  points: readonly LonLat[],
  loop: boolean,
  now: number,
): { points: LonLat[] } | "no-fix" | null {
  const progress = state.progressM;
  if (state.arrived || progress === null || progress < END_PART_WAY_M) return null;
  const left = model.lengthM - progress;
  if (left < END_LEFT_MIN_M || left < END_LEFT_MIN_SHARE * model.lengthM) return null;
  const fix = state.goodFix;
  if (!fix || now - fix.at > END_FIX_MAX_AGE_MS) return "no-fix";
  return { points: replanPoints(model, progress, fix.point, points, loop) };
}
