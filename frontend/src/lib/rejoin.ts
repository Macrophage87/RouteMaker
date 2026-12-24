// Back to the planned route when a re-plan finds none (the owner, 2026-10-17: "when off route if no route
// can be found try to find the nearest route back to the route"). Off route, a re-plan from here to the end
// can fail where a short ride back to the line does not: a long ride's plan runs out of time, or the rest
// of the trip cannot be planned again. The way back is planned on its own, to a point on the line ahead,
// and joined to the planned route from there, so the rest of the ride is the route already planned.
import type { DescriptionEntry, ErrorKind, RouteResult, RouteResponse, StressSpan } from "./api.ts";
import { haversineM, type LonLat } from "./geo.ts";
import { ARRIVE_M, lineAlong, measureMap, pointAt, snap, wayWords, type RideModel } from "./navigate.ts";
import { t } from "./i18n.ts";
import { METRES_PER_MILE } from "./format.ts";
import { VIA_MARKS } from "./pointKinds.ts";

/**
 * The way back aims this far along the line past its nearest point ahead (about 300 ft), so it ends on the
 * planned road with the turn onto it, not at the edge of it.
 */
export const REJOIN_AHEAD_M = 100;
/** Further points the way back tries when the nearer one cannot be reached, past the first. */
export const REJOIN_FURTHER_M = [500, 1500] as const;
/** Two points closer than this along the line are one try. */
const REJOIN_SAME_M = 50;

/**
 * The way back to the planned line moves on the map only once its point has moved this far (about 50 ft), so the
 * map and App are not drawn again at every fix for a point that barely moved. Our default, unmeasured.
 */
export const WAY_BACK_STEP_M = 15;

/**
 * An automatic re-route keeps off the planned line from a little behind the rider's last place on it to this far ahead
 * (about two city blocks), unless going back to it saves half a mile (the API's `left_line`), and the way back joins it
 * past there (the owner, 2026-12-16: "people will make turns due to current conditions, like a right turn at a red
 * light ... It shouldn't just try putting back on the route"). Our default, unmeasured.
 */
export const LEFT_AHEAD_M = 250;
/** ...and from this far behind it, so a place held a little short of the corner still covers it. Our default, unmeasured. */
export const LEFT_BEHIND_M = 20;
/** The API takes a line of at most this many points. */
const LEFT_MOST_POINTS = 50;

/**
 * The stretch of the planned line the rider just left (LEFT_BEHIND_M behind `progressM` to LEFT_AHEAD_M ahead, never
 * past the next stop or via point not yet reached, as rejoinTargets' cap), with where it ends along the line. Null
 * where under 2 m is left. The API keeps the rider's own corner open.
 */
export function leftStretch(model: RideModel, progressM: number, kept?: readonly number[]): { line: LonLat[]; untilM: number } | null {
  const from = Math.max(0, progressM - LEFT_BEHIND_M);
  const to = Math.min(progressM + LEFT_AHEAD_M, model.lengthM, nextStopM(model, progressM, kept));
  if (!(to - from >= 2)) return null;
  const inner: LonLat[] = [];
  model.along.forEach((m, i) => {
    if (m > from && m < to) inner.push(model.coordinates[i]);
  });
  // Evenly thinned to the API's limit, the ends kept.
  const room = LEFT_MOST_POINTS - 2;
  const thinned = inner.length > room ? Array.from({ length: room }, (_, k) => inner[Math.floor((k * inner.length) / room)]) : inner;
  return { line: [pointAt(model, from), ...thinned, pointAt(model, to)], untilM: to };
}

/**
 * Whether Ride shows (and draws) the way back to the planned line: off the route, where no new route is coming,
 * that is with no signal for a re-plan (its note `noSignal`), after Keep the planned route, or on a fixed route.
 * With no signal the rider had only "the planned route is still shown" before (backlog 2026-11-12, area 06 item 4a).
 */
