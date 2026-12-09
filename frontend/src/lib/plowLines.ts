/**
 * DC's plow status on the map in a snow storm (the owner, 2026-12-09: "Show plow status on the map during a
 * snowstorm"; "We should mark unplowed, but tracked streets too"; "Unplowed is more relevant"; then "Have the sprinkles
 * as a layer shown with lts colors underneath. Basically have the white sprinkles, or snowflakes if you can, scattered
 * along the road. Very dense white snowflakes means unplowed. Just a shadow means tracked and plowed."). The server
 * answers (GET /api/plowed-streets, routemaker/plowed.py `shown`) only while a DC storm counts: DC's tracked plow
 * routes, streets and residential (light-plow) areas, as plowed (at least 95% done, or a block a DDOT inspector saw
 * clear), partly plowed, or not started (or a block an inspector saw snowy or icy). Between storms, and away from DC,
 * it answers `storm: false` and nothing is drawn.
 *
 * Every tracked street has a soft mid-grey shadow under its stress colour (one grey for both map flavours, so it needs
 * no dark-map paint); over the colour, small white snowflakes (with a dark
 * rim, so they show on the light map too): none where plowed, a scatter where partly plowed, dense where not started;
 * and every so often a small plow where plowed or partly plowed (the owner: "Put it every so often for ones that are
 * fully plowed or partially ... We need to distinguish tracked and plowed from untracked"). The plow is a symbol, not
 * where a truck is: DC's truck positions are not open data.
 * An area has a faint wash, darker the less plowed, and the same flakes along its edge. The stress colours stay seen.
 * Where states overlap both are drawn: a block an inspector saw snowy on a plowed route shows flakes beside its
 * plows, and a block seen clear on a route not done shows the route's flakes, though routing counts that block clear. Under the names, closures and Go's routes. No press, no control.
 * Sizes and spacing are our default.
 */
export interface PlowStatus {
  storm: boolean;
  plowed: number[][][];
  areas: number[][][][];
  partial: number[][][];
  partial_areas: number[][][][];
  unplowed: number[][][];
  unplowed_areas: number[][][][];
  /** The box the server answered, [west, south, east, north]: narrower than the one asked when that was wide. */
  box?: number[];
}

import { hexToRgb, rasterise, type Raster } from "./stationIcons.ts";

export const PLOW_SOURCE = "plow-status";
export const PLOW_SHADOW_LAYER = "plow-status-shadow";
export const PLOW_AREA_LAYER = "plow-status-areas";
/** The closest zoom out the plow status shows at (our default): about a neighborhood across a phone. */
export const PLOW_MIN_ZOOM = 13;
export type PlowState = "plowed" | "partial" | "unplowed";
/** The snowflakes' icon on the map. */
export const PLOW_FLAKE_ICON = "plow-flake";
/** The plow's icon, and its layer: every so often along a street plowed or partly plowed. */
export const PLOW_TRUCK_ICON = "plow-truck";
export const PLOW_TRUCK_LAYER = "plow-status-trucks";
/** Pixels between plows along a street (our default): a few to a neighborhood's streets, under the flakes' density. */
export const PLOW_TRUCK_SPACING = 160;
/**
 * The snowflake layers, each with the state it marks, the pixels between its flakes along the street, and its offset
 * across the street: two for a street not started, at spacings that do not line up, so the flakes look scattered.
 */
export const PLOW_FLAKE_LAYERS: ReadonlyArray<{ id: string; state: PlowState; spacing: number; offset: number }> = [
  { id: "plow-status-flakes-partial", state: "partial", spacing: 46, offset: 0 },
  { id: "plow-status-flakes-unplowed", state: "unplowed", spacing: 17, offset: -2.5 },
  { id: "plow-status-flakes-unplowed-2", state: "unplowed", spacing: 23, offset: 2.5 },
];
/** The shadow and the areas' wash: a mid slate, a shade on the light map's pale ground and on the dark map's grey. */
export const PLOW_SHADOW = "#64748b";
/** The shadow's width, px: at least PLOW_SHADOW_BAND past the widest stress line on each side, at every zoom. */
export const PLOW_SHADOW_WIDTH = ["interpolate", ["linear"], ["zoom"], 13, 20, 16, 22, 18, 26];
/** The shadow band beside the widest stress line (Avoid's ring, in the strong look 12 px), px. */
export const PLOW_SHADOW_BAND = 3;
/** A flake's rim, so a white flake shows on the light map's pale ground. */
export const PLOW_FLAKE_RIM = "#334155";

