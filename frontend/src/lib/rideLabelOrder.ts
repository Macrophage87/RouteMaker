/**
 * EVERY STREET NAMED IN A RIDE. The owner, 2026-10-24: "try to make it so that all streets are labeled in ride mode
 * on the default look". MapLibre places labels from the top layer down, and a label that would overlap one already
 * placed is left out. The base map's street names (stressStyle.js ROAD_LABEL_LAYER_IDS) sit low in the stack: the
 * base map's shops and cafes (`pois`), its neighbourhood and town names (whose 18-20 px padding clears a wide box
 * round each), our water, restroom and repair icons and the route's hazard repeats are all above them, so each one
 * took its spot first and a street name near it went missing, most of all at the ride's 20 px.
 *
 * In a ride the street names, and the major trails' names under them (TRAIL_LABEL), go up to just under the station
 * names (railLayer.ts stationNamesTarget): placed before everything but the station names, the hazard marks, the ride
 * dots and Review's layers, they win their spot and the shops' names and icons give way. Drawn there, a name is also
 * over the route line on its white halo, so the street the rider is on can be read. After the ride they go back where
 * the base map put them, and Plan and the overview keep their own order.
 */
import { climbsUnder } from "./climbs.ts";
import { NAME_MIN_ZOOM, OVER_STATION_NAMES, RAIL_LAYERS, ROUTE_BOTTOM_LAYER, STOP_LAYERS } from "./railLayer.ts";
import { MTB_AREA_LAYER_ID, ROAD_LABEL_LAYER_IDS, TRAIL_LABEL_LAYER_ID } from "../stressStyle.js";
import { ROUTE_NAME_LAYER_ID } from "./routeNames.ts";
import { ROUTE_MILE_BIG_LAYER_ID, ROUTE_MILE_DOT_LAYER_ID, ROUTE_MILE_NUMBER_LAYER_ID } from "./routeMiles.ts";
import { STOP_LABEL_LAYER } from "./stopLabels.ts";
import { MILES_LAYER } from "./trailMiles.ts";

/**
 * The ride's lifted labels, bottom first: the trails' names under the minor streets', under the major roads', under
 * the route's own (lib/routeNames.ts), so the street the route takes is named before any other; the trail mile signs
 * (lib/trailMiles.ts) over the route's names, so a name never hides a sign; the route's mile
 * markers (lib/routeMiles.ts) over them all, so a street name never covers a mile's number; the stops' names
 * (lib/stopLabels.ts; Stephen 2026-12-13: "always show up on the map") on top, placed first.
 */
export const RIDE_LABEL_LAYERS: readonly string[] = [
  TRAIL_LABEL_LAYER_ID,
  ...ROAD_LABEL_LAYER_IDS.slice().reverse(),
  ROUTE_NAME_LAYER_ID,
  MILES_LAYER,
  ROUTE_MILE_DOT_LAYER_ID,
  ROUTE_MILE_BIG_LAYER_ID,
  ROUTE_MILE_NUMBER_LAYER_ID,
  STOP_LABEL_LAYER,
];

/**
 * Where the ride's labels go in `order` (the map's layers, bottom first): together, in RIDE_LABEL_LAYERS' order,
 * directly under the station names (or, without them, under the first layer that stays over them). `null` when they
 * are there already; otherwise the moveLayer target each goes under, bottom first (`undefined` = the very top).
 */
export function rideLabelsTarget(order: readonly string[]): { before: string | undefined } | null {
  const lifted = RIDE_LABEL_LAYERS.filter((id) => order.includes(id));
  if (lifted.length === 0) return null;
  const rest = order.filter((id) => !lifted.includes(id));
  const over = (id: string) => id === RAIL_LAYERS.names || OVER_STATION_NAMES.some((prefix) => id.startsWith(prefix));
  const first = rest.findIndex(over);
  const at = first === -1 ? rest.length : first;
  const want = [...rest.slice(0, at), ...lifted, ...rest.slice(at)];
  if (want.every((id, i) => order[i] === id)) return null;
  return { before: rest[at] };
}

/** Each lifted label's home: the layer it was under before the ride lifted it (`undefined` = the very top). */
export type LabelHomes = Map<string, string | undefined>;

/** The labels' homes in `order`: the next layer up from each (put back top first, a lifted one is home by then). */
export function labelHomes(order: readonly string[]): LabelHomes {
  const homes: LabelHomes = new Map();
  for (const id of RIDE_LABEL_LAYERS) {
    const at = order.indexOf(id);
    if (at === -1) continue;
    homes.set(id, order[at + 1]);
  }
  return homes;
}

