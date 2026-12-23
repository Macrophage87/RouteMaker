/**
 * THE CLOSED SITES. The owner, 2026-11-12, of NASA Goddard's roads drawn white with nothing saying why: "For these
 * large closed campuses, let's put a label on them so people don't wonder why they can't go there. Maybe put some
 * shading on the areas that lack public access." A map style, not a control: always on, in every mode.
 *
 * The sites are the military areas and secured federal compounds whose roads the rebuild closes to bicycles, plus
 * closed areas drawn by hand with their source (Patuxent Research Refuge's closed area): restricted-data/
 * restricted-sites.json, by scripts/build_restricted_sites.py from the OSM extract. Each is washed grey and hatched,
 * with a dashed edge (a cue that is not colour alone), under the base map's labels and the stress lines; a named
 * site's every piece carries its name and "No public access" (zoom rules below). A trip
 * point inside one is routed to its gate by the API (core.routing, move_restricted_points), which says so.
 *
 * Gated communities (kind "gated": streets that reach the rest only through a closed gate, routemaker.gated) are
 * closed the same way, and washed in their own colour. The owner, 2026-11-26: "Have them closed, like with
 * restricted areas in dc, but with a different color."
 *
 * These are functions of a small map interface so a test can run them against a stand-in (the real map needs WebGL).
 */
import { MAP_LABEL_FONT } from "./mapGlyphs.ts";
import { firstBaseLabel } from "./mapStyle.ts";
import { t } from "./i18n.ts";

export const RESTRICTED_SOURCE_ID = "restricted-sites";
export const RESTRICTED_TINT_LAYER = "restricted-sites-tint";
export const RESTRICTED_HATCH_LAYER = "restricted-sites-hatch";
export const RESTRICTED_EDGE_LAYER = "restricted-sites-edge";
export const RESTRICTED_LABEL_LAYER = "restricted-sites-label";
export const RESTRICTED_HATCH_IMAGE = "restricted-hatch";
export const RESTRICTED_HATCH_IMAGE_DARK = "restricted-hatch-dark";

/**
 * Our defaults: the wash from zoom 10; the name from zoom 13 and "No public access" under it from zoom 14; a small
 * piece's name and line from zoom 15. The owner, 2026-11-13, of the labels crowding a city-wide view (zoom 12) in Go:
 * "The no public access words are seen way too high up on the zoom level." Zoomed out, the hatching alone says the
 * area is closed; the words come when it is close. And of hatched blocks with no name: "some of the exclaves are
 * unlabeled", so every piece of a named site carries a label (scripts/build_restricted_sites.py).
 */
export const RESTRICTED_MIN_ZOOM = 10;
export const RESTRICTED_LABEL_MIN_ZOOM = 13;
export const RESTRICTED_NO_ACCESS_MIN_ZOOM = 14;
export const RESTRICTED_SMALL_MIN_ZOOM = 15;

/**
 * Gated communities from zoom 14 (our default, unmeasured). The owner, 2026-12-04, of thousands of brown specks over
 * the farmland round Charles Town at zoom 11: "It's fine if they are zoomed in, but zoomed out they look like noise."
 * Most are a gated lane or a private drive, about 135 m across (median), a few pixels below zoom 14, where the
 * dashed edge folds into a speck. The bases and secured compounds keep RESTRICTED_MIN_ZOOM.
 */
export const GATED_MIN_ZOOM = 14;

/** The label's second line. Short, as Go and Ride text is translated. */
export const NO_PUBLIC_ACCESS = "No public access";

/** Our defaults, unmeasured: the wash, hatch and edge colours, chosen to read on both maps without hiding the base map. */
export const RESTRICTED_STYLE = {
  light: { tint: "#6b6b78", tintOpacity: 0.12, ink: [70, 70, 85, 97] as const, edge: "#5f5f6c", text: "#33333d", halo: "#ffffff" },
  dark: { tint: "#000000", tintOpacity: 0.35, ink: [210, 210, 225, 102] as const, edge: "#a8a8bc", text: "#ececf4", halo: "#1f1f1f" },
} as const;

/** A gated community's kind, and its wash and edge (our defaults, unmeasured: a warm brown, apart from the grey). */
export const GATED_KIND = "gated";
export const GATED_STYLE = {
  light: { tint: "#9a6a2f", tintOpacity: 0.14, edge: "#7a5020" },
  dark: { tint: "#c08a48", tintOpacity: 0.2, edge: "#d6a466" },
} as const;

