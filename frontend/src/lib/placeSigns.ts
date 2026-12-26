/**
 * Places to see on the map (the owner, 2026-12-26, of the purple dots: "what are all the dots", then "categorize them and
 * clump them at a higher level"; picked "Best known + count"). A brown sign with one of four symbols at the best-known
 * place, "+20" beside it for the lesser-known ones close by, and the name of the best known. Zooming in splits them.
 *
 * Which places share a sign is worked out over every place, not the view, so panning never changes it, and once per
 * whole zoom. The spacings, the counts of wikis a name needs and the sizes are our defaults, picked by eye.
 * Loaded with the layer's first use (app/PlacesOverlay.ts). Plain data in, plain data out, so node --test runs all of it.
 */
import { MTB_SIGN, ROAD_LABEL, accessibilityOn, darkMapOn } from "../stressStyle.js";
import type { LonLat } from "./geo.ts";
import { MAP_LABEL_FONT } from "./mapGlyphs.ts";
import type { PlaceCategory, SightPlace } from "./places.ts";
import { arc, hexToRgb, inPolygon, nearPath, rasterise, signIcon, type Glyph, type Pt, type Raster } from "./stationIcons.ts";

/** As lib/places.ts PLACES_LAYER, PLACES_SOURCE_ID and PLACES_MIN_ZOOM, not imported from there: that would split App's chunk (4 KB more on the first load); a test holds them equal. */
export const PLACES_LAYER = "places-to-see";
export const PLACES_SOURCE_ID = "places-to-see";
export const PLACES_MIN_ZOOM = 7;

// --- Which places share a sign ------------------------------------------------

export type SignGroup = "museum" | "history" | "nature" | "farm";
export const SIGN_GROUP: Record<PlaceCategory, SignGroup> = {
  museum: "museum",
  historic: "history",
  lighthouse: "history",
  bridge: "history",
  garden: "nature",
  viewpoint: "nature",
  nature: "nature",
  zoo: "nature",
  market: "farm",
  drink: "farm",
};

/** The first whole zoom where every place has its own sign. */
export const SPLIT_ZOOM = 17;

/** How close two signs may be at a whole zoom, in CSS px; 0: none share. */
export function signSpacing(zoom: number, strong = false): number {
  const px = zoom >= SPLIT_ZOOM ? 0 : zoom >= 15 ? 32 : zoom >= 13 ? 76 : 92;
  return strong ? px * MTB_SIGN.strongScale : px;
}

/** The whole zoom the signs are grouped for. */
export const signZoom = (zoom: number): number => Math.min(SPLIT_ZOOM, Math.max(PLACES_MIN_ZOOM, Math.floor(zoom)));

export interface PlaceSign {
  /** The best known of the group: the sign is at it. */
  place: SightPlace;
  /** Its order, best known first. */
  rank: number;
  /** The lesser-known places its sign stands for. */
  others: SightPlace[];
}

/** Best known first: by the wikis that cover it, then a website and hours, then the id, so the order never changes. */
export function bestKnownFirst(places: readonly SightPlace[]): SightPlace[] {
  const score = (p: SightPlace) => (p.wikis ?? 0) + (p.website ? 0.5 : 0) + (p.hours ? 0.2 : 0);
  return [...places].sort((a, b) => score(b) - score(a) || (a.id < b.id ? -1 : 1));
}

/** Web Mercator in CSS px at `zoom` (MapLibre's 512 px tiles). */
function pixel(p: SightPlace, zoom: number): [number, number] {
  const world = 512 * 2 ** zoom;
  const s = Math.sin((p.lat * Math.PI) / 180);
  return [((p.lon + 180) / 360) * world, (0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI)) * world];
}