/** The parts of a MapLibre map the lift uses. */
export interface LabelOrderMap {
  getLayersOrder(): string[];
  getLayer(id: string): unknown;
  moveLayer(id: string, beforeId?: string): void;
}

/**
 * Lift the labels for a ride, or put them home after one. `homes` takes each label's home before its first lift (from
 * the order the map had then) and is emptied when they are home; a home that is gone (a style reload) leaves the label
 * where it is. Returns whether any label was put home.
 */
export function setRideLabelOrder(map: LabelOrderMap, riding: boolean, homes: LabelHomes): boolean {
  if (riding) {
    const move = rideLabelsTarget(map.getLayersOrder());
    if (!move) return false;
    // A label that comes after the first lift (the overlay's trail names, late) gets its home then.
    for (const [id, home] of labelHomes(map.getLayersOrder())) if (!homes.has(id)) homes.set(id, home);
    for (const id of RIDE_LABEL_LAYERS) if (map.getLayer(id)) map.moveLayer(id, move.before);
    return false;
  }
  if (homes.size === 0) return false;
  // Top first, so each label's home is in place when the one under it goes back.
  for (const id of RIDE_LABEL_LAYERS.slice().reverse()) {
    const home = homes.get(id);
    if (!map.getLayer(id) || !homes.has(id) || (home !== undefined && !map.getLayer(home))) continue;
    map.moveLayer(id, home);
  }
  homes.clear();
  return true;
}

/** The names placed ahead of the water, restroom and repair icons out of a ride, bottom first: a trail area's badge and a station's name (lib/transitStops.ts) still beat a town. */
const RAISED: readonly string[] = ["places_locality", MTB_AREA_LAYER_ID, TRAIL_LABEL_LAYER_ID, STOP_LAYERS[2]];
/** The stations' own icons: over those names from the zoom the stations are named at; further out a town's name is over the small dots. */
const DOTS: readonly string[] = [RAIL_LAYERS.stations, RAIL_LAYERS.elevators, RAIL_LAYERS.badges, STOP_LAYERS[4], STOP_LAYERS[0]];

/**
 * TOWNS AND TRAILS BEFORE ICONS (the owner, 2026-12-24). The water, restroom and repair icons are over the base map's
 * names and so were placed first: at zoom 12 a drinking fountain took "Silver Spring" off the map. Out of a ride the
 * towns' names, then the trails', go directly under the route's own names. With a route up they go under the route
 * instead, so none hides its stress color: still ahead of the repair stands, but not the water icons, which are over
 * the route. A ride keeps its own order (above).
 */
export function raiseNames(map: LabelOrderMap, routeShown: boolean, zoom: number): void {
  const order = map.getLayersOrder();
  const at = order.indexOf(routeShown ? ROUTE_BOTTOM_LAYER : ROUTE_NAME_LAYER_ID);
  const ids = [...RAISED, ...(zoom >= NAME_MIN_ZOOM ? DOTS : [])].filter((id) => order.includes(id));
  // Nothing to move once there, so its styledata cannot loop.
  if (at < 0 || ids.every((id, i) => order[at - ids.length + i] === id)) return;
  for (const id of ids) map.moveLayer(id, order[at]);
}

/** Whether a layer is a street's or a major trail's name. */
export const isNameLayer = (id: string): boolean => id === TRAIL_LABEL_LAYER_ID || ROAD_LABEL_LAYER_IDS.includes(id);

/**
 * Where climbs added now go (lib/climbs.ts), in `order`: under the lowest street or trail name, so a name is never drawn
 * under a climb (the owner, 2026-10-20); under the route while a ride has the names lifted over it, or with no names.
 */
export function climbsTarget(order: readonly string[], homes: LabelHomes): string {
  return (homes.size === 0 && order.find(isNameLayer)) || ROUTE_BOTTOM_LAYER;
}

/**
 * setRideLabelOrder, and once the names are home the climbs added during the ride (under the route) go back under the
 * lowest name, as climbsTarget puts them, and `home` runs (MapView: the closures under the names).
 */
export function applyRideLabelOrder(map: LabelOrderMap, riding: boolean, homes: LabelHomes, home: () => void): void {
  if (!setRideLabelOrder(map, riding, homes)) return;
  climbsUnder(map, map.getLayersOrder().find(isNameLayer) ?? TRAIL_LABEL_LAYER_ID);
  home();
}
