/**
 * The Scenic map layer (v0.8.0). The owner, 2026-10-16: "Name in the road panel and have as a layer. Possibly the
 * scenic roads and trails layer. We could also add the east coast greenway and usbr paths to that." Then:
 * "Basically looking for a scenic layer in general. Off by default. How about including covered bridges".
 *
 * One switch in Plan's Map layers, after Trails and terrain, off by default and kept on this device; not in Go
 * (its Layers sheet leaves the section out and the map draws nothing of it there). It draws:
 *
 * - a thin casing, two teal lines just outside the stress line and its rails (`line-gap-width`), on every way the
 *   stress tiles mark `scenic` (core/stress_tiles.py, from `segment.scenic`): Montgomery County's Rustic and
 *   Exceptional Rustic Roads, Maryland's Scenic Byways, the East Coast Greenway and the US Bicycle Routes, and
 *   covered bridges. Under the stress layers, which stay on top and keep their colours; never on the Mass Ride map.
 * - covered bridges as named teal dots and viewpoints as small teal rings, from Places to see's file
 *   (amenity-data/places.json; scripts/build_places.py marks a covered bridge `cv`). While Places to see is on it
 *   draws them already, so this layer leaves its dots off.
 *
 * The casing is never the only cue: the road panel says the designations in words ("Rustic Road (Montgomery
 * County)", "East Coast Greenway · USBR 50"; core/segment_info.py), and a dot's tap card names it. Nothing here
 * changes a route or a stress rating. Written with createElement so a test renders it.
 */
import { createElement as h, type ReactElement } from "react";
import { FACILITIES, STRESS_TILE_LAYER, accessibilityOn, casingWidth, closeIn, currentTiers, railWidth } from "../stressStyle.js";
import { LayerSection } from "./layerSection.ts";
import { withDarkPaint } from "./darkPaint.ts";
import type { SightPlace } from "./places.ts";
import { tEs } from "./i18n.ts";

export const SCENIC_LABEL = tEs("Scenic");
/** Read on every focus, so one short line. */
export const SCENIC_HINT = tEs("Scenic roads, long bike routes, covered bridges and viewpoints. Tap a road for its name.");
export const SCENIC_NO_STRESS = tEs("Scenic roads need the stress map, unavailable for now.");
export const SCENIC_NO_PLACES = tEs("Covered bridges and viewpoints are unavailable for now.");
/** Places to see's file ships empty until the build host fills it (amenity-data/README.md), as PLACES_NONE says. */
export const SCENIC_PLACES_NONE = tEs("No covered bridges or viewpoints yet: they arrive with the next map data update.");
export const SCENIC_PREF_KEY = "routemaker.scenicLayer";

/**
 * The casing's teal: not a stress colour in any palette, not a facility rail's violet, not the route's blue nor a
 * mountain-bike level's colour (scenicLayer.test.ts). 5.47:1 on the base map's white roads and the bridges' label
 * halo, and 3:1 or more on every surface of the light base map (the lowest, the water, 3.20:1; park 3.31:1).
 */
export const SCENIC_COLOUR = "#0f766e";
export const SCENIC_LINE_PX = 1.5;
export const SCENIC_STRONG_LINE_PX = 2;
export const SCENIC_CASING_LAYER = "scenic-casing";

/** A way the tiles mark scenic, and not a mountain-bike trail (drawn on its own layer). */
export const SCENIC_FILTER = ["all", ["==", ["get", "scenic"], true], ["!=", ["get", "mtb"], true]];

/**
 * The gap the two lines sit either side of: the tier's casing, a pixel each side for a ring, and the facility's rails,
 * so the casing is outside everything the stress layers draw on the way.
 */
export function scenicGap(tiers = currentTiers(), strong = accessibilityOn()): unknown[] {
  const casing = ["match", ["get", "tier"], ...tiers.flatMap((t: { tier: number }) => [t.tier, casingWidth(t) + 2]), Math.max(...tiers.map((t: { tier: number }) => casingWidth(t) + 2))];
  const rails = ["match", ["coalesce", ["get", "facility"], "none"], ...FACILITIES.flatMap((f: { facility: string }) => [f.facility, 2 * railWidth(f, strong)]), 0];
  return ["+", casing, rails];
}

