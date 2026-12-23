/** Sentences the route panel says about a route. */
import { bikeshareSaid } from "./bikeshare.ts";
import { t } from "./i18n.ts";
import { transitSaid } from "./transit.ts";
import type { CalmSearch, HillClimb, RouteResponse } from "./api.ts";
import { STRESS_TODAYS_TOP, TARGET_CEILING_RATIO } from "./dials.ts";

/**
 * How many times the target the plan's ceiling is, from the answer's own figures (1.25; 1.6 on Trailmaxxing, whose
 * ceiling is measured from the target: core.presets target_ceiling_ratio), to two places.
 */
function ceilingTimes(ceilingM: number, targetM: number): number {
  return targetM > 0 ? Number((ceilingM / targetM).toFixed(2)) : TARGET_CEILING_RATIO;
}
import { detour, pathLengthM, type LonLat } from "./geo.ts";
import { LOOP_START_NAME, loopNote } from "./loop.ts";
import { VIA_MARKS, namePoints, type PointNaming } from "./pointKinds.ts";
import { mtbSaid } from "./mtbMode.ts";
import { roadBikeNote } from "./roadBike.ts";
import { barrierNote } from "./barriers.ts";
import { easyMtbNote, offRoadMapNote } from "./easyMtb.ts";
import { outsideDcNote } from "./dcBoundary.ts";
import { hazardsSaid } from "./massHazards.ts";
import { roadHazardsSaid } from "./routeHazards.ts";
import { steepGradesSaid } from "./steepGrades.ts";
import {
  formatClimb,
  formatDistance,
  formatExtra,
  formatRoughDistance,
  formatSpeed,
  AVOID_MAX_SPAN_M,
  METRES_PER_MILE,
  SEEK_MAX_SPAN_M,
} from "./format.ts";
import { formatClimbSpoken, formatDistanceSpoken, formatDurationSpoken } from "./spokenFigures.ts";

/**
 * The pace the moving time assumes, derived from the answer itself (distance
 * over duration), so it cannot drift from what the API planned with. Mass Ride
 * is planned at parade pace (src/core/presets.py: 6 mph).
 */
export function paceText(route: Pick<RouteResponse, "distance_m" | "duration_s" | "preset">): string | null {
  if (!(route.distance_m > 0) || !(route.duration_s > 0)) return null;
  const kmh = route.distance_m / 1000 / (route.duration_s / 3600);
  const text = `about ${formatSpeed(kmh)}`;
  return route.preset === "mass-ride" ? `parade pace, ${text}` : text;
}

/**
 * The notice for a route far longer than it needs to be, or null.
 *
 * Against the most direct legal route (the API's `detour`, OWNER-DECISIONS 164:
 * "just warn people"): silent within the larger of 1.25 times or 0.33 mi, a note
 * up to 1.5 times ("+1.2 mi (1.9 km), to avoid 0.8 mi of busy roads"), a warning above, a
 * strong warning above 2 times; the tiers are src/routemaker/detour.py's. Where
 * the API could not get the direct route in time it compared with the straight
 * line, and the old notice (at least twice as long and 3 km more) is what is
 * said; an API older than this has no `detour` at all and gets the same.
 * Distances rather than a bare ratio, miles first.
 */
export interface DetourView {
  level: "note" | "warning" | "strong";
  text: string;
}

export function detourView(
  route: Pick<RouteResponse, "distance_m" | "preset" | "detour" | "dials">,
  points: readonly LonLat[],
): DetourView | null {
  const { detour: found } = route;
  if (found === null) return null;
  if (found !== undefined && found.basis === "direct_route" && route.preset !== "mass-ride") {
    if (found.level === null) return null;
    const ratio = found.ratio ?? route.distance_m / Math.max(found.reference_m, 1);
    // "Calm" only where the rider asked for the calm detour (above the old top
    // of the slider); a route at Default that is long for other reasons is just
    // "this route".
    const calm = (route.dials?.stress ?? 0) > STRESS_TODAYS_TOP;
    const head = `This ${calm ? "calm " : ""}route is ${ratioText(ratio, found.level)}× the direct distance, ${formatExtra(found.extra_m)}`;
    const buys =
      found.avoided_m && found.avoided_m > 0
        ? `, to avoid ${formatDistance(found.avoided_m)} of busy roads (LTS 3-4).`
        : ".";
    if (found.level === "note") return { level: "note", text: `${head}${buys}` };
    const tail =
      found.level === "strong"
        ? " That is more than twice as far. Move the Traffic slider down for a shorter route."
        : " That is more than 1.5 times the direct route. Move the Traffic slider down for a shorter route.";
    return { level: found.level, text: `${head}${buys}${tail}` };
  }
  const text = straightLineNotice(route, points);
  return text === null ? null : { level: "warning", text };
}

