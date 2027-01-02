/**
 * An opened GPX file as a plan the editor can change: at most 25 points
 * inside the coverage box, which the router then joins.
 *
 * PLAN.md, Import: a GPX route with at most 25 route points is routed through
 * those points; a denser route, and any track, is a line to follow. The plan
 * is for map matching on the server (a worker job with a progress endpoint).
 * Signed out, the file is not uploaded and there is no job, so a track becomes a
 * handful of via points chosen from its shape (trackMatch.ts), and the page
 * measures and says how closely the rerouted line follows the file.
 *
 * Chosen by measurement on the fifteen reference routes (PUBLIC-GPX report):
 * the track's 15 most significant corners first, then up to three rounds
 * that each add up to 5 points where the routed line missed the track, while
 * less than 97% of it is followed within 30 m and there is room under 25.
 * Corners beat points placed mid-block between them, and routing-led rounds
 * beat spending all 25 points on shape at once, most on the long trail rides.
 */
/**
 * The points an opened file is planned through, kept at the 25 the fifteen reference routes were measured with,
 * though a plan may now hold up to MAX_POINTS (geo.ts): the rounds above, not the room, end the fitting.
 */
export const IMPORT_MAX_POINTS = 25;
export const IMPORT_START_POINTS = 15;
export const REFINE_ROUNDS = 3;
export const REFINE_ADD = 5;
export const REFINE_GOAL = 0.97;
import { haversineM, knownOutside, type LonLat } from "./geo.ts";
import { PLAN_TYPE_PREFIX, parseDialsComment, type GpxFile, type GpxPoint, type GpxRoute } from "./gpx.ts";
import { fitMtbLevel, isMtb } from "./mtbMode.ts";
import { DEFAULT_PRESET, resolvePreset, type PresetId } from "./presets.ts";
import { fitSharpTurnWeight, fitTurnSeconds, fitBendWeight, fitWaitWeight, isCarrying, isWhen, fitTrailLevel, offersAtvTrails, offersAvoidFerries, offersBike, offersEasyMtb, offersPaved, offersStopsAndTurns, type Dials } from "./dials.ts";
import { filled, type Phrase } from "./gpxParse.ts";
import { cumulative, dedupe, fidelity, placesAlong, refineVias, significantIndexes, viaPoints, type Fidelity } from "./trackMatch.ts";

/** On the map, or not yet known to be off it (a file opened before the site has said which areas it serves). */
const onMap = (point: LonLat): boolean => !knownOutside(point);

/** Most vertices the reference line keeps for drawing and measuring. */
export const REFERENCE_MAX_VERTICES = 5000;
/** Metres the reference line may depart from the file's own line. */
export const REFERENCE_TOLERANCE_M = 2;
/**
 * Largest gap, in metres, between one part of a file's line and the next that
 * is still joined into one line: half a mile (805 m). A GPS dropout under a
 * bridge or a paused recording resumes close by; a gap wider than this is a
 * different ride, or the far side of a stretch outside the coverage box, and
 * following the straight jump across it as track froze the page (PLAN.md, the
 * GPX far-apart-parts import fix).
 */
export const JOIN_GAP_M = 805;

/** Most named waypoints an opened file marks on the map; past these they are counted, not drawn. */
export const WAYPOINT_MARKS_MAX = 50;
/** Longest waypoint name kept, in characters. */
export const WAYPOINT_NAME_MAX = 60;

/** A waypoint the file names, marked on the map at its position. */
export interface WaypointMark {
  at: LonLat;
  name: string;
}

/**
 * A file's waypoint name as plain text: control, zero-width and direction-override characters become spaces,
 * runs of space one, and it is cut to WAYPOINT_NAME_MAX characters. It is only ever text (a map label drawn
 * on the canvas, and page text React escapes), never markup.
 */
/** Control, zero-width, line-separator and direction characters, by code point (written as numbers on purpose). */
const INVISIBLE = new RegExp(
  `[${[
    [0x00, 0x1f],
    [0x7f, 0x9f],
    [0x200b, 0x200f],
    [0x2028, 0x202e],
    [0x2060, 0x2069],
    [0xfeff, 0xfeff],
  ]
    .map(([a, b]) => `\\u{${a.toString(16)}}-\\u{${b.toString(16)}}`)
    .join("")}]`,
  "gu",
);

