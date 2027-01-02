/**
 * GPX in and out, in the browser: nothing here touches the network.
 *
 * Reading is gpxParse.ts, loaded only when a file is opened.
 *
 * Writing builds GPX 1.1 from the planned route alone (PLAN.md, Formats and
 * the export cleanliness rules): the application as creator, no author, no
 * timestamp (a signed-out plan has no stored version time and the clock would
 * make the file differ run to run), fixed coordinate precision and a fixed
 * attribute order, so the same route always gives the same bytes. The
 * OpenStreetMap credit sits in metadata/copyright with no year (PLAN.md:42)
 * and the route's full attribution in metadata/desc. Track points carry
 * <ele> from the route's elevation profile where it has one (gpxText.ts,
 * elevationsAlong), to a tenth of a metre.
 */
import type { LonLat } from "./geo.ts";
import { tEs } from "./i18n.ts";
import { LOOP_START_NAME } from "./loop.ts";
import { VIA_POINT_NAME } from "./pointKinds.ts";

export const GPX_NS_11 = "http://www.topografix.com/GPX/1/1";
export const GPX_NS_10 = "http://www.topografix.com/GPX/1/0";

/** PLAN.md, Moderation and abuse limits: GPX uploads. The same caps apply here. */
export const MAX_GPX_BYTES = 20 * 1024 * 1024;
export const MAX_GPX_POINTS = 100_000;

export interface GpxPoint {
  lon: number;
  lat: number;
  name?: string;
  /** A route point's description: in a RouteMaker export, the stop's details. */
  desc?: string;
}

export interface GpxTrack {
  name?: string;
  segments: LonLat[][];
  /** Each trkpt's <ele> in metres, segment for segment and point for point; null where it has none. */
  elevations?: (number | null)[][];
}

export interface GpxRoute {
  name?: string;
  type?: string;
  /** rte/cmt: in a RouteMaker export, the sliders the route was planned with (PLAN_DIALS_PREFIX). */
  cmt?: string;
  points: GpxPoint[];
}

export interface GpxFile {
  version: "1.0" | "1.1";
  creator?: string;
  name?: string;
  tracks: GpxTrack[];
  routes: GpxRoute[];
  waypoints: GpxPoint[];
  /** Points dropped for an unusable lat or lon. */
  skipped: number;
}

// ---------------------------------------------------------------------------
// Writing

/** The credit GPX 1.1 metadata/copyright carries (PLAN.md:41-42). */
export const COPYRIGHT_AUTHOR = "OpenStreetMap contributors";
export const COPYRIGHT_LICENSE = "https://opendatacommons.org/licenses/odbl/1-0/";
export const OSM_COPYRIGHT_PAGE = "https://www.openstreetmap.org/copyright";
export const CREATOR = "RouteMaker";
/** rte/type of an exported plan, so the file reopens with its ride type. */
export const PLAN_TYPE_PREFIX = "routemaker:";
/**
 * rte/cmt of an exported plan: the sliders it was planned with, as
 * "routemaker:stress=50;hills=-50;when=weekend", so the file reopens with them.
 */
export const PLAN_DIALS_PREFIX = "routemaker:";

/** The sliders an export carries (dials.ts, Dials; `when` as the route was planned). */
export interface ExportDials {
  stress: number;
  hills: number;
  when?: string | null;
  carrying?: string | null;
  assist?: boolean;
  /** A loop the rider chose (OWNER-DECISIONS 374), so the file opens as one again. */
  loop?: boolean;
  /** "Keep to roads, not trails" (OWNER-DECISIONS 463), so the file reopens on roads only; not on Mass Ride, which always is. */
  trailsOff?: boolean;
  /** "Easy MTB trails" on Default and Trailmaxxing, so the file reopens on the MTB trails it rode. */
  easyMtb?: boolean;
  /** "Paved only" (the Surface setting), as the link carries it (paved=1). */
  paved?: boolean;
  /** "Avoid ferries", as the link carries it (noferry=1). */
  avoidFerries?: boolean;
  /** The hardest trail level (the Surface setting), as the link carries it (level=N, 0 included). */
  mtbLevel?: number;
  /** Mountain Bike's preferred trail level, as the link carries it (prefer=N). */
  mtbPreferred?: number;
  /** Mountain Bike's "ATV trails", as the link carries it (atv=1). */
  atvTrails?: boolean;
  /** A loop that comes back the same way, as the link carries it (outback=1). */
  outAndBack?: boolean;
  /** Fewer turns, as the link carries it (fewerturns=1). */
  fewerTurns?: boolean;
  /** The seconds a turn counts as, as the link carries it (turns=N, 0 included). */
  turnSeconds?: number;
  /** The rider's weight for sharp bends, as the link carries it (bends=N). */
  bendWeight?: number;
  /** The rider's wait weight, above the ride type's own, as the link carries it (waits=N). */
  waitWeight?: number;
  /** The rider's sharp-turn weight, as the link carries it (sharpturns=N, 0 included). */
  sharpTurnWeight?: number;
}

