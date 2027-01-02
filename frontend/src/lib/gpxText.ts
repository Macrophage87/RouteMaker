/** What the GPX section says, and the export's name and description. */
import { climbKnown } from "./climbKnown.ts";
import type { RouteProfile, RouteResponse } from "./api.ts";
import { haversineM, type LonLat } from "./geo.ts";
import { t, tEs } from "./i18n.ts";
import { WHENS, carryingWords, fitSharpTurnWeight, fitTrailLevel, fitTurnSeconds, fitBendWeight, fitWaitWeight, hillsWords, offersAtvTrails, offersAvoidFerries, offersEasyMtb, offersPaved, offersStopsAndTurns, seeksClimbs, stressWords, whenInSentence } from "./dials.ts";
import type { ExportDials, GpxExport } from "./gpx.ts";
import { JOIN_GAP_M, type ImportNote, type ImportedPlan } from "./gpxPlan.ts";
import { isMtb } from "./mtbMode.ts";
import { presetSaid, rideIdOf, type PresetId } from "./presets.ts";
import { gpxDescriptionText } from "./routeDescription.ts";
import { FIDELITY_WITHIN_M, type Fidelity } from "./trackMatch.ts";
import { formatClimb, formatDistance, milesFigure } from "./format.ts";

type ExportedRoute = Pick<
  RouteResponse,
  "preset" | "distance_m" | "climb_m" | "descent_m" | "geometry" | "attribution"
> &
  Partial<Pick<RouteResponse, "dials" | "description" | "description_overview" | "profile">>;

// US units first, metric in brackets (owner decision), in everything the
// file and this section say: the app's one formatter (format.ts).
const mi = milesFigure;

/** "4.7 mi (7.6 km)". */
export const milesText = formatDistance;

/** "266 ft (81 m)". */
export const feetText = formatClimb;

export function exportName(route: Pick<RouteResponse, "preset" | "distance_m" | "dials">): string {
  return tEs("{type} route, {distance}", { type: presetSaid(rideIdOf(route.preset, route.dials)), distance: milesText(route.distance_m) });
}

export function exportFileName(route: Pick<RouteResponse, "preset" | "distance_m">): string {
  return `routemaker-${route.preset}-${mi(route.distance_m).replace(".", "_")}mi.gpx`;
}

export function exportDescription(route: Pick<RouteResponse, "preset" | "distance_m" | "climb_m" | "descent_m"> & Partial<Pick<RouteResponse, "dials" | "profile" | "offline">>): string {
  const said = { type: presetSaid(rideIdOf(route.preset, route.dials)), distance: milesText(route.distance_m) };
  return climbKnown(route)
    ? tEs("{type}. {distance}, climb {climb}, descent {descent}. Planned with RouteMaker.", { ...said, climb: feetText(route.climb_m), descent: feetText(route.descent_m) })
    : tEs("{type}. {distance}. Planned with RouteMaker.", said);
}

/** The ride type and the sliders the route was planned with, in words (rte/desc). */
export function rideText(route: Pick<RouteResponse, "preset"> & Partial<Pick<RouteResponse, "dials">>): string {
  const head = t("Ride type: {type}.", { type: presetSaid(rideIdOf(route.preset, route.dials)) });
  const d = route.dials;
  if (!d) return head;
  const when = WHENS.find((w) => w.id === d.when)?.label;
  return (
    `${head} ${t("Traffic slider {value} of 100 ({words})", { value: d.stress, words: stressWords(d.stress) })}; ` +
    t("hills slider {value} ({words})", { value: d.hills, words: hillsWords(d.hills, seeksClimbs(route.preset)) }) +
    (when ? `; ${t("ride time {when}", { when: whenInSentence(when) })}` : "") +
    (d.carrying ? `; ${carryingWords(d.carrying)}` : "") +
    (d.assist && rideIdOf(route.preset, d) === route.preset ? `; ${t("electric assist")}` : "") +
    // "Keep to roads, not trails" (OWNER-DECISIONS 463); Mass Ride always keeps to roads, so it is not said there.
    (d.trails_off === true && route.preset !== "mass-ride" ? `; ${t("roads only, no trails")}` : "") +
    "."
  );
}

