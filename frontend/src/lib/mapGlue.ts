/**
 * What MapView does to the map, as functions of a small map interface, so a
 * test can run them against a stand-in (MapView itself needs WebGL).
 */
import { ROUTE_BAND_LAYER_ID, paintRouteTrails } from "./routeTrailLayers.ts";
import {
  DEFAULT_WHEN,
  FACILITIES,
  STRESS_TILE_LAYER,
  currentTiers,
  closeIn,
  stressFilters,
  BUSY_MIN_TIER,
  overlayOpacities,
  setFadeRideTime,
  stressOverlayLayers,
  mtbTrailPaint,
  mtbOverviewPaint,
  MTB_OVERVIEW_LAYER_ID,
  mtbTrailsOn,
  MTB_TRAIL_LAYER_ID,
  MTB_TRAIL_CASING_LAYER_ID,
  mtbTrailHaloPaint,
  MTB_LINE_LAYER_IDS,
  MTB_SIGN_LAYER_ID,
  routableMtbLevel,
  mtbSignImage,
  MTB_AREA,
  MTB_AREA_LAYER_ID,
  MTB_AREA_SOURCE_ID,
  mtbAreaLayout,
  mtbAreaTextPaint,
  MTB_LEVELS,
  isMtbLayerId,
  mtbLevelCasingLayerId,
  mtbLevelLayerId,
  mtbLevelPaint,
  MTB_LABEL_LAYER_ID,
  mtbLabelColor,
  ROAD_LABEL_LAYER_IDS,
  TRAIL_LABEL_LAYER_ID,
  trailLabelPaint,
  roadLabelPaint,
  PLACE_LABEL_LAYER_IDS,
  placeLabelPaint,
  scaledDash,
  HALF_STEP_DASH,
  HALF_STEP_TOP_DASH,
  UNPAVED_DASH,
  accessibilityOn,
  massRideOn,
  setMassRide,
  highStressLanesOn,
} from "../stressStyle.js";
import { HAZARD_SOURCE_ID, massLayerIds, massLayers } from "../massStyle.js";
import { ROUTE_NAME_LAYER_ID, routeNamePaint } from "./routeNames.ts";
import { addMtbSignImages, mtbAreaBox, type SignImageMap } from "./mtbSigns.ts";

/** The hazards' source before any are given (or on a page that is not a Mass Ride's). */
export const EMPTY_HAZARDS = { type: "FeatureCollection", features: [] } as const;

/** The parts of a MapLibre map the hazards' data uses. */
export interface HazardMap {
  getSource(id: string): unknown;
}

/**
 * Give the map the approved hazards (lib/massHazards.ts fetchHazards), or none: a Mass Ride's only
 * (325: "for this mode only"), so any other ride type sets an empty collection. Before the overlay
 * has its source there is nothing to set; it is added empty and set when the data next changes.
 */
export function setHazardData(map: HazardMap | null, data: object | null): void {
  const source = map?.getSource(HAZARD_SOURCE_ID) as { setData?: (d: object) => void } | undefined;
  source?.setData?.(data ?? EMPTY_HAZARDS);
}
import type { When } from "./dials.ts";
import { BASEMAP_SOURCE_ID, MASS_SOURCE_ID, firstBaseLabel, STRESS_SOURCE_ID, massSource, stressSource } from "./mapStyle.ts";
import { setDcMaskVisibility } from "./dcBoundary.ts";
import { withDarkPaint } from "./darkPaint.ts";
import type { RouteResponse } from "./api.ts";
import type { LonLat } from "./geo.ts";
import { ROUTE_AVOID_MARK_DASH, ROUTE_LANE_DASH, ROUTE_SECTION_WIDTHS, laneMarkFeatures, routeCorridorPaint, overlayFade, routeClasses, routeLaneMarks, routePaint, routeSections, sectionFeatures, usesCapacity, type RouteClassKey, type RouteLaneFacility, type RouteSection } from "./routeColours.ts";
import { transitOf, transitRideLines, transitRideSections, walkToTransit } from "./transit.ts";
import { focusFeatures, focusSortKey, focusedOpacity, type LegFocus } from "./legFocus.ts";

/** The parts of a MapLibre map these use. */
export interface OverlayMap {
  getSource(id: string): unknown;
  addSource(id: string, source: ReturnType<typeof stressSource> | ReturnType<typeof massSource> | { type: "geojson"; data: object }): void;
  getStyle(): { layers: ReadonlyArray<{ id: string; type: string; source?: string }> };
  addLayer(layer: object, beforeId?: string): void;
  getLayer(id: string): unknown;
  setLayoutProperty(id: string, name: string, value: unknown): void;
  setFilter(id: string, filter: unknown): void;
  setPaintProperty(id: string, name: string, value: unknown): void;
  /** MapLibre's; a stand-in may leave it out. */
  setLayerZoomRange?(id: string, minzoom: number, maxzoom: number): void;
  /** MapLibre's; a stand-in may leave it out (the base map's path names then stay as they are). */
  getFilter?(id: string): unknown;
  /** MapLibre's, for the mountain-bike trail signs' images (lib/mtbSigns.ts); a stand-in may leave them out. */
  hasImage?: SignImageMap["hasImage"];
  addImage?: SignImageMap["addImage"];
}

/**
 * Whether an overlay layer shows: with the overlay's switch on, a Mass Ride layer only in that
 * mode and every other (stress-map) layer only out of it (OWNER-DECISIONS 417, 417a: no trail,
 * protected bike lane or other facility layer at any zoom on the Mass Ride map). The mountain-bike
 * trails' line follows its own switch only (`mtb`, 454), with the stress map on or off and in
 * every ride type, Mass Ride too ("Three map layers for everyone (every mode, signed out too)").
 */
export function overlayLayerShown(id: string, visible: boolean, mass: boolean = massRideOn(), mtb: boolean = mtbTrailsOn()): boolean {
  // The mountain-bike trails are a map layer of their own (OWNER-DECISIONS 454): their switch alone, in every mode,
  // for the unrated trails' edge and line, each level's edge and line and the trail signs alike (456).
  // But in Mountain Bike, with that switch off, the trails' lines and signs still draw its trails shared with ATVs, with
  // the stress map, as the trails to ride do (stressStyle.js stressFilters, `mtbLayer`).
  if (isMtbLayerId(id)) return mtb || (visible && !mass && routableMtbLevel() !== null && (id === MTB_SIGN_LAYER_ID || MTB_LINE_LAYER_IDS.includes(id)));
  return visible && (MASS_IDS.has(id) ? mass : !mass);
}

const MASS_IDS = new Set<string>(massLayerIds());

/**
 * The base map's layer that names minor roads and paths (@protomaps/basemaps
 * `roads_labels_minor`). In Mass Ride mode it names no path (417a: no trail-name labels); out
 * of it, as the package drew it.
 */
export const BASEMAP_PATH_LABEL_LAYER = "roads_labels_minor";
export const MASS_PATH_LABEL_FILTER = ["in", "kind", "minor_road", "other"];
const basemapLabelFilter = new WeakMap<object, unknown>();

function setBasemapPathLabels(map: OverlayMap, mass: boolean): void {
  if (!map.getFilter || !map.getLayer(BASEMAP_PATH_LABEL_LAYER)) return;
  if (!basemapLabelFilter.has(map)) basemapLabelFilter.set(map, map.getFilter(BASEMAP_PATH_LABEL_LAYER));
  map.setFilter(BASEMAP_PATH_LABEL_LAYER, mass ? MASS_PATH_LABEL_FILTER : basemapLabelFilter.get(map));
}

/**
 * Add the stress overlay, once: under the base map's labels (and the route,
 * added later), over its roads, in exactly the order stressOverlayLayers
 * gives - every casing under every tier. Returns whether it was added.
 */