/**
 * Go's detour line (the owner's P1, 2026-10-28): one line at the notice's level, "2.3× as far, to skip 0.8 mi (1.3 km)
 * of busy roads.", or "2.3× as far as the direct route." where it skips none. Go has no Traffic slider to move, so the
 * slider's advice is Plan's (detourView). The straight-line notice (no direct route to compare) is shown short (detourLineShort), whole in Details.
 */
export function detourShort(
  route: Pick<RouteResponse, "distance_m" | "preset" | "detour" | "dials">,
  points: readonly LonLat[],
): DetourView | null {
  const view = detourView(route, points);
  const found = route.detour;
  if (view === null || !found || found.basis !== "direct_route" || route.preset === "mass-ride") return view;
  const ratio = (found.ratio ?? route.distance_m / Math.max(found.reference_m, 1)).toFixed(1);
  const text =
    found.avoided_m && found.avoided_m > 0
      ? t("{ratio}× as far, to skip {distance} of busy roads.", { ratio, distance: formatDistance(found.avoided_m) })
      : t("{ratio}× as far as the direct route.", { ratio });
  return { level: view.level, text };
}

/**
 * The ratio as the notice says it: to one decimal, or to two where one would
 * read as the very threshold the next sentence says it is beyond ("1.5× ...
 * more than 1.5 times", review r2).
 */
function ratioText(ratio: number, level: DetourView["level"]): string {
  const short = ratio.toFixed(1);
  const threshold = level === "strong" ? "2.0" : level === "warning" ? "1.5" : null;
  return short === threshold ? ratio.toFixed(2) : short;
}

/** A mile, and a quarter mile, in metres: the runs the direct guard weighs above their metres (core.routing GUARD_RUN_*). */
const GUARD_BUSY_RUN_M = METRES_PER_MILE;
const GUARD_LTS4_RUN_M = METRES_PER_MILE / 4;

/**
 * Below the top of the slider, where the plan kept a busier traffic position's route because the calmer one was not
 * worth its miles (the API's `calm_search.direct_guard`, core.routing `_worth_first`) and the route answered rides a
 * long unbroken busy run: one short line saying so, the run's length in it. The r7 panel of 2026-12-11 (Default 1):
 * a rider who asked for low stress was given 4.1 mi of unbroken LTS 3 and told nothing. Null otherwise.
 */
export function guardRunNote(search: RouteResponse["calm_search"]): string | null {
  const guard = search?.direct_guard;
  if (!guard || guard.kept_at == null) return null;
  const busy = guard.busy_run_m ?? 0;
  const lts4 = guard.lts4_run_m ?? 0;
  const run = busy >= GUARD_BUSY_RUN_M ? busy : lts4 >= GUARD_LTS4_RUN_M ? lts4 : 0;
  if (run <= 0) return null;
  return t("Busy road for {distance} without a break. The calmer route was much longer.", { distance: formatDistance(run) });
}

/**
 * Plain words for a calmer-route search the rider asked for (Traffic above
 * the old top of the slider) that did not run, or stopped before it was done
 * (the API's `calm_search.limited`, core.refine), or null where there is
 * nothing to say: it ran to its end, or was not asked for. `go`: Go's sheet, which has no crossing line below the top.
 */
