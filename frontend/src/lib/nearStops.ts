/**
 * When a ride takes a stop or a via point as reached without the route's own way to it: come near and left, or stayed
 * at out of order. Loaded with Ride mode alone, not with the page.
 */
import { haversineM, type LonLat } from "./geo.ts";
import { VIA_MARKS } from "./pointKinds.ts";
import { WINDOW_BEHIND_M, nextStop, replanKept, snap, type Cue, type RideFix, type RideModel } from "./navigate.ts";

/**
 * A stop or via point the rider came this close to (about 165 ft) and then rode away from, off the planned line, is
 * taken as reached, so a re-route never sends the rider back for it (Stephen, 2026-11-17: "If you pass within 200m of a
 * stop and then leave it, it's assumed that you've reached the stop", then "We could try 50m from that point"). His
 * choice. A big place (Union Station: "We're not expecting people to go to the exact entrance") would count from its
 * footprint's edge, which a plan's points do not carry yet.
 */
export const NEAR_STOP_M = 50;

/**
 * A via point is an anchor, not a place to reach (Stephen, 2026-11-27: "they are anchor points, but aren't mandatory"):
 * once the rider has come this close to the next one (about a quarter mile), a re-route takes it as reached, so it never
 * sends them round the block or back along the trail to touch its exact spot. Our default, unmeasured. Stops keep
 * NEAR_STOP_M: they are where the rider means to be.
 */
export const NEAR_VIA_M = 400;

/** How close the rider must come to the plan's `point` for a re-route to take it as reached: a via point's or a stop's. */
function nearM(point: LonLat, isVia: (p: LonLat) => boolean): number {
  return isVia(point) ? NEAR_VIA_M : NEAR_STOP_M;
}

/**
 * The next stop or via point the rider has not reached (replanKept's first, never the end) that a sure fix came within
 * NEAR_STOP_M (a via point: NEAR_VIA_M) of: one per place in the plan's points. Only the next one, so a stop the route reaches on a later pass (a
 * cafe for the way home, passed on the way out) is never counted. On the line (`off` false) the line's own way to it
 * must be that short too: a cafe across a creek that the route reaches later by a bridge is not passed by riding the
 * near bank. Off the line the rider's own way got them there, so a stop's straight distance counts; a via point's
 * line distance still does. Answers whether it took a new one.
 */
export function nearStopsStep(
  near: WeakSet<LonLat>,
  model: RideModel,
  progressM: number,
  points: readonly LonLat[],
  loop: boolean,
  here: LonLat,
  off: boolean,
  isVia: (p: LonLat) => boolean = VIA_MARKS.isVia,
  done?: WeakSet<LonLat>,
): boolean {
  // A stop the rider marked done (`done`; RideMode markDone, Stephen 2026-12-13) still ahead on the line is passed over,
  // so the one after it is the next at once, not only once the rider's place on the line is past it.
  const kept = replanKept(model, progressM, points, loop).slice(0, -1);
  const at = kept.findIndex((i) => !done?.has(points[i]));
  if (at < 0) return false;
  const next = points[kept[at]];
  if (!next || near.has(next)) return false;
  const within = nearM(next, isVia);
  if (haversineM(next, here) > within) return false;
  // On the line, the line's own way to it must be that short too. Off it, a stop counts by the straight distance (the
  // rider's own way got them there); a via point still by the line's, so a loop planned to lengthen the ride is not cut
  // short by a rider who strays near its far end.
  if (!off || isVia(next)) {
    const lineM = stopLineM(model, kept[at]);
    if (lineM !== null && lineM - progressM > within) return false;
  }
  near.add(next);
  return true;
}

/** The line's place for the plan's point `i` (a via point's pass, else its stop cue); null where the line does not place it. */
function stopLineM(model: RideModel, i: number): number | null {
  const pass = model.passes?.find((p) => p.point === i);
  if (pass) return pass.atM;
  const cue = model.cues.find((c) => c.kind === "stop" && (c.point ?? c.stop) === i);
  return cue ? cue.atM : null;
}

/**
 * Whether a re-route from `here` takes `point` as reached. A stop: the rider came within NEAR_STOP_M of it
 * (`nearStopsStep`) and is past NEAR_STOP_M from it now, so it is left. A via point: the rider came within NEAR_VIA_M
 * of it, wherever they are now, since it has done its work of bringing the route this way.
 */
export function leftNearStop(near: WeakSet<LonLat>, point: LonLat, here: LonLat, isVia: (p: LonLat) => boolean = VIA_MARKS.isVia): boolean {
  if (!near.has(point)) return false;
  return isVia(point) || haversineM(point, here) > NEAR_STOP_M;
}