export function addStressOverlay(map: OverlayMap, origin: string, visible: boolean, when?: When): boolean {
  if (map.getSource(STRESS_SOURCE_ID)) return false;
  map.addSource(STRESS_SOURCE_ID, stressSource(origin));
  // The Mass Ride map's own tiles (core/mass_tiles.py), read only by its layers.
  if (!map.getSource(MASS_SOURCE_ID)) map.addSource(MASS_SOURCE_ID, massSource(origin));
  // The approved Mass Ride hazards (massStyle.js hazardLayers): empty until MapView is given them.
  if (!map.getSource(HAZARD_SOURCE_ID)) map.addSource(HAZARD_SOURCE_ID, { type: "geojson", data: EMPTY_HAZARDS });
  const firstSymbol = firstBaseLabel(map.getStyle().layers);
  // Just over the base map's last layer (its top label), under whatever the app added already (a route up first).
  // Not counting the street names, which a ride lifts over the route (lib/rideLabelOrder.ts): over them the trail
  // names would go home over the route after the ride.
  const styleLayers = map.getStyle().layers;
  const lastBase = styleLayers.map((layer) => (ROAD_LABEL_LAYER_IDS.includes(layer.id) ? undefined : layer.source)).lastIndexOf(BASEMAP_SOURCE_ID);
  const overBaseLabels = lastBase === -1 ? firstSymbol : styleLayers[lastBase + 1]?.id;
  setFadeRideTime(when);
  // The trail areas' badges (stressStyle.js MTB_AREA): empty until lib/mtbAreas.ts syncMtbAreas fills it.
  if (!map.getSource(MTB_AREA_SOURCE_ID)) map.addSource(MTB_AREA_SOURCE_ID, { type: "geojson", data: { type: "FeatureCollection", features: [] } });
  // The mountain-bike trail signs' images, before their layer (stressStyle.js MTB_SIGN).
  if (map.hasImage && map.addImage) addMtbSignImages(map as SignImageMap);
  for (const layer of stressOverlayLayers(STRESS_SOURCE_ID, when) as Array<{ id: string; layout?: object }>) {
    // The Mass Ride layers (massStyle.js) are on only in that mode, and the stress map's only out of it.
    const shown = overlayLayerShown(layer.id, visible);
    // The trails' names over the base map's labels, which give way to them (stressStyle.js TRAIL_LABEL, 2026-11-04),
    // and under the app's own layers.
    // The trail areas' badges too, so a town's name gives way to a badge, not the badge to it (stressStyle.js MTB_AREA).
    const before = layer.id === TRAIL_LABEL_LAYER_ID || layer.id === MTB_AREA_LAYER_ID ? overBaseLabels : firstSymbol;
    map.addLayer({ ...layer, layout: { ...layer.layout, visibility: shown ? "visible" : "none" } }, before);
  }
  setBasemapPathLabels(map, massRideOn());
  return true;
}

/**
 * The map becomes (or stops being) the Mass Ride's (OWNER-DECISIONS 325, 417, 417a, 418): every
 * stress-map layer is hidden and the capacity layers show, the base map names no path, and the
 * grey mask outside the District shows (lib/dcBoundary.ts); or the reverse. In place.
 * `visible` is the overlay's switch (the mask follows the ride type alone, `area`: it says where
 * Mass Ride planning works whether or not the colours are on, and whether or not the tiles carry
 * a capacity yet). `on` is the capacity map itself, switched on only once the tiles carry one
 * (App's `massMap`): on an older table a Mass Ride keeps the stress layers its legend describes
 * (accessibility review S2). Before the map has its layers there is nothing to set: the overlay
 * and the mask are added in the mode then.
 */
export function setMassMode(map: OverlayMap | null, on: boolean, when: When, visible: boolean, area: boolean = on): void {
  setMassRide(on);
  if (!map) return;
  setStressWhen(map, when);
  setStressVisibility(map, visible);
  setBasemapPathLabels(map, on);
  // The grey outside DC follows the ride type, not the tiles: on a table built before the capacity
  // column a Mass Ride keeps the stress layers (`on` false) and still says, and shows, DC only.
  setDcMaskVisibility(map, area);
}

/**
 * Draw the overlay for the ride time `when`: a road closed to cars then draws
 * as an off-road path, and one the zoomed-out tiles carry only for other ride
 * times is not drawn (stressStyle.js, stressFilters). The tiles are the same
 * whatever the ride time; only the style's filters change.
 */
export function setStressWhen(map: OverlayMap, when: When): void {
  // The keys' fade reads it too (a road closed to cars then is a path); its listeners set the opacities again.
  setFadeRideTime(when);
  const filters = stressFilters(when);
  for (const [id, filter] of Object.entries(filters)) {
    if (map.getLayer(id)) map.setFilter(id, filter);
  }
  for (const layer of stressRoadLayers(when)) {
    const rail = /facility|far/.test(layer.id);
    if (!map.getLayer(layer.id) || !(rail || layer.layout?.["line-sort-key"])) continue;
    // The dark map's rail color where it has one, so a switch between light and dark repaints it.
    if (rail) map.setPaintProperty(layer.id, "line-color", layer.paint["line-color"]);
    // The drawing priority reads the ride time too: a road closed to cars draws as a path. So does a path's slimmer edge (stressStyle.js, casingPaint).
    if (layer.layout?.["line-sort-key"]) map.setLayoutProperty(layer.id, "line-sort-key", layer.layout["line-sort-key"]);
    map.setPaintProperty(layer.id, "line-width", layer.paint["line-width"]);
  }
}

/**
 * The "Show bike lanes on high-stress roads" switch was flipped (OWNER-DECISIONS
 * 275): once the map has loaded, its filters are set again in place for the ride
 * time it shows (setStressWhen reads the switch), from the same tiles. Before the
 * load there is nothing to set: the overlay is added with the switch as it is
 * then. MapView calls this from its subscription (the mutation review's F02).
 */
export function onLaneSwitch(map: OverlayMap | null, loaded: boolean, when: When): void {
  if (!map || !loaded) return;
  setStressWhen(map, when);
}

/**
 * A row of a map key was faded or shown again (stressStyle.js mapLevelFilter, FADED_OPACITY), or the Mountain Bike
 * level changed (which trails the routable layers draw, and so fade): each fadeable overlay layer's opacity is set
 * again in place. Paint only: the filters, and the route's own layers, are left as they are. Before the load there is
 * nothing to set: the overlay is added faded as the keys are then (addStressOverlay).
 *
 * The one place the three fades meet for a key change: the key's own (in overlayOpacities), times the fade under the
 * route showing (`routeFade`, routeOverlayFade) and the ride's busy fade (rideFocusFade), as setOverlayFade composes
 * them for a route or ride change. So a key row tapped with a route showing, or Show all at a ride's start, keeps both.
 */
export function setStressFade(map: OverlayMap | null, loaded: boolean, routeFade: number = 1): void {
  if (!map || !loaded) return;
  for (const [id, name, value] of overlayOpacities() as Array<[string, string, unknown]>) {
    if (!map.getLayer(id)) continue;
    // setOverlayFade's layers: the lines and the trail signs, but for those kept at full strength under a route.
    const under = (name === "line-opacity" || isMtbIcon(id)) && !keptUnderRoute(id) ? routeFade * rideFocusFade(id) : 1;
    map.setPaintProperty(id, name, under === 1 ? value : fadedOpacity(value, under));
  }
}

type RoadLayer = { id: string; paint: Record<string, unknown>; layout?: Record<string, unknown>; minzoom?: number; maxzoom?: number };
/** The stress map's roads and trails as they draw now, each level's lines and rails (stressStyle.js, stressOverlayLayers). */
const stressRoadLayers = (when: When, tiers = currentTiers()) => (stressOverlayLayers(STRESS_SOURCE_ID, when, tiers) as RoadLayer[]).filter((layer) => /^(stress|facility)-/.test(layer.id));

/**
 * Paint the overlay in the palette and strength in use: each tier's line and
 * casing, in colour and width, and the facility rails, which sit outside the
 * casing. All in place, so a rider's flip of the accessibility switch shows at
 * once, without a reload and without the tiles being fetched again. A layer
 * the map does not have (the overlay unavailable) is skipped.
 */