export function calmSearchNote(
  route: Pick<RouteResponse, "calm_search" | "dials" | "preset"> & Partial<Pick<RouteResponse, "distance_m">>,
  go = false,
): string | null {
  if (route.preset === "mass-ride") return null;
  if ((route.dials?.stress ?? 0) <= STRESS_TODAYS_TOP) {
    // At or below the old top the search looks for a way round the busiest crossings only (core.refine
    // CROSSING_ONLY_ROUNDS), and Plan tells the rider in one short line where it was skipped or cut short (the hunt,
    // 2026-11-08, S6: nothing was said, so a red crossing drew no word that no way round had been looked for). Not in
    // Go, which keeps its sheet short (no walls of text).
    if (go) return null;
    const limited = route.calm_search?.limited;
    const why = lookingLater(route.calm_search) ? CROSSING_LATER : limited ? CROSSING_SEARCH_LIMITS[limited] : null;
    const notes = [guardRunNote(route.calm_search), why].filter(Boolean);
    return notes.length ? notes.join(" ") : null;
  }
  const search = route.calm_search;
  const target = search?.target_distance_m;
  const over = overTarget(route);
  const notes: string[] = [];
  const run = guardRunNote(search);
  if (run) notes.push(run);
  if (search?.no_fit === true && target) {
    // No route within the target was found: the calmest one found is answered,
    // flagged (OWNER-DECISIONS 267, 298(2)), and it may be past the ceiling too.
    const ceiling = search.ceiling_m ?? null;
    const length = route.distance_m ?? (over !== null ? target + over : null);
    const pastCeiling = ceiling !== null && length !== null && length > ceiling;
    notes.push(
      pastCeiling
        ? `No route within your target distance of ${formatDistance(target)}, or within ${ceilingTimes(ceiling, target)} times it, was found. This is the least stressful one found.`
        : `No route within your target distance of ${formatDistance(target)} was found. This is the least stressful one found.`,
    );
    if (over !== null) notes.push(`It is ${formatDistance(over)} over your target.`);
  } else if (search?.limited === "ceiling") {
    const ceiling = search.ceiling_m;
    notes.push(
      ceiling
        ? `The calmer-route search stopped at the longest distance it allows, ${formatDistance(ceiling)}, so a calmer, longer route may exist.`
        : "The calmer-route search stopped at the longest distance it allows, so a calmer, longer route may exist.",
    );
    if (over !== null) notes.push(`It is ${formatDistance(over)} over your target, to avoid busier roads.`);
  } else {
    const why = lookingLater(search) ? CALM_LATER : search?.limited ? CALM_SEARCH_LIMITS[search.limited] : undefined;
    if (why) notes.push(why);
    // Past the target where the extra miles avoid enough busy road (OWNER-DECISIONS 271);
    // an older API's "target_distance" without `no_fit` says only how far.
    if (over !== null) {
      notes.push(
        search?.limited === "target_distance"
          ? `It is ${formatDistance(over)} over your target.`
          : `It is ${formatDistance(over)} over your target, to avoid busier roads.`,
      );
    }
  }
  // Also where the route went past the target from a busier first route (the 2026-12-10 route review, calm 5: a tight
  // Trailmaxxing target planned at a busier traffic position than Default and said only "over your target, to avoid
  // busier roads"). Not where no route fits: that note says the route is the least stressful one found.
  if (search?.fitted_at != null && search.no_fit !== true && target) {
    notes.push(
      `Your target distance of ${formatDistance(target)} is shorter than the calmest route, so this one uses some busier roads to fit.`,
    );
  }
  return notes.length ? notes.join(" ") : null;
}

/**
 * How far past the rider's target distance a route is (metres), or null where it is
 * within it or there is none (OWNER-DECISIONS 271): the answer's in `calm_search`, a
 * candidate's on the route itself.
 */
export function overTarget(route: Pick<RouteResponse, "calm_search" | "over_target_m">): number | null {
  const over = route.calm_search?.over_target_m ?? route.over_target_m ?? null;
  return over !== null && over > 0 ? over : null;
}

/**
 * What a screen reader hears when the route is past the rider's target distance, or
 * null: a sentence of its own, not a colour (OWNER-DECISIONS 271: always flagged).
 */
