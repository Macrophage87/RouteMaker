/**
 * GPX in, in the browser: nothing here touches the network.
 *
 * Reading is a small hand-written XML scanner rather than DOMParser, for two
 * reasons: it runs in a Web Worker (DOMParser does not exist there), so a
 * 20 MB file does not hold the page, and node --test can run it. It reads only
 * what the planner needs - track, route and waypoint positions and names - and
 * refuses what PLAN.md's import rules refuse (Moderation and abuse limits):
 * anything but well-formed GPX 1.0 or 1.1, a file over 20 MB or 100,000
 * points, and any DOCTYPE, which is where XML entity attacks live (the server
 * side uses defusedxml for the same reason).
 */
import type { LonLat } from "./geo.ts";
import { GPX_NS_10, GPX_NS_11, MAX_GPX_BYTES, MAX_GPX_POINTS, type GpxPoint, type GpxTrack, type GpxRoute, type GpxFile } from "./gpx.ts";

/** A sentence in English with {places}, and their values. */
export interface Phrase {
  english: string;
  vars?: Readonly<Record<string, string | number>>;
}
export const filled = ({ english, vars }: Phrase): string => english.replace(/\{(\w+)\}/g, (all, key: string) => String(vars?.[key] ?? all));

export class GpxError extends Error {
  readonly code: "not-gpx" | "malformed" | "doctype" | "too-big" | "too-many-points";
  /** The sentence before its places were filled, and the places: the page words it (gpxImport.ts worded). */
  readonly phrase: Phrase;
  constructor(code: GpxError["code"], english: string, vars?: Phrase["vars"]) {
    super(filled({ english, vars }));
    this.phrase = { english, vars };
    this.code = code;
    this.name = "GpxError";
  }
}

const ENTITIES: Record<string, string> = { lt: "<", gt: ">", amp: "&", quot: '"', apos: "'" };

function decodeEntities(text: string): string {
  if (!text.includes("&")) return text;
  return text.replace(/&(#x[0-9a-fA-F]+|#[0-9]+|[a-zA-Z]+);/g, (whole, ref: string) => {
    if (ref[0] === "#") {
      const code = ref[1] === "x" ? parseInt(ref.slice(2), 16) : parseInt(ref.slice(1), 10);
      return Number.isFinite(code) && code > 0 && code <= 0x10ffff ? String.fromCodePoint(code) : whole;
    }
    const named = ENTITIES[ref];
    if (named === undefined) throw new GpxError("malformed", "Unknown XML entity {entity}.", { entity: `&${ref};` });
    return named;
  });
}

const ATTRIBUTE = /([^\s=]+)\s*=\s*(?:"([^"]*)"|'([^']*)')/g;

const NO_ATTRIBUTES: ReadonlyMap<string, string> = new Map();

function parseAttributes(body: string): ReadonlyMap<string, string> {
  if (!body.includes("=")) return NO_ATTRIBUTES;
  const attributes = new Map<string, string>();
  ATTRIBUTE.lastIndex = 0;
  let match: RegExpExecArray | null;
  while ((match = ATTRIBUTE.exec(body)) !== null) {
    attributes.set(match[1], decodeEntities(match[2] ?? match[3] ?? ""));
  }
  return attributes;
}

/** The index of the `>` closing a tag that starts at `from`, skipping quoted values. */
function tagEnd(text: string, from: number): number {
  const first = text.indexOf(">", from);
  if (first < 0) return -1;
  // Nearly every tag has no quote before its first ">", or balanced ones.
  let quotes = 0;
  let mixed = false;
  for (let i = from; i < first; i += 1) {
    const c = text.charCodeAt(i);
    if (c === 34) quotes += 1;
    else if (c === 39) mixed = true;
  }
  if (!mixed && quotes % 2 === 0) return first;
  let quote = "";
  for (let i = from; i < text.length; i += 1) {
    const c = text[i];
    if (quote) {
      if (c === quote) quote = "";
    } else if (c === '"' || c === "'") {
      quote = c;
    } else if (c === ">") {
      return i;
    }
  }
  return -1;
}

function coordinate(value: string | undefined, limit: number): number | null {
  if (value === undefined || value.trim() === "") return null;
  const n = Number(value);
  return Number.isFinite(n) && Math.abs(n) <= limit ? n : null;
}

interface Open {
  qname: string;
  /** The element's GPX local name, or null for an element from another namespace. */
  gpx: string | null;
  scope: Map<string, string>;
}

