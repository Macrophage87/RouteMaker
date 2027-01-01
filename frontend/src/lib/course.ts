/**
 * A route compiled into a course for a bike computer: the line, its elevations and its turn cues, fitted to a
 * device profile (lib/deviceProfiles.ts), for the FIT (lib/fit.ts) and TCX (lib/tcx.ts) writers. PLAN.md, Import
 * and export: "Every export starts from one compiled route", "FIT course with course points pinned to the nearest
 * record; TCX".
 *
 * Nothing new is computed about the route here. The line and its elevations are the GPX export's
 * (gpxText.ts, elevationsAlong); the cues are Ride mode's (navigate.ts, rideModel): a turn is the turn and the
 * street, as the Ride cues say it, and hazards, walks, stops and the end are theirs too. Each cue is pinned to
 * the record nearest it along the line.
 *
 * Fitting to a profile: cues over its budget are dropped lowest priority first (notes on busier, calmer or unpaved
 * stretches, then flagged junctions, then turns onto unnamed ways, then the rest), and the start, the finish, the
 * stops and the Avoid and work-zone warnings are never dropped (PLAN.md: "danger-type cues are never dropped;
 * where protected cues alone exceed a profile's budget the export warns and offers a split"). So only those
 * warnings are danger cues: a flagged crossing, which can be dropped, is a note. Points over its budget, or a file
 * over its byte budget, are thinned by Douglas-Peucker at the smallest of a few fixed tolerances that fits (larger
 * ones after them for the bytes), never moving a cue's record. What was trimmed is said in one line (courseLine).
 *
 * Privacy: the plan's own points are named by role only, Start, Stop N and Finish, never by a saved place's label
 * (a Home is "Start" or "Finish" in the file). Times are the route's own moving time from a fixed base, never the
 * clock, so one route always gives the same bytes (PLAN.md, Clean exports).
 */
import { climbKnown } from "./climbKnown.ts";
import type { RouteResponse } from "./api.ts";
import type { DeviceProfile } from "./deviceProfiles.ts";
import { language, tEs } from "./i18n.ts";
import { formatDistance, formatFeet, formatMilesCapped } from "./format.ts";
import { haversineM, type LonLat } from "./geo.ts";
import { COPYRIGHT_AUTHOR, CREATOR } from "./gpx.ts";
import { elevationsAlong, exportFileName, exportName } from "./gpxText.ts";
import { writeFit } from "./fit.ts";
import { writeTcx } from "./tcx.ts";
import { CROSS_UNNAMED, crossWords, rideModel, saysNothing, turnWords, type Cue, type TurnMovement } from "./navigate.ts";
import { presetSaid, rideIdOf } from "./presets.ts";
import { PAGE_NOTES, type NoteKind, type RouteNote } from "./routeNotes.ts";

export type CourseFormat = "fit" | "tcx";

/**
 * The canonical cue types a course carries (PLAN.md's cue model, as far as the turn model produces it today:
 * left, right and a bear as slight left or right; no sharp, fork or u-turn).
 */
export type CourseCueType = "start" | "finish" | "stop" | "left" | "right" | "slight_left" | "slight_right" | "danger" | "walk" | "note";

const TURN_TYPES = { left: "left", right: "right", bear_left: "slight_left", bear_right: "slight_right" } as const;
const TURN_NAMES = {
  left: () => tEs("Left"),
  right: () => tEs("Right"),
  slight_left: () => tEs("Bear left"),
  slight_right: () => tEs("Bear right"),
} as const;

export interface CourseCue {
  type: CourseCueType;
  /** The record it is pinned to. */
  vertex: number;
  /** A short name for the unit's screen, within the profile's (and the format's) limit. */
  name: string;
  /** The cue in full, as Ride says it ("Left onto R Street Northwest."). */
  text: string;
}

export interface CourseRecord {
  lon: number;
  lat: number;
  /** Metres above sea level, or null where the route's profile has none. */
  ele: number | null;
  /** Metres along the line, as the route was planned (thinning keeps each record's own). */
  distM: number;
  /** Seconds from the course's start at the route's planned pace. */
  timeS: number;
}