export function targetSaid(route: Pick<RouteResponse, "calm_search" | "distance_m">): string | null {
  const target = route.calm_search?.target_distance_m;
  const over = overTarget(route);
  if (!target || over === null) return null;
  return t("{over} over your target of {target}.", { over: formatDistance(over), target: formatDistance(target) });
}

/**
 * The straight-line span past which the calm search does not run: the API's
 * `core.refine.REFINE_MAX_SPAN_M`, which tests/test_plan_constants.py holds
 * this to. Said as a round figure, as PLAN.md has it: "37 mi (60 km)".
 */
export const CALM_SEARCH_MAX_SPAN_M = 60_000;
// (Trailmaxxing at the top of the slider is not held to it: past 19 mi (30 km) it plans leg by leg, OWNER-DECISIONS 256.)

// "The usual route": the planner's first route for this ride type, before any
// calmer-route search (the a11y review's N2: "the router's own route" was an
// internal term). Hills seeking at the top no longer stops the search
// (OWNER-DECISIONS 298(3)), so there is no "seeking" here.
const CALM_SEARCH_LIMITS: Record<string, string> = {
  time: "The calmer-route search ran out of time, so there may be a calmer route than this one.",
  untraceable: "The calmer-route search could not read this route, so this is the usual route for this ride type.",
  span: `The calmer-route search does not run on trips over ${formatRoughDistance(CALM_SEARCH_MAX_SPAN_M)} in a straight line, so this is the usual route for this ride type.`,
  long_ride: "The calmer-route search does not run on long rides, so this is the usual route for this ride type.",
  split: "The calmer-route search could not cut this long trip into legs, so this is the usual route for this ride type.",
};

// Where the server goes on looking on a trip this long (`calm_search.later`, core/calmer_later.py), the search does run:
// after the route shows. A calmer route found takes the line's place ("Calmer route found.").
const CALM_LATER = "The calmer-route search keeps going after the route shows.";
const CROSSING_LATER = "The busy-crossing search keeps going after the route shows.";

function lookingLater(search: CalmSearch | null | undefined): boolean {
  return !!search?.later && (search.limited === "span" || search.limited === "long_ride");
}

/**
 * Below the top of the slider (`calmSearchNote`): the crossing search's stops in one short line each (the owner hates
 * walls of text). The hills seek (`seeking`) says nothing (OWNER-DECISIONS 298(3)), nor do the search's own ends.
 * English, as the rest of this note is (CALM_SEARCH_LIMITS): not yet in the catalogs.
 */
const CROSSING_TOO_LONG = "The search for a way round busy crossings does not run on trips this long.";
const CROSSING_SEARCH_LIMITS: Record<string, string> = {
  time: "The search for a way round busy crossings ran out of time.",
  untraceable: "The search for a way round busy crossings could not read this route.",
  no_route: "No way round the busy crossings was found.",
  span: CROSSING_TOO_LONG,
  long_ride: CROSSING_TOO_LONG,
  split: CROSSING_TOO_LONG,
};

function straightLineNotice(route: Pick<RouteResponse, "distance_m" | "preset">, points: readonly LonLat[]): string | null {
  if (!detour(points, route.distance_m).flagged) return null;
  const head = `This route is ${formatDistance(route.distance_m)} for points ${formatDistance(pathLengthM(points))} apart in straight lines.`;
  if (route.preset === "mass-ride") {
    return (
      `${head} Mass Ride keeps to roadways and skips trails and sidepaths, and many river crossings ` +
      "here are open to bikes only on their sidepath, so it can go a long way round. " +
      "Moving a point, or another ride type, may give a shorter route."
    );
  }
  return `${head} There may be no direct connection nearby; moving a point may help.`;
}

/**
 * The detour notice in few words, for its one line under the route (the owner, 2026-12-15: "Having this text truncate
 * doesn't make sense. Use fewer words if you can."). The whole notice stays in Details and for screen readers. Null in
 * Go where its line is already `detourShort`'s. English, as the notice is.
 */
