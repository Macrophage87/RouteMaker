/**
 * THE RIDE MAP'S OTHER LABELS, LARGER. In a ride the street, trail and route names go up to ROAD_LABEL.rideSize (20 px,
 * MapView's rideLabels effect). The map's smaller labels go up by the same share (the accessibility review,
 * 2026-10-29): the steep-grade marks' grades, a safety cue on Mass and Novice rides (13 to 17 px), the trail mile
 * markers (12 to 16 px, each sign with its figure), the mountain-bike trail names (15 to 20 px) and the climbs'
 * category numbers (9-11 to 12-15 px); and the station names (18 to 24 px, railLayer.ts RIDE_STATION_NAME_SIZE). After the ride each goes back to its own size.
 *
 * WITH THE ACCESSIBILITY SWITCH, or a system asking for more contrast (2026-12-24, the low vision check: at 40 cm 20/60
 * needs about 21 px, and no name grew), Plan and Go take the ride's sizes too, and every other name (LARGE_NAME_LAYERS)
 * the same share, its halo with it: neighborhoods 15 px or more, towns 17 to 23, parks 19 to 23, water and places 20.
 * A ride keeps its own sizes, where the streets come first. The route shields stay small, as the owner chose.
 */
import { MTB_LABEL_LAYER_ID, OTHER_LABEL_LAYER_IDS, PARK_NAME_LAYER_ID, PLACE_LABEL_LAYER_IDS, ROAD_LABEL, accessibilityOn } from "../stressStyle.js";
import { STEEP_GRADE_LAYER } from "./steepGrades.ts";
import { MILES_LAYER } from "./trailMiles.ts";
import { CLIMBS_MARKER_LAYER } from "./climbs.ts";
import { RAIL_LAYERS, STOP_LAYERS } from "./railLayer.ts";
import { RESTRICTED_LABEL_LAYER } from "./restrictedSites.ts";
import { SEA_NAME_LAYER_ID } from "./seaNames.ts";

/** How much larger in a ride: the street names' share (20 / 15). */
export const RIDE_LABEL_SCALE = ROAD_LABEL.rideSize / ROAD_LABEL.size;

/** The layers whose text goes up by RIDE_LABEL_SCALE in a ride. */
export const RIDE_SCALED_LABEL_LAYERS: readonly string[] = [STEEP_GRADE_LAYER, MILES_LAYER, MTB_LABEL_LAYER_ID, CLIMBS_MARKER_LAYER, RAIL_LAYERS.names];

/** The other names, larger by the same share with the accessibility switch, out of a ride. */
export const LARGE_NAME_LAYERS: readonly string[] = [
  ...PLACE_LABEL_LAYER_IDS,
  PARK_NAME_LAYER_ID,
  SEA_NAME_LAYER_ID,
  ...OTHER_LABEL_LAYER_IDS.filter((id) => id !== "roads_shields"),
  STOP_LAYERS[2],
  RESTRICTED_LABEL_LAYER,
  "route-choice-name",
];

/**
 * A layer's `text-size` times `k`, to the whole pixel: a number, or a zoom curve ("interpolate" or "step"), whose
 * sizes are scaled and stops kept (MapLibre takes a zoom curve only at the top, so it cannot be wrapped in a "*"), or
 * a "case" of sizes, at the top or at a stop.
 * Anything else is left as it is.
 */
export function scaledTextSize(size: unknown, k: number): unknown {
  const scale = (v: unknown): unknown => (typeof v === "number" ? Math.round(v * k) : Array.isArray(v) && v[0] === "case" ? v.map(scale) : v);
  if (!Array.isArray(size)) return scale(size);
  // ["interpolate", type, input, stop, size, stop, size, ...]: the sizes from index 4, every other one.
  if (size[0] === "interpolate") return size.map((v, i) => (i >= 4 && i % 2 === 0 ? scale(v) : v));
  // ["step", input, size, stop, size, ...]: the sizes at index 2, 4, ...
  if (size[0] === "step") return size.map((v, i) => (i >= 2 && i % 2 === 0 ? scale(v) : v));
  return scale(size);
}

/** The parts of a MapLibre map the sizes use. */
export interface LabelSizeMap {
  getLayer(id: string): unknown;
  getLayoutProperty(id: string, name: string): unknown;
  setLayoutProperty(id: string, name: string, value: never): void;
  getPaintProperty(id: string, name: string): unknown;
  setPaintProperty(id: string, name: string, value: never): void;
}

/**
 * Each of RIDE_SCALED_LABEL_LAYERS on the map at RIDE_LABEL_SCALE times its own size in a ride or with the accessibility
 * switch (`strong`), each of LARGE_NAME_LAYERS with the switch out of a ride, at its own size otherwise; out of a ride the
 * switch scales their halos too. `base` keeps each layer's own size, taken the first time it is seen; a layer not on the
 * map is skipped, and one already at the size wanted is left alone.
 */
export function applyRideLabelSizes(map: LabelSizeMap, riding: boolean, base: Record<string, unknown>, strong: boolean = accessibilityOn()): void {
  const large = strong && !riding;
  for (const id of [...RIDE_SCALED_LABEL_LAYERS, ...LARGE_NAME_LAYERS]) {
    if (!map.getLayer(id)) continue;
    const size = map.getLayoutProperty(id, "text-size");
    const own = (base[id] ??= size);
    const want = large || (riding && RIDE_SCALED_LABEL_LAYERS.includes(id)) ? scaledTextSize(own, RIDE_LABEL_SCALE) : own;
    if (JSON.stringify(size) !== JSON.stringify(want)) map.setLayoutProperty(id, "text-size", want as never);
    // The neighborhoods' and towns' halo is the switch's own already (stressStyle.js, PLACE_LABEL.strongHaloWidth).
    const halo = map.getPaintProperty(id, "text-halo-width");
    if (typeof halo !== "number" || PLACE_LABEL_LAYER_IDS.includes(id)) continue;
    const band = (base[`${id} halo`] ??= halo) as number;
    // Down to the tenth: MapLibre draws a halo up to a quarter of the text's size.
    const wide = large ? Math.floor(band * RIDE_LABEL_SCALE * 10) / 10 : band;
    if (halo !== wide) map.setPaintProperty(id, "text-halo-width", wide as never);
  }
}