export function setStressPalette(
  map: OverlayMap,
  when: When = DEFAULT_WHEN,
  tiers: ReturnType<typeof currentTiers> = currentTiers(),
): void {
  // The Mass Ride layers' casings are a pixel wider with the accessibility switch (massStyle.js).
  const mass = massLayers(STRESS_SOURCE_ID, STRESS_TILE_LAYER, accessibilityOn()).filter((l: { type: string }) => l.type === "line");
  for (const layer of [...stressRoadLayers(when, tiers), ...mass] as RoadLayer[]) {
    if (!map.getLayer(layer.id)) continue;
    // The accessibility switch has no zoomed-out look: its own zooms (stressStyle.js, FAR_MAX_ZOOM).
    if (!layer.id.startsWith("mass-")) map.setLayerZoomRange?.(layer.id, layer.minzoom ?? 0, layer.maxzoom ?? 24);
    map.setPaintProperty(layer.id, "line-color", layer.paint["line-color"]);
    map.setPaintProperty(layer.id, "line-width", layer.paint["line-width"]);
    // A casing is a ring around a faint line (stressStyle.js, FAINT), so its gap follows the line's width.
    if ("line-gap-width" in layer.paint) map.setPaintProperty(layer.id, "line-gap-width", layer.paint["line-gap-width"]);
    // The surface-unknown edge's dashes are in its own width, which the switch changes (stressStyle.js, unknownSurfaceLayers).
    if (layer.id === "stress-unknown-casing") map.setPaintProperty(layer.id, "line-dasharray", layer.paint["line-dasharray"]);
    // A half step's pattern: its own colours over its level's pattern, or the dash and its outline (the dash's
    // pattern in its own width, which the switch changes), as the palette has it (stressStyle.js, halfStep).
    if (layer.id.startsWith("stress-half-") && "line-dasharray" in layer.paint) map.setPaintProperty(layer.id, "line-dasharray", layer.paint["line-dasharray"]);
  }
  // The unrated mountain-bike trails' line (452a): wider and darker with the accessibility switch, and its white edge wider.
  if (map.getLayer(MTB_TRAIL_LAYER_ID)) {
    const paint = mtbTrailPaint();
    map.setPaintProperty(MTB_TRAIL_LAYER_ID, "line-color", paint["line-color"]);
    map.setPaintProperty(MTB_TRAIL_LAYER_ID, "line-width", paint["line-width"]);
  }
  if (map.getLayer(MTB_TRAIL_CASING_LAYER_ID)) map.setPaintProperty(MTB_TRAIL_CASING_LAYER_ID, "line-width", mtbTrailHaloPaint()["line-width"]);
  // The trail signs (v0.45.0): the switch's set, larger and with the darker ring (lib/mtbSigns.ts adds both).
  if (map.getLayer(MTB_SIGN_LAYER_ID)) map.setLayoutProperty(MTB_SIGN_LAYER_ID, "icon-image", mtbSignImage());
  // The trail areas' badges: larger, with darker words (their images follow, lib/mtbAreas.ts syncMtbAreas).
  if (map.getLayer(MTB_AREA_LAYER_ID)) {
    for (const [name, value] of Object.entries(mtbAreaLayout())) if (name !== "icon-image" && name !== "text-field") map.setLayoutProperty(MTB_AREA_LAYER_ID, name, value);
    for (const [name, value] of Object.entries(mtbAreaTextPaint())) map.setPaintProperty(MTB_AREA_LAYER_ID, name, value);
  }
  // Each level's line and white edge (456): wider with the accessibility switch; the colours stay.
  for (const { level } of MTB_LEVELS) {
    const paint = mtbLevelPaint(level);
    if (map.getLayer(mtbLevelLayerId(level))) map.setPaintProperty(mtbLevelLayerId(level), "line-width", paint.line["line-width"]);
    if (map.getLayer(mtbLevelCasingLayerId(level))) map.setPaintProperty(mtbLevelCasingLayerId(level), "line-width", paint.casing["line-width"]);
  }
  // The Mountain Bike ride type's zoomed-out line (2026-10-28): wider with the accessibility switch.
  if (map.getLayer(MTB_OVERVIEW_LAYER_ID)) {
    for (const [name, value] of Object.entries(mtbOverviewPaint())) map.setPaintProperty(MTB_OVERVIEW_LAYER_ID, name, value);
  }
  // The trail names (2026-10-10): an unblazed name's grey darkens with the accessibility switch, as a street name's.
  if (map.getLayer(MTB_LABEL_LAYER_ID)) {
    map.setPaintProperty(MTB_LABEL_LAYER_ID, "text-color", mtbLabelColor());
  }
  // The street names: darker, on a wider halo, with the accessibility switch (stressStyle.js, ROAD_LABEL).
  for (const id of ROAD_LABEL_LAYER_IDS) {
    if (!map.getLayer(id)) continue;
    for (const [name, value] of Object.entries(roadLabelPaint())) map.setPaintProperty(id, name, value);
  }
  // The neighbourhood and town names likewise (stressStyle.js, PLACE_LABEL).
  for (const id of PLACE_LABEL_LAYER_IDS) {
    if (!map.getLayer(id)) continue;
    for (const [name, value] of Object.entries(placeLabelPaint(id))) map.setPaintProperty(id, name, value);
  }
  // The trail names likewise (stressStyle.js, TRAIL_LABEL).
  if (map.getLayer(TRAIL_LABEL_LAYER_ID)) {
    for (const [name, value] of Object.entries(trailLabelPaint())) map.setPaintProperty(TRAIL_LABEL_LAYER_ID, name, value);
  }
  // The route's own street names likewise (lib/routeNames.ts).
  if (map.getLayer(ROUTE_NAME_LAYER_ID)) {
    for (const [name, value] of Object.entries(routeNamePaint())) map.setPaintProperty(ROUTE_NAME_LAYER_ID, name, value);
  }
}

/** The parts of a MapLibre map the route's coloured sections use. */
export interface RouteSectionsMap {
  getSource(id: string): unknown;
  getLayer?(id: string): unknown;
  setPaintProperty(id: string, name: string, value: unknown): void;
  setLayoutProperty?(id: string, name: string, value: unknown): void;
}

/** The map source the route's stress sections are drawn from (MapView adds it). */
export const ROUTE_STRESS_SOURCE_ID = "route-stress";

export const ROUTE_UNPAVED_LAYER_ID = "route-unpaved";

/** The route-section classes drawn dashed, which cannot share the solid layer (a dash array is not data-driven): a Mass Ride's. */
export function dashedRouteKeys(): RouteClassKey[] {
  return routeClasses()
    .filter((c) => c.dash)
    .map((c) => c.key);
}

/** The solid section layer's filter: every section but the dashed ones (drawn by routeDashLayers). */
export function solidRouteFilter(): unknown {
  return ["!", ["in", ["get", "key"], ["literal", dashedRouteKeys()]]];
}

/**
 * The dashed route sections of a Mass Ride (OWNER-DECISIONS 327: the under-60 and 60-to-120 bands
 * are dashed, short and long, the cue that is not colour; and Avoid's dash-dot): one layer a class,
 * over the solid layer, the section's halo showing in the gaps as the overlay's casing does.
 */
export function routeDashLayers(sourceId: string = ROUTE_STRESS_SOURCE_ID) {
  return routeClasses()
    .filter((c) => c.dash)
    .map((c) => ({
      id: `route-dash-${c.key}`,
      type: "line" as const,
      source: sourceId,
      filter: ["==", ["get", "key"], c.key],
      layout: { "line-join": "round" as const },
      paint: { "line-color": c.color, "line-width": closeIn(c.width), "line-dasharray": [...(c.dash as readonly number[])], "line-opacity": 0 },
    }));
}

/**
 * The dotted mark over the route's unpaved sections (OWNER-DECISIONS 302), as the
 * overlay draws one over an unpaved road: the map's own dash, in the section's halo
 * (its unpaved casing), which stands 3:1 or more from the brown under it.
 */
export function routeUnpavedLayer(sourceId: string = ROUTE_STRESS_SOURCE_ID) {
  return {
    id: ROUTE_UNPAVED_LAYER_ID,
    type: "line" as const,
    source: sourceId,
    filter: ["==", ["get", "unpaved"], true],
    layout: { "line-join": "round" as const },
    paint: { "line-color": ["get", "halo"], "line-width": closeIn(["get", "markWidth"]), "line-dasharray": [...UNPAVED_DASH] },
  };
}

/**
 * A half step's dash over the route's section in the colour-blind-friendly palette (HALF_DASHED: the owner,
 * 2026-10-31, "keep dashes with the same rules"), as the map draws one: the next level's colour from the
 * feature's `halfDash`, HALF_STEP_DASH over 1.5 to 3.5 and Avoid's dash-dot over 4.5, at the section's own
 * width. A layer a pattern, as a dash array is not data-driven. In the other palettes a half step has a colour of
 * its own and no feature carries a dash.
 */
export function routeHalfLayers(sourceId: string = ROUTE_STRESS_SOURCE_ID) {
  const top = ROUTE_SECTION_WIDTHS["4h"];
  return [
    // 2.5's, as on the map (stressStyle.js HALF_OUTLINES), and 4.5's under its dash-dot.
    { id: "route-half-outline", keys: ["2h"], dash: scaledDash(HALF_STEP_DASH, ROUTE_SECTION_WIDTHS["2h"], ROUTE_SECTION_WIDTHS["2h"] + 2) as number[], colour: "halfOutline", extra: 2 },
    { id: "route-half", keys: ["1h", "2h", "3h"], dash: HALF_STEP_DASH, colour: "halfDash", extra: 0 },
    // 4.5's dash is too close to its line (458b): its outline under it, a pixel each side, the dash scaled to it.
    { id: "route-half-top-outline", keys: ["4h"], dash: scaledDash(HALF_STEP_TOP_DASH, top, top + 2) as number[], colour: "halfOutline", extra: 2 },
    { id: "route-half-top", keys: ["4h"], dash: HALF_STEP_TOP_DASH, colour: "halfDash", extra: 0 },
  ].map(({ id, keys, dash, colour, extra }) => ({
    id,
    type: "line" as const,
    source: sourceId,
    filter: ["all", ["==", ["get", "half"], true], ["in", ["get", "key"], ["literal", keys]]],
    layout: { "line-join": "round" as const },
    paint: { "line-color": ["get", colour], "line-width": closeIn(["+", ["get", "width"], extra]), "line-dasharray": [...(dash as number[])], "line-opacity": 0 },
  }));
}