/** The answer as one GeoJSON collection, each street or area with its state (`state`). */
export function plowGeoJson(status: PlowStatus): object {
  const line = (state: PlowState) => (coordinates: number[][]) => ({ type: "Feature", properties: { state }, geometry: { type: "LineString", coordinates } });
  const area = (state: PlowState) => (rings: number[][][]) => ({ type: "Feature", properties: { state }, geometry: { type: "Polygon", coordinates: rings } });
  const long = (l: number[][]) => l.length >= 2;
  return {
    type: "FeatureCollection",
    features: [
      ...status.areas.map(area("plowed")),
      ...status.partial_areas.map(area("partial")),
      ...status.unplowed_areas.map(area("unplowed")),
      ...status.plowed.filter(long).map(line("plowed")),
      ...status.partial.filter(long).map(line("partial")),
      ...status.unplowed.filter(long).map(line("unplowed")),
    ],
  };
}

/** The light-plow areas' faint wash by state: darker the less plowed, so the streets inside read as such. */
export const PLOW_AREA_OPACITY: Record<PlowState, number> = { plowed: 0.04, partial: 0.08, unplowed: 0.14 };

/** A small six-armed snowflake, white with a dark rim, `px` across at the map's pixel ratio. */
export function plowFlakeIcon(pixelRatio = 2, px = 11): Raster {
  const size = Math.round(px * pixelRatio);
  const c = size / 2;
  const rim = 1 * pixelRatio;
  const arm = c - rim;
  const half = 0.65 * pixelRatio;
  const white = hexToRgb("#ffffff");
  const dark = hexToRgb(PLOW_FLAKE_RIM);
  const inFlake = (x: number, y: number, grow: number) => {
    const dx = x - c;
    const dy = y - c;
    if (Math.hypot(dx, dy) > arm + grow) return false;
    for (const deg of [90, 30, 150]) {
      const a = (deg * Math.PI) / 180;
      const along = Math.abs(dx * Math.cos(a) + dy * Math.sin(a));
      const across = Math.abs(dx * Math.sin(a) - dy * Math.cos(a));
      if (across <= half + grow) return true;
      // A short branch across each arm, two thirds out.
      if (Math.abs(along - arm * 0.62) <= half + grow && across <= arm * 0.3 + grow) return true;
    }
    return false;
  };
  return rasterise(size, pixelRatio, (x, y) => (inFlake(x, y, 0) ? white : inFlake(x, y, rim) ? dark : null));
}

/**
 * A small snowplow seen from the side, facing right: a dark slate body, cab and angled blade, with a white rim, so it
 * shows on the stress colours and on both maps. `px` wide at the map's pixel ratio, three quarters as tall.
 */
export function plowTruckIcon(pixelRatio = 2, px = 18): Raster {
  const size = Math.round(px * pixelRatio);
  const u = size / 18;
  const rim = 1 * pixelRatio;
  const dark = hexToRgb(PLOW_FLAKE_RIM);
  const white = hexToRgb("#ffffff");
  // In 18 units across: the bed (2..9), the cab (9..13, taller), the blade (13..17, leaning forward), two wheels.
  const inTruck = (x: number, y: number, grow: number) => {
    const gx = x / u;
    const gy = y / u;
    const g = grow / u;
    const box = (x0: number, y0: number, x1: number, y1: number) => gx >= x0 - g && gx <= x1 + g && gy >= y0 - g && gy <= y1 + g;
    const wheel = (cx: number) => Math.hypot(gx - cx, gy - 13) <= 1.8 + g;
    // The blade: a band leaning forward from (13.5, 8) to (16.5, 14).
    const t = (gy - 8) / 6;
    const blade = t >= -g / 6 && t <= 1 + g / 6 && Math.abs(gx - (13.5 + 3 * Math.min(Math.max(t, 0), 1))) <= 1 + g;
    return box(1.5, 8, 13, 12) || box(8.5, 4, 12.5, 8) || blade || wheel(4.5) || wheel(10.5);
  };
  return rasterise(size, pixelRatio, (x, y) => (inTruck(x, y, 0) ? dark : inTruck(x, y, rim) ? white : null));
}

/**
 * The map layers: the shadow (`shadow`, to go under the stress colours) and the rest (`over`, lowest first: the areas'
 * wash, then the flakes). From zoom PLOW_MIN_ZOOM only: zoomed out the flakes would bury the stress colours.
 */