export interface CourseTrim {
  profile: DeviceProfile;
  cuesBefore: number;
  cuesKept: number;
  /** Cues the course must keep (start, finish, stops, Avoid and work-zone warnings). */
  protectedCues: number;
  /** More of those than the budget: nothing is dropped (the turns are kept too) and the line says to split. */
  protectedOver: boolean;
  pointsBefore: number;
  pointsKept: number;
  /** The thinning tolerance used, in metres, or 0 where the line was not thinned. */
  toleranceM: number;
  /** The written file's size in bytes. */
  bytes: number;
  /** A part of a course cut to fit (`courseParts`): which, of how many. */
  part?: { index: number; of: number };
}

export interface Course {
  format: CourseFormat;
  /** The course's name, within the profile's (and the format's) limit. */
  name: string;
  /** The route's credits and what it is, for TCX's Course/Notes. */
  notes: string;
  records: CourseRecord[];
  cues: CourseCue[];
  /** Each cue's priority (Infinity: must be kept), only where the cues must be cut into parts (courseParts). */
  priorities?: number[];
  /** Seconds since 1970 of the first record: a fixed base, never the clock. */
  baseUnixS: number;
  totalM: number;
  totalS: number;
  /** Null where the route does not know its climb (climbKnown). */
  climbM: number | null;
  descentM: number | null;
  trim: CourseTrim;
}

/** 2000-01-01T00:00:00Z: every course starts here, so the bytes never depend on the clock. */
export const COURSE_BASE_UNIX_S = 946_684_800;
/** TCX's own caps (TrainingCenterDatabase v2: RestrictedToken_t 15, CoursePointName_t 10). */
export const TCX_COURSE_NAME_CHARS = 15;
export const TCX_CUE_NAME_CHARS = 10;
/** Douglas-Peucker tolerances tried in turn, in metres: the smallest that fits the profile is used. */
export const THIN_TOLERANCES_M = [1, 2, 5, 10] as const;
/** Tried after those only while the file is over the profile's byte budget, doubling up to this. */
const SIZE_TOLERANCE_MAX_M = 10_240;
/** The pace used where the route has no moving time: about 11 mph (5 m/s). */
const FALLBACK_PACE_MS = 5;
/** Never dropped, whatever the budget. */
const PROTECTED = Number.POSITIVE_INFINITY;
/**
 * The course name's credit where it fits (PLAN.md: FIT "carries attribution in the course name suffix"). Plain
 * ASCII: a unit's font may have no ©.
 */
export const FIT_NAME_CREDIT = " (c) OSM";

type CompiledRoute = Pick<RouteResponse, "preset" | "distance_m" | "duration_s" | "climb_m" | "descent_m" | "geometry" | "attribution"> &
  Partial<RouteResponse>;

const STREET_WORDS: Record<string, string> = {
  street: "St", avenue: "Ave", road: "Rd", drive: "Dr", boulevard: "Blvd", parkway: "Pkwy", place: "Pl",
  court: "Ct", lane: "Ln", terrace: "Ter", trail: "Trl", highway: "Hwy", circle: "Cir", square: "Sq",
  northwest: "NW", northeast: "NE", southwest: "SW", southeast: "SE", bridge: "Br", path: "Path",
  service: "Svc", sidewalk: "Sidewalk", alley: "Alley",
};

/** The API's ways by what they are, short, in Spanish: a street's own name first, as a unit cuts the end off. */
function shortWayEs(street: string): string | null {
  const lane = /^(.+?) (?:protected )?bike lane$/.exec(street);
  if (lane) return tEs("{street} bike lane", { street: abbreviateStreet(lane[1]) });
  switch (/^(?:path|sidewalk|service road|alley|parking aisle|stairs)\b/.exec(street)?.[0]) {
    case "path": return tEs("Path");
    case "sidewalk": return tEs("Sidewalk");
    case "service road": return tEs("Svc Rd");
    case "alley": return tEs("Alley");
    case "parking aisle": return tEs("Parking aisle");
    case "stairs": return tEs("Stairs");
    default: return null;
  }
}

/** "R Street Northwest" as a unit's screen has room for it: "R St NW". */
export function abbreviateStreet(street: string): string {
  const way = language() === "es" ? shortWayEs(street.trim()) : null;
  if (way !== null) return way;
  // "service road beside East-West Highway" (describe.beside_words) is "Svc Rd": a unit's 10 to 15 characters
  // have no room for the road beside it.
  return street
    .trim()
    .replace(/^(service road|sidewalk|path) beside .*$/, "$1")
    .split(/\s+/)
    .map((word) => STREET_WORDS[word.toLowerCase()] ?? word)
    .join(" ");
}

