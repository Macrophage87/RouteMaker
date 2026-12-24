/**
 * WHICH WAY THE ROUTE RUNS. The owner, 2026-12-24, on the map audit's list: small arrows along the finished route in Go,
 * Plan and a ride, so a loop that crosses itself says which arm to take. The plan lines' own arrow (MapView, PLAN_ARROW),
 * a near-black chevron on a white edge: a shape, over 14:1 on its edge, so it reads on every stress color.
 *
 * At even parts of a mile (a kilometer in metric), closer as the map comes nearer, never on a mile's dot, a stop's pin,
 * a junction's mark, a sharp bend or another arrow: one that would be slides a little along the line, or is left out.
 * Under the route's names and the hazard marks, which it gives way to. In a ride with stops, only on the leg ridden now.
 * On the canvas only: the turn list says the way in words.
 */
import type { RouteResponse } from "./api.ts";
import type { LonLat } from "./geo.ts";
import type { LegFocus } from "./legFocus.ts";
import { lineAlong, measureMap, routeLengthM } from "./navigate.ts";
import { KM_M, MARKER_EVERY, MILE_M, markerMinZooms } from "./routeMiles.ts";
import { pointAlong } from "./trackMatch.ts";
import { ROUTE_TRAIL_SIGN_LAYER } from "./routeTrailLayers.ts";
import { transitOf, transitRideLines } from "./transit.ts";
import { units, type Units } from "./units.ts";
import { accessibilityOn } from "../stressStyle.js";

export const ROUTE_ARROW_SOURCE_ID = "route-arrows";
/**
 * Arrows a mile (kilometer), and how far past the mile dots' first zoom (11; 12 in metric) each set shows from: ours,
 * tried on DC routes. The same number twice is placed again with more room, so an out-and-back's come sooner.
 */
const LEVELS = [[2, 0], [2, 0.5], [4, 1], [4, 2], [8, 3.5], [16, 5]] as const;
export const ROUTE_ARROW_LAYER_IDS: readonly string[] = LEVELS.map((_, set) => `route-arrow-${set}`);
/**
 * Half an arrow and a gap (px), and the marks' radii it keeps clear of: a dot or
 * another arrow, a numbered dot, a pin or an arrow the other way (nearer, the two read as a diamond), a junction's mark.
 */
const HALF = 8;
const DOT = 6;
const BIG = 15;
const PIN = 16;
const JUNCTION = 12;
/** Where an arrow is tried, in shares of the gap to the next, and how far (px) the line may bow under it. */
const SLIDES = [0, 0.2, -0.2, 0.35, -0.35, 0.5];
const BOW = 2;
/** From here (14 or the first set past it) an arrow leaves its place to a name. */
const CLEAR_ZOOM = 14;

type ArrowRoute = Pick<RouteResponse, "geometry" | "distance_m" | "leg_ends" | "description"> &
  Partial<Pick<RouteResponse, "intersections" | "barriers" | "road_hazards" | "steep_grades" | "transit">>;

const arrowSize = (strong: boolean) => (strong ? 1.45 : 1.1);
const minZooms = (u: Units) => LEVELS.map(([, zoom]) => markerMinZooms(u).dot + zoom);

