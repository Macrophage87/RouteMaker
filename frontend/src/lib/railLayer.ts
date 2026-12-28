/**
 * The rail stations' layers, as functions of a small map interface so a test
 * can run them against a stand-in (the real map needs WebGL), like mapGlue.ts.
 *
 * Order, bottom to top: the base map and its labels, the stress overlay
 * (which goes under the base map's first label layer), then these - ordinary
 * entrances, stations, elevators - then the route, then the markers (DOM, so
 * always on top). They go in directly under the route's casing, so they sit
 * over everything the base map and the overlay draw and under the ride; the
 * names then move up (MapView, stationNamesTarget), over the route and every
 * pin, under only the hazard marks, the ride dots and Review's layers.
 */
import {
  ALERT_BADGE_ICON,
  ELEVATOR_OUT_ICON,
  allIconLines,
  closedIconId,
  iconId,
  iconShape,
  lineStyle,
  railFeatures,
  visibleLines,
  type RailVisibility,
  type Station,
  type StationBadges,
} from "./railStations.ts";
import { PLACE_LABEL_LAYER_IDS, ROAD_LABEL, darkMapOn } from "../stressStyle.js";
import { CLOSED_RING, CLOSED_RING_DARK_MAP, OUTLINE, OUTLINE_DARK_MAP, alertBadgeIcon, closedStationIcon, elevatorIcon, elevatorOutIcon, stationIcon, type Raster } from "./stationIcons.ts";

export const RAIL_SOURCE_ID = "rail";
export const RAIL_LAYERS = {
  entrances: "rail-entrances",
  stations: "rail-stations",
  names: "rail-station-names",
  elevators: "rail-elevators",
  badges: "rail-badges",
} as const;
/** The transit layer's other systems' stops (lib/transitStops.ts), tapped as a station is. */
export const STOP_LAYERS = ["transit-rail-stops", "transit-bus-stops", "transit-stop-names", "transit-commuter-stops", "transit-street-stops"] as const;
export const ELEVATOR_ICON = "rail-elevator";
/** The route's lowest layer (MapView); the stations go directly under it. */
export const ROUTE_BOTTOM_LAYER = "route-casing";
/** A face the base map's glyphs include (scripts/fetch_basemap.sh), drawn in Atkinson Hyperlegible Next SemiBold (lib/mapGlyphs.ts). */
export const LABEL_FONT = "Noto Sans Medium";

/** Street level: where an elevator is worth drawing, and a plain entrance later still. */
export const ELEVATOR_MIN_ZOOM = 15;
export const ENTRANCE_MIN_ZOOM = 16;
/** Names from city zoom, not only street level (the owner, 2026-10-20: "probably show at most zooms too"), but not
 *  at region zooms where they run together ("Cap the zoom at the point when they stop running together"): at 12 the
 *  outer stations all have their names and downtown's sit clear of each other; where they still crowd, the busiest
 *  station's name stays (the names' sort key) and every name is there by about 13.5. */
export const NAME_MIN_ZOOM = 12;
/** From zoom 10, as the other systems' rail stops (lib/transitStops.ts): 8 until 2026-12-24, when the dots hid the trails
 *  zoomed out (Stephen, of the audit's later dots: "I like all of these"). The map opens at 11.2, with them. */
export const STATION_MIN_ZOOM = 10;
/** A station's name larger than the street names (ROAD_LABEL: 15 px, 20 px in a ride): the stations are often the
 *  wayfinders (the owner, 2026-10-20: "The metro names are now much smaller than the roadways, but are often the key
 *  wayfinders"; "More than street name size."). */
export const STATION_NAME_SIZE = ROAD_LABEL.size + 3;
export const RIDE_STATION_NAME_SIZE = ROAD_LABEL.rideSize + 4;
/** What stays over the station names: the route's hazard marks (a safety cue, which a name would also knock out of
 *  placement), the live ride dots and alerts, and Review mode's own layers. */
export const OVER_STATION_NAMES = ["route-hazard-", "ride-dots-", "ride-alerts-", "review-"] as const;

/**
 * Where the names layer belongs in `order` (the map's layers, bottom first): on top of everything but
 * OVER_STATION_NAMES ("Text should be on top in most cases", the owner, 2026-10-20). `null` when it is already
 * there; otherwise the moveLayer target, the layer to go under (`undefined` = the very top).
 */