/** The signs at a whole zoom, of places in bestKnownFirst's order: each takes in the lesser-known ones within the spacing. */
export function groupSigns(ranked: readonly SightPlace[], zoom: number, strong = false): PlaceSign[] {
  const near = signSpacing(zoom, strong);
  if (near === 0) return ranked.map((place, rank) => ({ place, rank, others: [] }));
  const at = ranked.map((p) => pixel(p, zoom));
  // Squares `near` wide, so a place's neighbours are in its square and the eight round it.
  const cells = new Map<string, number[]>();
  const cell = (i: number) => [Math.floor(at[i][0] / near), Math.floor(at[i][1] / near)];
  for (let i = 0; i < ranked.length; i += 1) {
    const key = cell(i).join();
    const list = cells.get(key);
    if (list) list.push(i);
    else cells.set(key, [i]);
  }
  const taken = new Uint8Array(ranked.length);
  const signs: PlaceSign[] = [];
  for (let i = 0; i < ranked.length; i += 1) {
    if (taken[i]) continue;
    taken[i] = 1;
    const others: number[] = [];
    const [cx, cy] = cell(i);
    for (let x = cx - 1; x <= cx + 1; x += 1) {
      for (let y = cy - 1; y <= cy + 1; y += 1) {
        for (const j of cells.get(`${x},${y}`) ?? []) {
          if (taken[j] || Math.hypot(at[j][0] - at[i][0], at[j][1] - at[i][1]) >= near) continue;
          taken[j] = 1;
          others.push(j);
        }
      }
    }
    signs.push({ place: ranked[i], rank: i, others: others.sort((a, b) => a - b).map((j) => ranked[j]) });
  }
  return signs;
}

/** groupSigns for one list of places, kept for each zoom once worked out. */
export function signsByZoom(places: readonly SightPlace[], strong = false): (zoom: number) => PlaceSign[] {
  const ranked = bestKnownFirst(places);
  const kept = new Map<number, PlaceSign[]>();
  return (zoom) => {
    const z = signZoom(zoom);
    let signs = kept.get(z);
    if (!signs) kept.set(z, (signs = groupSigns(ranked, z, strong)));
    return signs;
  };
}

/** Whether a sign's place is named at a whole zoom: the best known from wide, any known place close in, all once split. */
export function signNamed(place: SightPlace, zoom: number): boolean {
  if (zoom >= SPLIT_ZOOM) return true;
  const wikis = place.wikis ?? 0;
  if (zoom >= 15) return wikis > 0 || place.website !== undefined || place.hours !== undefined;
  return wikis >= (zoom >= 13 ? 10 : 4);
}

/**
 * Where a press on a sign with "+N" takes the map: the first whole zoom where it splits, over its places where they
 * all fit there, else about its own place.
 */
export function splitCamera(sign: PlaceSign, zoom: number, signsAt: (zoom: number) => PlaceSign[], view: { width: number; height: number }): { center: LonLat; zoom: number } {
  let to = signZoom(zoom);
  while (to < SPLIT_ZOOM) {
    to += 1;
    const then = signsAt(to).find((s) => s.place.id === sign.place.id);
    if (!then || then.others.length < sign.others.length) break;
  }
  const all = [sign.place, ...sign.others];
  const xs = all.map((p) => pixel(p, to));
  const span = (k: 0 | 1) => Math.max(...xs.map((p) => p[k])) - Math.min(...xs.map((p) => p[k]));
  const middle = (of: (p: SightPlace) => number) => (Math.min(...all.map(of)) + Math.max(...all.map(of))) / 2;
  const fits = span(0) < view.width - 100 && span(1) < view.height - 100;
  return { center: fits ? [middle((p) => p.lon), middle((p) => p.lat)] : [sign.place.lon, sign.place.lat], zoom: Math.max(to, zoom) };
}

// --- The map ------------------------------------------------------------------

/** The brown of US signs to parks and historic places, as the trail areas' badge; the symbol tells the kind, never the color. */
export const SIGN_COLOUR = "#6b3f1d";
/** The sign with its white edge, and the "+N" tag, in CSS px. */
export const SIGN_PX = 28;
const TAG_TEXT = 14;
const TAG_PAD = 4;
const NAME_PAD = 2;
export const PLACE_TAG_LAYER = "places-to-see-more";
export const PLACE_NAME_LAYER = "places-to-see-names";
const TAG_IMAGE = "place-tag";
const signImage = (group: SignGroup, strong: boolean) => `place-${group}${strong ? "-strong" : ""}`;