/** The arrows of every set: `set` its set (LEVELS), `turn` its degrees clockwise from east. None with no route. */
export function routeArrowFeatures(route: ArrowRoute | null | undefined, focus: LegFocus | null = null, u: Units = units()) {
  const features: { type: "Feature"; properties: { set: number; turn: number }; geometry: { type: "Point"; coordinates: LonLat } }[] = [];
  const line = (route?.geometry.coordinates ?? []) as LonLat[];
  const along = lineAlong(line);
  const lineM = along[line.length - 1];
  if (!route || !(lineM > 0)) return { type: "FeatureCollection" as const, features };
  const toLine = measureMap(route, along);
  const total = routeLengthM(route, lineM);
  const mile = u === "metric" ? KM_M : MILE_M;
  // Pixels at zoom 0, across the line's own latitude: distances here are compared, never said.
  const lat = Math.cos((line[0][1] * Math.PI) / 180);
  const flat = ([x, y]: LonLat) => [(x * 512) / 360, (-y * 512) / 360 / lat];
  const pxPerM = 512 / 40_075_017 / lat;
  const marks: number[][] = [];
  const mark = (at: LonLat, radius: number) => marks.push([...flat(at), radius]);
  for (let n = 1; n * mile < total - 1; n += 1) mark(pointAlong(line, along, toLine(n * mile)), n % MARKER_EVERY ? DOT : BIG);
  for (const i of [0, ...(route.leg_ends ?? [])]) if (line[i]) mark(line[i], PIN);
  for (const at of [...(route.intersections ?? []), ...(route.barriers?.items ?? [])]) mark([at.lon, at.lat], JUNCTION);
  for (const span of [...(route.road_hazards ?? []), ...(route.steep_grades ?? [])]) mark(pointAlong(line, along, toLine((span.from_m + span.to_m) / 2)), JUNCTION);
  const zooms = minZooms(u);
  LEVELS.forEach(([parts], set) => {
    const scale = 2 ** zooms[set];
    const half = HALF / (pxPerM * scale);
    // The marks and arrows by square, the widest clearance across, so a long route looks only near each arrow.
    const squares = new Map<string, number[][]>();
    const square = (v: number) => Math.floor((v * scale) / (PIN + HALF));
    const take = (it: number[]) => {
      const key = `${square(it[0])},${square(it[1])}`;
      squares.set(key, [...(squares.get(key) ?? []), it]);
    };
    const clear = (x: number, y: number, dx: number, dy: number) => {
      for (let i = 0; i < 9; i += 1)
        for (const [tx, ty, r, ox = 0, oy = 0] of squares.get(`${square(x) + (i % 3) - 1},${square(y) + Math.floor(i / 3) - 1}`) ?? []) if (Math.hypot(tx - x, ty - y) * scale < (dx * ox + dy * oy < 0 ? PIN : r) + HALF) return false;
      return true;
    };
    marks.forEach(take);
    const count = Math.ceil((total / mile) * parts) - 1;
    // From both ends at once, four from each in turn: where the way back is the way out, neither way takes every place.
    const order: number[] = [];
    for (let i = 2, out = 1, back = count; out <= back; i += 1) order.push(i & 4 ? back-- : out++);
    for (const k of order) {
      const m0 = toLine((k * mile) / parts);
      if (k % parts === 0 || (focus && (m0 < focus.fromM || m0 >= focus.toM))) continue;
      for (const slide of SLIDES) {
        const m = toLine(((k + slide) * mile) / parts);
        const at = pointAlong(line, along, m);
        const [x, y] = flat(at);
        const [ax, ay] = flat(pointAlong(line, along, m - half));
        const [bx, by] = flat(pointAlong(line, along, m + half));
        if (Math.hypot((ax + bx) / 2 - x, (ay + by) / 2 - y) * scale > BOW) continue;
        if (!clear(x, y, bx - ax, by - ay)) continue;
        take([x, y, DOT, bx - ax, by - ay]);
        features.push({ type: "Feature", properties: { set, turn: (Math.atan2(by - ay, bx - ax) * 180) / Math.PI }, geometry: { type: "Point", coordinates: at } });
        break;
      }
    }
  });
  return { type: "FeatureCollection" as const, features };
}

/** One layer a set, each until the next takes over. */
export function routeArrowLayers(strong = accessibilityOn(), u: Units = units()) {
  const zooms = minZooms(u);
  return ROUTE_ARROW_LAYER_IDS.map((id, i) => ({
    id,
    type: "symbol" as const,
    source: ROUTE_ARROW_SOURCE_ID,
    minzoom: zooms[i],
    maxzoom: zooms[i + 1] ?? 24,
    filter: ["==", ["get", "set"], i],
    layout: {
      "icon-image": "plan-leg-arrow",
      "icon-size": arrowSize(strong),
      "icon-rotate": ["get", "turn"],
      "icon-rotation-alignment": "map" as const,
      // Near enough to ride by, it gives way to the names and marks over it. Further out the water icons' wide clear
      // space (lib/waterRestrooms.ts) would take most arrows, so there a name is only drawn over one.
      "icon-allow-overlap": zooms[i] < CLEAR_ZOOM,
      // It takes no place from a name under the route.
      "icon-ignore-placement": true,
    },
  }));
}

interface ArrowMap {
  addSource(id: string, source: object): void;
  addLayer(layer: object, beforeId?: string): void;
  getLayersOrder(): string[];
  getSource(id: string): unknown;
  setLayerZoomRange(id: string, min: number, max: number): void;
  setLayoutProperty(id: string, name: string, value: unknown): void;
}

/**
 * The arrows of the route now shown (null: none), in the units and size now in use. The first time, their layers go
 * straight over the route's own, so under its names in a ride (which lifts those) and out of one.
 */
export function setRouteArrows(map: ArrowMap, route: ArrowRoute | null | undefined, focus: LegFocus | null | undefined): void {
  const data = routeArrowFeatures(route, focus);
  // A transit trip's later rides, each a line of its own.
  for (const coordinates of transitRideLines(route && transitOf(route)))
    data.features.push(...routeArrowFeatures({ geometry: { type: "LineString", coordinates }, distance_m: lineAlong(coordinates).at(-1) ?? 0, leg_ends: [coordinates.length - 1] } as ArrowRoute).features);
  const source = map.getSource(ROUTE_ARROW_SOURCE_ID) as { setData(data: unknown): void } | undefined;
  if (!source) {
    map.addSource(ROUTE_ARROW_SOURCE_ID, { type: "geojson", data });
    const order = map.getLayersOrder();
    for (const layer of routeArrowLayers()) map.addLayer(layer, order[order.indexOf(ROUTE_TRAIL_SIGN_LAYER) + 1]);
    return;
  }
  source.setData(data);
  for (const layer of routeArrowLayers()) {
    map.setLayerZoomRange(layer.id, layer.minzoom, layer.maxzoom);
    map.setLayoutProperty(layer.id, "icon-size", layer.layout["icon-size"]);
  }
}