export function cleanWaypointName(raw: string | undefined): string {
  if (!raw) return "";
  const plain = raw
    .replace(INVISIBLE, " ")
    .replace(/\s+/g, " ")
    .trim();
  return Array.from(plain).slice(0, WAYPOINT_NAME_MAX).join("").trim();
}

/**
 * The named points to mark: the file's waypoints when they are not the plan, and a route's named points when
 * the plan followed a track instead, inside the area, each place and name once, at most WAYPOINT_MARKS_MAX.
 * `unused` counts the file's waypoints neither the plan nor marked.
 */
export function waypointMarks(file: GpxFile, source: ImportedPlan["source"], routeUsed: GpxRoute | undefined): { marks: WaypointMark[]; unused: number } {
  const marks: WaypointMark[] = [];
  const seen = new Set<string>();
  let fromWaypoints = 0;
  const take = (p: GpxFile["waypoints"][number], waypoint: boolean) => {
    const name = cleanWaypointName(p.name);
    const at: LonLat = [p.lon, p.lat];
    if (!name || !onMap(at) || marks.length >= WAYPOINT_MARKS_MAX) return;
    const key = `${p.lon},${p.lat},${name}`;
    if (seen.has(key)) return;
    seen.add(key);
    marks.push({ at, name });
    if (waypoint) fromWaypoints += 1;
  };
  if (source !== "waypoints") for (const p of file.waypoints) take(p, true);
  for (const route of file.routes) if (route !== routeUsed) for (const p of route.points) take(p, false);
  return { marks, unused: source === "waypoints" ? 0 : file.waypoints.length - fromWaypoints };
}

export type ImportNote =
  | { kind: "outside"; share: number }
  | { kind: "joined"; parts: number }
  /** Parts lying more than JOIN_GAP_M from the part followed, left out rather than joined to it. */
  | { kind: "far-parts"; count: number }
  /** Waypoints neither the plan's points nor marked on the map: no name, outside the area, or past the cap. */
  | { kind: "waypoints-unused"; count: number }
  /** Named waypoints (and a followed route's named points) marked on the map, by name. */
  | { kind: "waypoints-shown"; names: string[] }
  | { kind: "skipped"; count: number }
  | { kind: "dense-route"; count: number }
  /** The file names a RouteMaker ride type the planner no longer offers; it opens as Default. */
  | { kind: "preset-gone"; id: string };

export interface ImportedPlan {
  points: LonLat[];
  /** The ride type a RouteMaker export names (Default for one no longer offered), or null. */
  preset: PresetId | null;
  /** The sliders a RouteMaker export was planned with, as far as the file says them; checked by fitDials. */
  dials?: Partial<Dials>;
  /** The names the file gives the plan's points, index for index (undefined where it gives none). */
  pointNames?: Array<string | undefined>;
  /** The stops' details by index, from a RouteMaker export alone: another app's descriptions are not the rider's. */
  pointDetails?: ReadonlyMap<number, string>;
  /** What the points came from. */
  source: "route" | "track" | "waypoints";
  /** The file's line inside the coverage box, simplified for drawing; empty when the file has none. */
  reference: LonLat[];
  /** Length of the file's line inside the coverage box, in metres. */
  referenceM: number;
  name?: string;
  notes: ImportNote[];
  /** The file's named waypoints not used as the plan's points, marked on the map (at most WAYPOINT_MARKS_MAX). */
  marks?: WaypointMark[];
  /**
   * The file's line snapped to the map's ways (POST /api/match, lib/gpxMatch.ts), which fitting then follows in
   * place of `reference`; the file's own line, `reference` and `verbatim` stay as they came.
   */
  matched?: { line: LonLat[]; share: number };
  /**
   * The file as it came (v0.7.0, "GPX export as close to identical as possible"): its text byte for byte,
   * and its whole track (every point, with its elevation where it has one), for a verbatim export, a saved
   * route, and the closure check. Absent on a plan not opened from a file.
   */
  verbatim?: Verbatim;
  /**
   * Opened from a saved route or a shared link that followed the file exactly (v0.9.0, "share the exact route"):
   * Plan's "Follow the file exactly" starts on, as the sharer had it.
   */
  exact?: boolean;
}