/** The first `chars` characters (by code point), without a trailing space. */
export function clip(text: string, chars: number): string {
  return Array.from(text).slice(0, chars).join("").trimEnd();
}

function named(street: string | null): string | null {
  if (!street) return null;
  const s = street.trim();
  return s && !(/^unnamed\b/i.test(s) && saysNothing(s)) ? s : null;
}

/**
 * A crossing's note: "Cross Redland Rd", or "Cross" for a road with no name. Clipped to the device's length like any
 * cue's name (compileCourse), so "Cross" always shows and the road's name as much as fits.
 */
export function crossName(cross: string): string {
  const road = crossedRoad(cross);
  return road ? tEs("Cross {road}", { road: abbreviateStreet(road) }) : tEs("Cross");
}

/** The road a crossing crosses, in full, or "" where it has no name (navigate.ts CROSS_UNNAMED). */
export function crossedRoad(cross: string): string {
  return named(cross) && cross !== CROSS_UNNAMED ? cross.trim() : "";
}

/** A cue's kind, short name and how much it matters, from Ride's cue. */
function fromRide(cue: Cue): { type: CourseCueType; name: string; priority: number } | null {
  const street = named(cue.street);
  switch (cue.kind) {
    case "turn": {
      // A U-turn (a re-route's, or at a dead end): a left, by its name.
      if (cue.movement === "uturn") return { type: "left", name: tEs("U-turn"), priority: 4 };
      // A crossing between two turns (navigate.crossWords): a note that says to cross, by the road's name (the v0.10.1
      // end review: the name alone read as one more street); the turn after it is the device's turn.
      if (cue.cross) return { type: "note", name: crossName(cue.cross), priority: 3 };
      const turn = TURN_TYPES[cue.movement ?? "right"];
      const priority = street && !/^unnamed\b/i.test(street) ? 4 : 3;
      return { type: turn, name: street ? abbreviateStreet(street) : TURN_NAMES[turn](), priority };
    }
    case "onto":
      return { type: "note", name: street ? abbreviateStreet(street) : tEs("Continue"), priority: 1 };
    case "crossing":
      // A road a path crosses straight over (2026-11-03): a note to cross it, by the road's name.
      return { type: "note", name: crossName(cue.cross ?? CROSS_UNNAMED), priority: 1 };
    case "walk":
      return { type: "walk", name: tEs("Walk bike"), priority: 4 };
    case "hazard": {
      // An Avoid-rated junction or a work zone is a danger cue and kept; a flagged crossing can go before a turn,
      // so it is a note: a danger cue is never dropped (PLAN.md).
      const kept = cue.source === "avoid" || cue.source === "workzone";
      const name = street ? abbreviateStreet(street) : tEs("Caution");
      return kept ? { type: "danger", name, priority: PROTECTED } : { type: "note", name, priority: cue.severity === "red" ? 2 : 1 };
    }
    case "busy":
      return { type: "note", name: tEs("Busy road"), priority: 0 };
    case "calmer":
      return { type: "note", name: tEs("Calmer"), priority: 0 };
    case "unpaved":
      return { type: "note", name: tEs("Unpaved"), priority: 0 };
    case "laneEnds":
      return { type: "note", name: tEs("Lane ends"), priority: 0 };
    case "stop":
      // A named stop (2026-10-24) is named on the unit, as its number is otherwise.
      return { type: "stop", name: cue.stopName ?? tEs("Stop {number}", { number: cue.stop ?? "" }).trim(), priority: PROTECTED };
    case "end":
      return { type: "finish", name: tEs("Finish"), priority: PROTECTED };
    case "note":
      // A route note (lib/routeNotes.ts), by the rider's own words: a caution is a danger cue, never dropped; a point
      // of interest a note, dropped with the crossings and the turns onto unnamed ways (priority 3).
      return cue.note?.kind === "caution"
        ? { type: "danger", name: cue.note.text, priority: PROTECTED }
        : { type: "note", name: cue.note?.text ?? tEs("Note"), priority: 3 };
  }
}

/** The index of the vertex nearest `m` metres along. */
function nearestVertex(along: readonly number[], m: number): number {
  let lo = 0;
  let hi = along.length - 1;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (along[mid] < m) lo = mid + 1;
    else hi = mid;
  }
  return lo > 0 && m - along[lo - 1] < along[lo] - m ? lo - 1 : lo;
}