/**
 * The elevation at each vertex of `line` from the route's profile, for the
 * GPX track's <ele>. The profile is sampled by distance along the route as the
 * router measured it, so each vertex's distance along the line is scaled to
 * the profile's length and the two samples either side of it are interpolated.
 * Null where either of those samples has no elevation (a leg the router had
 * none for), and all null without a profile. The figures are the router's
 * (the same ones the elevation chart draws), in metres, as GPX requires.
 */
export function elevationsAlong(
  line: readonly LonLat[],
  profile: Pick<RouteProfile, "m" | "elevation_m"> | null | undefined,
): (number | null)[] {
  const none = () => line.map(() => null);
  if (!profile || profile.m.length < 2 || profile.m.length !== profile.elevation_m.length || line.length === 0) return none();
  if (!profile.elevation_m.some((e) => e !== null)) return none();
  const along: number[] = [0];
  for (let i = 1; i < line.length; i += 1) along.push(along[i - 1] + haversineM(line[i - 1], line[i]));
  const lineM = along[along.length - 1];
  const first = profile.m[0];
  const profileM = profile.m[profile.m.length - 1] - first;
  const scale = lineM > 0 ? profileM / lineM : 0;
  const out: (number | null)[] = [];
  let j = 0;
  for (const d of along) {
    const at = first + d * scale;
    // Advance to the last sample at or before `at` (the walk only moves forward).
    while (j < profile.m.length - 2 && profile.m[j + 1] <= at) j += 1;
    const m0 = profile.m[j];
    const m1 = profile.m[j + 1];
    const e0 = profile.elevation_m[j];
    const e1 = profile.elevation_m[j + 1];
    if (at <= m0 || m1 <= m0) {
      out.push(e0);
    } else if (at >= m1) {
      out.push(e1);
    } else if (e0 === null || e1 === null) {
      out.push(null);
    } else {
      out.push(e0 + ((e1 - e0) * (at - m0)) / (m1 - m0));
    }
  }
  return out;
}

/**
 * The export of the route shown, planned through `points`. `loop` is
 * whether that route was planned as a loop the rider chose (App's
 * routedLoop, from loop.loopStops; OWNER-DECISIONS 374), not the live toggle
 * and not the API's echoed `dials.loop`, which is also true for a ride that
 * ends on its start with the toggle off; such a ride keeps Start and End.
 * Mass Ride has no loop. `federal` is a Mass Ride's federal-land lines
 * (lib/federalStops.ts federalLines, item 239), carried in the description.
 */