/** The casing layer over the stress tiles' source. */
export function scenicCasingLayer(sourceId = "stress", tiers = currentTiers(), strong = accessibilityOn()): Record<string, unknown> {
  // The lighter teal on the dark map (lib/darkPaint.ts); the overlay adds the layer again when the style key changes.
  return withDarkPaint({
    id: SCENIC_CASING_LAYER,
    type: "line",
    source: sourceId,
    "source-layer": STRESS_TILE_LAYER,
    filter: SCENIC_FILTER,
    layout: { "line-join": "round", "line-cap": "round" },
    paint: { "line-color": SCENIC_COLOUR, "line-width": strong ? SCENIC_STRONG_LINE_PX : SCENIC_LINE_PX, "line-gap-width": closeIn(scenicGap(tiers, strong)) },
  });
}

/** Whether the layer draws: its switch, outside Go and off the Mass Ride map. */
export function scenicShown(on: boolean, mode: "go" | "plan" | string, massMap: boolean): boolean {
  return on && mode !== "go" && !massMap;
}

// --- Covered bridges and viewpoints ---------------------------------------------------------

export const SCENIC_POINTS_SOURCE = "scenic-points";
export const SCENIC_VIEWPOINT_LAYER = "scenic-viewpoints";
export const SCENIC_BRIDGE_LAYER = "scenic-bridges";
export const SCENIC_BRIDGE_LABEL_LAYER = "scenic-bridge-labels";
export const SCENIC_POINT_LAYERS = [SCENIC_VIEWPOINT_LAYER, SCENIC_BRIDGE_LAYER, SCENIC_BRIDGE_LABEL_LAYER] as const;
/** From the widest zoom that draws trails, as Places to see (the owner, 2026-10-17: "as wide as possible"); a bridge's name from 11. */
export const SCENIC_POINTS_MIN_ZOOM = 7;
export const SCENIC_LABEL_MIN_ZOOM = 11;
/** The base map's glyphs include this face (scripts/fetch_basemap.sh), as the climbs' and mountain-bike labels use. */
export const SCENIC_FONT = "Noto Sans Medium";

export type ScenicPointKind = "bridge" | "viewpoint";

export function scenicKind(place: SightPlace): ScenicPointKind | null {
  if (place.category === "bridge" && place.covered) return "bridge";
  return place.category === "viewpoint" ? "viewpoint" : null;
}

/** The covered bridges and viewpoints, as the points' source. */
export function scenicPointsGeoJson(places: readonly SightPlace[]): object {
  const features = [];
  for (const p of places) {
    const kind = scenicKind(p);
    if (kind) features.push({ type: "Feature", properties: { id: p.id, kind, name: p.name }, geometry: { type: "Point", coordinates: [p.lon, p.lat] } });
  }
  return { type: "FeatureCollection", features };
}

/**
 * A viewpoint's ring (white inside, a teal edge), a covered bridge's solid teal dot, and the bridge's name under it
 * from zoom 11: the two differ in shape, not only in size.
 */
export function scenicPointLayers(dark?: boolean): Record<string, unknown>[] {
  const base = { source: SCENIC_POINTS_SOURCE, minzoom: SCENIC_POINTS_MIN_ZOOM };
  // The viewpoint's edge is the lighter teal on the dark map (lib/darkPaint.ts).
  const layers: Array<{ id: string; paint?: object } & Record<string, unknown>> = [
    {
      id: SCENIC_VIEWPOINT_LAYER,
      type: "circle",
      ...base,
      filter: ["==", ["get", "kind"], "viewpoint"],
      paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], SCENIC_POINTS_MIN_ZOOM, 2.5, 11, 3, 16, 4.5], "circle-color": "#ffffff", "circle-stroke-color": SCENIC_COLOUR, "circle-stroke-width": 2 },
    },
    {
      id: SCENIC_BRIDGE_LAYER,
      type: "circle",
      ...base,
      filter: ["==", ["get", "kind"], "bridge"],
      paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], SCENIC_POINTS_MIN_ZOOM, 3, 11, 4, 16, 6.5], "circle-color": SCENIC_COLOUR, "circle-stroke-color": "#ffffff", "circle-stroke-width": 1.5 },
    },
    {
      id: SCENIC_BRIDGE_LABEL_LAYER,
      type: "symbol",
      ...base,
      minzoom: SCENIC_LABEL_MIN_ZOOM,
      filter: ["==", ["get", "kind"], "bridge"],
      layout: { "text-field": ["get", "name"], "text-font": [SCENIC_FONT], "text-size": 15, "text-anchor": "top", "text-offset": [0, 0.8], "text-optional": true },
      // The street names' size and halo (the owner, 2026-10-21: "All into stret name style").
      paint: { "text-color": SCENIC_COLOUR, "text-halo-color": "#ffffff", "text-halo-width": 3.5 },
    },
  ];
  return layers.map((layer) => withDarkPaint(layer, dark));
}

