/**
 * The route line on trails. On a mountain-bike trail (Stephen, 2026-11-07: "makes it easy to tell you're on a mtb trail";
 * 2026-12-24: "the new map icons ... on the route itself with the straight colors") each stretch (`trail_levels`) is a
 * solid line in its trail's color (its level's, or the unrated trails' brown; lib/aheadGraph.ts trailLevelColor) on the
 * route's white band, with the map's trail signs along it (stressStyle.js MTB_SIGN), whether or not the trails' map
 * layer is on. Along any blazed trail (`trail_blazes`; the same day: "the blaze color as an underglow", then "where it's
 * white, make it the blaze color") the route's white band is in the blaze's shade, a thin rim at its edges: a white
 * blaze is the white band between dark lines, and no blaze is the plain one. Plan, Go and Ride draw both.
 */
import type { RouteResponse } from "./api.ts";
import { haversineM, type LonLat } from "./geo.ts";
import { trailLevelColor, trailsBesideAvoid } from "./aheadGraph.ts";
import { ROUTE_BAND_WIDTH, ROUTE_LINE_WIDTH } from "./routeColours.ts";
import { focusFeatures } from "./legFocus.ts";
import { addMtbSignImages, type SignImageMap } from "./mtbSigns.ts";
import { BLAZE_LABEL, MTB_SIGN, ROAD_LABEL, accessibilityOn, blazeHaloColor, blazeTextColor, darkMapOn, mtbSignImage } from "../stressStyle.js";

export const ROUTE_TRAIL_SOURCE = "route-trails";
export const ROUTE_TRAIL_LAYER = "route-trail";
export const ROUTE_TRAIL_SIGN_LAYER = "route-trail-signs";
/** The white edge that keeps a trail's color clear of a blaze of the same color. */
export const ROUTE_TRAIL_EDGE_LAYER = "route-trail-edge";
export const ROUTE_TRAIL_LAYER_IDS = [ROUTE_TRAIL_EDGE_LAYER, ROUTE_TRAIL_LAYER, ROUTE_TRAIL_SIGN_LAYER] as const;
/** The blaze and its rim, over the route's white band and under its line. */
export const ROUTE_BLAZE_SOURCE = "route-blazes";
export const ROUTE_BLAZE_RIM_LAYER = "route-blaze-rim";
export const ROUTE_BLAZE_LAYER = "route-blaze";
/** The route's blue line and the white gaps over its hand-drawn legs, as MapView adds them under the trail layers. */
export const ROUTE_LINE_LAYER = "route-line";
export const ROUTE_DRAWN_GAPS_LAYER = "route-drawn-gaps";
/** The route's line layers, for what is drawn just over them (lib/waterRestrooms.ts waterLayerBefore). */
export const ROUTE_LINE_LAYERS = [ROUTE_LINE_LAYER, ROUTE_DRAWN_GAPS_LAYER, ...ROUTE_TRAIL_LAYER_IDS];
/** The blaze's rim at each edge of the band, a white blaze's (which has only its rim to tell it from no blaze), and the trail's edge, in px (our defaults, unmeasured). */
export const BLAZE_RIM_PX = 1;
export const WHITE_BLAZE_RIM_PX = 2;
export const TRAIL_EDGE_PX = 1;

type RouteLine = Pick<RouteResponse, "geometry" | "distance_m"> & Partial<Pick<RouteResponse, "trail_levels" | "trail_blazes" | "stress_spans">>;
type SpanFeature<P> = { type: "Feature"; properties: P; geometry: { type: "LineString"; coordinates: LonLat[] } };

