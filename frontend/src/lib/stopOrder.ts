/**
 * Stops in any order (OWNER-DECISIONS 449): "Best order" puts the stops in the
 * order that rides best. The API (POST /api/stop-order, core.stoporder) gets the
 * ride as a route request would send it and answers the new order; the page then
 * reorders its points as one edit, which Undo takes back, and the route is asked
 * for as after any edit. "Best" is what any route is best by (the owner, 2026-10-10):
 * the router's cost, riding time with the ride's stress and hills priced in. The start stays first and the end last; in a loop the
 * rider chose (OWNER-DECISIONS 374) every point after the start is a stop and
 * may move. What changed is said in words, stop by stop.
 */
import { describeError } from "./api.ts";
import { closureFields, dialFields, type Dials } from "./dials.ts";
import { formatDistance, formatDuration } from "./format.ts";
import { coordinatesText } from "./geocode.ts";
import type { LonLat } from "./geo.ts";
import { reverseKeepsStart } from "./loop.ts";
import { twoPointsOnly, type PresetId } from "./presets.ts";
import { pointName } from "./summary.ts";
import { stopsOnly, withViasOnLegs } from "./pointKinds.ts";
import { t, tEs } from "./i18n.ts";

export const BEST_ORDER_LABEL = t("Best order");
/** The most stops and ends Best order takes (core/api.py STOP_ORDER_MAX_POINTS): offered only up to it. */
export const ORDER_MAX_POINTS = 25;

/** What the API answers (core.api.StopOrderOut). */
export interface StopOrder {
  order: number[];
  changed: boolean;
  by: "route_cost" | "riding_time" | "straight_line" | null;
  exact: boolean;
  before_s: number | null;
  after_s: number | null;
  before_m: number | null;
  after_m: number | null;
}

export type StopOrderResult = { ok: true; answer: StopOrder } | { ok: false; message: string };

/**
 * Whether the last point is a stop that may move: in a loop the rider chose, unless the ride
 * already ends on its start. The same test as Reverse keeping the start (loop.ts).
 */
const lastMoves = reverseKeepsStart;

/** How many points Best order may move: those between the start and the end, or every one after a loop's start. */
export function stopsThatMove(points: readonly LonLat[], loop: boolean): number {
  return Math.max(0, points.length - (lastMoves(points, loop) ? 1 : 2));
}

/** Whether Plan offers Best order for these stops and ends: two or more that may move, up to ORDER_MAX_POINTS, never on
 *  a Mass Ride. */
export function bestOrderOffered(stops: readonly LonLat[], loop: boolean, massRide = false): boolean {
  return !massRide && stopsThatMove(stops, loop) >= 2 && stops.length <= ORDER_MAX_POINTS;
}

/** Whether an answer fits these points: every point once, the start first, and the end last unless it is a stop. */
export function fitsOrder(order: readonly number[], points: readonly LonLat[], loop: boolean): boolean {
  const n = points.length;
  if (order.length !== n || order[0] !== 0) return false;
  if (!lastMoves(points, loop) && order[n - 1] !== n - 1) return false;
  const seen = new Set(order);
  return seen.size === n && order.every((i) => Number.isInteger(i) && i >= 0 && i < n);
}

export function reorderedPoints(points: readonly LonLat[], order: readonly number[]): LonLat[] {
  return order.map((i) => points[i]);
}

function looksLikeOrder(value: unknown): value is StopOrder {
  if (!value || typeof value !== "object") return false;
  const v = value as Partial<StopOrder>;
  return Array.isArray(v.order) && typeof v.changed === "boolean";
}

type FetchLike = (url: string, init: RequestInit) => Promise<Response>;