/** An opened file's own text and line, unchanged. */
export interface Verbatim {
  /** The file's text, or null once closed stretches were rerouted (the export is then written from `track`). */
  text: string | null;
  /** [lon, lat] or [lon, lat, elevation], every track point in the file's order (a route's points where it has no track). */
  track: Array<[number, number] | [number, number, number]>;
}

/** The whole line of a parsed file: every track point with its elevation, or the first route's points. */
export function verbatimTrack(file: GpxFile): Verbatim["track"] {
  const out: Verbatim["track"] = [];
  for (const t of file.tracks) {
    t.segments.forEach((segment, s) => {
      segment.forEach(([lon, lat], i) => {
        const ele = t.elevations?.[s]?.[i];
        out.push(typeof ele === "number" ? [lon, lat, ele] : [lon, lat]);
      });
    });
  }
  if (out.length >= 2) return out;
  const route = file.routes.find((r) => r.points.length >= 2);
  return route ? route.points.map((p) => [p.lon, p.lat] as [number, number]) : out;
}

export class ImportError extends Error {
  readonly code: "empty" | "outside" | "waypoints";
  readonly phrase: Phrase;
  constructor(code: ImportError["code"], english: string, vars?: Phrase["vars"]) {
    super(filled({ english, vars }));
    this.phrase = { english, vars };
    this.code = code;
    this.name = "ImportError";
  }
}

/** The share of a line, by length, outside the coverage box, and its inside runs. */
export function clipToCoverage(line: readonly LonLat[]): { runs: LonLat[][]; outsideShare: number } {
  const runs: LonLat[][] = [];
  let current: LonLat[] = [];
  let outside = 0;
  let total = 0;
  for (let i = 0; i < line.length; i += 1) {
    const p = line[i];
    if (i > 0) {
      const d = haversineM(line[i - 1], p);
      total += d;
      const mid: LonLat = [(line[i - 1][0] + p[0]) / 2, (line[i - 1][1] + p[1]) / 2];
      if (!onMap(mid)) outside += d;
    }
    if (onMap(p)) {
      current.push(p);
    } else if (current.length) {
      runs.push(current);
      current = [];
    }
  }
  if (current.length) runs.push(current);
  const allOutside = line.length > 0 && runs.length === 0;
  return { runs, outsideShare: total > 0 ? outside / total : allOutside ? 1 : 0 };
}

/**
 * The part of a file's line the plan follows. Each segment is clipped to the
 * coverage box; the pieces that leaves, in the file's order, are joined while
 * each starts within JOIN_GAP_M of where the one before it ended. Of the
 * joined runs the longest is followed, and the pieces of the rest are counted
 * as left out (leftOut counts those runs, not their pieces): joining them
 * would draw a straight jump across the gap and follow it as track. A
 * one-point piece joins its neighbours like any other (some apps write a
 * segment per point), but a run that is one point on its own is no line and
 * neither followed nor counted. outsideShare is the share of the file's
 * length outside the box, the gaps between segments not counted.
 */
export function followedPart(lines: readonly (readonly LonLat[])[]): {
  pieces: LonLat[][];
  leftOut: number;
  outsideShare: number;
} {
  const pieces: LonLat[][] = [];
  let outside = 0;
  let total = 0;
  let anyPoint = false;
  for (const segment of lines) {
    if (segment.length) anyPoint = true;
    const kept = dedupe(segment);
    const clipped = clipToCoverage(kept);
    const length = cumulative(kept).at(-1) ?? 0;
    total += length;
    outside += clipped.outsideShare * length;
    pieces.push(...clipped.runs);
  }
  const chains: LonLat[][][] = [];
  for (const piece of pieces) {
    const last = chains.at(-1);
    const end = last?.at(-1)?.at(-1);
    if (last && end && haversineM(end, piece[0]) <= JOIN_GAP_M) last.push(piece);
    else chains.push([piece]);
  }
  // A run that is a lone point (a track grazing the box) is no line to follow.
  const runsToFollow = chains.filter((chain) => dedupe(chain.flat()).length >= 2);
  let best: LonLat[][] = [];
  let bestM = -1;
  for (const chain of runsToFollow) {
    const m = cumulative(chain.flat()).at(-1) ?? 0;
    if (m > bestM) {
      best = chain;
      bestM = m;
    }
  }
  const allOutside = anyPoint && pieces.length === 0;
  return {
    pieces: best,
    leftOut: Math.max(0, runsToFollow.length - 1),
    outsideShare: total > 0 ? outside / total : allOutside ? 1 : 0,
  };
}

