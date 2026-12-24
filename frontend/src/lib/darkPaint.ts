/**
 * The overlay layers' dark-map paint (the owner, 2026-11-01: battery audit). The base map is the Protomaps dark
 * flavour in the dark theme and in a ride or Roam after civil dusk (lib/mapFlavour.ts). The overlays' light-map paint
 * stays exactly as it is; a layer whose colour is under 3:1 on the dark map, or reads the wrong way there (a grey
 * mask that lightens what is outside), has its dark-map paint here, keyed by layer id, set while the dark map shows
 * and put back after (applyDarkPaint). darkMap.test.ts holds every colour to 3:1 on the dark surfaces.
 *
 * The stress tiers, the faint edges, the mountain-bike ticks and the route's casing follow by the palette's repaint
 * instead (stressStyle.js DARK_MAP, routeColours.ts casingOnMap), as they are built from the tiers.
 */
import { darkMapOn } from "../stressStyle.js";
import { STOP_LABEL_DARK_PAINT, STOP_LABEL_LAYER } from "./stopLabels.ts";

/** The Scenic casing's dark-map teal: 3:1 or more on every dark surface, and still no stress, rail or route colour. */
export const SCENIC_DARK_COLOUR = "#2dd4bf";

/** The coverage and District masks darken what is outside on the dark map (a grey would lighten it), and their edges are light. */
export const MASK_DARK = "#000000";
export const MASK_EDGE_DARK = "#c3c8d0";

/**
 * Go's other routes on the dark map: their white edge solid, not 0.7, so the faint line inside it stays 3:1 from the
 * edge, which is what meets the dark map (darkMap.test.ts).
 */
export const CHOICE_CASING_DARK_OPACITY = 1;

/** Plan's route before the last change, dashed under the route (MapView): the light map's paint, and a light grey on the dark map (1.2:1 there until 2026-12-24). */
export const GHOST_LAYER = "route-ghost";
export const GHOST_PAINT = { "line-color": "#4b5563", "line-width": 4, "line-opacity": 0.8, "line-dasharray": [2, 1.5] };

export type PaintTable = Readonly<Record<string, Readonly<Record<string, unknown>>>>;

const INTERVALS_DARK_STEPS = ["step", ["to-number", ["get", "t"], 0], "#f472b6", 5, "#e879f9", 8, "#f0abfc", 12, "#f5c2fd", 20, "#fad5ff"];

export const DARK_PAINT: PaintTable = {
  "coverage-mask": { "fill-color": MASK_DARK, "fill-opacity": 0.45 },
  "coverage-edge": { "line-color": MASK_EDGE_DARK, "line-width": 1.5 },
  "massride-dc-mask": { "fill-color": MASK_DARK, "fill-opacity": 0.55 },
  "massride-dc-edge": { "line-color": MASK_EDGE_DARK },
  "scenic-casing": { "line-color": SCENIC_DARK_COLOUR },
  // A viewpoint is a white ring with a teal edge: the edge is what meets the map.
  "scenic-viewpoints": { "circle-stroke-color": SCENIC_DARK_COLOUR },
  "route-choice-casing": { "line-opacity": CHOICE_CASING_DARK_OPACITY },
  [GHOST_LAYER]: { "line-color": "#b0b7c1" },
  // The Intervals layer's pinks by minutes (lib/intervals.ts INTERVALS_DARK_RAMP and intervalsColour, kept here so
  // this file imports nothing of it): brighter for longer efforts.
  "intervals-line": { "line-color": INTERVALS_DARK_STEPS },
  "intervals-arrows": { "text-color": INTERVALS_DARK_STEPS, "text-halo-color": "#111827" },
  // The stops' names (lib/stopLabels.ts): white on the dark map's halo.
  [STOP_LABEL_LAYER]: STOP_LABEL_DARK_PAINT,
};

/** A layer as it is added now: its dark-map paint over its own while the dark map shows. */
export function withDarkPaint<T extends { id: string; paint?: object }>(layer: T, dark: boolean = darkMapOn(), table: PaintTable = DARK_PAINT): T {
  const over = table[layer.id];
  return dark && over ? { ...layer, paint: { ...layer.paint, ...over } } : layer;
}

/** The parts of a MapLibre map the repaint uses. */
export interface DarkPaintMap {
  getLayer(id: string): unknown;
  setPaintProperty(id: string, name: string, value: unknown): void;
}

/**
 * Paint every layer in `table` (DARK_PAINT, and the topo lines' own, lib/mapFlavour.ts) that is on the map for the
 * flavour: the dark values, or the light ones from `light` (each layer's own definition, by id). A layer not yet
 * added takes its paint when added (withDarkPaint).
 */
export function applyDarkPaint(
  map: DarkPaintMap,
  dark: boolean,
  light: ReadonlyArray<{ id: string; paint?: Record<string, unknown> }>,
  table: PaintTable = DARK_PAINT,
): void {
  const byId = new Map(light.map((layer) => [layer.id, layer.paint ?? {}]));
  for (const [id, over] of Object.entries(table)) {
    if (!map.getLayer(id)) continue;
    const own = byId.get(id);
    for (const name of Object.keys(over)) {
      const value = dark ? over[name] : own?.[name];
      if (value !== undefined) map.setPaintProperty(id, name, value);
    }
  }
}
