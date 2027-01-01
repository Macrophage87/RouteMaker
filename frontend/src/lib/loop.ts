/**
 * Make it a loop (OWNER-DECISIONS 266): out to the destination and back to the start
 * by a different way. A ride that ends where it starts is one without asking.
 * With the toggle on, the first point is the start and the finish and every later
 * point is a stop (OWNER-DECISIONS 374): no second point is stacked on the start.
 */
import type { RouteResponse } from "./api.ts";
import type { Dials } from "./dials.ts";
import { runs, twoPointsOnly, type PresetId } from "./presets.ts";
import { RUN_TARGET_MAX_M, fitTarget } from "./dials.ts";
import { formatDistance } from "./format.ts";
import { haversineM, type LonLat } from "./geo.ts";
import { t, tEs } from "./i18n.ts";

/** A ride ends where it starts within this (metres): `core.routing.LOOP_SAME_M`, held equal by tests/test_plan_constants.py. */
export const LOOP_SAME_M = 50;

/** Whether the points start and end in the same place, with a place between. */
export function isRoundTrip(points: readonly LonLat[]): boolean {
  return points.length >= 3 && haversineM(points[0], points[points.length - 1]) <= LOOP_SAME_M;
}

/**
 * Whether Reverse keeps the start (OWNER-DECISIONS 374): in a loop the rider
 * chose, the start is also the finish, so Reverse rides the stops the other
 * way around from the same start. A ride that already ends on its start
 * (isRoundTrip) is reversed whole: its two ends are one place.
 */
export function reverseKeepsStart(points: readonly LonLat[], loop: boolean): boolean {
  return loop && !isRoundTrip(points);
}

/** The points after Reverse: the stops the other way around in a loop, otherwise the whole list. */
export function reversedPoints(points: readonly LonLat[], loop: boolean): LonLat[] {
  if (points.length < 2) return [...points];
  if (reverseKeepsStart(points, loop)) return [points[0], ...points.slice(1).reverse()];
  return [...points].reverse();
}

/** Whether Reverse changes anything: a loop of a start and one stop is the same either way around. */
export function canReverse(points: readonly LonLat[], loop: boolean): boolean {
  return points.length >= (reverseKeepsStart(points, loop) ? 3 : 2);
}

export interface LoopView {
  label: string;
  /** On, whether chosen or because the ride ends where it starts. */
  checked: boolean;
  /** Implied by the points: it cannot be turned off short of moving a point. */
  implied: boolean;
  hint: string;
}

export const LOOP_LABEL = "Make it a loop";

/** The first point of a loop the rider chose, where the ride starts and finishes (OWNER-DECISIONS 374). */
export const LOOP_START_NAME = "Start and finish";

/**
 * Whether points are named and placed as a loop's: the rider turned "Make it a
 * loop" on (OWNER-DECISIONS 374), so the first point is the start and finish and
 * every later one a stop. Mass Ride has no loop. An implied loop (a ride that ends
 * on its start without the toggle) keeps the usual names.
 */
export function loopStops(preset: PresetId, loop: boolean | undefined): boolean {
  return preset !== "mass-ride" && !twoPointsOnly(preset) && loop === true;
}

/**
 * What to do first when the loop is checked before any point is placed (OWNER-DECISIONS 389). It is the
 * toggle's visible hint then, and what is said once when the box is checked (pointText.ts).
 */
export const LOOP_FIRST_HINT = t("Place the starting point, then a stop or two along the way.");

/** The toggle's hint: what it does now, in the state the points are in. */
function loopHint(loop: boolean | undefined, implied: boolean, count: number, outAndBack: boolean): string {
  // Out and back (2026-11-13): the same way back, on purpose.
  if (outAndBack && (implied || loop === true)) {
    return count === 0 ? LOOP_FIRST_HINT : t("Starts and finishes at your first point. The way back does not avoid the way out, so to one stop it comes back the same way.");
  }
  if (implied) {
    return t("This ride ends where it starts, so it is planned as a loop: the way back avoids the roads the way out used, where there is another way.");
  }
  if (loop === true) {
    return count === 0
      ? LOOP_FIRST_HINT
      : t("Starts and finishes at your first point. Each point you add after it is a stop on the way around, and the way back avoids the roads the way out used where there is another way.");
  }
  if (count < 2) return t("Loop or Out and back finishes back at the start. Each point you add is then a stop.");
  return t("Loop plans the way to your end point, then a different way back to the start. Out and back comes back the same way.");
}

/**
 * The toggle, or null where it does not apply (Mass Ride). It shows with no points placed too
 * (OWNER-DECISIONS 389); with a start alone it can be chosen, and the next click is then a stop
 * (OWNER-DECISIONS 374).
 */
export function loopView(preset: PresetId, loop: boolean | undefined, points: readonly LonLat[], outAndBack = false): LoopView | null {
  if (preset === "mass-ride" || twoPointsOnly(preset)) return null;
  const implied = isRoundTrip(points);
  return { label: LOOP_LABEL, checked: implied || loop === true, implied, hint: loopHint(loop, implied, points.length, outAndBack) };
}

/**
 * The dials an empty plan in Plan starts with (Stephen 2026-10-20: "For plan we should do loop as default"): Make it a
 * loop on where the ride type has it, so the clicks after the start are stops and the ride comes back; setting an
 * end turns it off (roadInfo.ts placeAtSpot). The same object when nothing changes.
 */
export function planStartDials(preset: PresetId, dials: Dials): Dials {
  if (preset === "mass-ride" || twoPointsOnly(preset) || dials.loop === true) return dials;
  return withLoop(dials, true);
}