export const ROUTE_AVOID_LAYER_ID = "route-avoid";

/**
 * The white dash-dot down the middle of the route's paved Avoid sections (OWNER-DECISIONS 397 asks
 * that the magenta is not the only cue): drawn as the unpaved mark is, at the mark's width, from the
 * feature's own `mark` colour. An unpaved Avoid carries the unpaved dots instead (routeColours.ts).
 */
export function routeAvoidLayer(sourceId: string = ROUTE_STRESS_SOURCE_ID) {
  return {
    id: ROUTE_AVOID_LAYER_ID,
    type: "line" as const,
    source: sourceId,
    filter: ["==", ["get", "avoid"], true],
    layout: { "line-join": "round" as const },
    paint: { "line-color": ["get", "mark"], "line-width": closeIn(["get", "markWidth"]), "line-dasharray": [...ROUTE_AVOID_MARK_DASH] },
  };
}

/** The map source the route's lane marks are drawn from (MapView adds it with routeLaneLayers). */
export const ROUTE_LANES_SOURCE_ID = "route-lanes";

/**
 * The route's lane marks (routeColours.ts, routeLaneMarks): a protected lane's posts and a painted
 * lane's dots either side of the section, in the white band, as two rails a `line-gap-width` apart.
 * One layer a facility, as a dash array is not data-driven; painted under protected, as on the map.
 * Over the band, under the sections' rings and halos.
 */
export function routeLaneLayers(sourceId: string = ROUTE_LANES_SOURCE_ID) {
  return (["lane", "protected"] as RouteLaneFacility[]).map((facility) => ({
    id: `route-lanes-${facility}`,
    type: "line" as const,
    source: sourceId,
    filter: ["==", ["get", "facility"], facility],
    layout: { "line-join": "round" as const, "line-cap": "butt" as const },
    paint: {
      "line-color": ["get", "color"],
      "line-width": closeIn(["get", "width"]),
      "line-gap-width": closeIn(["get", "gap"]),
      "line-dasharray": [...ROUTE_LANE_DASH[facility]],
      "line-opacity": 0,
    },
  }));
}

/**
 * The route's coloured sections, and a transit trip's later rides' after them (lib/transit.ts,
 * `transitRideSections`), so every ride of the trip is drawn alike; null where there are none. The walk to a trip's
 * first train is dotted with its other walks instead (walkToTransit; MapView's syncTransit).
 */
export function routeAndRideSections(route: (Pick<RouteResponse, "geometry" | "stress_spans"> & Partial<Pick<RouteResponse, "transit">>) | null): RouteSection[] | null {
  if (!route || walkToTransit(route)) return null;
  const own = routeSections(route.geometry.coordinates as [number, number][], route.stress_spans) ?? [];
  const all = [...own, ...transitRideSections(route.transit)];
  return all.length > 0 ? all : null;
}

/**
 * The route source's lines: the route, and each later ride of a transit trip drawn in the route's
 * colours, so the casing and band go under those rides too. The pointer's hit test is made
 * against the route's own geometry, never this source, so the rides cannot be grabbed.
 */
export function routeLineData(route: (Pick<RouteResponse, "geometry"> & Partial<Pick<RouteResponse, "transit">>) | null) {
  if (!route || walkToTransit(route)) return { type: "FeatureCollection" as const, features: [] };
  const rides = transitRideLines(route.transit);
  if (rides.length === 0) return { type: "Feature" as const, properties: {}, geometry: route.geometry };
  return {
    type: "FeatureCollection" as const,
    features: [route.geometry, ...rides.map((coordinates) => ({ type: "LineString" as const, coordinates }))].map((geometry) => ({
      type: "Feature" as const,
      properties: {},
      geometry,
    })),
  };
}

/**
 * Draw the route's sections in the palette in use: cut the route at its
 * stress spans, put them in the sections source, and set the route layers'
 * opacities and casing. The colours travel in the features, so a change of
 * palette has to put the sections in again, which is why this is not part of
 * placing the route.
 */
export function setRouteSections(
  map: RouteSectionsMap,
  route: (Pick<RouteResponse, "geometry" | "stress_spans"> & Partial<Pick<RouteResponse, "transit">>) | null,
  stale: boolean,
  /** The casing's colour where the route is not the rider's own among several to choose from (lib/routeChoice.ts). */
  casing?: string,
  /** In a ride with stops, the leg ridden now (lib/legFocus.ts): drawn at full strength, the rest faded. */
  legFocus: LegFocus | null = null,
): void {
  const sections = routeAndRideSections(route);
  // A transit trip's later rides are not legs of this line: no focus on such a route.
  const focus = route && !transitOf(route) ? legFocus : null;
  const line = (route?.geometry.coordinates ?? []) as LonLat[];
  (map.getSource(ROUTE_STRESS_SOURCE_ID) as { setData(data: object): void } | undefined)?.setData(focusFeatures(sectionFeatures(sections), line, focus));
  const paint = routePaint(sections !== null, stale, casing);
  const faded = (base: number) => focusedOpacity(base, focus);
  map.setPaintProperty("route-line", "line-opacity", faded(paint.lineOpacity));
  map.setPaintProperty("route-stress", "line-opacity", faded(paint.sectionOpacity));
  map.setPaintProperty("route-halo", "line-opacity", faded(paint.haloOpacity));
  map.setPaintProperty("route-ring", "line-opacity", faded(paint.haloOpacity));
  map.setPaintProperty("route-casing", "line-color", paint.casingColor);
  map.setPaintProperty("route-casing", "line-opacity", faded(ROUTE_CASING_OPACITY));
  map.setPaintProperty(ROUTE_UNPAVED_LAYER_ID, "line-opacity", faded(paint.sectionOpacity));
  map.setPaintProperty(ROUTE_AVOID_LAYER_ID, "line-opacity", faded(paint.sectionOpacity));
  for (const layer of routeHalfLayers()) map.setPaintProperty(layer.id, "line-opacity", faded(paint.sectionOpacity));
  for (const layer of routeDashLayers()) map.setPaintProperty(layer.id, "line-opacity", faded(paint.sectionOpacity));
  // The trails' colour and signs over the sections, and the blaze in the white band.
  paintRouteTrails(map, faded(paint.sectionOpacity));
  // The protected and painted lanes the route rides, marked in its white band (the owner, 2026-11-01), following the
  // "Show bike lanes on high-stress roads" switch as the map's rails do. Only on a route drawn in sections.
  const marks = sections && route ? routeLaneMarks(route.geometry.coordinates as LonLat[], route.stress_spans, highStressLanesOn()) : [];
  (map.getSource(ROUTE_LANES_SOURCE_ID) as { setData(data: object): void } | undefined)?.setData(focusFeatures(laneMarkFeatures(marks), line, focus));
  for (const layer of routeLaneLayers()) if (!map.getLayer || map.getLayer(layer.id)) map.setPaintProperty(layer.id, "line-opacity", faded(paint.sectionOpacity));
  // A route in sections is a corridor (routeColours.ts, routeCorridorPaint); under any route the map's colours fade (overlayFade).
  const corridor = routeCorridorPaint(sections !== null, stale);
  map.setPaintProperty("route-casing", "line-width", closeIn(corridor.casingWidth));
  map.setPaintProperty(ROUTE_BAND_LAYER_ID, "line-opacity", faded(corridor.bandOpacity));
  // The leg drawn over the rest where the route meets itself; the layers' own order with no focus.
  if (map.setLayoutProperty) {
    for (const id of ["route-casing", ROUTE_BAND_LAYER_ID, "route-ring", "route-halo", "route-stress", "route-line"]) if (!map.getLayer || map.getLayer(id)) map.setLayoutProperty(id, "line-sort-key", focusSortKey(focus));
  }
  setOverlayFade(map, routeOverlayFade(route));
}

/** The route casing's own opacity (MapView's route-casing layer). */
export const ROUTE_CASING_OPACITY = 0.9;

/**
 * The map's fade under `route` (routeColours.ts, overlayFade): a Mass Ride's only when its sections
 * are drawn by capacity, the same test the corridor uses, so the two never disagree. None with the
 * High contrast switch on; the switch calls setRouteSections again, so a flip takes effect at once.
 */
export function routeOverlayFade(route: Pick<RouteResponse, "geometry" | "stress_spans"> | null | undefined): number {
  // The High contrast switch keeps the map at full strength: the overlay's 3:1 edges (stressContrast.test.ts)
  // are measured at its own opacities, and a faded edge falls under them (review of PR #100).
  if (!route || accessibilityOn()) return overlayFade(false, false);
  const sections = routeSections(route.geometry.coordinates as [number, number][], route.stress_spans);
  return overlayFade(true, sections !== null && usesCapacity(route.stress_spans));
}