export function wayBackShown(off: boolean, keepPlanned: boolean, fixed: boolean, noSignal: boolean): boolean {
  return off && (keepPlanned || fixed || noSignal);
}

/** `next`, unless `was` is within WAY_BACK_STEP_M of it: then `was`, the same object, so nothing is drawn again. */
export function steadyPoint(was: LonLat | null, next: LonLat | null): LonLat | null {
  if (!next) return null;
  return was && haversineM(was, next) < WAY_BACK_STEP_M ? was : next;
}

/**
 * Whether a failed re-plan is worth a way back: not with no signal (a way back would not get through either)
 * nor when the planner asked the rider to slow down (it would be refused too).
 */
export function triesWayBack(kind: ErrorKind): boolean {
  return kind !== "network" && kind !== "rate-limited";
}

/**
 * Whether a failed re-plan starts the way back: as `triesWayBack`, but a slow-down is tried once, since a long
 * re-plan can be refused for the long ride's one slot, which a short way back does not take.
 */
export function startsWayBack(kind: ErrorKind): boolean {
  return kind !== "network";
}

/**
 * Whether the ride's route is one the rider chose over the first (routing audit D15): a route to choose from ranked 2
 * or lower, or Go's More direct or Calmer (lib/neighbours.ts), which join the choice after the rider's own. A way
 * back keeps its route's rank (joinRoutes), so the next re-route rejoins it too; a new plan's answer is ranked 1 or not
 * at all, the rider's new route.
 */
export function ridesChosenRoute(route: Pick<RouteResponse, "rank" | "neighbour">): boolean {
  return (route.rank ?? 0) >= 2 || !!route.neighbour;
}

/**
 * Whether a re-route tries the way back to the route ahead before a new plan to the end (routing audit D15; the owner,
 * 2026-10-27: "stops need to be made and via points should be followed as the default unless there's an overriding
 * reason to change"): only an automatic one (the rider left the route; never one they asked for, a detour, a held
 * U-turn's check, a restart or a skipped stop), on a route they chose over the first, so a new plan does not pull them
 * back toward the route they turned down. On any other route a new plan comes first, as the owner set on 2026-10-17
 * ("when off route if no route can be found try to find the nearest route back to the route").
 *
 * On a loop (`loop`: Make it a loop, or points that end on the start) as well (the hunt, 2026-11-08, V1): a new plan
 * runs from the rider to the start, which the API does not plan as a loop, so the rest of the loop could come back as
 * the way out; the way back keeps the loop as planned.
 */
export function rejoinsFirst(
  route: Pick<RouteResponse, "rank" | "neighbour">,
  how: { asked: boolean; detour: boolean; check: boolean; restart: boolean; skip: boolean },
  loop = false,
): boolean {
  return !how.asked && !how.detour && !how.check && !how.restart && !how.skip && (ridesChosenRoute(route) || loop);
}

/**
 * The way back as the ride's new route, or the last failure's kind (null where none was asked): each target in
 * turn (`rejoinTargets`) asked for with `request` (here to that point), the first answered joined to `planned`
 * there (`joinRoutes`). `kept` is navigate.ts replanKept's answer for the plan's points. A failure that a
 * further point would meet too (no signal, slow down) ends the tries, as does `cancelled` (Keep the planned
 * route, End ride, a newer re-plan). `notBeforeM`: a stretch the rider marked closed ends there on the planned line
 * (lib/roadClosed.ts), so the way back joins it past that, never on it. `pastM`: the end of the stretch an automatic
 * re-route left (leftStretch), which the way back joins past too, where the next stop allows.
 */