function referenceOf(line: readonly LonLat[]): LonLat[] {
  if (line.length <= 2) return [...line];
  return significantIndexes(line, REFERENCE_MAX_VERTICES, REFERENCE_TOLERANCE_M).map((i) => line[i]);
}

/**
 * The ride type and sliders a RouteMaker export's route names. A ride type
 * the planner no longer offers is Default, with a note; its sliders were that
 * ride type's, so they are not kept.
 */
function rideOf(route: GpxRoute | undefined, notes: ImportNote[]): Pick<ImportedPlan, "preset" | "dials"> {
  const type = route?.type;
  if (!type || !type.startsWith(PLAN_TYPE_PREFIX)) return { preset: null };
  const named = type.slice(PLAN_TYPE_PREFIX.length);
  // A ride type renamed since the file was saved opens as the ride type it became (Riding with kids is
  // Novice and Nervous, v0.7.0).
  const id = resolvePreset(named);
  if (id === null) {
    notes.push({ kind: "preset-gone", id: named });
    return { preset: DEFAULT_PRESET };
  }
  const fields = parseDialsComment(route?.cmt);
  if (!fields) return { preset: id };
  const dials: Partial<Dials> = {};
  const stress = Number(fields.stress);
  const hills = Number(fields.hills);
  if (fields.stress !== undefined && Number.isFinite(stress)) dials.stress = stress;
  if (fields.hills !== undefined && Number.isFinite(hills)) dials.hills = hills;
  if (isWhen(fields.when)) dials.when = fields.when;
  if (isCarrying(fields.carrying)) dials.carrying = fields.carrying;
  // On a share-bike ride type the motor is its bike choice.
  if (fields.assist === "1") Object.assign(dials, offersBike(id) ? { bike: "ebike" } : { assist: true });
  // A loop the rider chose (OWNER-DECISIONS 374): without it the last stop would open as the end.
  if (fields.loop === "1") dials.loop = true;
  // "Keep to roads, not trails" (OWNER-DECISIONS 463): without it the plan would reopen on trails.
  if (fields.trailsoff === "1") dials.trailsOff = true;
  // "Easy MTB trails", on the ride types that offer it, as a link's easymtb=1: without it the plan
  // would reopen off the MTB trails it rode.
  if (fields.easymtb === "1" && offersEasyMtb(id)) dials.easyMtb = true;
  // "Paved only" (the Surface setting), as a link's paved=1.
  if (fields.paved === "1" && offersPaved(id)) dials.paved = true;
  if (fields.noferry === "1" && offersAvoidFerries(id)) dials.avoidFerries = true;
  // The hardest trail level (the Surface setting), as a link's level=N; held to what the ride type takes.
  const level = Number(fields.level);
  if (fields.level !== undefined && fitTrailLevel(id, { ...dials, mtbLevel: level }) !== undefined) dials.mtbLevel = level;
  const preferred = fitMtbLevel(Number(fields.prefer));
  if (isMtb(id) && preferred !== undefined) dials.mtbPreferred = preferred;
  // Mountain Bike's "ATV trails", as a link's atv=1: without it the plan would reopen off them.
  if (fields.atv === "1" && offersAtvTrails(id)) dials.atvTrails = true;
  if (fields.outback === "1") dials.outAndBack = true;
  // Plan's Fewer turns and wait weight (Ride settings popup), as a link's fewerturns=1 and waits=N.
  if (fields.fewerturns === "1" && offersStopsAndTurns(id)) dials.fewerTurns = true;
  const turns = fields.turns === undefined ? undefined : fitTurnSeconds(id, Number(fields.turns));
  if (turns !== undefined) dials.turnSeconds = turns;
  const bends = fitBendWeight(id, Number(fields.bends));
  if (bends !== undefined) dials.bendWeight = bends;
  const waits = fitWaitWeight(id, Number(fields.waits));
  if (fields.waits !== undefined && waits !== undefined) dials.waitWeight = waits;
  const sharp = fields.sharpturns === undefined ? undefined : fitSharpTurnWeight(id, Number(fields.sharpturns));
  if (sharp !== undefined) dials.sharpTurnWeight = sharp;
  return { preset: id, dials };
}