/** The symbols are drawn on the app's icons' 24 by 24 grid. */
const grid = (glyph: Glyph): Glyph => (x, y) => glyph(x * 34 - 5, y * 34 - 5);
const ROOF: Pt[] = [[12, 2.5], [2.5, 8], [2.5, 10], [21.5, 10], [21.5, 8]];
const OBELISK: Pt[] = [[12, 1.5], [9.3, 5], [8, 17.5], [16, 17.5], [14.7, 5]];
const LEAF: Pt[] = [[20.5, 3], [14.3, 3.5], [9.5, 5], [6.2, 7.2], [4.2, 10.1], [3.5, 13.5], [3.6, 14.7], [3.8, 15.7], [4.2, 16.6], [4.6, 17.5], [5.2, 18.2], [6.5, 15.6], [8.1, 13.4], [10.1, 11.5], [12.4, 10.1], [15, 9], [12.8, 10.8], [10.8, 12.7], [9.2, 14.7], [7.9, 17], [7, 19.5], [7.7, 19.8], [8.5, 20], [9.2, 20.2], [10, 20.3], [10.8, 20.3], [14.6, 19.5], [17.3, 17.1], [19.2, 13.4], [20.2, 8.6]];
const BASKET: Pt[] = [[2.5, 10.5], [21.5, 10.5], [19.2, 20.5], [4.8, 20.5]];
const HANDLE = arc(12, 10.5, 5.8, 180, 360);
const SYMBOL: Record<SignGroup, Glyph> = {
  museum: grid((x, y) => inPolygon(x, y, ROOF) || [5.5, 10, 14, 18.5].some((c) => Math.abs(x - c) <= 1.2 && y >= 11 && y <= 18) || (Math.abs(x - 12) <= 9.5 && Math.abs(y - 20.2) <= 1.4)),
  history: grid((x, y) => inPolygon(x, y, OBELISK) || (Math.abs(x - 12) <= 7.5 && Math.abs(y - 20.5) <= 1.6)),
  nature: grid((x, y) => inPolygon(x, y, LEAF) || nearPath(x, y, 2.2, [6.3, 17.5], [4.5, 22])),
  farm: grid((x, y) => (inPolygon(x, y, BASKET) && ![9, 12, 15].some((c) => Math.abs(x - c) <= 0.75 && y >= 13.5 && y <= 17.5)) || nearPath(x, y, 2.4, ...HANDLE)),
};

interface ImageMap {
  hasImage(id: string): boolean;
  addImage(id: string, image: Omit<Raster, "pixelRatio">, options: object): void;
}

/** The tag: white, a brown edge, stretched round its words by the map (icon-text-fit). */
function tagImage(pixelRatio: number): Raster {
  const size = 20 * pixelRatio;
  const white = hexToRgb("#ffffff");
  const brown = hexToRgb(SIGN_COLOUR);
  const r = 6 * pixelRatio;
  return rasterise(size, pixelRatio, (x, y) => {
    const out = r - Math.hypot(Math.max(r - x, x - size + r, 0), Math.max(r - y, y - size + r, 0));
    const inner = Math.min(out, x, y, size - x, size - y);
    return out < 0 ? null : inner < 2 * pixelRatio ? brown : white;
  });
}

/** The four signs, plain and the accessibility switch's larger ones, and the tag: those the map has not got. */
export function addPlaceImages(map: ImageMap, pixelRatio: number): void {
  const add = (id: string, draw: () => Raster, options: object = {}) => {
    if (map.hasImage(id)) return;
    const { pixelRatio: ratio, ...image } = draw();
    map.addImage(id, image, { pixelRatio: ratio, ...options });
  };
  for (const group of Object.keys(SYMBOL) as SignGroup[]) {
    for (const strong of [false, true]) add(signImage(group, strong), () => signIcon(SYMBOL[group], SIGN_COLOUR, pixelRatio, SIGN_PX * (strong ? MTB_SIGN.strongScale : 1), 2, 0.24));
  }
  const [a, b, size] = [7 * pixelRatio, 13 * pixelRatio, 20 * pixelRatio];
  add(TAG_IMAGE, () => tagImage(pixelRatio), { stretchX: [[a, b]], stretchY: [[a, b]], content: [0, 0, size, size] });
}