export function stationNamesTarget(order: readonly string[]): { before: string | undefined } | null {
  const over = (id: string) => OVER_STATION_NAMES.some((prefix) => id.startsWith(prefix));
  const rest = order.filter((id) => id !== RAIL_LAYERS.names);
  const first = rest.findIndex(over);
  const at = first === -1 ? rest.length : first;
  const want = [...rest.slice(0, at), RAIL_LAYERS.names, ...rest.slice(at)];
  if (want.every((id, i) => order[i] === id)) return null;
  return { before: rest[at] };
}

/** WMATA's badges from where a station's name would nearly show: further out they would crowd the lines. */
export const BADGE_MIN_ZOOM = 12;

const byKind = (kind: string) => ["==", ["get", "kind"], kind];

/**
 * From zoom 14 a street's, park's or town's name keeps clear of a station's icon: under one, "D St SE" read "St SE"
 * (the short names, 2026-12-24). Further out a name may cross it, so none is lost to the crowd of dots.
 */
export const DOT_IGNORES_NAMES = ["step", ["zoom"], true, 14, false];

/** The layers, bottom first. */
export function railLayers(sourceId = RAIL_SOURCE_ID) {
  return [
    {
      id: RAIL_LAYERS.entrances,
      type: "circle",
      source: sourceId,
      minzoom: ENTRANCE_MIN_ZOOM,
      filter: byKind("entrance"),
      paint: {
        "circle-radius": 3.5,
        "circle-color": "#6b7280",
        "circle-opacity": 0.7,
        "circle-stroke-color": "#ffffff",
        "circle-stroke-width": 1,
        "circle-stroke-opacity": 0.7,
      },
    },
    {
      id: RAIL_LAYERS.stations,
      type: "symbol",
      source: sourceId,
      minzoom: STATION_MIN_ZOOM,
      filter: byKind("station"),
      layout: {
        "icon-image": ["get", "icon"],
        "icon-size": ["interpolate", ["linear"], ["zoom"], 8, 0.5, 11, 0.7, 14, 1, 17, 1.3],
        "icon-allow-overlap": true,
        "icon-ignore-placement": DOT_IGNORES_NAMES,
        // Interchanges over the single-line stations beside them.
        "symbol-sort-key": ["get", "sort"],
      },
    },
    {
      // The names in a layer of their own, so the busiest station keeps its name where two crowd: one layer's sort
      // key both draws (higher on top: interchanges over single-line icons) and places (lower first), so the icons'
      // key could not also put the interchanges' names first.
      id: RAIL_LAYERS.names,
      type: "symbol",
      source: sourceId,
      minzoom: NAME_MIN_ZOOM,
      filter: byKind("station"),
      layout: {
        // Most lines first; a closed station (sort 0) last.
        "symbol-sort-key": ["-", 0, ["get", "sort"]],
        "text-field": ["get", "name"],
        "text-font": [LABEL_FONT],
        "text-size": STATION_NAME_SIZE,
        "text-anchor": "top",
        // In ems, so it grows with the text: clear of the icon at the street names' sizes.
        "text-offset": [0, 1],
        "text-max-width": 8,
      },
      paint: stationNamePaint(),
    },
    {
      id: RAIL_LAYERS.elevators,
      type: "symbol",
      source: sourceId,
      minzoom: ELEVATOR_MIN_ZOOM,
      filter: byKind("elevator"),
      layout: {
        "icon-image": ELEVATOR_ICON,
        "icon-size": ["interpolate", ["linear"], ["zoom"], ELEVATOR_MIN_ZOOM, 0.9, 18, 1.25],
        "icon-allow-overlap": true,
        "icon-ignore-placement": true,
      },
    },
    {
      // A WMATA alert names the station (amber "!"), or an elevator there is out (crossed-out lift):
      // beside the station's icon, its card says which in words (lib/stationTimes.ts).
      id: RAIL_LAYERS.badges,
      type: "symbol",
      source: sourceId,
      minzoom: BADGE_MIN_ZOOM,
      filter: byKind("badge"),
      layout: {
        "icon-image": ["get", "icon"],
        "icon-offset": ["get", "offset"],
        "icon-allow-overlap": true,
        "icon-ignore-placement": true,
      },
    },
  ];
}