export function plowLayers(): { shadow: Record<string, unknown>; over: Record<string, unknown>[] } {
  return {
    shadow: {
      id: PLOW_SHADOW_LAYER,
      type: "line",
      source: PLOW_SOURCE,
      minzoom: PLOW_MIN_ZOOM,
      layout: { "line-join": "round", "line-cap": "round" },
      // Wider than the widest stress line it lies under (Avoid's ring, 10.5 px, 12 in the strong look), so a
      // band of it shows beside every tier at every zoom shown; a little blur, for a shadow's soft edge.
      paint: { "line-color": PLOW_SHADOW, "line-opacity": 0.6, "line-width": PLOW_SHADOW_WIDTH, "line-blur": 3 },
    },
    over: [
      {
        id: PLOW_AREA_LAYER,
        type: "fill",
        source: PLOW_SOURCE,
        minzoom: PLOW_MIN_ZOOM,
        filter: ["==", ["geometry-type"], "Polygon"],
        paint: { "fill-color": PLOW_SHADOW, "fill-opacity": ["match", ["get", "state"], "plowed", PLOW_AREA_OPACITY.plowed, "partial", PLOW_AREA_OPACITY.partial, PLOW_AREA_OPACITY.unplowed] },
      },
      ...PLOW_FLAKE_LAYERS.map(({ id, state, spacing, offset }) => ({
        id,
        type: "symbol",
        source: PLOW_SOURCE,
        minzoom: PLOW_MIN_ZOOM,
        filter: ["==", ["get", "state"], state],
        layout: {
          "symbol-placement": "line",
          "symbol-spacing": spacing,
          "icon-image": PLOW_FLAKE_ICON,
          "icon-size": ["interpolate", ["linear"], ["zoom"], PLOW_MIN_ZOOM, 0.7, 16, 1, 18, 1.3],
          "icon-offset": [0, offset],
          "icon-rotation-alignment": "map",
          "icon-allow-overlap": true,
          "icon-ignore-placement": true,
        },
      })),
      {
        id: PLOW_TRUCK_LAYER,
        type: "symbol",
        source: PLOW_SOURCE,
        minzoom: PLOW_MIN_ZOOM,
        filter: ["all", ["==", ["geometry-type"], "LineString"], ["in", ["get", "state"], ["literal", ["plowed", "partial"]]]],
        layout: {
          "symbol-placement": "line",
          "symbol-spacing": PLOW_TRUCK_SPACING,
          "icon-image": PLOW_TRUCK_ICON,
          "icon-size": ["interpolate", ["linear"], ["zoom"], PLOW_MIN_ZOOM, 0.8, 16, 1, 18, 1.2],
          // Upright, as a plow is seen, whatever way the street runs.
          "icon-rotation-alignment": "viewport",
          "icon-allow-overlap": true,
          "icon-ignore-placement": true,
        },
      },
    ],
  };
}

/** Every plow layer id. */
export function plowLayerIds(): string[] {
  const { shadow, over } = plowLayers();
  return [shadow, ...over].map((layer) => String(layer.id));
}

type Fetch = typeof fetch;

/** The plow status inside a box, or null where it cannot be asked. */
export async function loadPlowStatus(origin: string, box: { west: number; south: number; east: number; north: number }, get: Fetch = fetch): Promise<PlowStatus | null> {
  const q = new URLSearchParams(Object.entries(box).map(([k, v]) => [k, v.toFixed(3)]));
  try {
    const response = await get(`${origin}/api/plowed-streets?${q}`, { headers: { Accept: "application/json" } });
    if (!response.ok) return null;
    const body = (await response.json()) as Partial<PlowStatus>;
    if (typeof body.storm !== "boolean") return null;
    return {
      storm: body.storm,
      plowed: Array.isArray(body.plowed) ? body.plowed : [],
      areas: Array.isArray(body.areas) ? body.areas : [],
      partial: Array.isArray(body.partial) ? body.partial : [],
      partial_areas: Array.isArray(body.partial_areas) ? body.partial_areas : [],
      unplowed: Array.isArray(body.unplowed) ? body.unplowed : [],
      unplowed_areas: Array.isArray(body.unplowed_areas) ? body.unplowed_areas : [],
      ...(Array.isArray(body.box) && body.box.length === 4 ? { box: body.box } : {}),
    };
  } catch {
    return null;
  }
}