const isArea = ["in", ["geometry-type"], ["literal", ["Polygon", "MultiPolygon"]]];
/** An area to draw: a gated community only from GATED_MIN_ZOOM, every other site from the layer's own minzoom. */
const isShownArea = ["all", isArea, ["any", ["!=", ["get", "kind"], GATED_KIND], [">=", ["zoom"], GATED_MIN_ZOOM]]];
const isLabel = ["all", ["==", ["geometry-type"], "Point"], ["has", "name"]];

/** An 8x8 tile of rising diagonal stripes (RGBA), drawn at pixelRatio 1 so it reads at any density. */
export function hatchImage(ink: readonly [number, number, number, number]): { width: number; height: number; data: Uint8Array } {
  const size = 8;
  const data = new Uint8Array(size * size * 4);
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      if ((x + y) % 8 !== 7 && (x + y) % 8 !== 0) continue;
      data.set(ink, (y * size + x) * 4);
    }
  }
  return { width: size, height: size, data };
}

/** The layers, on the light map or the dark. */
export function restrictedLayers(dark = false, noAccess = t(NO_PUBLIC_ACCESS)): Record<string, unknown>[] {
  const s = dark ? RESTRICTED_STYLE.dark : RESTRICTED_STYLE.light;
  const g = dark ? GATED_STYLE.dark : GATED_STYLE.light;
  const byKind = (gatedColour: string | number, other: string | number) => ["match", ["get", "kind"], GATED_KIND, gatedColour, other];
  const name = ["get", "name"];
  const full = ["format", name, {}, "\n", {}, noAccess, { "font-scale": 0.82 }];
  const small = ["==", ["get", "small"], true];
  return [
    {
      id: RESTRICTED_TINT_LAYER,
      type: "fill",
      source: RESTRICTED_SOURCE_ID,
      minzoom: RESTRICTED_MIN_ZOOM,
      filter: isShownArea,
      paint: { "fill-color": byKind(g.tint, s.tint), "fill-opacity": byKind(g.tintOpacity, s.tintOpacity) },
    },
    {
      id: RESTRICTED_HATCH_LAYER,
      type: "fill",
      source: RESTRICTED_SOURCE_ID,
      minzoom: RESTRICTED_MIN_ZOOM,
      filter: isShownArea,
      paint: { "fill-pattern": dark ? RESTRICTED_HATCH_IMAGE_DARK : RESTRICTED_HATCH_IMAGE },
    },
    {
      id: RESTRICTED_EDGE_LAYER,
      type: "line",
      source: RESTRICTED_SOURCE_ID,
      minzoom: RESTRICTED_MIN_ZOOM,
      filter: isShownArea,
      paint: { "line-color": byKind(g.edge, s.edge), "line-width": 1.5, "line-dasharray": [3, 2] },
    },
    {
      id: RESTRICTED_LABEL_LAYER,
      type: "symbol",
      source: RESTRICTED_SOURCE_ID,
      minzoom: RESTRICTED_LABEL_MIN_ZOOM,
      filter: isLabel,
      layout: {
        // A piece under the build step's LABEL_MIN_M2 (`small`: the Marine Barracks' blocks, a lab's annex) is named
        // only from RESTRICTED_SMALL_MIN_ZOOM, where it is big enough on screen to carry its name.
        "text-field": [
          "step",
          ["zoom"],
          ["case", small, "", name],
          RESTRICTED_NO_ACCESS_MIN_ZOOM,
          ["case", small, "", full],
          RESTRICTED_SMALL_MIN_ZOOM,
          full,
        ],
        "text-font": [MAP_LABEL_FONT],
        // Our default: the street names' size (ROAD_LABEL.size), the second line a little smaller.
        "text-size": 15,
        "text-max-width": 12,
      },
      paint: { "text-color": s.text, "text-halo-color": s.halo, "text-halo-width": 2.5 },
    },
  ];
}

/** The dark map's paint of the layers, by id, for lib/darkPaint.ts (set while the dark map shows, put back after). */
export function restrictedDarkPaint(): Record<string, Record<string, unknown>> {
  return Object.fromEntries(restrictedLayers(true, "").map((layer) => [layer.id as string, layer.paint as Record<string, unknown>]));
}

/** The light map's paint of the same layers, to put back. */
export function restrictedLightPaint(): Array<{ id: string; paint: Record<string, unknown> }> {
  return restrictedLayers(false, "").map((layer) => ({ id: layer.id as string, paint: layer.paint as Record<string, unknown> }));
}

/** No sites: the source's data until the view comes near some (restrictedSitesFeed). */
const EMPTY_SITES = { type: "FeatureCollection", features: [] as unknown[] };