/**
 * Whether a layer of the overlay stays at full strength under a route: a Mass Ride's hazard rails
 * are warnings on roads the route may ride, and the trail names are words, not colours. Avoid
 * roads fade with the rest (Stephen, 2026-10-12: "The avoid roads don't need to be that prominent
 * as we're not going to ride them."); the route's own Avoid sections keep their magenta.
 */
export function keptUnderRoute(id: string): boolean {
  return id.startsWith("mass-hazard") || id === MTB_LABEL_LAYER_ID;
}

/**
 * A layer's own opacity times `fade`. A zoom step or interpolation keeps its stops, each output
 * scaled (MapLibre allows ["zoom"] only at the top of an expression); anything else is wrapped.
 */
export function fadedOpacity(base: unknown, fade: number): unknown {
  if (fade === 1) return base ?? 1;
  if (base === undefined) return fade;
  if (typeof base === "number") return base * fade;
  const expr = base as unknown[];
  const scale = (v: unknown) => (typeof v === "number" ? v * fade : ["*", fade, v]);
  if (Array.isArray(expr) && expr[0] === "step") {
    // ["step", input, out0, stop1, out1, ...]: outputs at 2, 4, 6, ...
    return expr.map((v, i) => (i >= 2 && i % 2 === 0 ? scale(v) : v));
  }
  if (Array.isArray(expr) && (expr[0] === "interpolate" || expr[0] === "interpolate-hcl" || expr[0] === "interpolate-lab")) {
    // ["interpolate", type, input, stop1, out1, ...]: outputs at 4, 6, ...
    return expr.map((v, i) => (i >= 4 && i % 2 === 0 ? scale(v) : v));
  }
  return scale(base);
}

/** The mountain-bike layers that draw an icon (the trail signs and the trail areas' badges), which fade as the lines do. */
const isMtbIcon = (id: string) => id === MTB_SIGN_LAYER_ID || id === MTB_AREA_LAYER_ID;

/**
 * Fade the overlay's road colours by `fade` under a route, or put them back (1): every line layer
 * but those `keptUnderRoute`, and the mountain-bike trail signs with their lines, each from its own opacity. A layer
 * the map does not have yet is skipped; the overlay sets it again when it is added (MapView, addStress).
 */
export function setOverlayFade(map: Pick<RouteSectionsMap, "getLayer" | "setPaintProperty">, fade: number): void {
  for (const layer of stressOverlayLayers(STRESS_SOURCE_ID) as Array<{ id: string; type: string; paint?: Record<string, unknown> }>) {
    const sign = isMtbIcon(layer.id);
    if ((layer.type !== "line" && !sign) || keptUnderRoute(layer.id) || !map.getLayer?.(layer.id)) continue;
    // A trail area's badge fades its words with it.
    for (const name of sign ? (layer.id === MTB_AREA_LAYER_ID ? ["icon-opacity", "text-opacity"] : ["icon-opacity"]) : ["line-opacity"]) {
      map.setPaintProperty(layer.id, name, fadedOpacity(layer.paint?.[name], fade * rideFocusFade(layer.id)));
    }
  }
}

/**
 * In a ride the map is for the route and finding the way (the owner, 2026-10-21: "A similar pass should
 * happen when in a ride. Prioritize the path and wayfinding."): the busy roads (LTS 3, LTS 4, Avoid) and their rails fade by RIDE_BUSY_FADE on
 * top of the route's own fade, so the calm ways a rider might turn onto stand out. Street and station
 * names, the route, closures and hazards are untouched. The busy roads keep full strength with the High contrast switch, whose
 * edges are measured at it (routeOverlayFade).
 */
export const RIDE_BUSY_FADE = 0.5;
let rideFocus = false;

/** The extra fade a layer takes in a ride (1 outside one). */
export function rideFocusFade(id: string, riding: boolean = rideFocus): number {
  if (!riding) return 1;
  if (accessibilityOn() || id.startsWith("mtb-")) return 1;
  const tier = Number(id.match(/-(\d)$/)?.[1] ?? 0);
  return id.endsWith("-busy") || tier >= BUSY_MIN_TIER ? RIDE_BUSY_FADE : 1;
}

/** A ride started or ended: the overlay's fade under `route` set again with the ride's focus, or without. */
export function setRideFocus(
  map: Pick<RouteSectionsMap, "getLayer" | "setPaintProperty">,
  riding: boolean,
  route: Pick<RouteResponse, "geometry" | "stress_spans"> | null | undefined,
): void {
  rideFocus = riding;
  setOverlayFade(map, routeOverlayFade(route));
}

/** Show or hide every overlay layer that is on the map. */
export function setStressVisibility(map: OverlayMap, visible: boolean): void {
  for (const { id } of stressOverlayLayers(STRESS_SOURCE_ID)) {
    // Every layer follows the mode as well as the switch (overlayLayerShown).
    if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", overlayLayerShown(id, visible) ? "visible" : "none");
  }
}

/**
 * The markers effect's dependencies: the points, the counter App bumps to
 * put a dragged marker back without changing the points (a drag outside the
 * area), and the loop toggle, which renames them (OWNER-DECISIONS 374).
 * Without the counter a put-back marker stays where it was dropped. `federal`
 * is a Mass Ride's per-point federal-land warnings (lib/federalStops.ts, item
 * 239), which change a marker's name and badge; passed as an array, it is
 * compared by its words, so a new array saying the same keeps the markers.
 */
export function markerDeps<P>(
  points: readonly P[],
  markerReset: number,
  loop?: boolean,
  federal?: ReadonlyArray<string | null>,
): readonly unknown[] {
  return [points, markerReset, loop === true, (federal ?? []).map((w) => w ?? "").join("\n")];
}

/** What is under the pointer, as MapView finds it. */
export interface PointerState {
  /** A via's Remove or a rail station's card is open. */
  popupOpen: boolean;
  /** A station's symbol (or one of its elevators) is under the pointer, within the tap slop. */
  onStation: boolean;
  /** The route line is within the hit tolerance, clear of the markers. */
  onLine: boolean;
}

export type MapClickAction = "close-popup" | "ignore" | "station" | "line" | "point";

/**
 * What a click (or tap) on the map does. Nothing a click does while a popup
 * is open edits the route: a via's Remove or a station's card that is open is
 * closed, and on a station that station's card opens in its place; clicking
 * away is how a rider dismisses a popup, and it must not also add a point.
 * The click a browser still sends at the end of a drag of the line is
 * ignored. Otherwise a click on a station opens its card, even where the
 * route runs over it - owner, 2026-09-28: "Tap = station, drag = line" (a
 * press there that becomes a drag is the line's; pointerTarget). Then a click
 * on the line puts a via in that leg, and anywhere else it is a new point.
 * With `lineTapIsPoint` (Go, where a press is the destination: the owner, 2026-10-12, "the location you press
 * is the end"; stops belong in Plan), a click on the line is the map's like anywhere else; a drag of the line
 * is unchanged (pointerTarget).
 */
export function mapClickAction(state: PointerState & { afterDrag: boolean; lineTapIsPoint?: boolean }): MapClickAction {
  if (state.popupOpen) return state.onStation ? "station" : "close-popup";
  if (state.afterDrag) return "ignore";
  if (state.onStation) return "station";
  return state.onLine && !state.lineTapIsPoint ? "line" : "point";
}

export interface PointerAnswer {
  /** What a hover shows: a station's hover card, the line's handle, or nothing. */
  hover: "station" | "line" | "map";
  /**
   * Whether a press is (provisionally) the line's: if it becomes a drag it
   * drags the line; released as a click, it is mapClickAction's.
   */
  grab: boolean;
}

/**
 * What the pointer is on, for a hover and a press. A press near the line is
 * the line's wherever it is, a station included (owner, 2026-09-28: "A quick
 * click/tap opens the station card; pressing and dragging grabs the route
 * line. Both work everywhere."), but not while a popup is open, since a click
 * then only closes it. A hover over a station shows the station's card - with
 * a hint that the line can be dragged there too, where it can - and the
 * line's handle shows only off the stations, so the two never answer one
 * pointer together.
 */
export function pointerTarget(state: PointerState): PointerAnswer {
  const grab = state.onLine && !state.popupOpen;
  return { hover: state.onStation ? "station" : grab ? "line" : "map", grab };
}

/** What lies under a pointer, as MapView's finders report it. */
export interface Under<S, L> {
  station: S | null;
  line: L | null;
}

function stateOf(under: Under<unknown, unknown>, popupOpen: boolean): PointerState {
  return { popupOpen, onStation: under.station !== null, onLine: under.line !== null };
}

/**
 * A map card open in `map` (MapLibre's container): any MapLibre popup but a hover card. The closure, junction, dock,
 * scenic and trail-mile cards close themselves on a map click, after the main click has run; a click that only
 * closed one also chose another route or moved a point (Stephen 2026-10-25: "when map popups do close, they can open
 * the last route, even if not the intended route").
 */
export const OPEN_CARD_SELECTOR = ".maplibregl-popup:not(.rail-hover)";