/** The parts of a MapLibre map these use. */
export interface RailMap {
  getSource(id: string): unknown;
  addSource(id: string, source: { type: "geojson"; data: unknown }): void;
  addLayer(layer: object, beforeId?: string): void;
  getLayer(id: string): unknown;
  hasImage(id: string): boolean;
  addImage(id: string, image: Omit<Raster, "pixelRatio">, options: { pixelRatio: number }): void;
  getFilter?(id: string): unknown;
  setFilter?(id: string, filter: unknown): void;
}

/**
 * ONE NAME PER STATION. The base map's points of interest (@protomaps/basemaps `pois`) name OpenStreetMap's
 * stations too, so a station we draw was named twice: ours in the larger face, the base map's under it (the owner,
 * 2026-10-21: "Metros are sometimes written twice"). The base map's station is left out in a square this far each
 * way of a station shown (about 1,000 ft [300 m]; to 1,400 ft [420 m] at the corners); OSM's station node can sit on a
 * platform end, a long platform's half length (about 600 ft) from DC's point. A station further off keeps its base
 * map name (VRE, Amtrak, MARC's other lines, Baltimore's), and so does ours when its toggle is off; one sharing the
 * spot (VRE at L'Enfant Plaza, Amtrak at Union Station) is named by ours.
 */
export const BASEMAP_POIS_LAYER = "pois";
export const BASEMAP_STATION_REACH_M = 300;
/**
 * An airport named by its station: the base map's airport label is left out this far each way of a station shown whose
 * name is an airport's (the owner, 2026-10-23, of National Airport's two labels: "This one is redunant as well, since we
 * have labels for each"). About 2 mi (3.2 km): the base map puts the airport's name near its middle, a mile or more from
 * the station at National (about 0.6 mi [1 km]), Dulles and BWI's rail station.
 */
export const BASEMAP_AIRPORT_REACH_M = 3200;
const AIRPORT_STATION = /\bAirport\b/i;
const M_PER_DEGREE_LAT = 111_320;
/**
 * A town or neighborhood named as its station ("Silver Spring", "Wheaton") was printed beside it (the owner, 2026-12-24):
 * from the station names' own zoom the station's name stands for both, this far each way (about half a mile). Our
 * default: in the DC tiles such a pair is within about 2,000 ft (600 m).
 */
export const PLACE_STATION_REACH_M = 800;
const basemapFilters = new WeakMap<object, Map<string, unknown>>();

/** The squares `reach_m` each way of each point, as a MultiPolygon's coordinates. */
function squaresAround(points: readonly Station["point"][], reachM: number) {
  return points.map(([lon, lat]) => {
    const dLat = reachM / M_PER_DEGREE_LAT;
    const dLon = dLat / Math.cos((lat * Math.PI) / 180);
    return [[[lon - dLon, lat - dLat], [lon + dLon, lat - dLat], [lon + dLon, lat + dLat], [lon - dLon, lat + dLat], [lon - dLon, lat - dLat]]];
  });
}

/** The base map's `pois` filter with the stations shown here left out, and the airports a shown station names. */
export function basemapPoisFilter(base: unknown, stations: readonly Station[], visibility: RailVisibility): unknown {
  const shown = stations.filter((station) => visibleLines(station, visibility).length > 0);
  if (shown.length === 0) return base;
  const left: unknown[] = [["all", ["==", ["get", "kind"], "station"], ["within", { type: "MultiPolygon", coordinates: squaresAround(shown.map((s) => s.point), BASEMAP_STATION_REACH_M) }]]];
  const airports = shown.filter((station) => AIRPORT_STATION.test(station.name)).map((s) => s.point);
  if (airports.length > 0) left.push(["all", ["==", ["get", "kind"], "aerodrome"], ["within", { type: "MultiPolygon", coordinates: squaresAround(airports, BASEMAP_AIRPORT_REACH_M) }]]);
  const ours = left.length === 1 ? left[0] : ["any", ...left];
  return base === undefined || base === null ? ["!", ours] : ["all", base, ["!", ours]];
}