export function exportOf(route: ExportedRoute, points: readonly LonLat[], loop = false, federal: readonly string[] = [], vias: readonly number[] = [], names: ReadonlyMap<number, string> = new Map(), details: ReadonlyMap<number, string> = new Map()): GpxExport {
  const waits = route.dials ? fitWaitWeight(route.preset as PresetId, route.dials.wait_weight) : undefined;
  const sharp = route.dials ? fitSharpTurnWeight(route.preset as PresetId, route.dials.sharp_turn_weight) : undefined;
  const turns = route.dials ? fitTurnSeconds(route.preset as PresetId, route.dials.turn_cost_s) : undefined;
  const bends = route.dials ? fitBendWeight(route.preset as PresetId, route.dials.bend_weight) : undefined;
  const level = route.dials
    ? fitTrailLevel(route.preset as PresetId, { mtbLevel: route.dials.mtb_level ?? undefined, easyMtb: route.dials.easy_mtb, paved: route.dials.paved })
    : undefined;
  const dials: ExportDials | undefined = route.dials
    ? {
        stress: route.dials.stress,
        hills: route.dials.hills,
        when: route.dials.when,
        carrying: route.dials.carrying,
        assist: route.dials.assist === true,
        ...(route.dials.trails_off === true && route.preset !== "mass-ride" ? { trailsOff: true } : {}),
        // Easy MTB trails, as the link carries it (easymtb=1): without it the file reopens off the MTB trails.
        ...(route.dials.easy_mtb === true && offersEasyMtb(route.preset as PresetId) ? { easyMtb: true } : {}),
        // Paved only (the Surface setting, or the All paved option), as the link carries it (paved=1).
        ...(route.dials.paved === true && offersPaved(route.preset as PresetId) ? { paved: true } : {}),
        ...(route.dials.avoid_ferries === true && offersAvoidFerries(route.preset as PresetId) ? { avoidFerries: true } : {}),
        ...(level !== undefined ? { mtbLevel: level } : {}),
        ...(isMtb(route.preset as PresetId) && route.dials.mtb_preferred ? { mtbPreferred: route.dials.mtb_preferred } : {}),
        // Mountain Bike's ATV trails, as the link carries it (atv=1).
        ...(route.dials.atv_trails === true && offersAtvTrails(route.preset as PresetId) ? { atvTrails: true } : {}),
        ...(route.dials.out_and_back === true ? { outAndBack: true } : {}),
        // Plan's Fewer turns and wait weight, as the link carries them (fewerturns=1, waits=N).
        ...(route.dials.fewer_turns === true && offersStopsAndTurns(route.preset as PresetId) ? { fewerTurns: true } : {}),
        ...(turns !== undefined ? { turnSeconds: turns } : {}),
        ...(bends !== undefined ? { bendWeight: bends } : {}),
        ...(waits !== undefined ? { waitWeight: waits } : {}),
        ...(sharp !== undefined ? { sharpTurnWeight: sharp } : {}),
      }
    : undefined;
  return {
    name: exportName(route),
    description: exportDescription(route),
    attribution: route.attribution,
    preset: route.preset,
    ...(dials ? { dials } : {}),
    rideText: rideText(route),
    ...(gpxDescriptionText(route, federal) ? { routeText: gpxDescriptionText(route, federal) } : {}),
    planPoints: points,
    ...(vias.length ? { vias } : {}),
    ...(names.size ? { stopNames: names } : {}),
    ...(details.size ? { stopDetails: details } : {}),
    ...(loop && route.preset !== "mass-ride" ? { loop: true } : {}),
    geometry: route.geometry.coordinates,
    ...(route.profile ? { elevations: elevationsAlong(route.geometry.coordinates, route.profile) } : {}),
  };
}

function percent(share: number): number {
  // Never "100%" for a share that is not all, nor "0%" for one that is not none.
  const p = Math.round(share * 100);
  if (p === 100 && share < 1) return 99;
  if (p === 0 && share > 0) return 1;
  return p;
}

/** Most waypoint names said in the line; the rest are counted. */
export const WAYPOINT_NAMES_SAID = 8;

/** "3 waypoints on the map: Coffee, Water, Summit." The names are the file's, cleaned (gpxPlan.ts). */
export function waypointsShownText(names: readonly string[]): string {
  const said = names.slice(0, WAYPOINT_NAMES_SAID).join(", ");
  const more = names.length > WAYPOINT_NAMES_SAID ? `, and ${names.length - WAYPOINT_NAMES_SAID} more` : "";
  return `${names.length === 1 ? "1 waypoint" : `${names.length} waypoints`} on the map: ${said}${more}.`;
}

function noteText(note: ImportNote): string {
  switch (note.kind) {
    case "outside":
      return `${percent(note.share)}% left out: outside the map's area.`;
    case "joined":
      return `${note.parts} parts joined into one route.`;
    case "far-parts":
      return note.count === 1
        ? `1 part left out: over ${milesText(JOIN_GAP_M)} from the longest part.`
        : `${note.count} parts left out: over ${milesText(JOIN_GAP_M)} from the longest part.`;
    case "waypoints-unused":
      return note.count === 1
        ? "1 waypoint not shown: no name, outside the map's area, or too many."
        : `${note.count} waypoints not shown: no name, outside the map's area, or too many.`;
    case "waypoints-shown":
      return waypointsShownText(note.names);
    case "skipped":
      return note.count === 1
        ? "1 point skipped: no usable position."
        : `${note.count} points skipped: no usable position.`;
    case "preset-gone":
      return `Its ride type "${note.id}" is no longer offered.`;
    case "dense-route":
      return `${note.count} route points, too many for a plan: followed as a track.`;
  }
}

/** Lines about an opened file, one fact each: what it became, and anything left out. */
export function importSentences(plan: ImportedPlan): string[] {
  const named = plan.name ? `"${plan.name}"` : "The file";
  const count = plan.points.length;
  const head =
    plan.source === "track"
      ? // No count: fitting adds points after this is said (GpxPanel), and the list shows them.
        `${named}: a ${milesText(plan.referenceM)} track.`
      : plan.source === "route"
        ? `${named}: ${count} route points${plan.preset ? `, as ${presetSaid(rideIdOf(plan.preset, plan.dials))}` : ""}.`
        : `${named}: no track or route. Its ${count} waypoints are the plan, in order.`;
  return [head, ...plan.notes.filter((note) => note.kind !== "preset-gone").map(noteText)];
}