/** The parts of a MapLibre map the layers use. */
export interface RestrictedMap {
  getSource(id: string): unknown;
  addSource(id: string, source: object): void;
  getStyle(): { layers: ReadonlyArray<{ id: string; type: string; source?: string }> };
  addLayer(layer: object, beforeId?: string): void;
  hasImage(id: string): boolean;
  addImage(id: string, image: { width: number; height: number; data: Uint8Array }): void;
}

/**
 * Add the sites' layers, once, with no sites yet (restrictedSitesFeed gives the source the ones near the view): the
 * wash, hatch and edge over the base map's land and under its labels and the overlays (as the coverage mask is: before
 * the first label, or the first overlay layer, whichever comes first), the names over the base map's labels and under
 * the overlays (before the first overlay layer).
 */
export function addRestrictedSites(map: RestrictedMap, dark: boolean, overlayIds: ReadonlySet<string> = new Set()): boolean {
  if (map.getSource(RESTRICTED_SOURCE_ID)) return false;
  if (!map.hasImage(RESTRICTED_HATCH_IMAGE)) map.addImage(RESTRICTED_HATCH_IMAGE, hatchImage(RESTRICTED_STYLE.light.ink));
  if (!map.hasImage(RESTRICTED_HATCH_IMAGE_DARK)) map.addImage(RESTRICTED_HATCH_IMAGE_DARK, hatchImage(RESTRICTED_STYLE.dark.ink));
  map.addSource(RESTRICTED_SOURCE_ID, { type: "geojson", data: EMPTY_SITES });
  const layers = map.getStyle().layers;
  // The base map's first label, not the contours' (lib/mapStyle.ts firstBaseLabel), which sit under its roads.
  const label = firstBaseLabel(layers);
  const underLabels = layers.find((layer) => layer.id === label || overlayIds.has(layer.id))?.id;
  const underOverlays = layers.find((layer) => overlayIds.has(layer.id))?.id;
  for (const layer of restrictedLayers(dark)) {
    map.addLayer(layer, layer.type === "symbol" ? underOverlays : underLabels);
  }
  return true;
}

// --- Only the sites near the view ----------------------------------------------------------------------------------

/**
 * Only what can be drawn near the view: areas and named points, none below RESTRICTED_MIN_ZOOM−1, gated areas from
 * GATED_MIN_ZOOM−1, within one view of the screen; fed again when the view nears the edge. What the map draws is
 * unchanged (memory audit 2026-12-23, finding 1).
 */

/** [west, south, east, north]. */
export type Box = readonly [number, number, number, number];

interface SiteFeature {
  type: "Feature";
  properties?: { kind?: string; name?: string } | null;
  geometry?: { type: string; coordinates: unknown } | null;
}

/**
 * The drawn sites, each kept as its JSON text (a third of the parsed objects' memory, read again only for the few
 * fed), with their boxes and whether each is gated.
 */
export interface SiteIndex {
  features: string[];
  /** West, south, east, north of each feature, four to a feature. */
  boxes: Float64Array;
  gated: Uint8Array;
}

function growBox(box: number[], coords: unknown): void {
  if (!Array.isArray(coords)) return;
  if (typeof coords[0] === "number") {
    const [x, y] = coords as number[];
    box[0] = Math.min(box[0], x);
    box[1] = Math.min(box[1], y);
    box[2] = Math.max(box[2], x);
    box[3] = Math.max(box[3], y);
    return;
  }
  for (const c of coords) growBox(box, c);
}

const isDrawn = (f: SiteFeature) =>
  f.geometry?.type === "Polygon" || f.geometry?.type === "MultiPolygon" || (f.geometry?.type === "Point" && typeof f.properties?.name === "string");

/** The file's features the layers can draw, with their boxes. */
export function indexSites(collection: unknown): SiteIndex {
  const all = (collection as { features?: SiteFeature[] } | null)?.features;
  const drawn = Array.isArray(all) ? all.filter(isDrawn) : [];
  const boxes = new Float64Array(drawn.length * 4);
  const gated = new Uint8Array(drawn.length);
  drawn.forEach((f, i) => {
    const box = [Infinity, Infinity, -Infinity, -Infinity];
    growBox(box, f.geometry?.coordinates);
    boxes.set(box, i * 4);
    gated[i] = f.properties?.kind === GATED_KIND ? 1 : 0;
  });
  return { features: drawn.map((f) => JSON.stringify(f)), boxes, gated };
}