/** A place name layer's filter (an expression: stressStyle.js) with the places a shown station names left out. */
export function placeNameFilter(base: unknown, stations: readonly Station[], visibility: RailVisibility): unknown {
  const shown = stations.filter((station) => visibleLines(station, visibility).length > 0);
  if (shown.length === 0) return base;
  return [
    "all",
    base,
    [
      "any",
      ["<", ["zoom"], NAME_MIN_ZOOM],
      ["!", ["in", ["get", "name"], ["literal", shown.map((s) => s.name)]]],
      ["!", ["within", { type: "MultiPolygon", coordinates: squaresAround(shown.map((s) => s.point), PLACE_STATION_REACH_M) }]],
    ],
  ];
}

function hideBasemapStationNames(map: RailMap, stations: readonly Station[], visibility: RailVisibility): void {
  if (!map.setFilter || !map.getFilter) return;
  const own = basemapFilters.get(map) ?? new Map<string, unknown>();
  basemapFilters.set(map, own);
  for (const id of [BASEMAP_POIS_LAYER, ...PLACE_LABEL_LAYER_IDS]) {
    if (!map.getLayer(id)) continue;
    if (!own.has(id)) own.set(id, map.getFilter(id));
    map.setFilter(id, (id === BASEMAP_POIS_LAYER ? basemapPoisFilter : placeNameFilter)(own.get(id), stations, visibility));
  }
}

/** Every image the layers can ask for: one per combination of lines, and the elevator. */
export function railImages(stations: readonly Station[], pennColour: string, pixelRatio: number, dark = darkMapOn()) {
  const images: Array<{ id: string; raster: Raster }> = stationImages(stations, pennColour, pixelRatio, dark);
  images.push({ id: ELEVATOR_ICON, raster: elevatorIcon(pixelRatio) });
  images.push({ id: ALERT_BADGE_ICON, raster: alertBadgeIcon(pixelRatio) });
  images.push({ id: ELEVATOR_OUT_ICON, raster: elevatorOutIcon(pixelRatio) });
  return images;
}

/**
 * The station icons alone, open and closed, their ring light on the dark map (stationIcons.ts OUTLINE_DARK_MAP and
 * CLOSED_RING_DARK_MAP; the owner, 2026-11-01: battery audit).
 */
function stationImages(stations: readonly Station[], pennColour: string, pixelRatio: number, dark: boolean) {
  const closed = (["circle", "square"] as const).map((shape) => ({
    id: closedIconId(shape),
    raster: closedStationIcon(shape, pixelRatio, undefined, dark ? CLOSED_RING_DARK_MAP : CLOSED_RING),
  }));
  const open = allIconLines(stations).map((lines) => ({
    id: iconId(lines),
    raster: stationIcon(
      lines.map((line) => lineStyle(line, pennColour).color),
      iconShape(lines),
      pixelRatio,
      undefined,
      dark ? OUTLINE_DARK_MAP : OUTLINE,
    ),
  }));
  return [...open, ...closed];
}

/**
 * The station names' colours. On the light map, dark on the street names' white band (a closed station's grey as well
 * as "(closed)", railClosures.ts; #4b5563 is 7.6:1 on white). On the dark map (the owner, 2026-11-01: battery audit),
 * light on the street names' dark halo, so a name is not a white band on an unlit screen; the closed grey still the
 * lighter-contrast of the two, 4.5:1 or more (darkMap.test.ts).
 */
export const STATION_NAME = { color: "#1f2937", closed: "#4b5563", halo: "#ffffff", darkColor: "#e5e7eb", darkClosed: "#9ca3af" } as const;

/** The station names' paint on the light map or the dark. */
export function stationNamePaint(dark: boolean = darkMapOn()): Record<string, unknown> {
  return {
    "text-color": ["case", ["==", ["get", "closed"], true], dark ? STATION_NAME.darkClosed : STATION_NAME.closed, dark ? STATION_NAME.darkColor : STATION_NAME.color],
    "text-halo-color": dark ? ROAD_LABEL.darkHalo : STATION_NAME.halo,
    // The street names' band, so a line under a name does not hide it.
    "text-halo-width": ROAD_LABEL.haloWidth,
  };
}