export function dialsComment(dials: ExportDials): string {
  const parts = [`stress=${Math.round(dials.stress)}`, `hills=${Math.round(dials.hills)}`];
  if (dials.when) parts.push(`when=${dials.when}`);
  if (dials.carrying) parts.push(`carrying=${dials.carrying}`);
  if (dials.assist) parts.push("assist=1");
  if (dials.loop) parts.push("loop=1");
  if (dials.trailsOff) parts.push("trailsoff=1");
  if (dials.easyMtb) parts.push("easymtb=1");
  if (dials.paved) parts.push("paved=1");
  if (dials.avoidFerries) parts.push("noferry=1");
  if (typeof dials.mtbLevel === "number") parts.push(`level=${dials.mtbLevel}`);
  if (dials.mtbPreferred) parts.push(`prefer=${dials.mtbPreferred}`);
  if (dials.atvTrails) parts.push("atv=1");
  if (dials.outAndBack) parts.push("outback=1");
  if (dials.fewerTurns) parts.push("fewerturns=1");
  if (typeof dials.turnSeconds === "number") parts.push(`turns=${dials.turnSeconds}`);
  if (dials.bendWeight) parts.push(`bends=${dials.bendWeight}`);
  if (dials.waitWeight) parts.push(`waits=${dials.waitWeight}`);
  if (typeof dials.sharpTurnWeight === "number") parts.push(`sharpturns=${dials.sharpTurnWeight}`);
  return PLAN_DIALS_PREFIX + parts.join(";");
}

/** The fields of a dials comment, or null for any other comment. Values are checked by the caller (dials.ts). */
export function parseDialsComment(cmt: string | undefined): Record<string, string> | null {
  if (!cmt || !cmt.startsWith(PLAN_DIALS_PREFIX)) return null;
  const fields: Record<string, string> = {};
  for (const part of cmt.slice(PLAN_DIALS_PREFIX.length).split(";")) {
    const eq = part.indexOf("=");
    if (eq > 0) fields[part.slice(0, eq).trim()] = part.slice(eq + 1).trim();
  }
  return "stress" in fields || "hills" in fields ? fields : null;
}

export interface GpxExport {
  /** The route's name, e.g. "Group Ride route, 7.6 mi (12.3 km)". */
  name: string;
  /** One line about the ride: type, distance, climb. */
  description: string;
  /** The route answer's attribution strings. */
  attribution: readonly string[];
  /** The ride type's id, written into rte/type. */
  preset: string;
  /** The sliders the route was planned with, written into rte/cmt; left out when unknown. */
  dials?: ExportDials;
  /** The ride type and sliders in words, written into rte/desc. */
  rideText?: string;
  /** The route description (plain text, a line to an entry), written into rte/desc after rideText. */
  routeText?: string;
  /** The plan's own points: start, vias, end (in a loop, the start and finish, then stops). */
  planPoints: readonly LonLat[];
  /**
   * The via points among them (v0.7.0, "Via points vs stops"), by index: each is a route point named
   * "Via point", never a numbered stop, so a file opened again keeps each point's kind.
   */
  vias?: readonly number[];
  /** The stops' own names by index (2026-10-24): a named stop's route point carries its name, as a file opens it. */
  stopNames?: ReadonlyMap<number, string>;
  /** The stops' details by index (2026-12-13): each its route point's <desc>, as text. */
  stopDetails?: ReadonlyMap<number, string>;
  /** A loop the rider chose (OWNER-DECISIONS 374): the first point is "Start and finish" and the rest are stops. */
  loop?: boolean;
  /** The route line. */
  geometry: readonly LonLat[];
  /**
   * Metres above sea level at each vertex of `geometry`, index for index, from
   * the route's elevation profile; null (or the array absent) where it has none,
   * and that trkpt is written without <ele>.
   */
  elevations?: readonly (number | null)[];
}

function escapeXml(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    // Characters XML 1.0 cannot carry at all.
    .replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f￾￿]/g, "");
}

function position([lon, lat]: LonLat): string {
  return `lat="${lat.toFixed(6)}" lon="${lon.toFixed(6)}"`;
}