export function detourLineShort(
  route: Pick<RouteResponse, "distance_m" | "preset" | "detour" | "dials">,
  points: readonly LonLat[],
  goMode = false,
): string | null {
  const view = detourView(route, points);
  if (view === null) return null;
  const found = route.detour;
  if (found && found.basis === "direct_route" && route.preset !== "mass-ride") {
    if (goMode) return null;
    const ratio = ratioText(found.ratio ?? route.distance_m / Math.max(found.reference_m, 1), view.level);
    const head =
      found.avoided_m && found.avoided_m > 0
        ? `${ratio}× as far, to skip ${formatDistance(found.avoided_m)} of busy roads.`
        : `${ratio}× as far as the direct route.`;
    return view.level === "note" ? head : `${head} Lower Traffic for a shorter route.`;
  }
  const ratio = (route.distance_m / Math.max(pathLengthM(points), 1)).toFixed(1);
  return route.preset === "mass-ride"
    ? `${ratio}× the straight line between points: Mass Ride keeps off trails and sidepaths.`
    : `${ratio}× the straight line between points. Moving a point may help.`;
}

/** The notice's words alone (`detourView`'s text), or null. */
export function detourNotice(
  route: Pick<RouteResponse, "distance_m" | "preset" | "detour" | "dials">,
  points: readonly LonLat[],
): string | null {
  return detourView(route, points)?.text ?? null;
}

/**
 * The detour notice as a screen reader hears it with the route: its tier in a
 * word and how much longer, in a sentence (a11y review of integrate-2, 4.1.3:
 * a rider moving the slider to the top was not told the route is 2.4 times the
 * direct distance). "times", not "×", which is read as "multiplication sign".
 * The notice itself, with its advice, is in the summary.
 */
export function detourSaid(
  route: Pick<RouteResponse, "distance_m" | "preset" | "detour" | "dials">,
  points: readonly LonLat[],
): string | null {
  const view = detourView(route, points);
  if (view === null) return null;
  const found = route.detour;
  if (found && found.basis === "direct_route" && route.preset !== "mass-ride" && found.level !== null) {
    const ratio = found.ratio ?? route.distance_m / Math.max(found.reference_m, 1);
    const tier = { note: t("Note"), warning: t("Warning"), strong: t("Strong warning") }[found.level];
    return t("{tier}: {ratio} times the direct distance, {extra} longer.", { tier, ratio: ratioText(ratio, found.level), extra: formatDistance(found.extra_m) });
  }
  // The straight-line notice: its first sentence says it.
  return `Warning: ${view.text.split(". ")[0].replace(/^This/, "this").replace(/\.$/, "")}.`;
}

/** "2 very high stress junctions", or null when there are none (or the API did not say). */
export function redJunctionsSaid(route: Pick<RouteResponse, "intersections">): string | null {
  const red = (route.intersections ?? []).filter((junction) => junction.severity === "red").length;
  if (red === 0) return null;
  return red === 1 ? t("1 very high stress junction.") : t("{count} very high stress junctions.", { count: red });
}

/**
 * Which route of several is said (lib/candidates.ts announceHow): `chosen` when the
 * rider picked one of the routes to choose from, `others` on arrival with more than
 * one (how many more there are).
 */
export interface AnnounceHow {
  /** `name`: Go's "More direct" or "Calmer" (lib/neighbours.ts), said by its name rather than its rank. */
  chosen?: { rank: number; of: number; name?: string };
  others?: number;
}

/**
 * What a screen reader hears when a route arrives, or when the rider chooses one
 * of the routes to choose from (nothing was planned then, so it is not "Route
 * planned"; the a11y review's N4): the figures, then the detour's tier, the very
 * high stress junctions, the target and the loop when there are any, and on
 * arrival how many other routes there are to choose from (the summary has the rest).
 */
