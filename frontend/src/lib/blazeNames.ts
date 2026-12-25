/**
 * THE BASE MAP'S TRAIL NAMES IN THEIR BLAZE. Stephen, 2026-12-25, of one trail named in orange and again in dark grey: "It
 * mixes blaze colors and black". From BASE_PATH_NAMES_MIN_ZOOM the base map names every path as well as our own trail
 * names do, and its tiles know no blazes. So the blazes come from the stress tiles loaded now, by the trail's name, and
 * roadLabelPaint (stressStyle.js) draws the base map's names in them. A name with two colors in view is left dark:
 * which piece is which cannot be told by name.
 */
import { BLAZE_LABEL, STRESS_TILE_LAYER, TRAIL_NAME_TILE_LAYER, roadLabelPaint, setBlazedPaths } from "../stressStyle.js";
import { STRESS_SOURCE_ID } from "./mapStyle.ts";

/** The base map's layer that names paths, and the zoom it starts at (@protomaps/basemaps). */
export const BASE_PATH_NAMES_LAYER = "roads_labels_minor";
export const BASE_PATH_NAMES_MIN_ZOOM = 15;
/** How long to wait for more tiles before looking again (ms; our default): a change lays the base map's tiles out again. */
const SETTLE_MS = 150;

type DataEvent = { sourceId?: string; tile?: unknown };
/** The parts of a MapLibre map this uses. */
export interface BlazeNamesMap {
  getZoom(): number;
  getBounds(): { getWest(): number; getSouth(): number; getEast(): number; getNorth(): number };
  getLayer(id: string): unknown;
  getSource(id: string): unknown;
  setPaintProperty(id: string, name: string, value: never): unknown;
  querySourceFeatures(id: string, options: never): Array<{ properties?: Record<string, unknown> | null; geometry: Geometry }>;
  on(event: "idle" | "moveend" | "sourcedata", listener: (event: DataEvent) => void): unknown;
  off(event: "idle" | "moveend" | "sourcedata", listener: (event: DataEvent) => void): unknown;
}

type Geometry = { type: string; coordinates: unknown };
/** A line's length in degrees of latitude: enough to compare pieces of one trail. */
function lineLength({ type, coordinates }: Geometry): number {
  const lines = (type === "LineString" ? [coordinates] : type === "MultiLineString" ? coordinates : []) as [number, number][][];
  let sum = 0;
  for (const line of lines) for (let i = 1; i < line.length; i += 1) sum += Math.hypot((line[i][0] - line[i - 1][0]) * Math.cos((line[i][1] * Math.PI) / 180), line[i][1] - line[i - 1][1]);
  return sum;
}

/**
 * The trails' names in the tiles loaded now, by the one blaze each has ({ orange: ["Orange Trail"] }), in a set order.
 * As in the rebuild (pipeline/trail_routes.py BLAZE_CARRY_SHARE), a blaze on under half of the trail there is most
 * often another trail's that shares a stretch: the name stays dark.
 */
export function blazedNames(map: BlazeNamesMap): Record<string, string[]> {
  const trails = new Map<string, { all: number; blazed: number; blazes: Set<string> }>();
  for (const [sourceLayer, property] of [[STRESS_TILE_LAYER, "name"], [TRAIL_NAME_TILE_LAYER, "trail_name"]]) {
    for (const { properties, geometry } of map.querySourceFeatures(STRESS_SOURCE_ID, { sourceLayer, filter: ["has", property] } as never)) {
      const name = String(properties?.[property]);
      const trail = trails.get(name) ?? { all: 0, blazed: 0, blazes: new Set<string>() };
      trails.set(name, trail);
      const length = lineLength(geometry);
      trail.all += length;
      if (!properties?.blaze) continue;
      trail.blazed += length;
      trail.blazes.add(String(properties.blaze));
    }
  }
  const out: Record<string, string[]> = {};
  for (const blaze of Object.keys(BLAZE_LABEL.light)) {
    const names = [...trails].filter(([, t]) => t.blazes.size === 1 && t.blazes.has(blaze) && t.blazed >= t.all / 2).map(([name]) => name);
    if (names.length > 0) out[blaze] = names.sort();
  }
  return out;
}

/** The stress tiles in view (their closest zoom, 14), as a key: a ride's map moves at every fix, mostly within the same ones. */
function tilesInView(map: BlazeNamesMap): string {
  const n = 2 ** 14;
  const x = (lon: number) => Math.floor(((lon + 180) / 360) * n);
  const y = (lat: number) => Math.floor(((1 - Math.asinh(Math.tan((lat * Math.PI) / 180)) / Math.PI) / 2) * n);
  const b = map.getBounds();
  return [x(b.getWest()), y(b.getNorth()), x(b.getEast()), y(b.getSouth())].join();
}

/** Keep the base map's trail names in the blazes of the tiles on the map. Returns its stop. */
export function syncBlazeNames(map: BlazeNamesMap): () => void {
  let applied = "{}";
  let timer: ReturnType<typeof setTimeout> | undefined;
  // Looked at again only once a tile has loaded or the map has moved onto other tiles.
  let dirty = true;
  let seen = "";
  const update = () => {
    if (!dirty || map.getZoom() < BASE_PATH_NAMES_MIN_ZOOM || !map.getLayer(BASE_PATH_NAMES_LAYER) || !map.getSource(STRESS_SOURCE_ID)) return;
    dirty = false;
    seen = tilesInView(map);
    const names = blazedNames(map);
    const next = JSON.stringify(names);
    if (next === applied) return;
    applied = next;
    setBlazedPaths(names);
    const paint = roadLabelPaint();
    for (const property of ["text-color", "text-halo-color"] as const) map.setPaintProperty(BASE_PATH_NAMES_LAYER, property, paint[property] as never);
  };
  const onData = (event: DataEvent) => {
    if (event.sourceId !== STRESS_SOURCE_ID || !event.tile) return;
    dirty = true;
    if (timer !== undefined) return;
    timer = setTimeout(() => {
      timer = undefined;
      update();
    }, SETTLE_MS);
  };
  const onMove = () => void (dirty ||= tilesInView(map) !== seen);
  map.on("sourcedata", onData);
  map.on("moveend", onMove);
  map.on("idle", update);
  return () => {
    clearTimeout(timer);
    setBlazedPaths({});
    map.off("sourcedata", onData);
    map.off("moveend", onMove);
    map.off("idle", update);
  };
}