/** Elements whose text the reader keeps. */
const TEXT_ELEMENTS = new Set(["name", "type", "cmt", "desc", "ele"]);

/**
 * Read a GPX document. Throws GpxError for anything that is not well-formed
 * GPX 1.0 or 1.1 within the caps.
 */
export function parseGpx(text: string): GpxFile {
  if (text.length > MAX_GPX_BYTES) {
    throw new GpxError("too-big", "The file is larger than 20 MB.");
  }
  const stack: Open[] = [];
  let file = null as GpxFile | null;
  let rootClosed = false;
  let points = 0;
  let track: GpxTrack | null = null;
  let segment: LonLat[] | null = null;
  let heights: (number | null)[] | null = null;
  // Whether the trkpt open now was kept, so the <ele> of a skipped one is not given to the one before.
  let trkptKept = false;
  let route: GpxRoute | null = null;
  let point: GpxPoint | null = null;
  // Set inside the helpers below, so declared without narrowing to null.
  let capture = null as string | null;

  const countPoint = () => {
    points += 1;
    if (points > MAX_GPX_POINTS) {
      throw new GpxError("too-many-points", "The file has more than {count} points.", { count: MAX_GPX_POINTS.toLocaleString("en-US") });
    }
  };

  const parentGpx = () => (stack.length ? stack[stack.length - 1].gpx : null);

  const outsideRoot = (chunk: string) => {
    // Text before any element: not XML at all (a PDF, a FIT file, a picture), so not GPX (backlog 2026-11-12 review).
    if (chunk.trim() && file === null && !rootClosed) throw new GpxError("not-gpx", "This is not a GPX file.");
    if (chunk.trim() && (file === null || rootClosed)) {
      throw new GpxError("malformed", "The file has text outside its GPX element.");
    }
  };

  const open = (qname: string, attributes: ReadonlyMap<string, string>): Open => {
    const outer = stack.length ? stack[stack.length - 1].scope : new Map<string, string>();
    let scope = outer;
    for (const [key, value] of attributes) {
      if (key === "xmlns" || key.startsWith("xmlns:")) {
        if (scope === outer) scope = new Map(outer);
        scope.set(key === "xmlns" ? "" : key.slice(6), value);
      }
    }
    const colon = qname.indexOf(":");
    const prefix = colon < 0 ? "" : qname.slice(0, colon);
    const local = colon < 0 ? qname : qname.slice(colon + 1);
    const ns = scope.get(prefix);
    const gpx = ns === GPX_NS_11 || ns === GPX_NS_10 ? local : null;
    return { qname, gpx, scope };
  };

  const start = (element: Open, attributes: ReadonlyMap<string, string>) => {
    const parent = parentGpx();
    if (stack.length === 0) {
      if (file !== null || rootClosed) throw new GpxError("malformed", "The file has more than one root element.");
      const version = attributes.get("version");
      if (element.gpx !== "gpx" || (version !== "1.0" && version !== "1.1")) {
        throw new GpxError("not-gpx", "This is not a GPX 1.0 or 1.1 file.");
      }
      const expected = version === "1.1" ? GPX_NS_11 : GPX_NS_10;
      if (element.scope.get(element.qname.includes(":") ? element.qname.split(":")[0] : "") !== expected) {
        throw new GpxError("not-gpx", "This is not a GPX 1.0 or 1.1 file.");
      }
      file = { version, creator: attributes.get("creator"), tracks: [], routes: [], waypoints: [], skipped: 0 };
      return;
    }
    const current = file as GpxFile | null;
    if (!current || element.gpx === null) return;
    const name = element.gpx;
    if (name === "trk" && parent === "gpx") {
      track = { segments: [], elevations: [] };
      current.tracks.push(track);
    } else if (name === "trkseg" && parent === "trk" && track) {
      segment = [];
      heights = [];
      track.segments.push(segment);
      track.elevations?.push(heights);
    } else if (name === "rte" && parent === "gpx") {
      route = { points: [] };
      current.routes.push(route);
    } else if (
      (name === "trkpt" && parent === "trkseg") ||
      (name === "rtept" && parent === "rte") ||
      (name === "wpt" && parent === "gpx")
    ) {
      countPoint();
      trkptKept = false;
      const lat = coordinate(attributes.get("lat"), 90);
      const lon = coordinate(attributes.get("lon"), 180);
      if (lat === null || lon === null) {
        current.skipped += 1;
        point = null;
        return;
      }
      if (name === "trkpt") {
        segment?.push([lon, lat]);
        heights?.push(null);
        trkptKept = true;
      } else {
        point = { lon, lat };
        if (name === "rtept") route?.points.push(point);
        else current.waypoints.push(point);
      }
    } else if (TEXT_ELEMENTS.has(name)) {
      capture = "";
    }
  };

  const end = (element: Open) => {
    const current = file as GpxFile | null;
    const name = element.gpx;
    if (stack.length === 0) {
      rootClosed = true;
      return;
    }
    if (!current || name === null) return;
    const parent = parentGpx();
    if (TEXT_ELEMENTS.has(name) && capture !== null) {
      const value = capture.trim();
      capture = null;
      if (!value) return;
      if (name === "name") {
        if ((parent === "metadata" && stack.length === 2) || (parent === "gpx" && stack.length === 1)) current.name ??= value;
        else if (parent === "trk" && track) track.name = value;
        else if (parent === "rte" && route) route.name = value;
        else if ((parent === "rtept" || parent === "wpt") && point) point.name = value;
      } else if (name === "type" && parent === "rte" && route) {
        route.type = value;
      } else if (name === "desc" && parent === "rtept" && point) {
        point.desc = value;
      } else if (name === "cmt" && parent === "rte" && route) {
        route.cmt = value;
      } else if (name === "ele" && parent === "trkpt" && trkptKept && heights && heights.length) {
        const ele = Number(value);
        if (Number.isFinite(ele)) heights[heights.length - 1] = ele;
      }
      return;
    }
    if (name === "trk") track = null;
    else if (name === "trkseg") {
      segment = null;
      heights = null;
    }
    else if (name === "rte") route = null;
    else if (name === "rtept" || name === "wpt") point = null;
  };

  let i = 0;
  const n = text.length;
  if (text.charCodeAt(0) === 0xfeff) i = 1;
  while (i < n) {
    const lt = text.indexOf("<", i);
    const chunk = text.slice(i, lt < 0 ? n : lt);
    if (chunk) {
      if (stack.length === 0) outsideRoot(chunk);
      else if (capture !== null) capture += decodeEntities(chunk);
      else if (chunk.includes("&")) decodeEntities(chunk);
    }
    if (lt < 0) break;
    if (text.startsWith("<!--", lt)) {
      const close = text.indexOf("-->", lt + 4);
      if (close < 0) throw new GpxError("malformed", "The file ends inside a comment.");
      i = close + 3;
      continue;
    }
    if (text.startsWith("<![CDATA[", lt)) {
      const close = text.indexOf("]]>", lt + 9);
      if (close < 0 || stack.length === 0) throw new GpxError("malformed", "The file has a broken CDATA section.");
      if (capture !== null) capture += text.slice(lt + 9, close);
      i = close + 3;
      continue;
    }
    if (text.startsWith("<!", lt)) {
      // DOCTYPE, ENTITY and the rest of the DTD: refused, never expanded.
      throw new GpxError("doctype", "GPX files with a DOCTYPE are not accepted.");
    }
    if (text.startsWith("<?", lt)) {
      const close = text.indexOf("?>", lt + 2);
      if (close < 0) throw new GpxError("malformed", "The file ends inside a processing instruction.");
      i = close + 2;
      continue;
    }
    const gt = tagEnd(text, lt + 1);
    if (gt < 0) throw new GpxError("malformed", "The file ends inside a tag.");
    const body = text.slice(lt + 1, gt);
    i = gt + 1;
    if (body[0] === "/") {
      const qname = body.slice(1).trim();
      const top = stack.pop();
      if (!top || top.qname !== qname) throw new GpxError("malformed", "The file's tags do not match up.");
      end(top);
      continue;
    }
    const selfClosing = body.endsWith("/");
    const inner = selfClosing ? body.slice(0, -1) : body;
    const nameEnd = inner.search(/[\s]/);
    const qname = nameEnd < 0 ? inner : inner.slice(0, nameEnd);
    if (!qname || !/^[A-Za-z_][\w.:-]*$/.test(qname)) throw new GpxError("malformed", "The file has a broken tag.");
    const attributes = parseAttributes(nameEnd < 0 ? "" : inner.slice(nameEnd));
    const element = open(qname, attributes);
    start(element, attributes);
    if (selfClosing) {
      end(element);
    } else {
      stack.push(element);
    }
  }
  if (stack.length || !file) {
    throw new GpxError(file ? "malformed" : "not-gpx", file ? "The file ends before its GPX element does." : "This is not a GPX file.");
  }
  return file;
}