/** Whether a popup is open: a via's Remove (null when none), a station's card, or any card in `map`. */
export function popupsOpen(viaPopup: unknown, cards: { cardOpen(): boolean } | null, map: { querySelector(selector: string): unknown } | null = null): boolean {
  return viaPopup !== null || (cards?.cardOpen() ?? false) || (map?.querySelector(OPEN_CARD_SELECTOR) ?? null) !== null;
}

/** The line a press at `under` picks up (provisionally), or null: the press is the map's. */
export function pressGrab<L>(under: Under<unknown, L>, popupOpen: boolean): L | null {
  return pointerTarget(stateOf(under, popupOpen)).grab ? under.line : null;
}

/**
 * A map layer whose features open a card on a press (water and restrooms, climbs, federal land, and any card
 * added later): its card is open, and whether a press at a screen point is on one of its shown features. Each
 * card's own click handler opens and closes it; this is only what the main click needs to know of them.
 */
export interface FeatureCards {
  open(): boolean;
  hits(point: { x: number; y: number }): boolean;
}

/**
 * Whether a press is a feature card's rather than the map's: on a shown feature of one of `cards` ("card": it
 * opens that card), else while one of them is open ("close": the press only closes it), else null (the map's).
 * Read in Go before the main click, where a press on the map sets the destination (lib/appMode.ts goTapSetsEnd):
 * a press for a card, or to dismiss one, must not also replace the destination. Cards not yet on the map are null.
 */
/** The map a trail press is read from (MapLibre's own, or a test's stand-in). */
export interface TrailPressMap {
  getLayer(id: string): unknown;
  queryRenderedFeatures(box: [[number, number], [number, number]], options: { layers: string[] }): ReadonlyArray<unknown>;
  project(lngLat: [number, number]): { x: number; y: number };
  unproject(point: [number, number]): { lng: number; lat: number };
}

interface PressedFeature {
  id?: string | number;
  properties?: { mtb?: unknown } | null;
  geometry?: { type?: string; coordinates?: unknown } | null;
}

/** A drawn line's parts, in [lon, lat]: a LineString's one, a MultiLineString's each; nothing else. */
function lineParts(feature: PressedFeature): number[][][] {
  const geometry = feature.geometry;
  if (geometry?.type === "LineString") return [geometry.coordinates as number[][]];
  if (geometry?.type === "MultiLineString") return geometry.coordinates as number[][][];
  return [];
}

/** The point on `feature`'s drawn line nearest `point`, in screen pixels, and how far it is; null with no line. */
function nearestOn(map: TrailPressMap, feature: PressedFeature, point: { x: number; y: number }): { x: number; y: number; d: number } | null {
  let best: { x: number; y: number; d: number } | null = null;
  for (const part of lineParts(feature)) {
    const screen = part.map(([lon, lat]) => map.project([lon, lat]));
    for (let i = 0; i < screen.length; i += 1) {
      const a = screen[i];
      const b = screen[i + 1] ?? a;
      const dx = b.x - a.x;
      const dy = b.y - a.y;
      const span = dx * dx + dy * dy;
      const t = span === 0 ? 0 : Math.max(0, Math.min(1, ((point.x - a.x) * dx + (point.y - a.y) * dy) / span));
      const x = a.x + dx * t;
      const y = a.y + dy * t;
      const d = Math.hypot(point.x - x, point.y - y);
      if (best === null || d < best.d) best = { x, y, d };
    }
  }
  return best;
}

/**
 * The point on the mountain-bike trail a press at `point` is on, or null (the owner, 2026-10-19: "The information
 * should be available when clicked on" and "Basically make them clickable."). Only drawn lines within `slop` pixels
 * count, among `layers` (the stress overlay's): the trail layer's own lines, and in the Mountain Bike ride type the
 * routable lines, which draw the trails up to the rider's level. A press nearer a road's line than any trail's is
 * the road's (a point, as before). The point is the nearest on the trail's line itself, so the panel describes that
 * trail however coarse a finger's press was.
 */
export function mtbTrailPressed(map: TrailPressMap, point: { x: number; y: number }, slop: number, layers: readonly string[]): LonLat | null {
  return mtbTrailAt(map, point, slop, layers)?.point ?? null;
}

/** As mtbTrailPressed, with the trail's tile properties (its `mtb_name` and `mtb_level`) for the hover card. */
export function mtbTrailAt(
  map: TrailPressMap,
  point: { x: number; y: number },
  slop: number,
  layers: readonly string[],
): { point: LonLat; properties: Record<string, unknown>; way: string } | null {
  // Not the trail areas' badges, which stand for a park, not a trail (zoomToMtbArea).
  const drawn = layers.filter((id) => id !== MTB_AREA_LAYER_ID && map.getLayer(id));
  if (drawn.length === 0) return null;
  const box: [[number, number], [number, number]] = [
    [point.x - slop, point.y - slop],
    [point.x + slop, point.y + slop],
  ];
  let trail: { x: number; y: number; d: number; properties: Record<string, unknown>; way: string } | null = null;
  let road = Infinity;
  for (const feature of map.queryRenderedFeatures(box, { layers: drawn }) as PressedFeature[]) {
    const near = nearestOn(map, feature, point);
    if (near === null) continue;
    if (feature.properties?.mtb === true) {
      if (trail === null || near.d < trail.d) trail = { ...near, properties: feature.properties, way: wayOf(feature) };
    } else road = Math.min(road, near.d);
  }
  if (trail === null || road < trail.d) return null;
  const { lng, lat } = map.unproject([trail.x, trail.y]);
  return { point: [lng, lat], properties: trail.properties, way: trail.way };
}

/** A trail area's badge as a press finds it: its point on a trail and its area's [west, south, east, north]. */
export interface MtbAreaHit {
  at: LonLat;
  bounds: [number, number, number, number];
}

/**
 * The trail area's badge under `point`, by where it draws (lib/mtbAreas.ts mtbAreaBox: the badge, its bar at its
 * width and its words beside it, larger with the accessibility switch), within `slop` of the press; the nearest when two are close.
 * Null with none.
 */
export function mtbAreaAt(
  map: Pick<TrailPressMap, "getLayer" | "queryRenderedFeatures" | "project">,
  point: { x: number; y: number },
  slop: number,
  strong: boolean = accessibilityOn(),
): MtbAreaHit | null {
  if (!map.getLayer(MTB_AREA_LAYER_ID)) return null;
  const box: [[number, number], [number, number]] = [
    [point.x - slop, point.y - slop],
    [point.x + slop, point.y + slop],
  ];
  let best: (MtbAreaHit & { d: number }) | null = null;
  for (const feature of map.queryRenderedFeatures(box, { layers: [MTB_AREA_LAYER_ID] }) as PressedFeature[]) {
    const p = (feature.properties ?? {}) as Record<string, unknown>;
    const at = feature.geometry?.type === "Point" ? (feature.geometry.coordinates as LonLat) : null;
    if (!at || typeof p.label !== "string") continue;
    const screen = map.project(at);
    const b = mtbAreaBox(p.label, strong, typeof p.bar === "number" ? p.bar : undefined);
    const dx = point.x - screen.x;
    const dy = point.y - screen.y;
    // How far the press is outside the badge's box, in pixels across or down (0 on it).
    const off = Math.max(b.left - dx, dx - b.right, b.top - dy, dy - b.bottom, 0);
    if (off > slop) continue;
    const d = off * 1000 + Math.hypot(dx, dy);
    if (!best || d < best.d) best = { at, bounds: [Number(p.w), Number(p.s), Number(p.e), Number(p.n)], d };
  }
  return best ? { at: best.at, bounds: best.bounds } : null;
}

/** The parts of a MapLibre map a badge's tap uses: MapLibre's fit of a box to the screen. */
export interface AreaCameraMap {
  cameraForBounds?(bounds: [[number, number], [number, number]], options: { padding: number; maxZoom: number }): { center?: unknown; zoom?: number } | undefined;
}

/**
 * Where a tap on a trail area's badge takes the map: its whole area on the screen, at most MTB_AREA.maxZoom; but at
 * least MTB_AREA.zoom, where the trails and their signs draw, about the badge's point for an area too big to fit there.
 */
export function mtbAreaCamera(map: AreaCameraMap, area: MtbAreaHit): { center: [number, number]; zoom: number } {
  const [w, s, e, n] = area.bounds;
  const fit = [w, s, e, n].every(Number.isFinite) ? map.cameraForBounds?.([[w, s], [e, n]], { padding: 48, maxZoom: MTB_AREA.maxZoom }) : undefined;
  if (!fit?.center || typeof fit.zoom !== "number" || !(fit.zoom >= MTB_AREA.zoom)) return { center: area.at, zoom: MTB_AREA.zoom };
  const c = fit.center as { lng: number; lat: number } | [number, number];
  return { center: Array.isArray(c) ? [c[0], c[1]] : [c.lng, c.lat], zoom: Math.min(fit.zoom, MTB_AREA.maxZoom) };
}

