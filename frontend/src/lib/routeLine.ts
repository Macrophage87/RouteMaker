/**
 * The route's line as the app draws it, for the app's map (MapView.tsx) and an embedded route's (post/embedMap.ts):
 * its sources and layers, in order, empty until lib/mapGlue.ts setRouteSections fills and shows them.
 */
import { closeIn } from "../stressStyle.js";
import {
  ROUTE_CASING_OPACITY,
  ROUTE_LANES_SOURCE_ID,
  ROUTE_STRESS_SOURCE_ID as ROUTE_STRESS_SOURCE,
  routeAvoidLayer,
  routeDashLayers,
  routeHalfLayers,
  routeLaneLayers,
  routeUnpavedLayer,
  solidRouteFilter,
} from "./mapGlue.ts";
import { routeDrawnLines } from "./planLegs.ts";
import { ROUTE_BLUE, ROUTE_CASING_PLAIN, ROUTE_CASING_WIDTH, ROUTE_HALO_WIDTH, ROUTE_LINE_WIDTH, sectionFeatures } from "./routeColours.ts";
import { ROUTE_DRAWN_GAPS_LAYER, ROUTE_LINE_LAYER, addRouteBand, addRouteTrails, type RouteTrailsMap } from "./routeTrailLayers.ts";

export const ROUTE_SOURCE = "route";
/** The route's legs drawn by hand (lib/planLegs.ts). */
export const ROUTE_DRAWN_SOURCE = "route-drawn";
export type RouteLineMap = RouteTrailsMap;

export function addRouteLine(map: RouteLineMap, route: Parameters<typeof addRouteBand>[2], stale: boolean): void {
  map.addSource(ROUTE_SOURCE, { type: "geojson", data: { type: "FeatureCollection", features: [] } });
  map.addLayer({
    id: "route-casing",
    type: "line",
    source: ROUTE_SOURCE,
    layout: { "line-join": "round", "line-cap": "round" },
    paint: { "line-color": ROUTE_CASING_PLAIN, "line-width": closeIn(ROUTE_CASING_WIDTH), "line-opacity": ROUTE_CASING_OPACITY },
  });
  // The route's corridor: a white band inside a wider casing, so a route drawn in the map's own
  // colours reads over the roads (routeColours.ts, routeCorridorPaint). Shown by setRouteSections.
  // On a blazed trail the band is in the blaze's color (lib/routeTrailLayers.ts).
  addRouteBand(map, ROUTE_SOURCE, route, stale);
  // The route in its traffic stress, between the casing and the line: one
  // feature per section, each in its class's colour. The line itself
  // stays, drawn in the route's blue only when there are no sections (an
  // older API); it is also what the stale dimming and the rail and
  // reference layers are placed against, and the pointer's hit test is
  // made against the route's geometry, not against any layer, so a
  // second line layer changes nothing about grabbing or dragging it.
  // The protected and painted lanes the route rides: the map's rails either side of the section, in the white
  // band (lib/mapGlue.ts, routeLaneLayers; the owner, 2026-11-01). Filled by setRouteSections.
  map.addSource(ROUTE_LANES_SOURCE_ID, { type: "geojson", data: { type: "FeatureCollection", features: [] } });
  for (const layer of routeLaneLayers()) map.addLayer(layer);
  map.addSource(ROUTE_STRESS_SOURCE, { type: "geojson", data: sectionFeatures(null) });
  // A one-pixel halo under each section, dark or white by class, so the
  // section is 3:1 from what touches it (lib/routeColours.ts, ROUTE_HALO_PATH).
  // The near-black ring outside the halo of a two-tone LTS 3 or LTS 4 section (OWNER-DECISIONS 371).
  // Butt caps (the re-check's NT3): a round cap showed a pixel of near-black past a ringed
  // section's end, under the next section's narrower halo.
  map.addLayer({
    id: "route-ring",
    type: "line",
    source: ROUTE_STRESS_SOURCE,
    layout: { "line-join": "round", "line-cap": "butt" },
    paint: { "line-color": ["get", "ring"], "line-width": closeIn(["coalesce", ["get", "ringWidth"], 0]), "line-opacity": 0 },
  });
  map.addLayer({
    id: "route-halo",
    type: "line",
    source: ROUTE_STRESS_SOURCE,
    layout: { "line-join": "round", "line-cap": "round" },
    paint: { "line-color": ["get", "halo"], "line-width": closeIn(["coalesce", ["get", "haloWidth"], ROUTE_HALO_WIDTH]), "line-opacity": 0 },
  });
  map.addLayer({
    id: "route-stress",
    type: "line",
    source: ROUTE_STRESS_SOURCE,
    layout: { "line-join": "round", "line-cap": "round" },
    filter: solidRouteFilter(),
    paint: { "line-color": ["get", "color"], "line-width": closeIn(["coalesce", ["get", "width"], ROUTE_LINE_WIDTH]) },
  });
  // A Mass Ride's dashed sections (the cue besides colour, OWNER-DECISIONS 327).
  for (const layer of routeDashLayers()) map.addLayer(layer);
  // The dotted mark over an unpaved section, in its halo colour (OWNER-DECISIONS 302):
  // brown is not the only thing that says unpaved.
  map.addLayer(routeUnpavedLayer(ROUTE_STRESS_SOURCE));
  // The white dash-dot over a paved Avoid section (397): magenta is not the only thing that says Avoid.
  map.addLayer(routeAvoidLayer(ROUTE_STRESS_SOURCE));
  // A half step's dash in the colour-blind-friendly palette (the owner, 2026-10-31: "keep dashes with the same rules").
  for (const layer of routeHalfLayers(ROUTE_STRESS_SOURCE)) map.addLayer(layer);
  map.addLayer({
    id: ROUTE_LINE_LAYER,
    type: "line",
    source: ROUTE_SOURCE,
    layout: { "line-join": "round", "line-cap": "round" },
    paint: { "line-color": ROUTE_BLUE, "line-width": closeIn(ROUTE_LINE_WIDTH) },
  });
  // The route's legs drawn by hand (manual mode, v0.10.0, lib/planLegs.ts): white gaps over the line, so they
  // read dashed beside the routed legs' solid line. Not while the route is greyed for a new plan.
  map.addSource(ROUTE_DRAWN_SOURCE, { type: "geojson", data: routeDrawnLines(null, 0) });
  map.addLayer({
    id: ROUTE_DRAWN_GAPS_LAYER,
    type: "line",
    source: ROUTE_DRAWN_SOURCE,
    layout: { "line-join": "round", "line-cap": "butt" },
    paint: { "line-color": "#ffffff", "line-width": closeIn(ROUTE_LINE_WIDTH + 1), "line-dasharray": [1.2, 1.2] },
  });
  // Mountain-bike trails on the route in their trail's colour, with the map's trail signs (lib/routeTrailLayers.ts).
  addRouteTrails(map, route, stale);
}