export function announceRoute(route: RouteResponse, points: readonly LonLat[] = [], how: AnnounceHow = {}): string {
  const head = how.chosen
    ? how.chosen.name
      ? t("{name} route chosen: ", { name: how.chosen.name })
      : t("Route {rank} of {of} chosen: ", { rank: how.chosen.rank, of: how.chosen.of })
    : t("Route planned: ");
  // A transit trip: its scheduled total and the comparison, in brief; the steps are in the panel's list.
  const transit = transitSaid(route);
  if (transit) return transit;
  const bikeshare = bikeshareSaid(route);
  if (bikeshare) {
    return [bikeshare, detourSaid(route, points), redJunctionsSaid(route)].filter(Boolean).join(" ");
  }
  const figures =
    head +
    // The units in words (the a11y review's a11y-6): "mi", "h" and a bare "m" were read as letters or as minutes.
    t("{distance}, {time} moving time, climb {climb}.", { distance: formatDistanceSpoken(route.distance_m), time: formatDurationSpoken(route.duration_s), climb: formatClimbSpoken(route.climb_m) });
  const others = !how.chosen && how.others ? othersSaid(how.others) : null;
  // A Mass Ride's rider-marked hazards (FOLLOWUP-MASSRIDE-MAP part 3, 325: "announced"), after the junctions.
  return [figures, movedPointsNote(route, points), walkInNote(route), noviceWalksNote(route), outsideDcNote(route), detourSaid(route, points), redJunctionsSaid(route), hazardsSaid(route), roadHazardsSaid(route), steepGradesSaid(route), targetSaid(route), loopNote(route), mtbSaid(route.mtb), easyMtbNote(route)?.text ?? null, offRoadMapNote(route)?.text ?? null, barrierNote(route)?.text ?? null, roadBikeNote(route), others]
    .filter(Boolean)
    .join(" ");
}

/**
 * What the planner says of a trip point it moved (the API's `moved_points`): one inside the National Zoo
 * goes to the bike racks by the Harvard Street entrance (OWNER-DECISIONS 291(4)), so the route does not end
 * where the rider put it. Shown in the route view and said with the route (REBUILD-BUNDLE spec review S4).
 * "End: This point is inside the National Zoo, ... The route goes to the racks." Null where none moved.
 */
export function movedPointsNote(route: Pick<RouteResponse, "moved_points" | "point_notes" | "loop">, points: readonly LonLat[] = []): string | null {
  // With them, the notes on a stop or the end (the API's `point_notes`; the owner, 2026-10-29): "End: This end point
  // is not typically open to the public, make sure you're authorized to go here." In point order.
  const noted = [...(route.moved_points ?? []), ...(route.point_notes ?? [])].sort((a, b) => a.index - b.index);
  if (noted.length === 0) return null;
  // Each point as the points list and the map name it.
  const names = namePoints(points, VIA_MARKS.isVia, !!route.loop);
  return noted.map(({ index, note }) => pointNoted(names[index], index, note)).join(" ");
}

/** "End: <note>", "Stop 2: <note>", "Start: <note>", in the app's language (the v0.15.0 end review). */
function pointNoted(point: PointNaming | undefined, index: number, note: string): string {
  if (point?.role === "start") return t("Start: {note}", { note });
  if (point?.role === "end") return t("End: {note}", { note });
  if (point?.role === "via") return t("Via point: {note}", { note });
  return t("Stop {number}: {note}", { number: point?.number ?? index, note });
}

/**
 * What the planner says of the walks at the route's ends where the ride stops short of the point (the API's
 * `walk_in`; the owner, 2026-10-17: "let them route there, but switch to walk mode"): "Walk your bike the last
 * 300 ft (90 m) to your destination." Null where the ride reaches both ends.
 */
export function walkInNote(route: Pick<RouteResponse, "walk_in">): string | null {
  const walks = route.walk_in;
  if (!walks) return null;
  const said: string[] = [];
  if (walks.start) said.push(t("Walk your bike {distance} to where the ride starts.", { distance: formatDistance(walks.start.distance_m) }));
  if (walks.end) said.push(t("Walk your bike the last {distance} to your destination.", { distance: formatDistance(walks.end.distance_m) }));
  return said.length ? said.join(" ") : null;
}

/**
 * The walks as the route's note line shows them, short enough for a phone's line (the audit's P14: the whole sentence
 * was cut off at "to your destin…"): "Walk the last 300 ft (90 m)". The whole sentence stays for screen readers and Info.
 */