export async function wayBackRoute(
  planned: RouteResponse,
  model: RideModel,
  progressM: number,
  here: LonLat,
  kept: readonly number[],
  request: (points: LonLat[]) => Promise<RouteResult>,
  cancelled: () => boolean = () => false,
  notBeforeM = -Infinity,
  pastM = -Infinity,
): Promise<{ route: RouteResponse } | { failed: ErrorKind | null }> {
  // A kept point's index in the new plan's points: after the rider's position, in order.
  const renumber = new Map(kept.map((old, i) => [old, i + 1] as const));
  let failed: ErrorKind | null = null;
  for (const target of rejoinTargets(model, progressM, here, notBeforeM, kept, pastM)) {
    if (cancelled()) break;
    // Through the target and on to a point a little further along the line (`onward`), so the way back arrives going
    // the line's way: a plain end could be reached from ahead, and the rider sent back along the line to it and then
    // round again (the hunt, 2026-11-08, V6; the API takes a heading at the start only). Joined at the onward point.
    const onward = target.onward;
    const result = await request(onward ? [here, VIA_MARKS.via([target.point[0], target.point[1]]), onward.point] : [here, target.point]);
    if (result.ok) return { route: joinRoutes(result.route, planned, onward?.atM ?? target.atM, renumber) };
    failed = result.error.kind;
    if (!triesWayBack(failed)) break;
  }
  return { failed };
}

export interface RejoinTarget {
  /** Metres along the planned line. */
  atM: number;
  point: LonLat;
  /**
   * REJOIN_ONWARD_M further along the line, where that is before the next stop or the end: the way back goes through
   * the target to here, so it joins the line going the line's way. Absent at a stop or the end.
   */
  onward?: { atM: number; point: LonLat };
}

/** How far past a target along the line the way back carries on to, through the target (`RejoinTarget.onward`). */
export const REJOIN_ONWARD_M = 50;

/**
 * Where the way back may join the planned route, nearest first: the line's nearest point to `here` ahead
 * of the rider's last place on it (as wayBack finds it), a little past that, then further along. Never
 * past the next stop or via point not yet reached, so none is skipped; never before `notBeforeM` (the end of a
 * stretch the rider marked closed) and a little past it, nor before `pastM` (leftStretch's end) where the cap allows.
 * Empty when none is left ahead. With `kept` (the re-plan's points, navigate.ts replanKept), a stop or via point it
 * leaves out (one taken as reached) does not hold the way back.
 */
export function rejoinTargets(model: RideModel, progressM: number, here: LonLat, notBeforeM = -Infinity, kept?: readonly number[], pastM = -Infinity): RejoinTarget[] {
  const cap = Math.min(model.lengthM, nextStopM(model, progressM, kept));
  if (!(cap > progressM)) return [];
  if (notBeforeM >= cap) return [];
  const nearest = snap(model, here, Math.max(progressM, notBeforeM), cap);
  if (!nearest) return [];
  const first = Math.min(Math.max(nearest.alongM, notBeforeM, pastM) + REJOIN_AHEAD_M, cap);
  const out: RejoinTarget[] = [];
  for (const m of [first, ...REJOIN_FURTHER_M.map((d) => Math.min(first + d, cap))]) {
    if (out.length && m - out[out.length - 1].atM < REJOIN_SAME_M) continue;
    const on = m + REJOIN_ONWARD_M;
    out.push({ atM: m, point: pointAt(model, m), ...(on <= cap ? { onward: { atM: on, point: pointAt(model, on) } } : {}) });
  }
  return out;
}

/** The line's place for the next stop or via point the rider has not reached (replanPoints' test); the end where none. */
function nextStopM(model: RideModel, progressM: number, kept?: readonly number[]): number {
  const counts = (point: number | null | undefined) => !kept || point == null || kept.includes(point);
  let next = Infinity;
  for (const c of model.cues) if (c.kind === "stop" && c.atM > progressM + ARRIVE_M && counts(c.point ?? c.stop)) next = Math.min(next, c.atM);
  for (const p of model.passes ?? []) if (p.atM > progressM + ARRIVE_M && counts(p.point)) next = Math.min(next, p.atM);
  return next;
}