/** Ask the API for the best order; not for a Mass Ride (the page has no button there). The weight is not sent. */
export async function requestStopOrder(
  points: readonly LonLat[],
  preset: PresetId,
  dials: Dials,
  fetchImpl: FetchLike = (url, init) => fetch(url, init),
): Promise<StopOrderResult> {
  let response: Response;
  try {
    response = await fetchImpl("/api/stop-order", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({
        points,
        preset,
        // The order does not use the weight, so it is not sent (OWNER-DECISIONS 264's privacy:
        // the weight leaves the device only for the plan that uses it). The riding speed and the closure
        // choices are sent: the legs are timed and routed as the plan's. The roads marked closed with Go round
        // (`blocked_lines`) belong to a ride's re-plans alone, and Best order is never offered during a ride.
        // Not Plan's start time (lib/startTime.ts): the order is worked out for now, as the API's stop-order plans.
        // Nor Loop, kept through a change of ride type, for one that plans none, as the route's own request (lib/api.ts).
        ...dialFields({ ...dials, systemWeightKg: undefined, startAt: undefined, ...(twoPointsOnly(preset) ? { loop: false } : {}) }),
        ...closureFields(dials),
      }),
    });
  } catch {
    return { ok: false, message: tEs("Best order did not get through. Check your connection and try again.") };
  }
  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }
  if (response.ok && looksLikeOrder(body)) return { ok: true, answer: body };
  const error = describeError(response.ok ? 500 : response.status, body, response.headers.get("Retry-After"));
  // A busy planner says so in its title, its message only what to do (lib/api.ts describeError).
  return { ok: false, message: `${tEs("Best order not found.")} ${error.kind === "timed-out" ? `${error.title}. ` : ""}${error.message}` };
}

/** How a point is said: its place name, or its coordinates. */
type Names = { name: (point: LonLat) => { name: string } | undefined };

function placeOf(point: LonLat, names: Names): string {
  return names.name(point)?.name ?? tEs("the point at {coordinates}", { coordinates: coordinatesText(point) });
}

function savings(answer: StopOrder): string {
  const parts: string[] = [];
  // Whether every part is a cost to the rider (more riding, longer): then the calmer roads are a "but".
  let allCosts = true;
  const { before_s, after_s, before_m, after_m } = answer;
  const timed = answer.by !== "straight_line" && before_s !== null && after_s !== null;
  if (timed && before_s > after_s) {
    parts.push(tEs("about {time} less riding", { time: formatDuration(before_s - after_s) }));
    allCosts = false;
  } else if (timed && answer.by === "route_cost" && after_s > before_s) {
    parts.push(tEs("about {time} more riding", { time: formatDuration(after_s - before_s) }));
  }
  if (before_m !== null && after_m !== null && before_m !== after_m) {
    const distance = formatDistance(Math.abs(before_m - after_m));
    const straight = answer.by === "straight_line";
    if (after_m < before_m) {
      allCosts = false;
      parts.push(straight ? tEs("{distance} shorter in straight lines", { distance }) : tEs("{distance} shorter", { distance }));
    } else parts.push(straight ? tEs("{distance} longer in straight lines", { distance }) : tEs("{distance} longer", { distance }));
  }
  // By the router's cost, an order no quicker is chosen for its calmer or flatter ways.
  const calmer = answer.by === "route_cost" && !(timed && before_s > after_s);
  if (parts.length === 0) return calmer ? ` ${tEs("The new order is on calmer or flatter roads.")}` : "";
  const both = parts.length === 2 && calmer ? tEs("{first} and {second}", { first: parts[0], second: parts[1] }) : parts.join(", ");
  const text = !calmer
    ? both
    : allCosts
      ? tEs("{change}, but on calmer or flatter roads", { change: both })
      : tEs("{change}, on calmer or flatter roads", { change: both });
  return ` ${text[0].toUpperCase()}${text.slice(1)}.`;
}

const STRAIGHT_LINE_NOTE = tEs("By straight-line distance: riding times were not available.");
/** Up to this many stops the server orders by the router's cost (core.stoporder.COST_MAX_STOPS). */
export const COST_MAX_STOPS = 10;

function ridingTimeNote(points: readonly LonLat[], loop: boolean): string {
  return stopsThatMove(points, loop) > COST_MAX_STOPS
    ? tEs("By riding time alone, not stress or hills: more than {count} stops.", { count: COST_MAX_STOPS })
    : tEs("By riding time alone: stress and hills could not be weighed.");
}

/**
 * What is said after Best order: each stop that moved, in its new place, by name, with the
 * number it had; how many stayed; what it saves; and that Undo puts it back.
 * `points` are the points as they were before the reorder.
 */