/**
 * The notice for a file whose ride type the planner no longer offers: it
 * opened as Default instead (gpxPlan.ts). Shown as a notice, not a hint.
 */
export function presetNotice(plan: Pick<ImportedPlan, "notes">): string | null {
  for (const note of plan.notes) {
    if (note.kind === "preset-gone") {
      return `Its ride type, "${note.id}", is no longer offered. Opened as ${presetSaid("default")}.`;
    }
  }
  return null;
}

/**
 * Below either share the route is said to differ from the file. Measured on
 * the reference routes (PUBLIC-GPX report): the planner reproduces most
 * tracks at 90% and more; below that there is a stretch the rider will want
 * to look at.
 */
export const FIDELITY_WARN_BELOW = 0.9;

export interface FidelityNotice {
  warn: boolean;
  /** One fact a line. */
  lines: string[];
}

export function fidelityNotice(f: Fidelity, followedAs?: PresetId, exactly = false): FidelityNotice {
  const followed = percent(f.trackCovered);
  const onTrack = percent(f.routeOnTrack);
  const head = `The route follows ${followed}% of the file's track, within ${feetText(FIDELITY_WITHIN_M)}`;
  const close = f.trackCovered >= FIDELITY_WARN_BELOW && f.routeOnTrack >= FIDELITY_WARN_BELOW;
  // The route is the file's own line (core/follow.py): it parts from it only where the ride type cannot ride it.
  if (followedAs) {
    const as = presetSaid(followedAs);
    if (close) return { warn: false, lines: [`The route follows the file's track, rated for ${as}.`] };
    const why = exactly ? `no way there for ${as}` : `no way there for ${as}, or bikes may not ride it`;
    return { warn: true, lines: [`${head}.`, `Rated for ${as}.`, "The faint line is the file's track.", `Where they part: ${why}.`] };
  }
  if (close) return { warn: false, lines: [`${head}.`] };
  return {
    warn: true,
    lines: [
      `${head}.`,
      ...(f.routeOnTrack < FIDELITY_WARN_BELOW ? [`${100 - onTrack}% of the route is off the track.`] : []),
      "The faint line is the file's track.",
      "To match it, move or add points, or try another ride type.",
    ],
  };
}

/**
 * Where a followed file rides against one-way traffic (core/follow.py `against_traffic`), by street, the first three
 * named: the route goes round it there, or follows it in the manual mode (`exactly`). Null where there is none.
 */
export function againstTrafficNotice(
  stretches: readonly { name: string | null; distance_m: number }[] | null | undefined,
  exactly = true,
): string[] | null {
  if (!stretches?.length) return null;
  const said = stretches.slice(0, 3).map((s) => `${s.name ?? "an unnamed street"} (${formatDistance(s.distance_m)})`);
  if (stretches.length > 3) said.push(`${stretches.length - 3} more`);
  const list = said.length > 1 ? `${said.slice(0, -1).join(", ")} and ${said.at(-1)}` : said[0];
  return [`The file rides against one-way traffic on ${list}.`, exactly ? "The route follows it there: take care." : "The route goes around it there."];
}

/** Plan's manual mode for an opened file (Stephen 2026-10-17, a road the police close for a parade). */
export const FOLLOW_EXACT_SAID = "Follow the file exactly, even where bikes may not ride";
export const FOLLOW_EXACT_HINT = [
  "Rides against one-way traffic and on roads closed to bikes, where the file does.",
  "Use it only where those roads are closed for your ride, such as an escorted parade.",
];

/**
 * What fitting took out (gpxPlan.ts, nextFitStep): points the route could
 * reach only by looping round or riding out and back, where the file goes a
 * way the ride type does not ride (a trail on Mass Ride, a one-way against
 * its traffic).
 */
export function prunedNotice(count: number): string {
  const points = count === 1 ? "1 point" : `${count} points`;
  return `Took out ${points}: this ride type does not ride the file's way there.`;
}