/** Each stretch as a line along the route, its traced metres scaled to the drawn line (as lib/routeHazards.ts). */
function spanFeatures<S extends { from_m: number; to_m: number }, P>(route: RouteLine | null, spans: readonly S[], properties: (span: S) => P | null) {
  const features: SpanFeature<P>[] = [];
  const coordinates = (route?.geometry.coordinates ?? []) as LonLat[];
  if (!route || spans.length === 0 || coordinates.length < 2) return { type: "FeatureCollection" as const, features };
  const along = [0];
  for (let i = 1; i < coordinates.length; i += 1) along.push(along[i - 1]! + haversineM(coordinates[i - 1]!, coordinates[i]!));
  const drawn = along[along.length - 1]!;
  const traced = route.stress_spans?.length ? route.stress_spans[route.stress_spans.length - 1]!.to_m : route.distance_m;
  if (!(drawn > 0) || !(traced > 0)) return { type: "FeatureCollection" as const, features };
  const scale = drawn / traced;
  const at = (m: number): LonLat => {
    let k = 0;
    while (k < along.length - 2 && along[k + 1]! < m) k += 1;
    const piece = along[k + 1]! - along[k]!;
    const f = piece > 0 ? Math.min(1, Math.max(0, (m - along[k]!) / piece)) : 0;
    const a = coordinates[k]!;
    const b = coordinates[k + 1]!;
    return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f];
  };
  for (const span of spans) {
    const own = properties(span);
    if (!own) continue;
    const from = Math.max(0, span.from_m * scale);
    const to = Math.min(drawn, Math.max(span.to_m * scale, from + 1));
    const line: LonLat[] = [at(from)];
    for (let i = 0; i < coordinates.length; i += 1) if (along[i]! > from && along[i]! < to) line.push(coordinates[i]!);
    line.push(at(to));
    features.push({ type: "Feature", properties: own, geometry: { type: "LineString", coordinates: line } });
  }
  return { type: "FeatureCollection" as const, features };
}

/** The mountain-bike trail stretches; `mtb_level` as the tiles carry it (none on an unrated trail), for the signs. */
export function routeTrailFeatures(route: RouteLine | null) {
  return spanFeatures(route, trailsBesideAvoid(route?.trail_levels ?? [], route?.stress_spans), ({ level }) => {
    const color = trailLevelColor(level);
    return color ? { level, color, ...(level > 0 ? { mtb_level: level } : {}) } : null;
  });
}

/** The blazed stretches, those in a color the map draws. */
export function routeBlazeFeatures(route: RouteLine | null) {
  return spanFeatures(route, route?.trail_blazes ?? [], ({ blaze }) => (Object.hasOwn(BLAZE_LABEL.light, blaze) ? { blaze } : null));
}

/** The trail's color on its white edge over the route's own, and its signs over that. */
export function routeTrailLayers(): Record<string, unknown>[] {
  return [
    {
      id: ROUTE_TRAIL_EDGE_LAYER,
      type: "line",
      source: ROUTE_TRAIL_SOURCE,
      layout: { "line-join": "round", "line-cap": "butt" },
      paint: { "line-color": MTB_SIGN.outlineColor, "line-width": ROUTE_LINE_WIDTH + 2 * TRAIL_EDGE_PX },
    },
    {
      id: ROUTE_TRAIL_LAYER,
      type: "line",
      source: ROUTE_TRAIL_SOURCE,
      layout: { "line-join": "round", "line-cap": "butt" },
      paint: { "line-color": ["get", "color"], "line-width": ROUTE_LINE_WIDTH },
    },
    {
      id: ROUTE_TRAIL_SIGN_LAYER,
      type: "symbol",
      source: ROUTE_TRAIL_SOURCE,
      layout: {
        "symbol-placement": "line",
        "symbol-spacing": MTB_SIGN.spacing,
        "icon-image": mtbSignImage(),
        "icon-rotation-alignment": "viewport",
        "icon-keep-upright": false,
        "icon-allow-overlap": false,
        "icon-padding": MTB_SIGN.padding,
      },
      paint: {},
    },
  ];
}

/** The blaze's colors on the map showing: its names' shades and halos, so the band matches the trail's name. */
function blazeColors() {
  const dark = darkMapOn();
  const halo = dark ? ROAD_LABEL.darkHalo : ROAD_LABEL.halo;
  return { rim: blazeHaloColor(halo, dark), band: blazeTextColor(halo, dark) };
}