/**
 * Riding a list of stops out of order (the owner): a rider who reaches a later stop first is not sent back to the one
 * jumped by every re-route. Only the next stop counts by passing it (`nearStopsStep`); a later stop counts once
 * the rider stays there: sure fixes within NEAR_STOP_M of it for this long, none of them faster than LINGER_MAX_SPEED_MS.
 * Riding past one keeps the rule above, so a cafe planned for the way home is not counted on the way out. Our default,
 * unmeasured.
 *
 * Only off the planned line (Stephen: "Make sure this doesn't remove stops that you'd ride through, like the start of
 * intervals"): a rider on the line who rests (an interval's rest, a red light) by a stop the route reaches later (an
 * out-and-back, a loop, a place the line passes twice) is following the plan, and only the next stop counts for them.
 */
export const LINGER_MS = 30_000;
/** A fix faster than this (about 7 mph) is riding on, not stopped at the place: the lingering starts again. Our default, unmeasured. */
export const LINGER_MAX_SPEED_MS = 3;

/**
 * Off the line too, a stop within NEAR_STOP_M of the line from WINDOW_BEHIND_M behind the rider's last place on it to
 * this far ahead is one the route rides through next: it is left to the next-stop rule, never counted out of order.
 * Our default, unmeasured.
 */
export const LINGER_AHEAD_M = 500;

/** Where the rider has been lingering: the plan's stop they are by, and since when. */
export interface Linger {
  point: LonLat;
  since: number;
}

/**
 * One sure fix's step of lingering (LINGER_MS): the stop not yet reached (never a via point or the end) within
 * NEAR_STOP_M of `fix`, nearest first, and how long the rider has stayed by it. `reached` is that stop once stayed by
 * long enough, and `jumped` whether a stop before it in the plan is still not reached (`near` holds those reached), so a
 * re-route may put the rest in a new order. A stop jumped is not dropped: it stays to be ridden to. A linger begins
 * only off the line (`off`), never by a stop on the stretch of line just ahead (LINGER_AHEAD_M); one begun goes on
 * while the rider stays by its stop, slow, through a re-route made meanwhile.
 */
export function lingerStep(
  linger: Linger | null,
  near: WeakSet<LonLat>,
  model: RideModel,
  progressM: number,
  points: readonly LonLat[],
  loop: boolean,
  fix: Pick<RideFix, "point" | "speedMs" | "at">,
  off: boolean,
  isVia: (p: LonLat) => boolean = VIA_MARKS.isVia,
): { linger: Linger | null; reached: LonLat | null; jumped: boolean } {
  const none = { linger: null, reached: null, jumped: false };
  const stops = replanKept(model, progressM, points, loop)
    .slice(0, -1)
    .map((i) => points[i])
    .filter((p) => p && !isVia(p));
  const moving = fix.speedMs !== null && fix.speedMs > LINGER_MAX_SPEED_MS;
  // A linger begun off the line goes on while the rider stays by its stop, through a re-route made meanwhile (its new
  // line starts where they stand); a new one begins only off the line.
  const carried = linger && !moving && stops.includes(linger.point) && !near.has(linger.point) && haversineM(linger.point, fix.point) <= NEAR_STOP_M ? linger : null;
  let kept: Linger;
  if (carried) kept = carried;
  else {
    if (!off) return none;
    // By the line just ahead (or just behind): the route rides through it next, so it waits for the next-stop rule.
    const aheadM = Math.min(model.lengthM, progressM + LINGER_AHEAD_M);
    const onStretch = (p: LonLat) => (snap(model, p, Math.max(0, progressM - WINDOW_BEHIND_M), aheadM)?.offM ?? Infinity) <= NEAR_STOP_M;
    let by: LonLat | null = null;
    let best = NEAR_STOP_M;
    for (const p of stops) {
      if (near.has(p)) continue;
      const d = haversineM(p, fix.point);
      if (d <= best && !onStretch(p)) {
        best = d;
        by = p;
      }
    }
    if (!by) return none;
    kept = { point: by, since: fix.at };
  }
  if (fix.at - kept.since < LINGER_MS) return { linger: kept, reached: null, jumped: false };
  const by = kept.point;
  const before = stops.slice(0, stops.indexOf(by));
  return { linger: null, reached: by, jumped: before.some((p) => !near.has(p)) };
}

/** The leg in focus moves on in steps this long, so the map is drawn again every so often, not at every fix. */
export const LEG_FOCUS_STEP_M = 25;

/**
 * The leg ridden now on a ride with stops (lib/legFocus.ts; Stephen: "Ideally we should focus mainly on the next point
 * and put the other routes as lower alpha"): from the rider's place on the line (in LEG_FOCUS_STEP_M steps) to the next
 * stop not `reached`. Null with no stop ahead, so a ride to one place, and the last leg to the end, are drawn as before.
 */
export function legFocusOf(model: RideModel, progressM: number, reached?: (cue: Cue) => boolean): { fromM: number; toM: number } | null {
  const stop = nextStop(model, progressM, reached);
  if (!stop) return null;
  return { fromM: Math.floor(Math.max(0, progressM) / LEG_FOCUS_STEP_M) * LEG_FOCUS_STEP_M, toM: stop.atM };
}