/** Said when a destination picked from search ends a loop (the owner, 2026-10-22, App pickPlace). */
export const LOOP_ENDED_BY_SEARCH = t("Destination set. Loop off: the ride ends there.");

/** The dials with the loop on, or off (taken off the object, and Out and back with it). */
export function withLoop(dials: Dials, on: boolean): Dials {
  const next: Dials = { ...dials };
  if (on) next.loop = true;
  else {
    delete next.loop;
    delete next.outAndBack;
  }
  return next;
}

/**
 * How the ride ends (Stephen 2026-11-13, his pick: the Loop control as a three-way choice): One way to the end
 * point, a Loop back to the start by a different way, or Out and back, the same way back.
 */
export type LoopWay = "one-way" | "loop" | "out-and-back";

export const LOOP_WAYS: readonly { way: LoopWay; label: string }[] = [
  { way: "one-way", label: t("One way") },
  { way: "loop", label: t("Loop") },
  { way: "out-and-back", label: t("Out and back") },
];

/** The ways a ride type offers: not Out and back on Run, whose loops are made by its own planner (core/run_plan.py). */
export function loopWays(preset: PresetId): readonly { way: LoopWay; label: string }[] {
  return runs(preset) ? LOOP_WAYS.filter((w) => w.way !== "out-and-back") : LOOP_WAYS;
}

/** The way the ride ends now: a loop chosen or implied by its points, and whether it comes back the same way. */
export function loopWay(dials: Pick<Dials, "loop" | "outAndBack">, implied: boolean): LoopWay {
  if (!implied && dials.loop !== true) return "one-way";
  return dials.outAndBack === true ? "out-and-back" : "loop";
}

/**
 * The dials for a way chosen. A ride already ending where it starts (`implied`) keeps its points' names: only Out and
 * back is set or taken off, and One way is no choice for it (it changes nothing).
 */
export function withLoopWay(dials: Dials, way: LoopWay, implied: boolean): Dials {
  if (way === "one-way") return implied ? dials : withLoop(dials, false);
  const next: Dials = implied ? { ...dials } : withLoop(dials, true);
  if (way === "out-and-back") next.outAndBack = true;
  else delete next.outAndBack;
  return next;
}

/**
 * A loop's way back as the route's note line shows it, where the whole sentence runs past a phone's line (the audit's
 * P14: "…so this loop retu…"); null where loopNote's own words are shown. The whole sentence stays for screen readers
 * and Info.
 */
export function loopNoteShort(route: Pick<RouteResponse, "loop">): string | null {
  const loop = route.loop;
  if (!loop || loop.same_way) return null;
  if (loop.fallback === "out_and_back") return t("Loop returns the same way: no other fit.");
  // Fewer words, wrapped rather than cut off (the owner, 2026-12-15); the whole sentence stays in Details.
  if (loop.fallback) return tEs("Usual way back: the search ran out of time.");
  if (loop.overlap_pct == null || loop.shared_m == null || loop.shared_m <= 0) return null;
  return tEs("{percent}% of the way back, {distance}, repeats the way out.", { percent: Math.round(loop.overlap_pct), distance: formatDistance(loop.shared_m) });
}

/** Whether a loop's repeated stretch rounds to 0% of the way back (Plan leaves that line out). */
export function loopRepeatsNone(route: Pick<RouteResponse, "loop">): boolean {
  const loop = route.loop;
  return !!loop && !loop.fallback && (loop.shared_m ?? 0) > 0 && (loop.overlap_pct ?? 100) < 0.5;
}

/** What the route summary says of a loop's way back, or null where the route is not a loop. */
export function loopNote(route: Pick<RouteResponse, "loop">): string | null {
  const loop = route.loop;
  if (!loop) return null;
  // Out and back on purpose (2026-11-13): no way back was looked for, so nothing is said of one.
  if (loop.same_way) return null;
  if (loop.fallback === "out_and_back") {
    return tEs("There is no other way back that fits, so this loop returns the way it went out.");
  }
  if (loop.fallback) return tEs("This loop could not look for another way back in time, so the way back is the usual route for this ride type.");
  if (loop.overlap_pct == null || loop.shared_m == null) return null;
  if (loop.shared_m <= 0) return tEs("The way back shares no road with the way out.");
  return tEs("{percent}% of the way back, {distance}, is on roads the way out used.", { percent: Math.round(loop.overlap_pct), distance: formatDistance(loop.shared_m) });
}

/**
 * Whether a plan is routed from its start alone: a Run loop from its start (runLoopFromStart), or a Rebalance Ride, which
 * has no destination (Stephen, 2026-11-07: "You start where you are, and then go to the nearest bikeshare dock that has
 * extra bikes and then to a bikeshare dock with less").
 */
export function plansFromStart(preset: PresetId, points: readonly LonLat[], dials: Pick<Dials, "loop" | "targetDistanceM">): boolean {
  return (preset === "rebalance" && points.length >= 1) || runLoopFromStart(preset, points, dials);
}

/**
 * Whether a Run is planned from its start alone (Run, 2026-11-02): Make it a loop on and a target distance set, so
 * the API finds a loop about that long from the start (core/run_plan.py target_loop).
 */
export function runLoopFromStart(preset: PresetId, points: readonly LonLat[], dials: Pick<Dials, "loop" | "targetDistanceM">): boolean {
  const target = fitTarget(dials.targetDistanceM);
  // A target kept from a longer ride is past a run loop's 31 mi (50 km) (core/run_plan.py RUN_TARGET_MAX_M).
  return runs(preset) && points.length === 1 && dials.loop === true && target !== undefined && target <= RUN_TARGET_MAX_M;
}