/** Draw the station icons and names again for the base map's flavour, where they are on the map (lib/mapFlavour.ts). */
export function setRailFlavour(
  map: Pick<RailMap, "hasImage" | "getLayer"> & {
    updateImage(id: string, image: Omit<Raster, "pixelRatio">): void;
    setPaintProperty(id: string, name: string, value: unknown): void;
  },
  stations: readonly Station[],
  pennColour: string,
  pixelRatio: number,
  dark: boolean,
): void {
  if (map.getLayer(RAIL_LAYERS.names)) {
    for (const [name, value] of Object.entries(stationNamePaint(dark))) map.setPaintProperty(RAIL_LAYERS.names, name, value);
  }
  for (const { id, raster } of stationImages(stations, pennColour, pixelRatio, dark)) {
    if (!map.hasImage(id)) continue;
    const { width, height, data } = raster;
    map.updateImage(id, { width, height, data });
  }
}

/**
 * Add the stations, once: their icons, their source for the toggles as they
 * are, and their layers directly under the route. Returns whether they were
 * added.
 */
export function addRailStations(
  map: RailMap,
  stations: readonly Station[],
  visibility: RailVisibility,
  pennColour: string,
  pixelRatio: number,
  isClosed?: (station: Station) => boolean,
  badges?: (station: Station) => StationBadges | null,
): boolean {
  if (map.getSource(RAIL_SOURCE_ID)) return false;
  for (const { id, raster } of railImages(stations, pennColour, pixelRatio)) {
    if (map.hasImage(id)) continue;
    const { width, height, data } = raster;
    map.addImage(id, { width, height, data }, { pixelRatio: raster.pixelRatio });
  }
  map.addSource(RAIL_SOURCE_ID, { type: "geojson", data: railFeatures(stations, visibility, isClosed, badges) });
  const before = map.getLayer(ROUTE_BOTTOM_LAYER) ? ROUTE_BOTTOM_LAYER : undefined;
  for (const layer of railLayers()) map.addLayer(layer, before);
  hideBasemapStationNames(map, stations, visibility);
  return true;
}

/** Show the stations the toggles ask for, the day's closed ones struck through and WMATA's badges beside. */
export function setRailVisibility(
  map: RailMap,
  stations: readonly Station[],
  visibility: RailVisibility,
  isClosed?: (station: Station) => boolean,
  badges?: (station: Station) => StationBadges | null,
): void {
  const source = map.getSource(RAIL_SOURCE_ID) as { setData?: (data: unknown) => void } | undefined;
  source?.setData?.(railFeatures(stations, visibility, isClosed, badges));
  hideBasemapStationNames(map, stations, visibility);
}

/** The rail feature under a click, if any: a station, or one of its elevators. */
export interface RailHit {
  id: string;
  /** Set when an elevator was tapped: that elevator is the point to use. */
  elevator?: [number, number];
}

export function railHitFrom(
  features: ReadonlyArray<{
    properties?: Record<string, unknown> | null;
    geometry?: { type: string; coordinates?: unknown };
    layer?: { id: string };
  }>,
): RailHit | null {
  // An icon before any name: the names draw over the icons, and a large name can cover the station beside its own.
  const iconsFirst = [...features].sort((a, b) => Number(a.layer?.id === RAIL_LAYERS.names) - Number(b.layer?.id === RAIL_LAYERS.names));
  for (const feature of iconsFirst) {
    const props = feature.properties ?? {};
    if (typeof props.id !== "string") continue;
    if (props.kind === "elevator" && feature.geometry?.type === "Point") {
      const [lon, lat] = feature.geometry.coordinates as number[];
      return { id: props.id, elevator: [lon, lat] };
    }
    if (props.kind === "station" || props.kind === "badge") return { id: props.id };
  }
  return null;
}

/**
 * The station a tap at `point` is on, from the stations' own points: the
 * nearest shown one within `reach` pixels of it, projected by `project`. What
 * stationAt falls back to when the rendered-feature query misses.
 */
export function stationNear(
  stations: readonly Station[],
  visibility: RailVisibility,
  project: (point: [number, number]) => { x: number; y: number },
  point: { x: number; y: number },
  reach: number,
): RailHit | null {
  let best: { id: string; d: number } | null = null;
  for (const station of stations) {
    if (visibleLines(station, visibility).length === 0) continue;
    const at = project(station.point);
    const d = Math.hypot(at.x - point.x, at.y - point.y);
    if (d <= reach && (best === null || d < best.d)) best = { id: station.id, d };
  }
  return best && { id: best.id };
}