export function planPointName(index: number, count: number, loop = false): string {
  if (index === 0) return loop ? LOOP_START_NAME : "Start";
  if (!loop && index === count - 1) return "End";
  return `Stop ${index}`;
}

/**
 * Every plan point's name in a file, in English whatever the language, as opening one reads its roles by them (pointKinds.ts ROLE_NAME): stops numbered among themselves (or by their own names, 2026-10-24), via points
 * named VIA_POINT_NAME.
 */
export function planPointNames(count: number, loop = false, vias: readonly number[] = [], names: ReadonlyMap<number, string> = new Map()): string[] {
  let stops = 0;
  return Array.from({ length: count }, (_, index) => {
    if (index === 0 || (!loop && index === count - 1)) return planPointName(index, count, loop);
    if (vias.includes(index)) return VIA_POINT_NAME;
    stops += 1;
    return names.get(index) ?? `Stop ${stops}`;
  });
}

/**
 * The GPX 1.1 document for a planned route. Children are in the order the
 * GPX 1.1 schema's sequences require (metadata, wpt, rte, trk; name, desc,
 * copyright, link, keywords in metadata).
 */
export function writeGpx(input: GpxExport): string {
  const lines: string[] = [];
  const credit = input.attribution.length ? input.attribution.join("; ") : `© ${COPYRIGHT_AUTHOR}, ODbL`;
  lines.push('<?xml version="1.0" encoding="UTF-8"?>');
  lines.push(
    `<gpx xmlns="${GPX_NS_11}" version="1.1" creator="${CREATOR}"` +
      ` xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"` +
      ` xsi:schemaLocation="${GPX_NS_11} http://www.topografix.com/GPX/1/1/gpx.xsd">`,
  );
  lines.push("  <metadata>");
  lines.push(`    <name>${escapeXml(input.name)}</name>`);
  lines.push(`    <desc>${escapeXml(tEs("Route data: {credit}.", { credit }))}</desc>`);
  lines.push(`    <copyright author="${escapeXml(COPYRIGHT_AUTHOR)}">`);
  lines.push(`      <license>${COPYRIGHT_LICENSE}</license>`);
  lines.push("    </copyright>");
  lines.push(`    <link href="${OSM_COPYRIGHT_PAGE}">`);
  lines.push(`      <text>© ${escapeXml(COPYRIGHT_AUTHOR)}</text>`);
  lines.push("    </link>");
  lines.push("  </metadata>");
  if (input.planPoints.length >= 2) {
    lines.push("  <rte>");
    lines.push(`    <name>${escapeXml(input.name)}</name>`);
    if (input.dials) {
      const dials = input.loop === true ? { ...input.dials, loop: true } : input.dials;
      lines.push(`    <cmt>${escapeXml(dialsComment(dials))}</cmt>`);
    }
    const routeDesc = [input.rideText, input.routeText].filter((part) => part).join("\n\n");
    if (routeDesc) lines.push(`    <desc>${escapeXml(routeDesc)}</desc>`);
    lines.push(`    <type>${escapeXml(PLAN_TYPE_PREFIX + input.preset)}</type>`);
    const names = planPointNames(input.planPoints.length, input.loop === true, input.vias, input.stopNames);
    input.planPoints.forEach((p, index) => {
      lines.push(`    <rtept ${position(p)}>`);
      lines.push(`      <name>${escapeXml(names[index])}</name>`);
      // A stop's details (a shopping list, an interval set), after its name as GPX 1.1's wptType orders them.
      const details = input.stopDetails?.get(index);
      if (details) lines.push(`      <desc>${escapeXml(details)}</desc>`);
      lines.push("    </rtept>");
    });
    lines.push("  </rte>");
  }
  lines.push("  <trk>");
  lines.push(`    <name>${escapeXml(input.name)}</name>`);
  lines.push(`    <desc>${escapeXml(input.description)}</desc>`);
  lines.push("    <type>cycling</type>");
  lines.push("    <trkseg>");
  input.geometry.forEach((p, index) => {
    const ele = input.elevations?.[index];
    // GPX 1.1 wptType: ele is the first child, in metres (https://www.topografix.com/GPX/1/1/, read 2026-10-11).
    if (typeof ele === "number" && Number.isFinite(ele)) {
      lines.push(`      <trkpt ${position(p)}><ele>${ele.toFixed(1)}</ele></trkpt>`);
    } else {
      lines.push(`      <trkpt ${position(p)}/>`);
    }
  });
  lines.push("    </trkseg>");
  lines.push("  </trk>");
  lines.push("</gpx>");
  return `${lines.join("\n")}\n`;
}