export function walkInShort(route: Pick<RouteResponse, "walk_in">): string | null {
  const walks = route.walk_in;
  if (!walks) return null;
  const shown: string[] = [];
  if (walks.start) shown.push(t("Walk {distance} to the start", { distance: formatDistance(walks.start.distance_m) }));
  if (walks.end) shown.push(t("Walk the last {distance}", { distance: formatDistance(walks.end.distance_m) }));
  return shown.length ? shown.join(" · ") : null;
}

/**
 * Novice and Nervous's walks past a short busy stretch (v0.11.0; core.novice_walks; the owner, 2026-10-21: "walk a
 * bike on sidewalk mode should definitely be a consideration"): "Walk your bike on the sidewalk along Redland Road,
 * 0.2 mi (0.3 km)." or, for more than one, "Walk your bike on the sidewalk past 2 busy stretches, 0.5 mi (0.8 km)."
 * Null where none is walked.
 */
export function noviceWalksNote(route: Pick<RouteResponse, "novice">): string | null {
  const walks = route.novice?.walks ?? [];
  if (!walks.length) return null;
  const metres = walks.reduce((sum, walk) => sum + walk.distance_m, 0);
  if (walks.length === 1) return t("Walk your bike on the sidewalk along {road}, {distance}.", { road: walks[0].road ?? t("a busy road"), distance: formatDistance(metres) });
  return t("Walk your bike on the sidewalk past {count} busy stretches, {distance}.", { count: walks.length, distance: formatDistance(metres) });
}

/** "2 other routes to choose from, under Routes to choose from." */
export function othersSaid(others: number): string {
  return others === 1
    ? t("1 other route to choose from, under Routes to choose from.")
    : t("{count} other routes to choose from, under Routes to choose from.", { count: others });
}

/**
 * What the route summary says of the Hills slider's search for climbs, or null where
 * it did not look. "calm_first": at the top of the traffic slider the stress order
 * and the target still decide, and climbing only breaks ties (OWNER-DECISIONS 298(3)).
 */
export function seekNote(seek: RouteResponse["hills_seek"]): string | null {
  if (!seek) return null;
  switch (seek.limited) {
    case "calm_first":
      return "At this Traffic setting, looking for climbs only chooses between equally calm routes, preferring the one that climbs more.";
    case "two_points":
      return "Looking for climbs works on routes with just a start and an end; this one has stops, so it is the fastest route.";
    case "loop":
      return t("Looking for climbs works on routes from a start to a different end; on a loop, this is the fastest route.");
    case "long_ride":
      return `Looking for climbs is done only when the start and end are within ${formatRoughDistance(SEEK_MAX_SPAN_M)} of each other; this is the fastest route.`;
    case "timed_out":
      return "Looking for climbs took too long this time; this is the fastest route.";
  }
  const said =
    seek.chosen === 0
      ? `None of the ${seek.candidates - 1} alternatives climbed more within the distance allowed; this is the fastest route.`
      : `Chose a route with ${formatClimb(seek.extra_climb_m)} more climbing for ${formatDistance(seek.extra_distance_m)} more distance, from ${seek.candidates} routes compared.`;
  return [said, climbsRiddenNote(seek.climbs ?? []), climbSeekNote(seek)].filter(Boolean).join(" ");
}

/**
 * The categorised climbs the route rides, named (FOLLOWUP-HILL-SEEK, OWNER-DECISIONS 205): "It rides 1
 * climb: Category 4 climb, 0.8 miles (1.3 km) at 5.0%, 262 ft (80 m) gained." Empty for none.
 */
export function climbsRiddenNote(climbs: readonly HillClimb[]): string {
  if (climbs.length === 0) return "";
  const count = `${climbs.length} ${climbs.length === 1 ? "climb" : "climbs"}`;
  return `It rides ${count}: ${climbs.map((c) => c.text).join("; ")}.`;
}

/**
 * What limited the hill seek, if anything: the server had no Climbs layer file, so it did not look past the
 * router's own routes; or its time ran out, so only some routes through nearby climbs were compared.
 */