const detailsOf = (route: GpxRoute | undefined, points: readonly GpxPoint[]): ReadonlyMap<number, string> =>
  new Map(route?.type?.startsWith(PLAN_TYPE_PREFIX) ? points.flatMap((p, i) => (p.desc ? [[i, p.desc] as const] : [])) : []);

export function planFromGpx(file: GpxFile, maxPoints: number = IMPORT_MAX_POINTS): ImportedPlan {
  const notes: ImportNote[] = [];
  if (file.skipped > 0) notes.push({ kind: "skipped", count: file.skipped });

  const segments: LonLat[][] = [];
  for (const track of file.tracks) {
    for (const segment of track.segments) {
      if (segment.length > 0) segments.push(segment);
    }
  }
  const trackLine: LonLat[] = segments.flat();
  const route = file.routes.find((r) => r.points.length >= 2);
  const routeLine: LonLat[] = route ? route.points.map((p) => [p.lon, p.lat]) : [];
  const name = file.name ?? file.tracks.find((t) => t.name)?.name ?? route?.name;

  // Where the line to draw and follow comes from: the track, or a route too
  // dense to route through point by point.
  let lines = segments;
  if (trackLine.length < 2 && route && route.points.length > maxPoints) {
    lines = [routeLine];
    notes.push({ kind: "dense-route", count: route.points.length });
  }
  const followed = followedPart(lines);
  const inside = followed.pieces.flat();
  const reference = referenceOf(inside);
  const referenceM = cumulative(inside).at(-1) ?? 0;

  const withTail = (plan: Omit<ImportedPlan, "notes" | "name" | "reference" | "referenceM">): ImportedPlan => {
    if (inside.length >= 2) {
      if (followed.outsideShare > 0) notes.push({ kind: "outside", share: followed.outsideShare });
      if (followed.pieces.length > 1) notes.push({ kind: "joined", parts: followed.pieces.length });
      if (followed.leftOut > 0) notes.push({ kind: "far-parts", count: followed.leftOut });
    }
    const { marks, unused } = waypointMarks(file, plan.source, plan.source === "route" ? route : undefined);
    if (marks.length) notes.push({ kind: "waypoints-shown", names: marks.map((m) => m.name) });
    if (unused > 0) notes.push({ kind: "waypoints-unused", count: unused });
    return { ...plan, reference: inside.length >= 2 ? reference : [], referenceM, ...(name ? { name } : {}), notes, ...(marks.length ? { marks } : {}) };
  };

  // A route of at most 25 points, all inside the area: its points are the plan.
  if (route && route.points.length <= maxPoints && routeLine.every(onMap)) {
    return withTail({
      points: routeLine,
      ...rideOf(route, notes),
      pointNames: route.points.map((p) => p.name),
      pointDetails: detailsOf(route, route.points),
      source: "route",
    });
  }
  if (inside.length >= 2) {
    const start = Math.min(IMPORT_START_POINTS, maxPoints);
    return withTail({ points: viaPoints(inside, start, "corners"), preset: null, source: "track" });
  }
  // A route partly outside the area and no track: its inside points, in order.
  const routeInside = routeLine.filter(onMap);
  if (routeInside.length >= 2 && routeInside.length <= maxPoints) {
    notes.push({ kind: "outside", share: 1 - routeInside.length / routeLine.length });
    const kept = (route?.points ?? []).filter((p) => onMap([p.lon, p.lat]));
    return withTail({ points: routeInside, ...rideOf(route, notes), pointNames: kept.map((p) => p.name), pointDetails: detailsOf(route, kept), source: "route" });
  }
  const waypoints: LonLat[] = file.waypoints.map((p) => [p.lon, p.lat]);
  const waypointsInside = waypoints.filter(onMap);
  if (waypointsInside.length >= 2 && waypointsInside.length <= maxPoints) {
    if (waypointsInside.length < waypoints.length) {
      notes.push({ kind: "outside", share: 1 - waypointsInside.length / waypoints.length });
    }
    const names = file.waypoints.filter((p) => onMap([p.lon, p.lat])).map((p) => p.name);
    return withTail({ points: waypointsInside, preset: null, pointNames: names, source: "waypoints" });
  }
  const everything = [...trackLine, ...routeLine, ...waypoints];
  if (everything.length > 0 && !everything.some(onMap)) {
    throw new ImportError("outside", "Nothing in this file is inside the area this map covers.");
  }
  if (waypointsInside.length > maxPoints) {
    throw new ImportError(
      "waypoints",
      "This file has only waypoints, more than {count} of them, and no track or route to say their order.",
      { count: maxPoints },
    );
  }
  throw new ImportError("empty", "This file has no track, route or waypoints to plan from.");
}