/**
 * One route: `leg` (here to the line, planned on its own) and then `planned` from `atM` metres along its
 * line to its end. The description and the stress sections are carried over in line metres (the measure the
 * ride model and the map draw by), the planned part shifted to follow the leg. `kept` maps a planned point's
 * index to its index in the new plan's points (navigate.ts replanKept, after the rider's position), so its
 * stops keep their numbers right; a stop or via point it leaves out is not carried. The route's own summary
 * (its stress and facility miles, its climbs) is the planned route's still: Ride mode does not show it.
 */
export function joinRoutes(leg: RouteResponse, planned: RouteResponse, atM: number, kept: ReadonlyMap<number, number>): RouteResponse {
  const legLine = leg.geometry.coordinates;
  const plannedLine = planned.geometry.coordinates;
  const legAlong = lineAlong(legLine);
  const plannedAlong = lineAlong(plannedLine);
  const legM = legAlong.length ? legAlong[legAlong.length - 1] : 0;
  const plannedM = plannedAlong.length ? plannedAlong[plannedAlong.length - 1] : 0;
  const cut = Math.min(Math.max(atM, 0), plannedM);
  const rest = plannedM - cut;
  // The planned line from the cut: its point there, then each vertex past it (none for a metre or less).
  const tail: LonLat[] = [];
  if (rest > 1) {
    tail.push(pointAt({ coordinates: plannedLine, along: plannedAlong }, cut));
    for (let i = 0; i < plannedLine.length; i += 1) if (plannedAlong[i] > cut) tail.push(plannedLine[i]);
  }
  const gap = tail.length && legLine.length ? haversineM(legLine[legLine.length - 1], tail[0]) : 0;
  const shift = legM + gap;
  const totalM = shift + (tail.length ? rest : 0);
  const coordinates = [...legLine, ...tail];

  const legToLine = measureMap(leg, legAlong);
  const plannedToLine = measureMap(planned, plannedAlong);
  const description: DescriptionEntry[] = [];
  for (const entry of leg.description ?? []) {
    // A two-point leg has no stops; its arrival is the planned route's to give.
    if (entry.kind === "via") continue;
    description.push(atMetres(entry, legToLine(entry.from_m), legToLine(entry.to_m)));
  }
  if (tail.length) {
    for (const entry of planned.description ?? []) {
      let from = plannedToLine(entry.from_m);
      const to = plannedToLine(entry.to_m);
      // Behind the cut: gone. A point exactly at it (a stop the way back aimed for) stays.
      if (to < cut || (to === cut && from < cut)) continue;
      let moved = entry;
      if (from < cut) {
        // Joined part way along: the turn onto it was the planned route's, not the way back's, so its words go too.
        from = cut;
        moved = entry.turn ? { ...entry, turn: null, text: continueWords(entry.street), text_lanes_hidden: null } : entry;
      }
      if (entry.via != null) {
        const via = kept.get(entry.via);
        if (via === undefined) continue;
        moved = { ...moved, via };
      }
      description.push(atMetres(moved, from - cut + shift, to - cut + shift));
    }
  }

  const spans = joinSpans(leg, legM, planned, plannedM, cut, shift, totalM, tail.length > 0);
  const fraction = plannedM > 0 ? rest / plannedM : 0;
  const ended = tail.length === 0;
  // Where it turns round at a signal (uturnStep): the leg's own, else the planned route's while still ahead.
  const plannedTurnM = planned.turns_at_m != null ? plannedToLine(planned.turns_at_m) : -1;
  const turnsAtM = leg.turns_at_m != null ? legToLine(leg.turns_at_m) : tail.length && plannedTurnM > cut ? plannedTurnM - cut + shift : null;
  return {
    ...planned,
    geometry: { type: "LineString", coordinates },
    distance_m: leg.distance_m + planned.distance_m * fraction,
    duration_s: leg.duration_s + planned.duration_s * fraction,
    // Description metres are line metres now, so no leg ends are needed to map them.
    leg_ends: undefined,
    // Both or neither: one route's line metres stretched over the other's would put its cues in the wrong places.
    description: leg.description && (planned.description || !tail.length) ? description : null,
    description_overview: null,
    // Either part's dirt (rideTrip.ts rodeDirt reads `dirt_trails`; RideMode its `dirt_closed`): from `planned` alone,
    // a way back planned along a dirt trail (on_dirt) lost it, so riding that trail never set dirt_ridden and later
    // re-plans dropped dirt, against the owner's "If someone goes onto a dirt trail, any reroutes should include dirt"
    // (the hunt, round 2, R2-7).
    dirt_trails: Boolean(leg.dirt_trails || (tail.length && planned.dirt_trails)),
    dirt_closed: Boolean(leg.dirt_closed || (tail.length && planned.dirt_closed)),
    turns_at_m: turnsAtM,
    offline: Boolean(leg.offline || (tail.length && planned.offline)),
    stress_spans: spans,
    // The trails as the sections are: the leg's, then the planned route's past the cut, in line metres.
    trail_levels: joinTrails((r) => r.trail_levels, leg, legM, planned, plannedM, cut, shift, tail.length > 0),
    trail_blazes: joinTrails((r) => r.trail_blazes, leg, legM, planned, plannedM, cut, shift, tail.length > 0),
    profile: null,
    // The planned route's marks are fractions of its own line: spread evenly over the joined one instead.
    time_marks: null,
    candidates: null,
    avoid_alternate: null,
    closure_through: null,
    arrival_side: ended ? leg.arrival_side : planned.arrival_side,
    // A stop's side (D17) by its number in the new plan's points, as its description entry is renumbered above.
    leg_arrival_sides: tail.length ? joinedSides(planned.leg_arrival_sides, kept) : null,
  };
}