/** The blaze's rim, as wide as the route's white band, and the blaze inside it. */
export function routeBlazeLayers(): Record<string, unknown>[] {
  const { rim, band } = blazeColors();
  const inBand = (id: string, color: unknown, width: unknown) => ({
    id,
    type: "line",
    source: ROUTE_BLAZE_SOURCE,
    layout: { "line-join": "round", "line-cap": "butt" },
    paint: { "line-color": color, "line-width": width },
  });
  return [
    inBand(ROUTE_BLAZE_RIM_LAYER, rim, ROUTE_BAND_WIDTH),
    inBand(ROUTE_BLAZE_LAYER, band, ["match", ["get", "blaze"], "white", ROUTE_BAND_WIDTH - 2 * WHITE_BLAZE_RIM_PX, ROUTE_BAND_WIDTH - 2 * BLAZE_RIM_PX]),
  ];
}

interface PaintMap {
  getLayer?(id: string): unknown;
  setPaintProperty(id: string, name: string, value: unknown): void;
  setLayoutProperty?(id: string, name: string, value: unknown): void;
}

/** The trails and blazes at the route's sections' `opacity`, in the palette, map theme and sign size in use (lib/mapGlue.ts setRouteSections). */
export function paintRouteTrails(map: PaintMap, opacity: unknown): void {
  const has = (id: string) => !map.getLayer || Boolean(map.getLayer(id));
  for (const id of [ROUTE_TRAIL_EDGE_LAYER, ROUTE_TRAIL_LAYER]) if (has(id)) map.setPaintProperty(id, "line-opacity", opacity);
  if (has(ROUTE_TRAIL_SIGN_LAYER)) {
    map.setPaintProperty(ROUTE_TRAIL_SIGN_LAYER, "icon-opacity", opacity);
    map.setLayoutProperty?.(ROUTE_TRAIL_SIGN_LAYER, "icon-image", mtbSignImage(accessibilityOn()));
  }
  const { rim, band } = blazeColors();
  for (const [id, color] of [[ROUTE_BLAZE_RIM_LAYER, rim], [ROUTE_BLAZE_LAYER, band]] as const) {
    if (!has(id)) continue;
    map.setPaintProperty(id, "line-opacity", opacity);
    map.setPaintProperty(id, "line-color", color);
  }
}

/** The parts of a MapLibre map the route's trails and blazes use. */
export interface RouteTrailsMap extends SignImageMap {
  addSource(id: string, source: { type: "geojson"; data: unknown }): void;
  addLayer(layer: Record<string, unknown>): void;
  getSource(id: string): unknown;
}

/** Add the blazes, after the route's white band and before its line. */
export function addRouteBlazes(map: RouteTrailsMap, route: RouteLine | null, stale: boolean): void {
  map.addSource(ROUTE_BLAZE_SOURCE, { type: "geojson", data: routeBlazeFeatures(stale ? null : route) });
  for (const layer of routeBlazeLayers()) map.addLayer(layer);
}

/** Add the trails' lines and signs (their images first), over the route's line. */
export function addRouteTrails(map: RouteTrailsMap, route: RouteLine | null, stale: boolean): void {
  addMtbSignImages(map);
  map.addSource(ROUTE_TRAIL_SOURCE, { type: "geojson", data: routeTrailFeatures(stale ? null : route) });
  for (const layer of routeTrailLayers()) map.addLayer(layer);
}

/** Draw a newly planned route's trails and blazes; none for a stale one. `focus` is the leg at full strength (lib/legFocus.ts). */
export function setRouteTrails(map: Pick<RouteTrailsMap, "getSource">, route: RouteLine | null, stale: boolean, focus: Parameters<typeof focusFeatures>[2]): void {
  const line = (route?.geometry.coordinates ?? []) as LonLat[];
  const shown = stale ? null : route;
  for (const [id, data] of [[ROUTE_TRAIL_SOURCE, routeTrailFeatures(shown)], [ROUTE_BLAZE_SOURCE, routeBlazeFeatures(shown)]] as const) {
    (map.getSource(id) as { setData(data: unknown): void } | undefined)?.setData(focusFeatures(data as never, line, focus));
  }
}