/**
 * A press on a trail area's badge (stressStyle.js MTB_AREA, z7-11, mtbAreaAt): the map moves to fit the area
 * (mtbAreaCamera). Returns whether it did (the press is then the badge's alone). Without `move`, only whether a badge
 * is under the press (the pointer's hand).
 */
export function zoomToMtbArea(
  map: Pick<TrailPressMap, "getLayer" | "queryRenderedFeatures" | "project"> & AreaCameraMap,
  point: { x: number; y: number },
  slop: number,
  move?: (to: { center: [number, number]; zoom: number }) => void,
): boolean {
  const area = mtbAreaAt(map, point, slop);
  if (!area) return false;
  move?.(mtbAreaCamera(map, area));
  return true;
}

/**
 * Whether a press, or the pointer, is free for a trail area's badge, as for a trail's line: not on a station, the
 * planned route's line (but in Go, where a press on it plans nothing; the pointer's hand leaves it out always, as a
 * trail's), a stop's or water's card feature, or one of Go's other routes to choose; no card open; not the click that
 * ends a drag; and the badge not faded under a route (`routeFade` below 1, routeOverlayFade), where a press is the
 * route's to edit.
 */
export function mtbAreaPressFree(press: {
  station: boolean;
  line: boolean;
  goPress: boolean;
  popupOpen: boolean;
  afterDrag: boolean;
  featureCard: boolean;
  choiceLine: boolean;
  routeFade: number;
}): boolean {
  return !press.station && !(press.line && !press.goPress) && !press.popupOpen && !press.afterDrag && !press.featureCard && !press.choiceLine && press.routeFade >= 1;
}

/** The drawn way: its feature id, else its first point (the tiles may carry no id). */
function wayOf(feature: PressedFeature): string {
  if (feature.id !== undefined) return String(feature.id);
  const first = lineParts(feature)[0]?.[0];
  return first ? `${first[0].toFixed(6)},${first[1].toFixed(6)}` : "";
}

export function featureCardPress(cards: ReadonlyArray<FeatureCards | null>, point: { x: number; y: number }): "card" | "close" | null {
  const shown = cards.filter((card): card is FeatureCards => card !== null);
  if (shown.some((card) => card.hits(point))) return "card";
  return shown.some((card) => card.open()) ? "close" : null;
}

export interface ClickEffects<S, L> {
  closePopups(): void;
  openCard(station: S): void;
  lineDrop(line: L): void;
  addPoint(): void;
}

/** Carry out a click at `under` (mapClickAction); returns what it was. */
export function runClick<S, L>(
  under: Under<S, L>,
  now: { popupOpen: boolean; afterDrag: boolean; lineTapIsPoint?: boolean },
  effects: ClickEffects<S, L>,
): MapClickAction {
  const action = mapClickAction({ ...stateOf(under, now.popupOpen), afterDrag: now.afterDrag, lineTapIsPoint: now.lineTapIsPoint });
  if (action === "close-popup" || action === "station") effects.closePopups();
  if (action === "station" && under.station !== null) effects.openCard(under.station);
  else if (action === "line" && under.line !== null) effects.lineDrop(under.line);
  else if (action === "point") effects.addPoint();
  return action;
}

export interface HoverEffects<S> {
  /** Draw the line's handle at a spot, or take it away (a map render). */
  drawHandle(at: readonly [number, number] | null): void;
  /** A station's hover card (with the line hint), or none. */
  stationHover(station: S | null, lineHint: boolean): void;
  setCursor(cursor: string): void;
}

/**
 * Carry out a hover at `under`. The handle is drawn, and the cursor written,
 * only when they change: a pointer nowhere near the line, frame after frame,
 * is no reason to render. `card`: a mountain-bike trail or a climb a click there would open
 * is under the pointer, which takes the pointing hand too (the owner, 2026-10-20: "Have the
 * ability to mouseover and click on the trail."; "Add the hover to climbs too").
 */
export function runHover<S, L extends { at: readonly [number, number] }>(
  under: Under<S, L>,
  popupOpen: boolean,
  shown: { handle: readonly [number, number] | null; cursor: string },
  effects: HoverEffects<S>,
  card = false,
): void {
  const target = pointerTarget(stateOf(under, popupOpen));
  const at = target.hover === "line" && under.line !== null ? under.line.at : null;
  if (hoverChanged(shown.handle, at)) effects.drawHandle(at);
  // The hover is the station's exactly when there is one under the pointer.
  effects.stationHover(under.station, target.hover === "station" && target.grab);
  const cursor = target.hover === "map" && !card ? "" : "pointer";
  if (shown.cursor !== cursor) effects.setCursor(cursor);
}

/**
 * Where the focus goes back to when a popup that took it closes: where it was
 * before, if that can still take it, or else the fallback (the map).
 */
export function focusBackTarget<E>(back: E | null, usable: (element: E) => boolean, fallback: E | null): E | null {
  return back !== null && usable(back) ? back : fallback;
}

/**
 * Whether the hover handle has to be drawn again: it appeared, went, or
 * moved. A pointer wandering away from the line gives "none" frame after
 * frame, and drawing "none" again is a map render for nothing.
 */
export function hoverChanged(before: readonly [number, number] | null, after: readonly [number, number] | null): boolean {
  if (before === null || after === null) return before !== after;
  return before[0] !== after[0] || before[1] !== after[1];
}

/** GET /api/coverage: the area the API routes in, as a GeoJSON polygon feature. */
export interface Coverage {
  type: "Feature";
  // One area is a Polygon; a map of more areas (core.api.coverage_geometry) is a MultiPolygon.
  geometry: { type: "Polygon"; coordinates: number[][][] } | { type: "MultiPolygon"; coordinates: number[][][][] };
  properties: Record<string, unknown>;
}

/** Each area's outer ring. */
export function coverageRings(coverage: Coverage): number[][][] {
  return coverage.geometry.type === "Polygon"
    ? [coverage.geometry.coordinates[0]]
    : coverage.geometry.coordinates.map((polygon) => polygon[0]);
}

/** Each area's box, (west, south, east, north), from its ring. */
export function coverageBoxes(coverage: Coverage): Array<[number, number, number, number]> {
  return coverageRings(coverage).map((ring) => {
    const lons = ring.map((p) => p[0]);
    const lats = ring.map((p) => p[1]);
    return [Math.min(...lons), Math.min(...lats), Math.max(...lons), Math.max(...lats)];
  });
}

export const COVERAGE_SOURCE_ID = "coverage";

// The world as Web Mercator draws it: the mask's outer ring.
const WORLD: number[][] = [
  [-180, -85.0511],
  [180, -85.0511],
  [180, 85.0511],
  [-180, 85.0511],
  [-180, -85.0511],
];

const lines = (coordinates: number[][][]) =>
  coordinates.map((line) => ({ type: "Feature" as const, properties: { part: "edge" }, geometry: { type: "LineString" as const, coordinates: line } }));

/**
 * What greys out the map beyond the covered area (owner request of 2026-09-27): the land outside it, and the area's
 * edge where that runs over land. Open water stays water: `sea`, the world outside the areas, colours it where the
 * base map's tiles end. All by the API's own answer (`routemaker.coverage.land_beyond`); one without it greys out the
 * world but the coverage rings, as before.
 */
export function coverageMask(coverage: Coverage) {
  const rings = coverageRings(coverage);
  // A hole winds the other way from its outer ring (RFC 7946 3.1.6); one hole per area.
  const outside = { type: "Polygon" as const, coordinates: [WORLD, ...rings.map((ring) => [...ring].reverse())] };
  const beyond = landBeyond(coverage);
  return {
    type: "FeatureCollection" as const,
    features: beyond
      ? [
          { type: "Feature" as const, properties: { part: "sea" }, geometry: outside },
          { type: "Feature" as const, properties: { part: "mask" }, geometry: { type: "MultiPolygon" as const, coordinates: beyond.land } },
          ...lines(beyond.edge),
        ]
      : [{ type: "Feature" as const, properties: { part: "mask" }, geometry: outside }, ...lines(rings)],
  };
}

function landBeyond(coverage: Coverage): { land: number[][][][]; edge: number[][][] } | null {
  const beyond = coverage.properties?.beyond as { land?: number[][][][]; edge?: number[][][] } | undefined;
  return Array.isArray(beyond?.land) && Array.isArray(beyond.edge) ? { land: beyond.land, edge: beyond.edge } : null;
}

/** Under the base map's own land, bottom first: the open water, and the land beyond, in its colours (`water`, `earth`), for where its tiles end. */
export const COVERAGE_GROUND = [
  { id: "coverage-sea", part: "sea", like: "water" },
  { id: "coverage-land", part: "mask", like: "earth" },
] as const;

