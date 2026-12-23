/**
 * A ride's stops (Stephen 2026-10-24): "If a reroute needs to be done assume via points are guides and stops are
 * mandatory, though add the option to skip a stop or go to a different one. Stops should appear on the map when
 * riding." A nearest place's "Instead", in the Detour menu, re-plans to that place in the next stop's stead.
 *
 * Done (the owner, 2026-12-13: "sometimes the actual location might differ a little from the
 * point such as large areas and you'll be off that point. We should be able to mark it complete."): one small check
 * button at the end of the Next line marks the next stop reached where the rider is, and Next, the leg in focus and the
 * cues move on at once along the line ridden now, which already goes on to the following stop: no re-route (Stephen,
 * the same day: "skip triggers a reroute and takes a while"); off the line, the ride's own off-route re-plan leaves it
 * out. A later stop's pin pressed offers Mark done, which counts it reached out of order as lingering by it does
 * (lib/navigate.ts lingerStep): marked at once, and the re-route with the rest in the quickest order comes in behind.
 * Done took the place of Skip this stop in More, which left the stop out of the re-route in the same way.
 */
import type { LonLat } from "./geo.ts";
import { haversineM } from "./geo.ts";
import { ARRIVE_M, NEAR_STOP_M, pointAt, type RideModel } from "./navigate.ts";
import type { RideStopMark } from "./pointKinds.ts";
import { t } from "./i18n.ts";

/** Done's name for a screen reader: "Mark Union Market done", or "Mark stop 2 done" for a stop with no name. */
export function markDoneName(stop: Pick<RideStopMark, "number" | "name">): string {
  return stop.name ? t("Mark {name} done", { name: stop.name }) : t("Mark stop {number} done", { number: stop.number });
}

/** The word a stop's pin, pressed, offers: it marks that stop reached. */
export const MARK_DONE = t("Mark done");

/**
 * Said as a stop is marked done. Nothing waits on a new route (Stephen 2026-12-13: "skip triggers a reroute and takes a
 * while"): the next stop moves on at once along the line ridden now, and a later stop's new order comes in behind it.
 */
export function markedDoneSaid(stop: Pick<RideStopMark, "number" | "name">): string {
  return stop.name ? t("Marked {name} done.", { name: stop.name }) : t("Marked stop {number} done.", { number: stop.number });
}

/** Said after Mark done, Skip or Make next, the note's Undo not being in the words read (the 2026-12-13 review). */
export const UNDO_ON_NOTE = t("Undo is on the note.");

/** Said on Undo after Mark done or Skip: the stop is ahead again. */
export function stopBackSaid(stop: Pick<RideStopMark, "number" | "name">): string {
  return stop.name ? t("{name} is back.", { name: stop.name }) : t("Stop {number} is back.", { number: stop.number });
}

/**
 * A stop marked done: whether it is a later one than the next (jumping the stops before it, so the re-route puts what is
 * left in the quickest order, as after a later stop lingered at). Null where it is not a stop still ahead.
 */
export function markDoneJumps(ahead: readonly Pick<RideStopMark, "point">[], stop: Pick<RideStopMark, "point">): boolean | null {
  const at = ahead.findIndex((s) => s.point === stop.point);
  return at < 0 ? null : at > 0;
}

/** The line either side of a stop that Skip weighs (`skipOnLine`), in metres. Our default, unmeasured. */
export const SKIP_SPAN_M = 200;
/** How much longer than the straight way across that stretch the line may be and still not be a detour. Our default, unmeasured. */
export const SKIP_DETOUR_RATIO = 1.5;

/**
 * Skip on the next stop (the 2026-12-13 review of "skip triggers a reroute and takes a while"): whether the line ridden
 * now reaches the stop (`index`, its place in the plan's points) with no spur, so skipping it is Mark done's: Next moves
 * on along the same line and nothing is asked. It does when its stop cue is on the line within NEAR_STOP_M of the stop
 * (as viaOnLine places a via point), and the line from SKIP_SPAN_M before that cue to SKIP_SPAN_M after it is no more
 * than SKIP_DETOUR_RATIO times the straight way between those two places: a line that goes out to the stop and doubles
 * back, or bends far off its way for it, is longer, and a re-route without the stop is worth asking. A plain corner at
 * the stop (about 1.41) is not a detour. A stop the line does not place is not on it.
 */