/** Distance in metres from `p` to the segment a-b, on a local flat projection (small spans only). */
function offsetM(p: LonLat, a: LonLat, b: LonLat): number {
  const kx = 111_320 * Math.cos((a[1] * Math.PI) / 180);
  const ky = 110_574;
  const [px, py] = [(p[0] - a[0]) * kx, (p[1] - a[1]) * ky];
  const [bx, by] = [(b[0] - a[0]) * kx, (b[1] - a[1]) * ky];
  const len = bx * bx + by * by;
  const t = len > 0 ? Math.max(0, Math.min(1, (px * bx + py * by) / len)) : 0;
  return Math.hypot(px - t * bx, py - t * by);
}

/**
 * Which vertices Douglas-Peucker keeps at `toleranceM`, the `keep` ones always: no dropped vertex lies further than
 * the tolerance from the thinned line, so the line never leaves the way by more.
 */
export function thin(line: readonly LonLat[], toleranceM: number, keep: ReadonlySet<number> = new Set()): boolean[] {
  const kept = line.map((_, i) => i === 0 || i === line.length - 1 || keep.has(i));
  const anchors = kept.flatMap((k, i) => (k ? [i] : []));
  for (let a = 1; a < anchors.length; a += 1) {
    const stack: [number, number][] = [[anchors[a - 1], anchors[a]]];
    while (stack.length) {
      const [from, to] = stack.pop() as [number, number];
      let worst = -1;
      let worstM = toleranceM;
      for (let i = from + 1; i < to; i += 1) {
        const d = offsetM(line[i], line[from], line[to]);
        if (d > worstM) {
          worst = i;
          worstM = d;
        }
      }
      if (worst > 0) {
        kept[worst] = true;
        stack.push([from, worst], [worst, to]);
      }
    }
  }
  return kept;
}

/**
 * The course's name: for FIT, the longest wording that fits with the credit after it; otherwise (and for TCX) the
 * longest wording that fits alone.
 */
export function courseName(route: Pick<RouteResponse, "preset" | "distance_m" | "dials">, chars: number, format: CourseFormat): string {
  const ride = presetSaid(rideIdOf(route.preset, route.dials));
  const miles = formatMilesCapped(route.distance_m);
  const options = [exportName(route), `${ride} ${formatDistance(route.distance_m)}`, `${ride} ${miles}`, formatDistance(route.distance_m), tEs("{distance} route", { distance: miles })];
  const fits = (text: string) => Array.from(text).length <= chars;
  const credited = format === "fit" ? options.find((o) => fits(o + FIT_NAME_CREDIT)) : undefined;
  if (credited) return credited + FIT_NAME_CREDIT;
  return options.find(fits) ?? clip(options[options.length - 1], chars);
}

/** The route's credits as the GPX export words them (gpx.ts writeGpx). */
export function creditLine(attribution: readonly string[]): string {
  const credit = attribution.length ? attribution.join("; ") : `© ${COPYRIGHT_AUTHOR}, ODbL`;
  return tEs("Route data: {credit}.", { credit });
}

/** A cue as every export reads it: Ride's, with its kind, its short name before any device's limit, and where it is. */
export interface RouteCue {
  type: CourseCueType;
  name: string;
  /** Ride's words in full. */
  text: string;
  /** Metres along the line (the finish's is the line's length). */
  atM: number;
  /** The street the cue turns onto or is on, or null where unnamed; for the start, the first stretch's. */
  street: string | null;
  priority: number;
  /** Ride's cue kind, and for a hazard the description entry it came from (avoid, workzone, junction...). */
  kind: Cue["kind"] | "start";
  source?: string;
  /** A jog's second turn (Ride's `joined`): a course point of its own, but no row of the cue sheet, the first's text saying it. */
  joined?: boolean;
  /** A jog's first turn: its own turn alone ("Right onto 6th Street Northwest."), for a course point's notes, `text` saying both. */
  turnText?: string;
  /** Ride's turn, for a picture of it (lib/cueArrow.ts): the movement, a jog's later turns, and a crossing first. */
  movement?: TurnMovement;
  then?: readonly { movement: TurnMovement; street: string | null; exit?: number }[];
  /** A turn onto a path just across a road (Ride's `across`): drawn across the road's two edges. */
  across?: boolean;
  /** That road, and a circle's exit by number: said on the cue sheet, where the turn and street alone leave them out. */
  acrossRoad?: string;
  exit?: number;
  /** A short path straight across a road between two turns (Ride's `cross` turn): drawn straight over it. */
  cross?: boolean;
  /** That road, for a `cross` turn's row ("Cross" and the road, as the connector's cue cards say it); "" with no name. */
  crossRoad?: string;
  /** A stop's number (from 1), its name or not. */
  stop?: number;
  /** A route note's kind and words (lib/routeNotes.ts), on a "note" cue. */
  note?: { kind: NoteKind; text: string };
  /** Ride's blaze for `street` (a turn or change onto a blazed trail, BlazeChip.tsx): painted beside it on the PDF cue sheet. */
  blaze?: string;
}