/**
 * The mask's two layers, bottom first, as the light map draws them: a pale
 * grey over the land beyond, which its place names still show through, and a
 * thin solid edge, 3:1 or more on both sides over every ground (Stephen,
 * 2026-12-24, of the quieter edge: "I like all of these"). With the
 * accessibility switch both are as heavy as they were (`strong`).
 * The dark map (lib/mapFlavour.ts; the owner, 2026-11-01: battery audit)
 * darkens instead, with a light edge (lib/darkPaint.ts).
 */
export const coverageMaskLayers = (strong: boolean = accessibilityOn()) => [
  {
    id: "coverage-mask",
    type: "fill",
    source: COVERAGE_SOURCE_ID,
    filter: ["==", ["get", "part"], "mask"],
    paint: (strong ? { "fill-color": "#5b616b", "fill-opacity": 0.42 } : { "fill-color": "#c3c6cb", "fill-opacity": 0.72 }) as Record<string, unknown>,
  },
  {
    id: "coverage-edge",
    type: "line",
    source: COVERAGE_SOURCE_ID,
    filter: ["==", ["get", "part"], "edge"],
    paint: (strong ? { "line-color": "#2f343b", "line-width": 1.5 } : { "line-color": "#656c79", "line-width": 1 }) as Record<string, unknown>,
  },
];

/** The parts of a MapLibre map the mask uses. */
export interface MaskMap {
  getSource(id: string): unknown;
  addSource(id: string, source: object): void;
  getStyle(): { layers: ReadonlyArray<{ id: string; type: string; source?: string; paint?: Record<string, unknown> }> };
  addLayer(layer: object, beforeId?: string): void;
}

/**
 * Add the mask, once, over the base map and under its labels - so a place
 * name beyond the edge is still read - and under the stress overlay, whichever
 * of the two reaches the map first. A layer added this way takes no clicks:
 * the map's own click handler still decides what a click outside does.
 */
export function addCoverageMask(map: MaskMap, coverage: Coverage): boolean {
  if (map.getSource(COVERAGE_SOURCE_ID)) return false;
  map.addSource(COVERAGE_SOURCE_ID, { type: "geojson", data: coverageMask(coverage) });
  const overlay = new Set(stressOverlayLayers(STRESS_SOURCE_ID).map((layer: { id: string }) => layer.id));
  const layers = map.getStyle().layers;
  const label = firstBaseLabel(layers);
  const before = layers.find((layer) => layer.id === label || overlay.has(layer.id))?.id;
  if (landBeyond(coverage)) {
    for (const { id, part, like } of COVERAGE_GROUND) {
      const colour = layers.find((layer) => layer.id === like)?.paint?.["fill-color"];
      if (colour) map.addLayer({ id, type: "fill", source: COVERAGE_SOURCE_ID, filter: ["==", ["get", "part"], part], paint: { "fill-color": colour } }, "earth");
    }
  }
  // Its dark-map paint while the dark map shows (lib/darkPaint.ts; the owner, 2026-11-01: battery audit).
  for (const layer of coverageMaskLayers()) map.addLayer(withDarkPaint({ ...layer }), before);
  return true;
}

/** The coverage the API serves, or null if it does not answer with one. */
export async function fetchCoverage(origin: string, get: typeof fetch = fetch): Promise<Coverage | null> {
  try {
    const response = await get(`${origin}/api/coverage`);
    if (!response.ok) return null;
    const body = (await response.json()) as Coverage;
    const type = body?.geometry?.type;
    if (type !== "Polygon" && type !== "MultiPolygon") return null;
    const rings = coverageRings(body);
    if (rings.length === 0 || rings.some((ring) => !Array.isArray(ring) || ring.length < 4)) return null;
    return body;
  } catch {
    return null;
  }
}

/** The parts of a MapLibre map the facility check uses. */
export interface FacilityMap {
  getSource(id: string): unknown;
  querySourceFeatures(
    id: string,
    options: { sourceLayer: string; filter: ["has", string] },
  ): Array<{ properties?: Record<string, unknown> | null }>;
  on(event: "idle", listener: () => void): unknown;
  off(event: "idle", listener: () => void): unknown;
}

/**
 * The bike-facility kinds the stress tiles on screen carry, among the ones the
 * legend knows. Until the routing lane's column exists the tiles carry only
 * "path", derived from the trail network (core/stress_tiles.py), so the legend
 * lists only the kinds the map has actually drawn.
 */
export function facilitiesOnMap(map: FacilityMap): Set<string> {
  const kinds = new Set<string>();
  if (!map.getSource(STRESS_SOURCE_ID)) return kinds;
  const known = new Set(FACILITIES.map((f: { facility: string }) => f.facility));
  for (const feature of map.querySourceFeatures(STRESS_SOURCE_ID, {
    sourceLayer: STRESS_TILE_LAYER,
    filter: ["has", "facility"],
  })) {
    const kind = feature.properties?.facility;
    if (typeof kind === "string" && known.has(kind)) kinds.add(kind);
  }
  return kinds;
}

/**
 * Report each time the map settles having drawn a facility kind it had not
 * drawn before, with every kind seen so far; stop once it has seen them all.
 */
export function watchForFacilities(map: FacilityMap, seen: (kinds: ReadonlySet<string>) => void): void {
  const all = new Set<string>();
  const check = () => {
    const before = all.size;
    for (const kind of facilitiesOnMap(map)) all.add(kind);
    if (all.size === before) return;
    seen(new Set(all));
    if (all.size === FACILITIES.length) map.off("idle", check);
  };
  map.on("idle", check);
}

/**
 * Whether the tiles on screen carry the Mass Ride capacity (`rpm`): the Mass Ride tiles
 * (core/mass_tiles.py), which only Mass Ride mode loads, or the stress tiles (core/stress_tiles.py),
 * which every other mode does. A table promoted before the capacity column has none: the legend
 * and panel say so by this.
 */
export function capacityOnMap(map: FacilityMap): boolean {
  return [MASS_SOURCE_ID, STRESS_SOURCE_ID].some(
    (id) => !!map.getSource(id) && map.querySourceFeatures(id, { sourceLayer: STRESS_TILE_LAYER, filter: ["has", "rpm"] }).length > 0,
  );
}

/** Report once the map has drawn a feature with a capacity (remembered: it is a property of the table, not the view). */
export function watchForCapacity(map: FacilityMap, seen: () => void): void {
  const check = () => {
    if (!capacityOnMap(map)) return;
    map.off("idle", check);
    seen();
  };
  map.on("idle", check);
}

/** The parts of a MapLibre map the zoom watch uses. */
export interface ZoomMap {
  getZoom(): number;
  on(event: "zoomend", listener: (event?: { originalEvent?: unknown }) => void): unknown;
}

/**
 * Report the zoom now and after every change, for the legend's zoom notes, and whether the rider
 * made the change: MapLibre's zoom buttons, keyboard, wheel and touch handlers give `zoomend` the
 * input event as `originalEvent`, and the app's own moves (the first fit to a route, a place search's
 * fly-to) have none. A sentence about the zoom is said only for the rider's (accessibility review S4).
 */
export function watchZoom(map: ZoomMap, zoom: (z: number, byRider: boolean) => void): void {
  zoom(map.getZoom(), false);
  map.on("zoomend", (event) => zoom(map.getZoom(), event?.originalEvent != null));
}

/** The parts of a MapLibre map the crosshair watch uses. */
export interface CentreMap {
  getCenter(): { lng: number; lat: number };
  project(lngLat: [number, number]): { x: number; y: number };
  on(event: "move" | "resize", listener: () => void): unknown;
  off(event: "move" | "resize", listener: () => void): unknown;
}

/**
 * Report where the map's centre is drawn, in pixels from the map's top left, now and on every move,
 * until the returned function is called. Map tools' crosshair sits there (review UI-2): a padded move
 * (a junction from the list, the chart's scrub) leaves MapLibre's padding set, so `getCenter()`, which
 * Map tools' actions use, is no longer the middle of the map.
 */
export function watchCentre(map: CentreMap, at: (pixel: { x: number; y: number }) => void): () => void {
  const report = () => {
    const { lng, lat } = map.getCenter();
    const { x, y } = map.project([lng, lat]);
    at({ x, y });
  };
  report();
  map.on("move", report);
  map.on("resize", report);
  return () => {
    map.off("move", report);
    map.off("resize", report);
  };
}

/**
 * An easeTo to one spot, centred in the part of the map `frame` leaves clear: by offset, since easeTo leaves its padding on
 * the map, and the next fitBounds adds its own to it (the route then no longer fits, and the map does not move).
 */
export function centredIn(frame: { top: number; right: number; bottom: number; left: number }) {
  return {
    padding: { top: 0, bottom: 0, left: 0, right: 0 },
    offset: [(frame.left - frame.right) / 2, (frame.top - frame.bottom) / 2] as [number, number],
  };
}