/** A dot's tap card, in words. */
export function scenicPointCard(place: SightPlace): string[] {
  return [place.name, scenicKind(place) === "bridge" ? tEs("Covered bridge.") : tEs("Viewpoint."), tEs("From OpenStreetMap.")];
}

// --- The switch, its status and the legend --------------------------------------------------

type Store = Pick<Storage, "getItem" | "setItem">;

function defaultStore(): Store | null {
  try {
    return typeof localStorage === "undefined" ? null : localStorage;
  } catch {
    return null;
  }
}

/** The switch as kept on this device; off when nothing is kept or storage is blocked (off by default). */
export function readScenicLayer(store: Store | null = defaultStore()): boolean {
  try {
    return store?.getItem(SCENIC_PREF_KEY) === "on";
  } catch {
    return false;
  }
}

export function saveScenicLayer(on: boolean, store: Store | null = defaultStore()): void {
  try {
    store?.setItem(SCENIC_PREF_KEY, on ? "on" : "off");
  } catch {
    // Not kept: the switch still works for this visit.
  }
}

/**
 * The section's status line: what of the layer cannot show while it is on. `places` is Places to see's file: not
 * loaded, unavailable, or loaded with no covered bridge or viewpoint in it (it ships empty), which is said rather
 * than leaving the rider to wonder where the dots are.
 */
export function scenicStatus(on: boolean, stressAvailable: boolean, places: "loading" | "unavailable" | readonly SightPlace[]): string {
  if (!on) return "";
  const dots = places === "unavailable" ? SCENIC_NO_PLACES : Array.isArray(places) && !places.some((p) => scenicKind(p)) ? SCENIC_PLACES_NONE : "";
  return [stressAvailable ? "" : SCENIC_NO_STRESS, dots].filter(Boolean).join(" ");
}

/** The Map layers section: one switch, its hint inside, and its key while the layer is drawn. */
export function ScenicSection({ on, onChange, status = "", drawn = on }: { on: boolean; onChange: (on: boolean) => void; status?: string; drawn?: boolean }): ReactElement {
  return h(
    LayerSection,
    { id: "scenic", title: SCENIC_LABEL, headingId: "scenic-heading", layers: [{ key: "scenic", label: SCENIC_LABEL, on }], onLayers: (next) => onChange(next.scenic), status },
    h("p", { className: "hint", id: "scenic-hint" }, SCENIC_HINT),
    drawn && h(ScenicLegend, null),
  );
}

export const SCENIC_LEGEND = [tEs("Rustic road, scenic byway, East Coast Greenway or US Bicycle Route"), tEs("Covered bridge"), tEs("Viewpoint")] as const;

/** The legend: the casing round a road's line, the bridges' dot and the viewpoints' ring. */
export function ScenicLegend(): ReactElement {
  const pictures = [
    [
      h("line", { key: 1, x1: 1, y1: 2, x2: 23, y2: 2, stroke: SCENIC_COLOUR, strokeWidth: SCENIC_LINE_PX }),
      h("line", { key: 2, x1: 1, y1: 6, x2: 23, y2: 6, stroke: "#9aa0a6", strokeWidth: 4 }),
      h("line", { key: 3, x1: 1, y1: 10, x2: 23, y2: 10, stroke: SCENIC_COLOUR, strokeWidth: SCENIC_LINE_PX }),
    ],
    h("circle", { cx: 12, cy: 6, r: 5, fill: SCENIC_COLOUR }),
    h("circle", { cx: 12, cy: 6, r: 4, fill: "#ffffff", stroke: SCENIC_COLOUR, strokeWidth: 2 }),
  ];
  return h(
    "ul",
    { className: "legend scenic-legend", "aria-label": tEs("Scenic legend") },
    ...SCENIC_LEGEND.map((words, i) =>
      h(
        "li",
        { key: words },
        h("svg", { width: 24, height: 12, "aria-hidden": "true", className: "scenic-swatch", viewBox: "0 0 24 12" }, pictures[i]),
        h("span", { className: "stress-label" }, words),
      ),
    ),
  );
}