export function bestOrderSaid(points: readonly LonLat[], answer: StopOrder, names: Names, loop: boolean): string {
  const why = answer.by === "straight_line" ? STRAIGHT_LINE_NOTE : answer.by === "riding_time" ? ridingTimeNote(points, loop) : "";
  const note = why && ` ${why}`;
  if (!answer.changed) return `${tEs("The stops are already in the best order.")}${note}`;
  const n = points.length;
  const last = lastMoves(points, loop) ? n : n - 1;
  const moved: string[] = [];
  let stayed = 0;
  for (let at = 1; at < last; at++) {
    const was = answer.order[at];
    if (was === at) {
      stayed += 1;
      continue;
    }
    moved.push(tEs("{point} is now {place} (was {was})", { point: pointName(at, n, loop), place: placeOf(points[was], names), was: pointName(was, n, loop) }));
  }
  const rest = stayed === 0 ? "" : stayed === 1 ? ` ${tEs("The other stop stays.")}` : ` ${tEs("The other {count} stops stay.", { count: stayed })}`;
  return `${tEs("Best order: {moves}.", { moves: moved.join(", ") })}${rest}${savings(answer)}${note} ${tEs("Undo puts the old order back.")}`;
}

/** The ride a press asked about, and the ride when the answer came. */
export interface OrderAsked {
  points: readonly LonLat[];
  preset: PresetId;
  dials: Dials;
  loop: boolean;
  /**
   * The ride without its via points (lib/pointKinds.ts stopsOnly; v0.7.0 "Best order moves stops only"), when
   * it has any: the order asked for is of these, and each via point stays on the leg it shapes (withViasOnLegs).
   */
  stops?: { points: readonly LonLat[]; leading: readonly LonLat[][] };
}

/**
 * What to do with an answer: the points to commit (a new order only), and what to say.
 * It is used only for the ride it was asked about: the same points, ride type and dials
 * (the costing it was chosen under), and only if it fits them.
 */
export function applyAnswer(
  asked: OrderAsked,
  now: { points: readonly LonLat[]; preset: PresetId; dials: Dials },
  result: StopOrderResult,
  names: Names,
): { commit?: LonLat[]; say: string } {
  if (now.points !== asked.points || now.preset !== asked.preset || now.dials !== asked.dials) {
    return { say: tEs("The ride changed. Press Best order again.") };
  }
  if (!result.ok) return { say: result.message };
  const ordered = asked.stops?.points ?? asked.points;
  if (!fitsOrder(result.answer.order, ordered, asked.loop)) {
    return { say: tEs("Best order not found. The planner's answer did not fit these points; try again.") };
  }
  const say = bestOrderSaid(ordered, result.answer, names, asked.loop);
  if (!result.answer.changed) return { say };
  if (!asked.stops) return { commit: reorderedPoints(asked.points, result.answer.order), say };
  // Each via point stays on the leg it shapes (pointKinds.ts withViasOnLegs; the hunt, 2026-11-08, V3); an order that
  // would split such a leg is not taken, since it was found without the via points.
  const placed = withViasOnLegs(result.answer.order, asked.stops);
  return placed ? { commit: placed, say } : { say: VIA_LEGS_KEPT_SAID };
}

/** Said where the best order would split a leg that has via points: the order stays as it is. Shown in Go too, so in every catalog. */
export const VIA_LEGS_KEPT_SAID = t("The stops stay in this order, to keep your via points on their way.");

export const FINDING_ORDER_SAID = t("Finding the best order for the stops.");
export const STILL_FINDING_ORDER_SAID = t("Still finding the best order.");

/**
 * A ride's re-route after a stop was jumped (a later one reached first, nearStops.ts lingerStep): `points` are the
 * re-route's, the rider's place first and the end last (a loop's finish, its start), and the stops left between are put
 * in the quickest order by Best order's own answer (`ask`, POST /api/stop-order), the end kept last. Via points stay on
 * their legs (withViasOnLegs). Null where nothing moves, the answer did not come or fit, or it would split a via
 * point's leg: the re-route then keeps the plan's order.
 */
export async function quickestOrder(
  points: readonly LonLat[],
  isVia: (p: LonLat) => boolean,
  ask: (stops: readonly LonLat[]) => Promise<StopOrderResult | null>,
): Promise<LonLat[] | null> {
  const split = stopsOnly(points, isVia, false);
  if (stopsThatMove(split.points, false) < 2) return null;
  const result = await ask(split.points);
  if (!result || !result.ok || !result.answer.changed || !fitsOrder(result.answer.order, split.points, false)) return null;
  const out = split.points.length === points.length ? reorderedPoints(split.points, result.answer.order) : withViasOnLegs(result.answer.order, split);
  // Every stop and via point still there, once each, the end last: a new order never drops one not reached.
  if (!out || out.length !== points.length || out[out.length - 1] !== points[points.length - 1] || points.some((p) => !out.includes(p))) return null;
  return out;
}