/**
 * The next round of via points for an imported track, or null when fitting
 * is done: the rounds are used up, the plan is full, or the route already
 * follows enough of the track (or refining finds nothing to add).
 */
export function nextRefinement(
  reference: readonly LonLat[],
  points: readonly LonLat[],
  route: readonly LonLat[],
  roundsDone: number,
  maxPoints: number = IMPORT_MAX_POINTS,
): LonLat[] | null {
  if (roundsDone >= REFINE_ROUNDS || points.length >= maxPoints || reference.length < 2 || route.length < 2) return null;
  if (fidelity(reference, route).trackCovered >= REFINE_GOAL) return null;
  const next = refineVias(reference, points, route, Math.min(REFINE_ADD, maxPoints - points.length));
  return next.length > points.length ? next : null;
}

/**
 * Most removals fitting tries (the GPX Mass Ride import fix): a point the
 * router can reach only by looping round to it, or by riding out to it and
 * back, is one on a stretch the ride type cannot ride the file's way - a
 * trail on Mass Ride's no-trail graph, a one-way against its traffic.
 */
export const PRUNE_MAX = 5;
/** Extra riding, in metres, round a point that makes it a candidate to take out: a quarter mile. */
export const SPUR_MIN_M = 400;
/** ...and the legs round it at least this many times the file's own length between its neighbours. */
export const SPUR_RATIO = 1.5;
/** Taking points out is kept only when it raises the fit score by more than this. */
export const MIN_GAIN = 0.005;

/**
 * One number for how well a route reproduces the file: the harmonic mean of
 * the share of the file it covers and the share of it that is on the file.
 * Covering more of the file by adding a loop or a spur does not raise it.
 */
export function fitScore(f: Fidelity): number {
  const sum = f.trackCovered + f.routeOnTrack;
  return sum > 0 ? (2 * f.trackCovered * f.routeOnTrack) / sum : 0;
}

/**
 * How far past the file the route rides round each point, in metres, index
 * for index (0 at the start and the end): its two legs' length less the
 * file's own length between its neighbours. Only a point whose legs ride at
 * least SPUR_MIN_M and SPUR_RATIO past the file has a value above 0. `legEnds`
 * is the route's index of each leg's last vertex; a loop's return leg, after
 * the last point, is not read. Null without a leg end for each point.
 */
export function spurExcess(
  reference: readonly LonLat[],
  points: readonly LonLat[],
  route: readonly LonLat[],
  legEnds: readonly number[] | undefined,
): number[] | null {
  if (!legEnds || points.length < 3 || reference.length < 2 || legEnds.length < points.length - 1) return null;
  const ends = legEnds.slice(0, points.length - 1);
  if (ends.some((e, i) => e < (i ? ends[i - 1] : 0) || e >= route.length)) return null;
  const onRoute = cumulative(route);
  const onFile = cumulative(reference);
  const places = placesAlong(reference, points);
  return points.map((_, k) => {
    if (k === 0 || k === points.length - 1) return 0;
    const ridden = onRoute[ends[k]] - (k >= 2 ? onRoute[ends[k - 2]] : 0);
    const filed = onFile[places[k + 1]] - onFile[places[k - 1]];
    const excess = ridden - filed;
    return excess >= SPUR_MIN_M && ridden >= SPUR_RATIO * filed ? excess : 0;
  });
}

const pointKey = (p: LonLat) => `${p[0]},${p[1]}`;