/** The sites to give the map for `box` at `zoom`: none below a zoom level before the layers show (see above). */
export function sitesIn(index: SiteIndex, box: Box, zoom: number): { type: "FeatureCollection"; features: SiteFeature[] } {
  const features: SiteFeature[] = [];
  if (zoom >= RESTRICTED_MIN_ZOOM - 1) {
    const gated = zoom >= GATED_MIN_ZOOM - 1;
    const [w, s, e, n] = box;
    const b = index.boxes;
    index.features.forEach((f, i) => {
      if (b[i * 4] > e || b[i * 4 + 2] < w || b[i * 4 + 1] > n || b[i * 4 + 3] < s) return;
      if (!gated && index.gated[i]) return;
      features.push(JSON.parse(f) as SiteFeature);
    });
  }
  return { type: "FeatureCollection", features };
}

/** `box` grown by `by` of its own width and height on each side. */
const grown = ([w, s, e, n]: Box, by: number): Box => [w - (e - w) * by, s - (n - s) * by, e + (e - w) * by, n + (n - s) * by];
const holds = (outer: Box, inner: Box) => inner[0] >= outer[0] && inner[1] >= outer[1] && inner[2] <= outer[2] && inner[3] <= outer[3];
const fetchJson = (url: string): Promise<unknown> => fetch(url).then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))));
/** Fetch the file and drop it unread: the service worker keeps it (sw/swCore.mjs LAZY_ASSET) for a ride without signal. */
const warmFetch = (url: string): Promise<unknown> => fetch(url).then((r) => (r.ok ? r.arrayBuffer() : Promise.reject(new Error(String(r.status)))));
/** A failed load's wait before the next try (our default, unmeasured). */
const RETRY_MS = 30_000;
/** Which sites a zoom feeds: none, all but the gated, all. */
const tier = (zoom: number) => (zoom < RESTRICTED_MIN_ZOOM - 1 ? 0 : zoom < GATED_MIN_ZOOM - 1 ? 1 : 2);

/** The parts of a MapLibre map the feed uses. */
export interface RestrictedFeedMap {
  getSource(id: string): unknown;
  getZoom(): number;
  getBounds(): { getWest(): number; getSouth(): number; getEast(): number; getNorth(): number };
}

export interface RestrictedFeedOptions {
  /** Fetch and parse the file. */
  load?: (url: string) => Promise<unknown>;
  /** Fetch the file unread, to have it kept offline. */
  warm?: (url: string) => Promise<unknown>;
  /** Where "online" is heard: the window. */
  events?: Pick<EventTarget, "addEventListener" | "removeEventListener">;
}

/**
 * Keep the source fed with the sites near the view: call `update` on every move (cheap until the view nears the fed
 * box's edge or crosses a zoom tier), and `dispose` before the map is removed. The file is fetched at once and dropped
 * unread, so the service worker has it for a ride without signal, and read (`load`) the first time a zoom shows sites. A
 * failed fetch is tried again at a move RETRY_MS later, or when the browser is back online.
 */
export function restrictedSitesFeed(
  map: RestrictedFeedMap,
  url: string,
  { load = fetchJson, warm = warmFetch, events = globalThis.window }: RestrictedFeedOptions = {},
): { update(): void; dispose(): void } {
  let index: SiteIndex | null = null;
  let loading = false;
  let failedAt = -Infinity;
  let fed: { box: Box; tier: number } | null = null;
  let warmed = false;
  let disposed = false;
  const update = () => {
    if (disposed) return;
    const zoom = map.getZoom();
    const t = tier(zoom);
    if (t === 0 && (fed === null || fed.tier === 0)) return;
    const b = map.getBounds();
    const view: Box = [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()];
    if (fed && fed.tier === t && (t === 0 || holds(fed.box, grown(view, 0.5)))) return;
    if (!index) {
      if (loading || Date.now() - failedAt < RETRY_MS) return;
      loading = true;
      void load(url)
        .then((data) => {
          index = indexSites(data);
        })
        .catch(() => {
          failedAt = Date.now();
        })
        .finally(() => {
          loading = false;
          if (index) update();
        });
      return;
    }
    const source = map.getSource(RESTRICTED_SOURCE_ID) as { setData?: (data: object) => void } | undefined;
    if (!source?.setData) return;
    const box = grown(view, 1);
    source.setData(t === 0 ? EMPTY_SITES : sitesIn(index, box, zoom));
    fed = { box, tier: t };
  };
  /** Fetch the file unread unless it has been, or is being, fetched. */
  const prime = () => {
    if (warmed || index || loading || disposed) return;
    warmed = true;
    warm(url).catch(() => {
      warmed = false;
    });
  };
  const online = () => {
    failedAt = -Infinity;
    update();
    prime();
  };
  events?.addEventListener("online", online);
  update();
  prime();
  return {
    update,
    dispose() {
      disposed = true;
      events?.removeEventListener("online", online);
    },
  };
}