/**
 * Ride's cues for the route, in order, with the start first: the one list the FIT and TCX courses and the PDF cue
 * sheets (cueSheetPdf.ts) are made from. `vias` are the plan's via points by index, which are not cues, as in Ride;
 * `names`, the stops' own names by index (lib/pointKinds.ts stopNames); `notes`, the route's notes, the page's unless
 * given (lib/routeNotes.ts).
 */
export function routeCues(route: CompiledRoute, vias: readonly number[] = [], names: ReadonlyMap<number, string> = new Map(), notes: readonly RouteNote[] = PAGE_NOTES.list): RouteCue[] {
  const model = rideModel(route as RouteResponse, vias, names, new Map(), notes);
  const all: RouteCue[] = [{ type: "start", name: tEs("Start"), text: tEs("Start."), atM: 0, street: named(model.stretches[0]?.street ?? null), priority: PROTECTED, kind: "start" }];
  for (const cue of model.cues) {
    // A steep downhill is Ride's alone.
    const made = cue.steep ? null : fromRide(cue);
    if (!made) continue;
    const atM = cue.kind === "end" ? model.lengthM : cue.atM;
    all.push({
      type: made.type,
      name: made.name,
      text: cue.text,
      atM,
      street: named(cue.street),
      priority: made.priority,
      kind: cue.kind,
      ...(cue.source ? { source: cue.source } : {}),
      ...(cue.joined ? { joined: true } : {}),
      ...(cue.then && cue.movement ? { turnText: cue.cross ? crossWords(cue.cross) : turnWords(cue.movement, cue.street, cue.stay === true, cue.exit ?? null, cue.toward ?? null) } : {}),
      ...(cue.kind === "turn" && cue.movement ? { movement: cue.movement } : {}),
      ...(cue.kind === "turn" && cue.then?.length ? { then: cue.then.map((t) => ({ movement: t.movement, street: named(t.street), ...(t.exit ? { exit: t.exit.number } : {}) })) } : {}),
      ...(cue.kind === "turn" && cue.across ? { across: true, acrossRoad: cue.across } : {}),
      ...(cue.kind === "turn" && cue.exit ? { exit: cue.exit.number } : {}),
      ...((cue.kind === "turn" && cue.cross) || cue.kind === "crossing" ? { cross: true } : {}),
      ...(cue.kind === "turn" && cue.cross ? { crossRoad: crossedRoad(cue.cross) } : {}),
      ...(cue.kind === "stop" && cue.stop != null ? { stop: cue.stop } : {}),
      ...(cue.note ? { note: cue.note } : {}),
      ...(cue.blaze ? { blaze: cue.blaze } : {}),
    });
  }
  return all;
}

/**
 * The route shown as a course for `profile`. `vias` are the plan's via points by index (pointKinds.ts), which are
 * not cues, as in Ride.
 */