export function signsGeoJson(signs: readonly PlaceSign[], zoom: number, strong = accessibilityOn()): object {
  return {
    type: "FeatureCollection",
    features: signs.map(({ place, rank, others }) => ({
      type: "Feature",
      properties: { id: place.id, rank, image: signImage(SIGN_GROUP[place.category], strong), ...(others.length > 0 ? { more: `+${others.length}` } : {}), ...(signNamed(place, zoom) ? { name: place.name } : {}) },
      geometry: { type: "Point", coordinates: [place.lon, place.lat] },
    })),
  };
}

type Layer = { id: string; paint: Record<string, unknown>; layout: Record<string, unknown> } & Record<string, unknown>;

/**
 * The layers, bottom first: the names, the "+N" tags, the signs. The map places the top one first, so a name gives way
 * to every sign and tag, and to a better-known place's name. Towns' and trails' names are placed ahead of these
 * (rideLabelOrder.ts raiseNames), so one can be over a sign's edge.
 */
export function placeSignLayers(layer: string, source: string, dark = darkMapOn(), strong = accessibilityOn()): Layer[] {
  const scale = strong ? MTB_SIGN.strongScale : 1;
  const half = (SIGN_PX / 2) * scale;
  const base = { type: "symbol", source, minzoom: PLACES_MIN_ZOOM };
  const size = strong ? 18 : TAG_TEXT;
  const nameSize = strong ? 18 : 14;
  return [
    {
      id: PLACE_NAME_LAYER,
      ...base,
      filter: ["has", "name"],
      layout: {
        "text-field": ["get", "name"],
        "text-font": [MAP_LABEL_FONT],
        "text-size": nameSize,
        "text-max-width": 8,
        "text-line-height": 1.1,
        "text-variable-anchor": ["top", "bottom", "right"],
        // Clear of its own sign by more than the padding, or the sign would always hide it. The map moves a name above
        // or below its point 7/24 of its size closer (MapLibre's baselineOffset).
        "text-radial-offset": (half + NAME_PAD + 1) / nameSize + 7 / 24,
        "text-padding": NAME_PAD,
        "symbol-sort-key": ["get", "rank"],
      },
      paint: { "text-color": dark ? "#f3d9c2" : "#4a2a10", "text-halo-color": dark ? ROAD_LABEL.darkHalo : ROAD_LABEL.halo, "text-halo-width": strong ? 4 : 2.5 },
    },
    {
      id: PLACE_TAG_LAYER,
      ...base,
      filter: ["has", "more"],
      layout: {
        "text-field": ["get", "more"],
        "text-font": [MAP_LABEL_FONT],
        "text-size": size,
        "text-anchor": "left",
        // Its left edge tucked under the sign's right.
        "text-offset": [(half + TAG_PAD - 1) / size, 0],
        "icon-image": TAG_IMAGE,
        "icon-text-fit": "both",
        "icon-text-fit-padding": [1, TAG_PAD + 1, 1, TAG_PAD + 3],
        "icon-allow-overlap": true,
        "text-allow-overlap": true,
        "symbol-sort-key": ["get", "rank"],
      },
      paint: { "text-color": "#3d220d" },
    },
    {
      id: layer,
      ...base,
      layout: { "icon-image": ["get", "image"], "icon-allow-overlap": true, "icon-padding": 0, "symbol-sort-key": ["get", "rank"] },
      paint: {},
    },
  ];
}

/** How far a press `dx`, `dy` px from a sign's middle is outside its square, or outside its tag of `more`; 0 on it. */
export function offSign(dx: number, dy: number, more = "", strong = accessibilityOn()): number {
  const scale = strong ? MTB_SIGN.strongScale : 1;
  const half = (SIGN_PX / 2) * scale;
  const right = more ? half + (more.length * TAG_TEXT * 0.6 + 2 * TAG_PAD) * scale : half;
  return Math.max(-half - dx, dx - right, Math.abs(dy) - half, 0);
}
