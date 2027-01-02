// How far out the map zooms: until every area it covers is in view, so the limit moves out as areas are added (Stephen
// 2027-01-02: "The map has gotten so big that we need to be able to zoom out more"). It was zoom 7, set for DC to Baltimore.
import { coverageEnvelope, type Box } from "./geo.ts";
import { mercX, mercY } from "./coveredConstrain.ts";
import { STRESS_ZOOMS } from "./mapStyle.ts";

/** MapLibre's world size at zoom 0. */
const TILE_SIZE = 512;
/** Half a zoom more than a tight fit, so a phone's sheet or Plan's panel does not hide the edges. Our default, by eye. */
const SPARE = 0.5;
/** A map of a small area still zooms out this far, as it always did. */
const SMALL_AREA = 7;

/** The widest zoom for a map this many CSS pixels large over the box. */
export function widestZoom([west, south, east, north]: Box, width: number, height: number): number {
  if (!(width > 0) || !(height > 0)) return SMALL_AREA;
  const fit = Math.log2(Math.min(width / (mercX(east) - mercX(west)), height / (mercY(south) - mercY(north))) / TILE_SIZE);
  return Math.min(SMALL_AREA, Math.max(STRESS_ZOOMS.spines, fit - SPARE));
}

/** Set the map's limit again: the areas came, or its box changed size. */
export function syncWidestZoom(map: { getContainer(): { clientWidth: number; clientHeight: number }; setMinZoom(zoom: number): unknown }): void {
  const box = map.getContainer();
  map.setMinZoom(widestZoom(coverageEnvelope(), box.clientWidth, box.clientHeight));
}