/**
 * The points to try taking out next, as indexes into `points`, or null when
 * there are none. The worst point is taken out together with the points next
 * to it that the route also loops round for (a stretch the ride type cannot
 * ride often carries two or three, and taking one out leaves the loop for
 * the next); once that has been tried, the worst point on its own.
 */
export function spurRemoval(
  reference: readonly LonLat[],
  points: readonly LonLat[],
  route: readonly LonLat[],
  legEnds: readonly number[] | undefined,
  tried: readonly string[] = [],
): number[] | null {
  const excess = spurExcess(reference, points, route, legEnds);
  if (!excess) return null;
  const order = excess
    .map((e, k) => [e, k] as const)
    .filter(([e]) => e > 0)
    .sort((a, b) => b[0] - a[0])
    .map(([, k]) => k);
  for (const k of order) {
    let a = k;
    let b = k;
    while (excess[a - 1] > 0) a -= 1;
    while (excess[b + 1] > 0) b += 1;
    const run = Array.from({ length: b - a + 1 }, (_, i) => a + i);
    for (const option of run.length > 1 ? [run, [k]] : [[k]]) {
      const key = option.map((i) => pointKey(points[i])).join(";");
      if (!tried.includes(key)) return option;
    }
  }
  return null;
}

/** Fitting an opened track: the points last sent, and how it is going. */
export interface Fit {
  points: LonLat[];
  /** Rounds of adding points so far. */
  rounds: number;
  /** "refine" adds points where the route missed the file; "prune" takes out ones it looped round for. */
  phase: "refine" | "prune";
  /** The best-fitting points routed so far, and their score. */
  best: { points: LonLat[]; score: number } | null;
  /** The removals tried, each its points' keys, kept or not. */
  tried: string[];
  /** Points taken out and kept out, and how many the step now being routed takes out. */
  removed: number;
  removing: number;
}

export function startFit(points: readonly LonLat[]): Fit {
  return { points: [...points], rounds: 0, phase: "refine", best: null, tried: [], removed: 0, removing: 0 };
}

/** How many points fitting took out, once nextFitStep has answered null for `fit` (its points are then the best). */
export function prunedCount(fit: Fit): number {
  return fit.removed + fit.removing;
}

function samePoints(a: readonly LonLat[], b: readonly LonLat[]): boolean {
  return a.length === b.length && a.every((p, i) => p[0] === b[i][0] && p[1] === b[i][1]);
}

/**
 * The next step of fitting, once the route for `fit.points` has arrived, or
 * null when fitting is done and those points stay. Rounds of adding points
 * (nextRefinement) come first, each kept unless it lowers the fit score
 * (fitScore); then points the route had to loop round or ride out and back
 * for are taken out (spurRemoval), each removal kept only when it raises the
 * score by more than MIN_GAIN. A step that is not kept goes back to the best
 * points, which are routed again, since their route is needed for the next
 * step; so fitting never leaves the route worse than its best.
 */
export function nextFitStep(
  reference: readonly LonLat[],
  fit: Fit,
  route: readonly LonLat[],
  legEnds: readonly number[] | undefined,
  maxPoints: number = IMPORT_MAX_POINTS,
): Fit | null {
  const score = fitScore(fidelity(reference, route));
  const again = fit.best !== null && samePoints(fit.points, fit.best.points);
  if (fit.best && !again) {
    const kept = fit.phase === "refine" ? score >= fit.best.score : score > fit.best.score + MIN_GAIN;
    if (!kept) return { ...fit, points: fit.best.points, phase: "prune", removing: 0 };
  }
  const best = again && fit.best ? fit.best : { points: fit.points, score };
  const removed = fit.removed + fit.removing;
  if (fit.phase === "refine") {
    const next = nextRefinement(reference, fit.points, route, fit.rounds, maxPoints);
    if (next) return { ...fit, points: next, rounds: fit.rounds + 1, best, removed, removing: 0 };
  }
  const removal = fit.tried.length < PRUNE_MAX ? spurRemoval(reference, fit.points, route, legEnds, fit.tried) : null;
  if (!removal) return null;
  const key = removal.map((i) => pointKey(fit.points[i])).join(";");
  return {
    ...fit,
    points: fit.points.filter((_, i) => !removal.includes(i)),
    phase: "prune",
    best,
    tried: [...fit.tried, key],
    removed,
    removing: removal.length,
  };
}