export function skipOnLine(model: Pick<RideModel, "coordinates" | "along" | "lengthM" | "cues">, index: number, stop: LonLat): boolean {
  if (index < 0 || model.coordinates.length < 2) return false;
  const cue = model.cues.find((c) => c.kind === "stop" && (c.point ?? c.stop) === index);
  if (!cue || haversineM(pointAt(model, cue.atM), stop) > NEAR_STOP_M) return false;
  const from = Math.max(0, cue.atM - SKIP_SPAN_M);
  const to = Math.min(model.lengthM, cue.atM + SKIP_SPAN_M);
  if (to - from <= 0) return true;
  return to - from <= SKIP_DETOUR_RATIO * haversineM(pointAt(model, from), pointAt(model, to));
}

/**
 * Undo after Done (2026-12-13 review): the stop marked done back in a re-route's points (`points`, here first, the end
 * last) where it sat in `order`, the plan's points when it was marked: before the first later stop of that order, else
 * before the end. Points already holding it are given back as they are.
 */
export function withStopBack(points: readonly LonLat[], stop: LonLat, order: readonly LonLat[]): LonLat[] {
  if (points.includes(stop) || points.length < 1) return [...points];
  const at = order.indexOf(stop);
  let to = points.length - 1;
  for (let i = 1; i < points.length - 1; i += 1) {
    const was = order.indexOf(points[i]);
    if (at >= 0 && was > at) {
      to = i;
      break;
    }
  }
  return [...points.slice(0, Math.max(1, to)), stop, ...points.slice(Math.max(1, to))];
}

/**
 * Make next, on a later stop's card (Stephen 2026-12-13: "Long pressing on the stop within the map should allow you to see
 * that and if not next, set it to next."): the rider's own pick, so no Best order. The word on its button, and what is said.
 */
export const MAKE_NEXT = t("Make next");
export function madeNextSaid(stop: Pick<RideStopMark, "number" | "name">): string {
  return stop.name ? t("{name} is next.", { name: stop.name }) : t("Stop {number} is next.", { number: stop.number });
}

/** The plan's order with `stop` first: what a re-route after Make next follows (`inOrder`). */
export function madeNextOrder(points: readonly LonLat[], stop: LonLat): LonLat[] {
  return [stop, ...points.filter((p) => p !== stop)];
}

/**
 * A re-route's points (`points`: the rider's place first, the end last, both kept where they are) with the ones `order`
 * holds put in its sequence, in the places they take among them; any it does not hold (a via point placed on the line
 * anew, a detour's place) keeps its own place.
 */
export function inOrder(points: readonly LonLat[], order: readonly LonLat[]): LonLat[] {
  if (points.length < 4) return [...points];
  const middle = points.slice(1, -1);
  const slots = middle.flatMap((p, i) => (order.includes(p) ? [i] : []));
  const sorted = slots.map((i) => middle[i]).sort((a, b) => order.indexOf(a) - order.indexOf(b));
  slots.forEach((slot, k) => (middle[slot] = sorted[k]));
  return [points[0], ...middle, points[points.length - 1]];
}

/**
 * Whether Undo after Mark done or Skip drops the re-route under way: only the one that Done or Skip itself asked
 * (`asked`, its ticket, null when it asked none), and only while it is still the latest (`current`). Another, such as
 * an off-route re-plan asked since, is left to come (the 2026-12-13 review).
 */
export function undoDropsReplan(busy: boolean, asked: number | null, current: number): boolean {
  return busy && asked !== null && asked === current;
}

/**
 * Whether the stops of `points` (a plan's, its start first) already run in `order`'s sequence. Only the points between
 * the ends count, as in `inOrder`: the start and the end are kept where they are. On a loop the end is the start, so
 * a loop's re-route ends on the place `order` may hold anywhere (Make next puts it second: `madeNextOrder`), and a
 * loop's own plan (`loop`, the end not among its points) has no end to leave out.
 */
export function followsOrder(points: readonly LonLat[], order: readonly LonLat[], loop = false): boolean {
  const seen = points.slice(1, loop ? points.length : -1).map((p) => order.indexOf(p)).filter((i) => i >= 0);
  return seen.every((v, i) => i === 0 || seen[i - 1] < v);
}

/** The stops ahead with the one made next (`pick`) first, the rest as they were; as they are where it is not among them. */
export function pickedFirst<T extends { point: LonLat }>(stops: T[], pick: LonLat | null): T[] {
  const at = pick ? stops.findIndex((s) => s.point === pick) : -1;
  return at > 0 ? [stops[at], ...stops.slice(0, at), ...stops.slice(at + 1)] : stops;
}

/** "Stop 2, Union Market", or "Stop 2" with no name. */
export function stopWords(stop: Pick<RideStopMark, "number" | "name">): string {
  return stop.name ? t("Stop {number}, {name}", { number: stop.number, name: stop.name }) : t("Stop {number}", { number: stop.number });
}