/** The planned route's per-leg sides indexed by the kept points' new numbers; null where it has none. */
function joinedSides(sides: RouteResponse["leg_arrival_sides"], kept: ReadonlyMap<number, number>): RouteResponse["leg_arrival_sides"] {
  if (!Array.isArray(sides)) return null;
  const out: ("left" | "right" | null)[] = [];
  for (const [old, now] of kept) {
    if (now < 1) continue;
    while (out.length < now) out.push(null);
    out[now - 1] = sides[old - 1] ?? null;
  }
  return out;
}

/** A joined stretch's words where the planned route turned onto it: what Ride mode says of it, with no turn. */
export function continueWords(street: string | null): string {
  return street ? t("Continue on {street}.", { street: wayWords(street) }) : t("Continue.");
}

function atMetres(entry: DescriptionEntry, from: number, to: number): DescriptionEntry {
  return { ...entry, from_m: from, to_m: to, from_mi: from / METRES_PER_MILE, to_mi: to / METRES_PER_MILE };
}

/**
 * The stress sections of the joined line, end to end from 0 (routeColours.ts usableSpans): the leg's, then the
 * planned route's from the cut, each scaled to its line as the map scales them. Undefined, drawn in one colour,
 * where either has none to give.
 */
/** The leg's trail stretches (or blazes, `spansOf`), then the planned route's past the cut, each in line metres (as joinSpans). */
function joinTrails<S extends { from_m: number; to_m: number }>(
  spansOf: (route: RouteResponse) => S[] | null | undefined,
  leg: RouteResponse,
  legM: number,
  planned: RouteResponse,
  plannedM: number,
  cut: number,
  shift: number,
  hasTail: boolean,
): S[] {
  const end = (r: RouteResponse) => {
    const s = r.stress_spans ?? [];
    return s.length ? s[s.length - 1].to_m : 0;
  };
  const out: S[] = [];
  const legEnd = end(leg);
  if (legEnd > 0) for (const t of spansOf(leg) ?? []) out.push({ ...t, from_m: (t.from_m * legM) / legEnd, to_m: (t.to_m * legM) / legEnd });
  const plannedEnd = end(planned);
  if (hasTail && plannedEnd > 0) {
    const scale = plannedM / plannedEnd;
    for (const t of spansOf(planned) ?? []) {
      const to = t.to_m * scale;
      if (to <= cut) continue;
      out.push({ ...t, from_m: Math.max(t.from_m * scale, cut) - cut + shift, to_m: to - cut + shift });
    }
  }
  return out;
}