export function compileCourse(route: CompiledRoute, profile: DeviceProfile, format: CourseFormat, vias: readonly number[] = [], names: ReadonlyMap<number, string> = new Map()): Course {
  const line = route.geometry.coordinates;
  const along: number[] = [0];
  for (let i = 1; i < line.length; i += 1) along.push(along[i - 1] + haversineM(line[i - 1], line[i]));
  const lineM = along[along.length - 1] ?? 0;
  const elevations = elevationsAlong(line, route.profile);
  const totalS = route.duration_s > 0 ? route.duration_s : lineM / FALLBACK_PACE_MS;
  const timeAt = (m: number) => (lineM > 0 ? (m / lineM) * totalS : 0);

  // The cues, Ride's, in order, with the start first.
  const nameChars = format === "tcx" ? Math.min(TCX_CUE_NAME_CHARS, profile.cueNameChars) : profile.cueNameChars;
  const all: (CourseCue & { priority: number })[] = routeCues(route, vias, names).map((cue) => ({
    type: cue.type,
    vertex: cue.type === "start" ? 0 : cue.type === "finish" ? line.length - 1 : nearestVertex(along, cue.atM),
    name: clip(cue.name, nameChars),
    // A course point is one turn: a jog's second is a point of its own, so the first's notes are its own turn.
    text: cue.turnText ?? cue.text,
    priority: cue.priority,
  }));

  // Over the budget: the least important first, and of those the one nearest the cue before it. Where the cues
  // that must be kept pass it by themselves, nothing is dropped: giving up every turn would still not make the
  // course fit, so the rider is told to split it instead.
  const dropped = new Set<number>();
  const protectedCount = all.filter((c) => c.priority === PROTECTED).length;
  const room = profile.maxCues;
  if (all.length > room && protectedCount <= room) {
    const order = all
      .map((c, i) => ({ i, priority: c.priority, gap: i > 0 ? along[c.vertex] - along[all[i - 1].vertex] : Infinity }))
      .filter((c) => c.priority !== PROTECTED)
      .sort((a, b) => a.priority - b.priority || a.gap - b.gap || a.i - b.i);
    for (const c of order.slice(0, all.length - room)) dropped.add(c.i);
  }
  const cues = all.filter((_, i) => !dropped.has(i)).map(({ priority: _priority, ...cue }) => cue);
  // Kept for courseParts, which trims each part as this trims a whole course.
  const priorities = protectedCount > room ? all.map((c) => c.priority) : undefined;

  const courseChars = format === "tcx" ? Math.min(TCX_COURSE_NAME_CHARS, profile.courseNameChars) : profile.courseNameChars;
  const name = courseName(route, courseChars, format);
  const notes = `${exportName(route)}. ${creditLine(route.attribution)} ${tEs("Planned with {app}.", { app: CREATOR })}`;
  const build = (keep: readonly boolean[], toleranceM: number): Course => {
    const index = new Map<number, number>();
    const records: CourseRecord[] = [];
    line.forEach(([lon, lat], i) => {
      if (!keep[i]) return;
      index.set(i, records.length);
      const ele = elevations[i];
      records.push({ lon, lat, ele: typeof ele === "number" && Number.isFinite(ele) ? ele : null, distM: along[i], timeS: timeAt(along[i]) });
    });
    return {
      format,
      name,
      notes,
      records,
      cues: cues.map((c) => ({ ...c, vertex: index.get(c.vertex) ?? 0 })),
      ...(priorities ? { priorities } : {}),
      baseUnixS: COURSE_BASE_UNIX_S,
      totalM: lineM,
      totalS,
      climbM: climbKnown(route) ? route.climb_m : null,
      descentM: climbKnown(route) ? route.descent_m : null,
      trim: {
        profile,
        cuesBefore: all.length,
        cuesKept: cues.length,
        protectedCues: protectedCount,
        protectedOver: protectedCount > profile.maxCues,
        pointsBefore: line.length,
        pointsKept: records.length,
        toleranceM,
        bytes: 0,
      },
    };
  };
  const sized = (course: Course): Course => {
    course.trim.bytes = format === "fit" ? writeFit(course).length : UTF8.encode(writeTcx(course)).length;
    return course;
  };
  const fits = (course: Course) => course.records.length <= profile.maxPoints && sized(course).trim.bytes <= profile.maxBytes;

  // Over the point or byte budget: thinned at the smallest tolerance that fits, the cues' records always kept.
  // Past the point budget's largest tolerance, only the bytes go on thinning it (doubling); a course still over
  // the point budget there stays at that tolerance, and the line says so.
  const pointsLast = THIN_TOLERANCES_M[THIN_TOLERANCES_M.length - 1];
  let course = build(line.map(() => true), 0);
  if (!fits(course)) {
    const pinned = new Set(cues.map((c) => c.vertex));
    const tolerances: number[] = [...THIN_TOLERANCES_M];
    for (let t = pointsLast * 2; t <= SIZE_TOLERANCE_MAX_M; t *= 2) tolerances.push(t);
    for (const t of tolerances) {
      course = build(thin(line, t, pinned), t);
      if (fits(course) || (t >= pointsLast && course.records.length > profile.maxPoints)) break;
    }
  }
  return course.trim.bytes > 0 ? course : sized(course);
}