/** A nearest place's second button while a stop is ahead: its words, and its name for a screen reader. */
export function insteadLabel(stop: RideStopMark): string {
  return t("Instead of stop {number}", { number: stop.number });
}
export function insteadName(place: string, stop: RideStopMark): string {
  return stop.name
    ? t("Go to {place} instead of stop {number}, {name}", { place, number: stop.number, name: stop.name })
    : t("Go to {place} instead of stop {number}", { place, number: stop.number });
}

/** Said as a place is chosen instead of the next stop. */
export function insteadSaid(place: string, stop: RideStopMark): string {
  return t("Finding a way to {place} instead of stop {number}.", { place, number: stop.number });
}

/** The Detour button's name: what it offers, the next stop's options too while one is ahead. */
export function detourButtonName(summary: string, stop: RideStopMark | null): string {
  return stop ? t("Detour: {summary}, or change stop {number}", { summary: summary.toLowerCase(), number: stop.number }) : t("Detour: {summary}", { summary: summary.toLowerCase() });
}

/** The re-plan's points without the stop at `skip` (its index in the plan): the rider's place stays first. */
export function withoutStop(points: readonly LonLat[], kept: readonly number[], here: LonLat, skip: number): LonLat[] {
  return [here, ...kept.filter((i) => i !== skip).map((i) => points[i])];
}

/**
 * Restarting part way (Stephen 2026-10-24: "let people pick the stops that are already done, with the logical defaults
 * selected and continue the rest"): a ride whose first fix is past a stop asks, once, which stops are done. Each stop
 * of the route, the ones behind the rider ticked.
 */
export interface RestartStop {
  /** Its place in the plan's points. */
  index: number;
  number: number;
  name?: string;
  /** Behind the rider on the line: ticked at first. */
  passed: boolean;
}

export const RESTART_HEADING = t("Already done?");
export const RESTART_LEAD = t("Ticked stops are skipped. Untick one to go back to it.");
export const RESTART_CONTINUE = t("Continue");
/**
 * Left unanswered while the rider rides this far (about 650 ft) from where it was asked, the question closes with the
 * stops as marked (the ride as it is), so it never holds re-routing back or covers the ride for long (the 2026-10-29
 * review).
 */
export const RESTART_AUTO_M = 200;
export const RESTART_AUTO_SAID = t("Continuing with the stops as marked.");

/** Said as the question shows. */
export function restartSaid(stops: readonly RestartStop[]): string {
  const done = stops.filter((s) => s.passed).length;
  return done === 1
    ? t("You are part way along. 1 stop is marked done. Continue to ride the rest.")
    : t("You are part way along. {n} stops are marked done. Continue to ride the rest.", { n: done });
}

/** Said when the picks change the route: the ride is planned again from here. */
export function restartReplanSaid(stops: readonly RestartStop[], done: ReadonlySet<number>): string {
  const back = stops.filter((s) => s.passed && !done.has(s.index));
  return back.length ? t("Finding a route back to {stops}.", { stops: back.map(stopWords).join(t(" and ")) }) : t("Finding a new route for the stops left.");
}

/** The route's stops, those behind `progressM` passed; null where none is behind (nothing to ask). */
export function restartStops(model: Pick<RideModel, "cues">, progressM: number): RestartStop[] | null {
  const stops: RestartStop[] = [];
  for (const cue of model.cues) {
    if (cue.kind !== "stop" || cue.stop === null) continue;
    stops.push({ index: cue.point ?? cue.stop, number: cue.stop, ...(cue.stopName ? { name: cue.stopName } : {}), passed: cue.atM <= progressM + ARRIVE_M });
  }
  return stops.some((s) => s.passed) ? stops : null;
}

/** The picks are the defaults: the ride goes on as it is, with no new route. */
export function restartUnchanged(stops: readonly RestartStop[], done: ReadonlySet<number>): boolean {
  return stops.every((s) => s.passed === done.has(s.index));
}

/**
 * The points a restart's re-plan keeps, by their place in the plan (as replanKept's): every stop not marked done,
 * behind the rider or not, in the plan's order; a via point only where it is still ahead; the end (a loop's start).
 */
export function restartKept(model: Pick<RideModel, "passes">, progressM: number, points: readonly LonLat[], loop: boolean, done: ReadonlySet<number>): number[] {
  const last = loop ? points.length : points.length - 1;
  const left: number[] = [];
  for (let i = 1; i < last; i += 1) {
    if (done.has(i)) continue;
    const pass = model.passes?.find((p) => p.point === i);
    if (pass && pass.atM <= progressM + ARRIVE_M) continue;
    left.push(i);
  }
  left.push(loop ? 0 : points.length - 1);
  return left;
}
