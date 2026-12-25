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
  getLayer(id: string): unknown;
  getSource(id: string): unknown;
  setPaintProperty(id: string, name: string, value: never): unknown;
  querySourceFeatures(id: string, options: never): Array<{ properties?: Record<string, unknown> | null }>;
  on(event: "idle" | "sourcedata", listener: (event: DataEvent) => void): unknown;
  off(event: "idle" | "sourcedata", listener: (event: DataEvent) => void): unknown;
}

/** The trails' names in the tiles loaded now, by the one blaze each has ({ orange: ["Orange Trail"] }), in a set order. */
export function blazedNames(map: BlazeNamesMap): Record<string, string[]> {
  const colors = new Map<string, Set<string>>();
  for (const [sourceLayer, property] of [[STRESS_TILE_LAYER, "name"], [TRAIL_NAME_TILE_LAYER, "trail_name"]]) {
    for (const { properties } of map.querySourceFeatures(STRESS_SOURCE_ID, { sourceLayer, filter: ["all", ["has", "blaze"], ["has", property]] } as never)) {
      const name = String(properties?.[property]);
      colors.set(name, (colors.get(name) ?? new Set()).add(String(properties?.blaze)));
    }
  }
  const out: Record<string, string[]> = {};
  for (const blaze of Object.keys(BLAZE_LABEL.light)) {
    const names = [...colors].filter(([, seen]) => seen.size === 1 && seen.has(blaze)).map(([name]) => name);
    if (names.length > 0) out[blaze] = names.sort();
  }
  return out;
}

/** Keep the base map's trail names in the blazes of the tiles on the map. Returns its stop. */
export function syncBlazeNames(map: BlazeNamesMap): () => void {
  let applied = "{}";
  let timer: ReturnType<typeof setTimeout> | undefined;
  const update = () => {
    if (map.getZoom() < BASE_PATH_NAMES_MIN_ZOOM || !map.getLayer(BASE_PATH_NAMES_LAYER) || !map.getSource(STRESS_SOURCE_ID)) return;
    const names = blazedNames(map);
    const next = JSON.stringify(names);
    if (next === applied) return;
    applied = next;
    setBlazedPaths(names);
    const paint = roadLabelPaint();
    for (const property of ["text-color", "text-halo-color"] as const) map.setPaintProperty(BASE_PATH_NAMES_LAYER, property, paint[property] as never);
  };
  const onData = (event: DataEvent) => {
    if (event.sourceId !== STRESS_SOURCE_ID || !event.tile || timer !== undefined) return;
    timer = setTimeout(() => {
      timer = undefined;
      update();
    }, SETTLE_MS);
  };
  map.on("sourcedata", onData);
  map.on("idle", update);
  return () => {
    clearTimeout(timer);
    setBlazedPaths({});
    map.off("sourcedata", onData);
    map.off("idle", update);
  };
}