const UTF8 = new TextEncoder();

const count = (n: number) => n.toLocaleString("en-US");
const megabytes = (bytes: number) => (bytes >= 1_000_000 ? `${Number((bytes / 1_000_000).toFixed(1))} MB` : `${Math.ceil(bytes / 1000)} KB`);

/**
 * What the export did to fit the device, in one short line for the GPX section's status: "FIT course for Garmin
 * Edge: all 42 cues and 3,120 points fit.", or what was left out, or the warning that the cues the course must keep
 * are more than the device shows.
 */
export function courseLine(course: Pick<Course, "format" | "trim">): string {
  const { profile, cuesBefore, cuesKept, protectedCues, protectedOver, pointsBefore, pointsKept, toleranceM } = course.trim;
  const head = tEs("{format} course for {device}", { format: course.format.toUpperCase(), device: profile.label });
  if (protectedOver) {
    return `${head}: ${tEs("needs {needed} cues, but the device shows {max}. Download the course instead: it comes in parts.", { needed: count(protectedCues), max: count(profile.maxCues) })}`;
  }
  const parts: string[] = [];
  if (cuesKept < cuesBefore) parts.push(tEs("kept {kept} of {total} cues, least important left out", { kept: count(cuesKept), total: count(cuesBefore) }));
  if (pointsKept < pointsBefore) {
    parts.push(
      pointsKept > profile.maxPoints
        ? tEs("thinned to {kept} points, still more than the {max} it takes", { kept: count(pointsKept), max: count(profile.maxPoints) })
        : tEs("thinned from {total} to {kept} points, within {distance} of the route", { total: count(pointsBefore), kept: count(pointsKept), distance: formatFeet(toleranceM) }),
    );
  }
  if (course.trim.bytes > profile.maxBytes) parts.push(tEs("still larger than the {size} it takes", { size: megabytes(profile.maxBytes) }));
  if (!parts.length) return `${head}: ${tEs("all {cues} cues and {points} points fit.", { cues: count(cuesKept), points: count(pointsKept) })}`;
  return `${head}: ${parts.join("; ")}.`;
}

/**
 * A course whose cues it must keep are more than the device shows (`trim.protectedOver`), cut into parts that each
 * fit: the backlog's "Split here", only where it is needed (Stephen, 2026-11-18: "Only do this if it's actually
 * required"). Any other course is one part, itself. Each part is a course of its own: its own start, its own finish,
 * distances and times from its own start, and its own climb; each part takes as many of the cues that must be kept as fit, cut at the
 * last stop among them, else half way between two of them, and then drops its least important cues, as a whole
 * course does, where it is still over the budget. Every cue that must be kept is in one part.
 */
