/**
 * Each stop's name on the map, beside its pin (Stephen 2026-12-13: "the stop name should always show up on the map,
 * both when viewing and on the ride"). One symbol layer for Plan, Go, an opened link and Ride, so the names take part
 * in the map's own label placement: drawn over the base map's labels, a street name under one is left out rather than
 * written across it. A stop's own name, else the map's name for its spot; a stop with neither shows only its number.
 * Via points are ridden through and are no stops: they have no name here.
 */
import type { LonLat } from "./geo.ts";
import { ROAD_LABEL, accessibilityOn } from "../stressStyle.js";

export const STOP_LABEL_SOURCE = "stop-labels";
export const STOP_LABEL_LAYER = "stop-labels";
/** The longest name drawn, in characters, before it is cut with an ellipsis (our default, unmeasured: a short street's worth). */
export const STOP_LABEL_MAX = 24;
/** The names' size (px): a little over the street names' 15 in Plan and Go, and their 20 in a ride or with the accessibility switch (ROAD_LABEL.rideSize). */
export const STOP_LABEL_SIZE = 16;
/** Dark text on a white halo; on the dark map (lib/darkPaint.ts) white on its dark halo. */
export const STOP_LABEL_PAINT = { "text-color": "#0f172a", "text-halo-color": ROAD_LABEL.halo, "text-halo-width": 3, "text-halo-blur": 0 };
export const STOP_LABEL_DARK_PAINT = { "text-color": "#ffffff", "text-halo-color": ROAD_LABEL.darkHalo };

export interface StopLabel {
  point: LonLat;
  name: string;
}

/** A name as drawn: spaces squeezed, at most STOP_LABEL_MAX characters, a longer one cut at a word with "…". */
export function shortStopName(name: string): string {
  const clean = name.replace(/\s+/g, " ").trim();
  const chars = Array.from(clean);
  if (chars.length <= STOP_LABEL_MAX) return clean;
  const cut = chars.slice(0, STOP_LABEL_MAX - 1).join("");
  const space = cut.lastIndexOf(" ");
  return `${(space > STOP_LABEL_MAX / 2 ? cut.slice(0, space) : cut).replace(/[\s,;:.-]+$/, "")}…`;
}

/** The labels' features: one point each, its name shortened; a stop with no name has none. */
export function stopLabelFeatures(labels: readonly StopLabel[] | null | undefined) {
  return {
    type: "FeatureCollection" as const,
    features: (labels ?? [])
      .filter((label) => label.name.trim())
      .map((label) => ({ type: "Feature" as const, properties: { name: shortStopName(label.name) }, geometry: { type: "Point" as const, coordinates: label.point } })),
  };
}

/**
 * The labels' layer: the name to the right of the pin, else left, below or above, wherever it is clear of the other
 * labels (never over them); clear of the 28 px pin (32 px for a ride's next stop) by the radial offset.
 */
export function stopLabelLayer(ride: boolean) {
  return {
    id: STOP_LABEL_LAYER,
    type: "symbol" as const,
    source: STOP_LABEL_SOURCE,
    layout: {
      "text-field": ["get", "name"],
      "text-font": [ROAD_LABEL.font],
      "text-size": ride || accessibilityOn() ? ROAD_LABEL.rideSize : STOP_LABEL_SIZE,
      "text-variable-anchor": ["left", "right", "top", "bottom"],
      "text-radial-offset": ride ? 1.1 : 1.3,
      "text-justify": "auto",
      "text-max-width": 14,
      "text-padding": 2,
      "text-allow-overlap": false,
      "text-ignore-placement": false,
    },
    paint: STOP_LABEL_PAINT,
  };
}