function joinSpans(
  leg: RouteResponse,
  legM: number,
  planned: RouteResponse,
  plannedM: number,
  cut: number,
  shift: number,
  totalM: number,
  hasTail: boolean,
): StressSpan[] | undefined {
  const legSpans = leg.stress_spans ?? [];
  const plannedSpans = planned.stress_spans ?? [];
  const legEnd = legSpans.length ? legSpans[legSpans.length - 1].to_m : 0;
  const plannedEnd = plannedSpans.length ? plannedSpans[plannedSpans.length - 1].to_m : 0;
  if (!(legEnd > 0) || (hasTail && !(plannedEnd > 0))) return undefined;
  const pieces: { span: StressSpan; to: number }[] = [];
  const legScale = legM / legEnd;
  for (const span of legSpans) pieces.push({ span, to: span.to_m * legScale });
  if (hasTail) {
    const scale = plannedM / plannedEnd;
    for (const span of plannedSpans) {
      const to = span.to_m * scale;
      if (to <= cut) continue;
      pieces.push({ span, to: to - cut + shift });
    }
  }
  const out: StressSpan[] = [];
  let at = 0;
  pieces.forEach(({ span, to }, i) => {
    // The last ends at the line's end; the gap from the leg's end to the cut goes to the leg's last.
    const end = i === pieces.length - 1 ? totalM : !hasTail || i !== legSpans.length - 1 ? to : shift;
    if (!(end > at)) return;
    out.push({ ...span, from_m: at, to_m: end });
    at = end;
  });
  return out.length ? out : undefined;
}

/**
 * A ride started away from its start (navigate.ts startsAway; Stephen, 2026-11-06: "If you start a route and aren't
 * near the starting point, the starting point will be the first stop"): `leg`, planned on its own from the rider to the
 * start, then the whole planned route as it is (joinRoutes at 0), so a route the rider chose, a file followed exactly
 * or a group's shared line is ridden unchanged after it. The start is the new plan's point 1, a stop arrived at where
 * the leg ends; the planned points follow it, one place on (`count`: the plan's points, a loop's end its start again).
 */
export function toStartRoute(leg: RouteResponse, planned: RouteResponse, count: number, loop: boolean): RouteResponse {
  const kept = new Map<number, number>();
  for (let i = 1; i < count + (loop ? 1 : 0); i += 1) kept.set(i, i + 1);
  const joined = joinRoutes(leg, planned, 0, kept);
  const legAlong = lineAlong(leg.geometry.coordinates);
  const atM = legAlong.length ? legAlong[legAlong.length - 1] : 0;
  let description = joined.description;
  if (description) {
    // (Its text is never empty: an entry with none is not read, routeDescription.ts usableEntries.)
    // After the leg's own entries, which joinRoutes puts first (its via entries left out), before the planned route's.
    const before = (leg.description ?? []).filter((e) => e.kind !== "via").length;
    const start: DescriptionEntry = { kind: "via", from_m: atM, to_m: atM, from_mi: atM / METRES_PER_MILE, to_mi: atM / METRES_PER_MILE, street: null, tier: null, facility: null, turn: null, via: 1, text: t("Start") };
    description = [...description.slice(0, before), start, ...description.slice(before)];
  }
  const sides = Array.isArray(joined.leg_arrival_sides) ? [...joined.leg_arrival_sides] : null;
  if (sides) sides[0] = leg.arrival_side === "left" || leg.arrival_side === "right" ? leg.arrival_side : null;
  return { ...joined, description, leg_arrival_sides: sides };
}