export function courseParts(course: Course): Course[] {
  const { profile } = course.trim;
  if (!course.trim.protectedOver || course.records.length < 2) return [course];
  const last = course.records.length - 1;
  const priorities = course.priorities ?? course.cues.map(() => PROTECTED);
  const middle = course.cues.map((cue, i) => ({ cue, priority: priorities[i] })).filter(({ cue }) => cue.type !== "start" && cue.type !== "finish");
  const kept = (c: { priority: number }) => c.priority === PROTECTED;
  // Each part holds as many cues it must keep as fit beside its own start and finish; the turns are trimmed after.
  const room = Math.max(1, profile.maxCues - 2);
  const spans: { from: number; to: number; cues: typeof middle; stop?: CourseCue }[] = [];
  let from = 0;
  let rest = middle;
  while (rest.filter(kept).length > room) {
    const musts = rest.filter(kept);
    const share = musts.slice(0, room);
    const stop = [...share].reverse().find((c) => c.cue.type === "stop" && c.cue.vertex > from);
    let to = stop ? stop.cue.vertex : Math.floor((share[room - 1].cue.vertex + musts[room].cue.vertex) / 2);
    // Cues on one record cannot be parted: the cut goes after them.
    if (to <= from) to = Math.min(last, Math.max(from + 1, share[room - 1].cue.vertex));
    // In route order: up to the stop, or every cue before the cut, but never more cues it must keep than its room:
    // where those past its share are on the cut's record, they start the next part, which begins on that record.
    const before = rest.filter((c) => c.cue.vertex <= to);
    const taken = stop
      ? rest.slice(0, rest.indexOf(stop) + 1)
      : before.filter(kept).length > room
        ? rest.slice(0, rest.indexOf(share[room - 1]) + 1)
        : before;
    spans.push({ from, to, cues: taken.filter((c) => c !== stop), stop: stop?.cue });
    rest = rest.filter((c) => !taken.includes(c));
    from = to;
    if (from >= last) break;
  }
  spans.push({ from, to: last, cues: rest });
  const nameChars = Array.from(course.name).length;
  return spans.map((span, i) => {
    const suffix = ` ${i + 1}/${spans.length}`;
    const records = course.records.slice(span.from, span.to + 1).map((r) => ({
      ...r,
      distM: r.distM - course.records[span.from].distM,
      timeS: r.timeS - course.records[span.from].timeS,
    }));
    const end = records[records.length - 1];
    // Over the device's budget: the least important dropped first, as compileCourse does for a whole course.
    const over = span.cues.length + 2 - profile.maxCues;
    const dropped = new Set(
      over > 0
        ? span.cues
            .map((c, j) => ({ j, priority: c.priority }))
            .filter((c) => c.priority !== PROTECTED)
            .sort((a, b) => a.priority - b.priority || a.j - b.j)
            .slice(0, over)
            .map((c) => c.j)
        : [],
    );
    const cues: CourseCue[] = [
      { type: "start", vertex: 0, name: i === 0 ? tEs("Start") : tEs("Part {n}", { n: i + 1 }), text: i === 0 ? tEs("Start.") : tEs("Part {n} of {count}.", { n: i + 1, count: spans.length }) },
      ...span.cues.filter((_, j) => !dropped.has(j)).map(({ cue }) => ({ ...cue, vertex: cue.vertex - span.from })),
      span.stop
        ? { ...span.stop, type: "finish", vertex: records.length - 1 }
        : { type: "finish", vertex: records.length - 1, name: i === spans.length - 1 ? tEs("Finish") : tEs("End {n}", { n: i + 1 }), text: i === spans.length - 1 ? tEs("Finish.") : tEs("End of part {n}; part {next} starts here.", { n: i + 1, next: i + 2 }) },
    ];
    const [climbM, descentM] = course.climbM === null ? [null, null] : climbAndDescent(records);
    const { priorities: _priorities, ...whole } = course;
    const part: Course = {
      ...whole,
      name: Array.from(course.name).slice(0, Math.max(0, nameChars - suffix.length)).join("").trimEnd() + suffix,
      records,
      cues,
      totalM: end.distM,
      totalS: end.timeS,
      climbM,
      descentM,
      trim: { ...course.trim, cuesBefore: span.cues.length + 2, cuesKept: cues.length, protectedOver: false, pointsBefore: records.length, pointsKept: records.length, part: { index: i + 1, of: spans.length } },
    };
    part.trim.bytes = course.format === "fit" ? writeFit(part).length : UTF8.encode(writeTcx(part)).length;
    return part;
  });
}

/** Climb and descent along a part's records, counted past a 3 m hysteresis so the profile's noise does not add up. */
function climbAndDescent(records: readonly CourseRecord[]): [number, number] {
  let climb = 0;
  let descent = 0;
  let base: number | null = null;
  for (const { ele } of records) {
    if (ele == null) continue;
    if (base == null) base = ele;
    else if (ele - base >= 3) { climb += ele - base; base = ele; }
    else if (base - ele >= 3) { descent += base - ele; base = ele; }
  }
  return [Math.round(climb), Math.round(descent)];
}

/** What a course that came in parts says: why, and how many files. */
export function partsLine(parts: readonly Pick<Course, "format" | "trim">[]): string {
  const { profile, protectedCues } = parts[0].trim;
  const head = tEs("{format} course for {device}", { format: parts[0].format.toUpperCase(), device: profile.label });
  return `${head}: ${tEs("needs {needed} cues, but the device shows {max}. Saved as {parts} parts, a file each.", { needed: count(protectedCues), max: count(profile.maxCues), parts: parts.length })}`;
}

/** The file's name: the GPX export's (gpxText.ts exportFileName), with the format's extension. */
export function courseFileName(route: Pick<RouteResponse, "preset" | "distance_m">, format: CourseFormat, part?: number): string {
  return exportFileName(route).replace(/\.gpx$/, part ? `-part-${part}.${format}` : `.${format}`);
}