function climbSeekNote(seek: NonNullable<RouteResponse["hills_seek"]>): string {
  switch (seek.climb_seek?.limited) {
    case "no_climbs":
      return "The Climbs layer is not available on this server, so only the router's own routes were compared.";
    case "time":
      return "Looking for routes through nearby climbs took too long; only some were compared.";
    default:
      return "";
  }
}

/**
 * What the route summary says of "fine with hills" (FOLLOWUP-HILLS-TOLERATE, OWNER-DECISIONS 242),
 * or null where the slider was not there. "calm_first": at the top of the traffic slider the
 * stress order decides and climbing counts only as the time it takes.
 */
export function tolerateNote(tolerate: RouteResponse["hills_tolerate"]): string | null {
  if (!tolerate) return null;
  switch (tolerate.limited) {
    case "calm_first":
      return "At this Traffic setting the calmest route decides; climbing counts as the time it takes.";
    case "two_points":
      return "Fine with hills compares routes with just a start and an end; this one has stops, so it is the usual route.";
    case "loop":
      return t("Fine with hills compares routes from a start to a different end; on a loop, this is the usual route.");
    case "long_ride":
      return `Fine with hills compares routes only when the start and end are within ${formatRoughDistance(AVOID_MAX_SPAN_M)} of each other; this is the usual route.`;
    case "timed_out":
      return "Comparing routes for fine with hills took too long this time; this is the usual route.";
  }
  if (tolerate.chosen === 0) {
    const others = tolerate.candidates - 1;
    if (others < 1) return "The router offered no other route to compare; this is the usual route.";
    if (others === 1) return "The one alternative was not quicker with climbing counted for less, or it was busier; this is the usual route.";
    return `None of the ${others} alternatives were quicker with climbing counted for less, or they were busier; this is the usual route.`;
  }
  const climb =
    tolerate.extra_climb_m > 0 ? `with ${formatClimb(tolerate.extra_climb_m)} more climbing` : "with no more climbing";
  // "More direct" only where it is shorter; a longer pick won on time with climbing counted for less.
  const lead =
    tolerate.extra_distance_m < 0
      ? `Chose a more direct route, ${formatDistance(-tolerate.extra_distance_m)} shorter`
      : `Chose a route that is quicker with climbing counted for less, ${formatDistance(tolerate.extra_distance_m)} longer`;
  return `${lead}, ${climb}, from ${tolerate.candidates} routes compared.`;
}

/** How long a plan runs before "Still planning" is said, once (the a11y review's SF1). */
export const STILL_PLANNING_AFTER_MS = 3000;

/**
 * What the status line says once a plan has run STILL_PLANNING_AFTER_MS: that it is
 * still going, and at the calm end of the traffic slider (where a plan takes up to
 * half a minute, LONG-CALM) why.
 */
export function stillPlanningSaid(preset: string, dials: { stress: number } | undefined): string {
  const calm = preset !== "mass-ride" && (dials?.stress ?? 0) > STRESS_TODAYS_TOP;
  return calm ? "Still planning. Calm routes at this setting can take up to half a minute." : "Still planning.";
}

/**
 * A point's name in the list: Start, Stop 1, Stop 2, ..., End. In a loop the rider chose
 * (OWNER-DECISIONS 374) the ride finishes at the start, so the first point is
 * "Start and finish" and every other point is a stop, never the end.
 */
export function pointName(index: number, count: number, loop = false): string {
  if (index === 0) return loop ? LOOP_START_NAME : "Start";
  if (!loop && index === count - 1 && count > 1) return "End";
  return `Stop ${index}`;
}

export { LOOP_START_NAME };

/**
 * What the route summary says where the router would not read some legs (the API's `unrated_m`, review
 * 2026-12-02 R1): their traffic stress, junctions and street names are not known, rather than shown only as
 * "not rated" on the map. Null where every leg was read.
 */
export function unratedNote(route: Pick<RouteResponse, "unrated_m">): string | null {
  const metres = route.unrated_m ?? 0;
  if (metres <= 0) return null;
  return t("{distance} of this route could not be read for traffic stress, so it shows as not rated, with no junctions or street names there.", {
    distance: formatDistance(metres),
  });
}
