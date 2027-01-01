/**
 * The transit layer's other systems (the owner, 2026-12-18: "Do all the busses too for the transit layer"; rail "if
 * they allow bikes and have reasonable headways"): the installed schedule's stations and bus stops in the map's view
 * (GET /api/transit/stops; core.transit.map_stops), drawn beside Metro and the Penn Line, which the map keeps drawing
 * from its own files. Shown with the Rail stations switch (either system on), no switch of their own; rail from mid
 * zoom, bus stops only close in. A tap opens the station's card (railInteraction.ts), its times the system's.
 *
 * A stop a bike may not board at is drawn too, for walk + transit or a parked bike (the owner, 2026-12-18: "there's
 * options that don't require bikes, like walk plus transit"), faded, its name too (the owner, 2026-12-20: "For the PRT,
 * only high-platform stations are allowed to be boarded. Show the others, but give them a fade"; a bus that takes no
 * bike the same): its card says "No bikes", and a bus agency that states no rule, taken as a bike on the rack, "Bike
 * rule unclear", drawn as a stop that takes one.
 *
 * A station's name is drawn as Metro's: the same size and zooms, without a trailing "Station" (`stopLabel`; the feed's
 * capitals are said as the name is written by the server, core.transit plain_case).
 *
 * Loaded the first time either rail switch is on (MapView), so the first load does not grow. Shapes, not colour alone: a station is a solid
 * diamond (Metro's are round, the Penn Line's square), a bus stop a bus on a rounded tile (the owner, 2026-12-21: "add a
 * bus icon at the bus stops instead of a circle, so it's not confused with intersections"); each dark on the light map
 * and light on the dark one, redrawn when the map's flavour changes (`setStopsFlavour`). A station whose lines the agency's feed
 * gives colours (the owner, 2026-12-20: "Pittsburgh has colored lines on its light rail. Use those colors") is a
 * diamond of its lines' colours, one wedge each as Metro's circles, ringed dark on the light map and light on the dark;
 * one whose lines have none is the same diamond in the one other-rail colour (OTHER_RAIL; the owner, 2026-12-20: "Pick
 * a color for the other rail infrastructure"). No track lines are drawn ("Tracks just make things confusing").
 * A trolley's own stop is a trolley on a tile of its lines' colours (the owner, 2026-12-27: "Give the trolley a different
 * icon"); at a station it shares with a railway, the diamond.
 * A ferry's dock is drawn as rail is, by zoom, as a white boat on a teal tile; two operators' docks at one point are one
 * mark, its card naming both.
 */
import type { LonLat } from "./geo.ts";
import { haversineM } from "./geo.ts";
import { DOT_IGNORES_NAMES, LABEL_FONT, ROUTE_BOTTOM_LAYER, STATION_NAME_SIZE, STOP_LAYERS, stationNamePaint } from "./railLayer.ts";
import { SHARED_STATION_M, visibleLines, type RailVisibility, type Station } from "./railStations.ts";
import { OTHER_RAIL, OUTLINE, OUTLINE_DARK_MAP, rasterise, hexToRgb, nearPath, type Raster, type Rgb } from "./stationIcons.ts";
import { darkMapOn } from "../stressStyle.js";
import { t } from "./i18n.ts";
import { SLOW_MS } from "./plannerOut.ts";
import { serverSaid } from "./serverSaid.ts";

export const STOPS_SOURCE = "transit-stops";
export const [RAIL_STOPS, BUS_STOPS, STOP_NAMES, COMMUTER_STOPS, STREET_STOPS] = STOP_LAYERS;
export const STOP_ICON = "transit-rail-stop";
export const TROLLEY_ICON = "transit-trolley-stop";
export const BUS_ICON = "transit-bus-stop";
export const COMMUTER_BUS_ICON = "transit-commuter-bus-stop";
/** As the server's (core.transit MAP_RAIL_MIN_ZOOM). */
export const RAIL_MIN_ZOOM = 10;
/** The bus signs from here (the owner, 2026-12-24: at 15, the server's MAP_BUS_MIN_ZOOM, they flooded a downtown). */
export const BUS_MIN_ZOOM = 16;
/** The base map's layer the bus signs go under: over the stress lines, under every street, place and trail name. */
export const BUS_UNDER = "roads_oneway";
/** A bus stop's name only at the closest zooms: they crowd before. */
export const BUS_NAME_MIN_ZOOM = 17;
/**
 * A commuter bus stop, icon and name, only fully zoomed in (the map's MAP_MAX_ZOOM; the owner, 2026-12-23: "Only show
 * the commuter bus at full zoom, as they are way less frequent").
 */
export const COMMUTER_MIN_ZOOM = 18;
/**
 * A commuter bus stop's tile, violet so it is told from the plain bus tile, Metro's lines and the route's blue (the
 * owner, 2026-12-23: "Commuter busses and metro busses should have different colors"): the light map's 4.3:1 on its background
 * (#ccc), its white bus 7.0:1, and apart from the restroom marker; the dark map's 3.4:1 or more, its near-black bus 5.4:1.
 */
export const COMMUTER_TILE = "#7e22ce";
export const COMMUTER_TILE_DARK_MAP = "#a78bfa";
export const STOP_NAME_MIN_ZOOM = 12;
/**
 * A trolley's own stops, every few blocks (core.transit STREET_GAP_M), from here, and their names from street zoom (the
 * owner, 2026-12-27: "Reduce the zoom that the trolley stops are shown at in Philly"). Our default: 160 m apart is 44 px here.
 */
export const STREET_MIN_ZOOM = 14;
export const STREET_NAME_MIN_ZOOM = 16;
/** Two systems' stops this close are one station, one mark: SEPTA's L and the trolley over it at Front and Girard, 10 m. */
export const SAME_STATION_M = 30;
/** A ferry dock's mark: a boat on a teal tile, 3.4:1 on the light map's land and 3.5:1 on its water, 8:1 on the dark one's. */
export const DOCK_ICON = "transit-ferry-dock";
export const DOCK_TILE = "#0f766e";
export const DOCK_TILE_DARK_MAP = "#5eead4";
/** The box asked for is snapped to this grid, in degrees, so a pan back is the browser's cache. */
export const RAIL_GRID = 1;
export const BUS_GRID = 0.05;
/** The widest box the server answers, each way (core.transit MAP_RAIL_SPAN_DEG, MAP_BUS_SPAN_DEG): grids' multiples. */
export const RAIL_SPAN = 6;
export const BUS_SPAN = 0.3;
export const DIAMOND_PX = 16;
/** The most lines whose wedges in a station's diamond have white between them. */
const SPLIT_LINES = 6;
export const BUS_ICON_PX = 16;
export const DOCK_ICON_PX = 18;
export const TROLLEY_ICON_PX = 18;
/** A stop a bike may not board at: its icon, and its name, this opaque; the name still 4.5:1 or more on the light map. */
export const FADED_ICON = 0.4;
/** A trolley's own stop, less faint: at 0.4 its drawing is lost on the streets under it. */
export const FADED_TROLLEY = 0.85;
export const FADED_NAME = 0.7;

/** One stop as the API gives it. */
export interface MapStop {
  system: string;
  name: string;
  lon: number;
  lat: number;
  bus: boolean;
  /** Whether a bike boards here by the agency's rule (core.transit map_bike); absent from an older server: yes. */
  bike?: "yes" | "no" | "unclear";
  /** The agency's bike rule in a line, where it bars bikes at some hours or on some days (core.transit MapStop.rule). */
  rule?: string | null;
  /** A rail station's lines' colours, "#FB1303" (the feed's route_color); absent or empty where none. */
  colors?: string[];
  /** A commuter bus stop: rush hour only, or a commuter agency (core.transit MapStop.commuter); absent: not one. */
  commuter?: boolean;
  /** A ferry dock; absent: not one. */
  ferry?: boolean;
  /** A stop only lines that stop every few blocks serve, a trolley's (core.transit MapStop.street); absent: not one. */
  street?: boolean;
}

/** The card's system line: the system's name, then its bike word where a bike may not board, only at some hours, or the rule is unclear. */
export function systemLabel(stop: Pick<MapStop, "system" | "bike" | "rule">): string {
  if (stop.bike === "no") return `${stop.system} · ${t("No bikes")}`;
  if (stop.bike === "unclear") return `${stop.system} · ${t("Bike rule unclear")}`;
  return stop.rule ? `${stop.system} · ${serverSaid(stop.rule).replace(/\.$/, "")}` : stop.system;
}

/** The colours of a station's diamond that are drawn: valid "#rrggbb" only, each once. */
function lineColours(colours: readonly string[] | undefined): string[] {
  return [...new Set((colours ?? []).filter((c) => /^#[0-9a-f]{6}$/i.test(c)).map((c) => c.toLowerCase()))];
}

/** A station's icon name: the plain diamond, or one of its lines' colours ("transit-rail-stop:#fb1303,#00e9ff"); a trolley's stop the same, a trolley. */
export function stopIconId(colours?: readonly string[], trolley = false): string {
  const drawn = lineColours(colours);
  const icon = trolley ? TROLLEY_ICON : STOP_ICON;
  return drawn.length > 0 ? `${icon}:${drawn.join(",")}` : icon;
}

/** The picture an icon name of `stopIconId` stands for. */
function stopIcon(id: string, pixelRatio: number, dark: boolean): Raster {
  const [icon, colours] = id.split(":");
  return (icon === TROLLEY_ICON ? trolleyIcon : diamondIcon)(pixelRatio, dark, colours?.split(","));
}

/**
 * A station: a diamond of its lines' colours, one wedge each from twelve o'clock clockwise split by thin white lines
 * (up to SPLIT_LINES of them: past that, as at Philadelphia's Suburban Station's thirteen, the white would hide the colours),
 * or OTHER_RAIL where it has none, ringed as Metro's circles are (dark on the light map, light on the dark one), so a
 * pale line (the T's Silver) keeps its edge.
 */
export function diamondIcon(pixelRatio = 2, dark = false, colours?: readonly string[]): Raster {
  const size = Math.round(DIAMOND_PX * pixelRatio);
  const c = size / 2;
  const own = lineColours(colours);
  const lines = (own.length > 0 ? own : [OTHER_RAIL]).map(hexToRgb);
  const ring = hexToRgb(dark ? OUTLINE_DARK_MAP : OUTLINE);
  const white = hexToRgb("#ffffff");
  const wedge = (2 * Math.PI) / Math.max(1, lines.length);
  const gap = 0.5 * pixelRatio;
  return rasterise(size, pixelRatio, (x, y) => {
    const dx = x - c;
    const dy = y - c;
    const d = Math.abs(dx) + Math.abs(dy);
    if (d > c) return null;
    if (d > c - 1.5 * pixelRatio) return ring;
    if (lines.length === 1) return lines[0];
    for (let k = 0; k < lines.length && lines.length <= SPLIT_LINES; k += 1) {
      const theta = k * wedge;
      if (dx * Math.sin(theta) - dy * Math.cos(theta) > 0 && Math.abs(dx * Math.cos(theta) + dy * Math.sin(theta)) < gap) return white;
    }
    let angle = Math.atan2(dx, -dy);
    if (angle < 0) angle += 2 * Math.PI;
    return lines[Math.min(lines.length - 1, Math.floor(angle / wedge))];
  });
}

/** Whether (x, y) is inside the rectangle [x0, x1] by [y0, y1], in sixteenths of the icon (`u`), its corners rounded by r. */
function inRound(u: number, x: number, y: number, x0: number, y0: number, x1: number, y1: number, r: number): boolean {
  const [ax, ay, bx, by, rr] = [x0 * u, y0 * u, x1 * u, y1 * u, r * u];
  if (x < ax || x > bx || y < ay || y > by) return false;
  const cx = Math.min(Math.max(x, ax + rr), bx - rr);
  const cy = Math.min(Math.max(y, ay + rr), by - rr);
  return Math.hypot(x - cx, y - cy) <= rr;
}

const luminance = (rgb: Rgb) => rgb.map((v) => ((v / 255) <= 0.04045 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4)).reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i], 0);

/**
 * A trolley's stop: a trolley from the front (the pole's bow over the roof, one headlight, the rails) on a rounded tile of
 * its lines' colours side by side, ringed as the diamonds are. The trolley is white or near black, whichever is told
 * better from the tile's worst colour.
 */
export function trolleyIcon(pixelRatio = 2, dark = false, colours?: readonly string[]): Raster {
  const size = Math.round(TROLLEY_ICON_PX * pixelRatio);
  const u = size / 16;
  const own = lineColours(colours);
  const tiles = (own.length > 0 ? own : [OTHER_RAIL]).map(hexToRgb);
  const ring = hexToRgb(dark ? OUTLINE_DARK_MAP : OUTLINE);
  const onWhite = 1.05 / (Math.max(...tiles.map(luminance)) + 0.05);
  const onBlack = (Math.min(...tiles.map(luminance)) + 0.05) / (luminance(hexToRgb(OUTLINE)) + 0.05);
  const trolley = hexToRgb(onWhite > onBlack ? "#ffffff" : OUTLINE);
  return rasterise(size, pixelRatio, (x, y) => {
    if (!inRound(u, x, y, 0, 0, 16, 16, 3.5)) return null;
    if (!inRound(u, x, y, 1.2, 1.2, 14.8, 14.8, 2.5)) return ring;
    const tile = tiles[Math.min(tiles.length - 1, Math.floor((x / size) * tiles.length))];
    const [px, py] = [x / u, y / u];
    const bow = nearPath(px, py, 0.9, [5.6, 2.8], [10.4, 2.8]) || nearPath(px, py, 0.9, [8, 2.8], [8, 5]);
    const rails = nearPath(px, py, 0.9, [5.8, 11.8], [4.6, 13.4]) || nearPath(px, py, 0.9, [10.2, 11.8], [11.4, 13.4]);
    if (!inRound(u, x, y, 4.3, 4.3, 11.7, 12, 1.8)) return bow || rails ? trolley : tile;
    const windshield = inRound(u, x, y, 5.5, 5.8, 10.5, 8.5, 0.5);
    return windshield || Math.hypot(px - 8, py - 10.2) <= 0.9 ? tile : trolley;
  });
}

/** A ferry dock: a boat from the side (hull, cabin, funnel) on a rounded tile. */
export function dockIcon(pixelRatio = 2, dark = false): Raster {
  const size = Math.round(DOCK_ICON_PX * pixelRatio);
  const u = size / 16;
  const tile = hexToRgb(dark ? DOCK_TILE_DARK_MAP : DOCK_TILE);
  const boat = hexToRgb(dark ? OUTLINE : "#ffffff");
  return rasterise(size, pixelRatio, (x, y) => {
    if (!inRound(u, x, y, 0, 0, 16, 16, 3.5)) return null;
    // The hull narrows to the keel; a line of the tile parts it from the cabin.
    const down = (y / u - 9) / 4;
    const hull = down >= 0 && down <= 1 && Math.abs(x / u - 8) <= 6 - 2.2 * down;
    const cabin = inRound(u, x, y, 4, 5.4, 12, 8.2, 0.5) || inRound(u, x, y, 7, 2.6, 9, 5.4, 0.2);
    return hull || cabin ? boat : tile;
  });
}

/**
 * A bus stop: a bus seen from the front (windshield, headlights, wheels) on a rounded tile, so it reads as a bus and
 * not as a junction's dot. The bus white on a near-black tile on the light map; dark on a light tile on the dark one.
 * A commuter stop's tile is violet (COMMUTER_TILE), its bus the same.
 */
export function busIcon(pixelRatio = 2, dark = false, commuter = false): Raster {
  const size = Math.round(BUS_ICON_PX * pixelRatio);
  const u = size / 16;
  const tile = hexToRgb(commuter ? (dark ? COMMUTER_TILE_DARK_MAP : COMMUTER_TILE) : dark ? OUTLINE_DARK_MAP : OUTLINE);
  const bus = hexToRgb(dark ? OUTLINE : "#ffffff");
  return rasterise(size, pixelRatio, (x, y) => {
    if (!inRound(u, x, y, 0, 0, 16, 16, 3.5)) return null;
    const wheel = inRound(u, x, y, 4.2, 11, 6.2, 13.6, 0.6) || inRound(u, x, y, 9.8, 11, 11.8, 13.6, 0.6);
    const body = inRound(u, x, y, 3.4, 2.4, 12.6, 12, 1.4);
    if (!body) return wheel ? bus : tile;
    const windshield = inRound(u, x, y, 4.6, 4.4, 11.4, 7.8, 0.5);
    const destination = inRound(u, x, y, 5.6, 3.1, 10.4, 3.8, 0.2);
    const lights = Math.hypot(x - 5.4 * u, y - 9.9 * u) <= 0.8 * u || Math.hypot(x - 10.6 * u, y - 9.9 * u) <= 0.8 * u;
    return windshield || destination || lights ? tile : bus;
  });
}

/**
 * The box to ask for at `zoom`, snapped out to its grid; null below the rail zoom. A view wider than the server
 * answers (a wide screen, a pitched map) asks for the widest box, centred on the view.
 */
export function stopsBox(west: number, south: number, east: number, north: number, zoom: number): string | null {
  if (zoom < RAIL_MIN_ZOOM) return null;
  const bus = zoom >= BUS_MIN_ZOOM;
  const g = bus ? BUS_GRID : RAIL_GRID;
  const span = bus ? BUS_SPAN : RAIL_SPAN;
  const edges = (lo: number, hi: number, limit: number) => {
    let a = Math.floor(lo / g) * g;
    let b = Math.ceil(hi / g) * g;
    if (b - a > span + 1e-9) {
      a = Math.round(((lo + hi) / 2 - span / 2) / g) * g;
      b = a + span;
    }
    const fix = (v: number) => +Math.min(limit, Math.max(-limit, v)).toFixed(2);
    return [fix(a), fix(b)];
  };
  const [w, e] = edges(west, east, 180);
  const [s, n] = edges(south, north, 90);
  return `w=${w}&s=${s}&e=${e}&n=${n}&zoom=${bus ? BUS_MIN_ZOOM : RAIL_MIN_ZOOM}`;
}

/**
 * A stop's name on the map: a station's as Metro's are, without a trailing "Station" ("South Hills Junction"), but where
 * the word is the name ("Union Station", "Penn Station", an incline's "Lower Station"); a bus stop's as it is.
 */
export function stopLabel(stop: Pick<MapStop, "name" | "bus">): string {
  const found = /^(.*\S)\s+Station$/i.exec(stop.name.trim());
  if (stop.bus || !found || /(?:^|\s)(?:Penn|Union|Lower|Upper|Metro|at)$/i.test(found[1])) return stop.name;
  return found[1];
}

/** The marks not every map has, a dock's and a trolley's, once drawn in this visit: the legend's rows for them show only then (RailStationsLegend.tsx). */
const seen = new Set<string>();
const seenListeners = new Set<() => void>();
function saw(icon: string) {
  if (seen.has(icon)) return;
  seen.add(icon);
  for (const listener of seenListeners) listener();
}
export const docksSeen = () => seen.has(DOCK_ICON);
export const trolleysSeen = () => seen.has(TROLLEY_ICON);
export function onStopsSeen(listener: () => void): () => void {
  seenListeners.add(listener);
  return () => seenListeners.delete(listener);
}

const briefLabel = (stop: MapStop) => systemLabel({ ...stop, rule: undefined });
const idOf = (stop: MapStop) => `stop:${stop.bus ? "b" : stop.ferry ? "f" : "r"}:${stop.lon},${stop.lat}`;

/**
 * The stops as Stations for the card, and their features: a station within SHARED_STATION_M of one the map draws
 * from its own files (`drawn`) is that station, already there with its card, and left out; a ferry dock never is.
 * Systems that share a station are one mark with all their lines' colours, faded only where none takes a bike and held
 * back only where all stop at the street: drawn each, the last covered the others (the owner, 2026-12-27: "several
 * stations for the SEPTA L show only the trolley").
 */
export function stopFeatures(stops: readonly MapStop[], drawn: readonly Station[]) {
  const stations = new Map<string, Station>();
  const features = [];
  /** The rail stations so far with their systems, to find the one a stop shares. */
  const rail: Array<{ station: Station; systems: string[]; brief: string[] }> = [];
  // A station before the trolley stops at it, so it gives the mark its name and place.
  for (const stop of [...stops].sort((a, b) => Number(a.street === true) - Number(b.street === true))) {
    const point: LonLat = [stop.lon, stop.lat];
    if (!stop.bus && !stop.ferry && drawn.some((s) => haversineM(s.point, point) <= SHARED_STATION_M)) continue;
    const id = idOf(stop);
    // Another operator's dock at the same point: one mark, its card naming both.
    const shared = stop.ferry ? stations.get(id) : undefined;
    if (shared) {
      // Each operator said once, however many docks it has here.
      const label = systemLabel(stop);
      if (!`, ${shared.system}, `.includes(`, ${label}, `)) shared.system += `, ${label}`;
      if (stop.bike !== "no") features.find((f) => f.properties.id === id)!.properties.faded = false;
      continue;
    }
    if (stop.ferry) saw(DOCK_ICON);
    const colors = stop.bus || stop.ferry ? [] : lineColours(stop.colors);
    const near = stop.bus || stop.ferry ? undefined : rail
      .filter((s) => s.systems[0] !== stop.system && haversineM(s.station.point, point) <= SAME_STATION_M)
      .sort((a, b) => haversineM(a.station.point, point) - haversineM(b.station.point, point))[0];
    if (near) {
      const { station: at, systems, brief } = near;
      at.shared ??= [{ system: at.system!, colors: at.colors ?? [] }];
      const same = at.shared[systems.indexOf(stop.system)];
      if (same) same.colors = lineColours([...same.colors, ...colors]);
      else {
        systems.push(stop.system);
        brief.push(briefLabel(stop));
        at.shared.push({ system: systemLabel(stop), colors });
      }
      // Without the hours a bike may not board: the card's rows say them.
      at.system = brief.join(", ");
      at.colors = lineColours(at.shared.flatMap((s) => s.colors));
      const { properties } = features.find((f) => f.properties.id === at.id)!;
      properties.faded &&= stop.bike === "no";
      properties.street &&= stop.street === true;
      properties.icon = stopIconId(at.colors, properties.street);
      continue;
    }
    const station: Station = { id, name: stop.name, point, metro: [], penn: false, elevators: [], osmElevators: [], entrances: [], system: systemLabel(stop), bus: stop.bus, ...(stop.ferry ? { ferry: true } : {}), ...(colors.length > 0 ? { colors } : {}) };
    stations.set(id, station);
    if (!stop.bus && !stop.ferry) rail.push({ station, systems: [stop.system], brief: [briefLabel(stop)] });
    features.push({
      type: "Feature" as const,
      geometry: { type: "Point" as const, coordinates: point },
      properties: { kind: "station", id, name: stop.name, label: stopLabel(stop), bus: stop.bus, commuter: stop.bus && stop.commuter === true, street: stop.street === true, faded: stop.bike === "no", icon: stop.ferry ? DOCK_ICON : stopIconId(colors, stop.street) },
    });
  }
  if (features.some((f) => f.properties.street)) saw(TROLLEY_ICON);
  return { stations, data: { type: "FeatureCollection" as const, features } };
}

/** The layers, bottom first. */
export function stopLayers(dark = darkMapOn()) {
  const bus = ["==", ["get", "bus"], true];
  const commuter = ["==", ["get", "commuter"], true];
  const street = ["==", ["get", "street"], true];
  const faded = ["==", ["get", "faded"], true];
  const fade = (opacity: number) => ["case", faded, opacity, 1];
  const busLayer = (id: string, minzoom: number, filter: unknown[], icon: string) => ({
    id,
    type: "symbol",
    source: STOPS_SOURCE,
    minzoom,
    filter,
    layout: {
      "icon-image": icon,
      "icon-size": ["interpolate", ["linear"], ["zoom"], 15, 0.8, 18, 1.2],
      "icon-allow-overlap": true,
      "icon-ignore-placement": true,
    },
    paint: { "icon-opacity": fade(FADED_ICON) },
  });
  const railLayer = (id: string, minzoom: number, filter: unknown[], faint: number) => ({
    id,
    type: "symbol",
    source: STOPS_SOURCE,
    minzoom,
    filter,
    layout: {
      "icon-image": ["coalesce", ["get", "icon"], STOP_ICON],
      "icon-size": ["interpolate", ["linear"], ["zoom"], RAIL_MIN_ZOOM, 0.6, 14, 1, 17, 1.25],
      "icon-allow-overlap": true,
      "icon-ignore-placement": DOT_IGNORES_NAMES,
    },
    paint: { "icon-opacity": fade(faint) },
  });
  return [
    busLayer(BUS_STOPS, BUS_MIN_ZOOM, ["all", bus, ["!", commuter]], BUS_ICON),
    busLayer(COMMUTER_STOPS, COMMUTER_MIN_ZOOM, ["all", bus, commuter], COMMUTER_BUS_ICON),
    railLayer(STREET_STOPS, STREET_MIN_ZOOM, ["all", ["!", bus], street], FADED_TROLLEY),
    railLayer(RAIL_STOPS, RAIL_MIN_ZOOM, ["all", ["!", bus], ["!", street]], FADED_ICON),
    {
      id: STOP_NAMES,
      type: "symbol",
      source: STOPS_SOURCE,
      minzoom: STOP_NAME_MIN_ZOOM,
      layout: {
        // A station's name from city zoom; a bus stop's only at street level, a commuter stop's fully zoomed in, as its
        // icon. Where two crowd, a stop a bike boards at keeps its name (lower first).
        "symbol-sort-key": ["case", faded, 1, 0],
        "text-field": [
          "step",
          ["zoom"],
          ["case", ["any", bus, street], "", ["get", "label"]],
          STREET_NAME_MIN_ZOOM,
          ["case", bus, "", ["get", "label"]],
          BUS_NAME_MIN_ZOOM,
          ["case", commuter, "", ["get", "label"]],
          COMMUTER_MIN_ZOOM,
          ["get", "label"],
        ],
        "text-font": [LABEL_FONT],
        "text-size": ["case", bus, STATION_NAME_SIZE - 4, STATION_NAME_SIZE],
        "text-anchor": "top",
        "text-offset": [0, 0.9],
        "text-max-width": 8,
        "text-optional": true,
      },
      paint: { ...stationNamePaint(dark), "text-opacity": fade(FADED_NAME) },
    },
  ];
}

/** The parts of a MapLibre map the flavour change uses. */
export interface FlavourMap {
  hasImage(id: string): boolean;
  getLayer(id: string): unknown;
  updateImage(id: string, image: Omit<Raster, "pixelRatio">): void;
  setPaintProperty(id: string, name: string, value: unknown): void;
}

/** The coloured stations' icons made so far, by name, redrawn with the map's flavour. */
const colouredIcons = new Set<string>();

/** Draw the stops' icons and paint again for the base map's flavour, as railLayer.ts setRailFlavour does the stations. */
export function setStopsFlavour(map: FlavourMap, pixelRatio: number, dark: boolean): void {
  for (const id of [STOP_ICON, ...colouredIcons]) {
    if (!map.hasImage(id)) continue;
    const { width, height, data } = stopIcon(id, pixelRatio, dark);
    map.updateImage(id, { width, height, data });
  }
  for (const [id, commuter] of [[BUS_ICON, false], [COMMUTER_BUS_ICON, true]] as const) {
    if (!map.hasImage(id)) continue;
    const { width, height, data } = busIcon(pixelRatio, dark, commuter);
    map.updateImage(id, { width, height, data });
  }
  if (map.hasImage(DOCK_ICON)) {
    const { width, height, data } = dockIcon(pixelRatio, dark);
    map.updateImage(DOCK_ICON, { width, height, data });
  }
  for (const layer of stopLayers(dark)) {
    if (!layer.paint || !map.getLayer(layer.id)) continue;
    for (const [name, value] of Object.entries(layer.paint)) map.setPaintProperty(layer.id, name, value);
  }
}

/** The parts of a MapLibre map this uses. */
export interface StopsMap {
  getSource(id: string): unknown;
  addSource(id: string, source: { type: "geojson"; data: unknown }): void;
  addLayer(layer: object, beforeId?: string): void;
  getLayer(id: string): unknown;
  hasImage(id: string): boolean;
  addImage(id: string, image: Omit<Raster, "pixelRatio">, options: { pixelRatio: number }): void;
  setLayoutProperty(id: string, name: string, value: unknown): void;
  getZoom(): number;
  getBounds(): { getWest(): number; getSouth(): number; getEast(): number; getNorth(): number };
  on(event: "moveend", listener: () => void): unknown;
}

type FetchLike = (url: string, init?: RequestInit) => Promise<Response>;

/** After a failure the same stops wait this long before a move asks again, twice as long at each failure, to 30 s. */
const RETRY_MS = 4_000;
const RETRY_MOST_MS = 30_000;
const LOST_MS = 30_000;

/**
 * Add the layer and keep it to the view: asked again when a move leaves the snapped box, nothing below the rail
 * zoom, and hidden while both rail switches are off. A failed answer (no schedule: 503) leaves the map as it was.
 */
export function attachTransitStops(
  map: StopsMap,
  options: { rail(): RailVisibility; stations: readonly Station[]; pixelRatio?: number; fetchImpl?: FetchLike },
) {
  const fetchImpl: FetchLike = options.fetchImpl ?? ((url, init) => fetch(url, init));
  // Icons for the screen's pixel density, whole numbers only (as MapView's iconPixelRatio), unless a test says.
  const ratio = options.pixelRatio ?? Math.min(3, Math.max(1, Math.ceil(window.devicePixelRatio || 1)));
  let stations = new Map<string, Station>();
  /** The box last answered, its stops, and the drawn stations they were thinned by (their ids). */
  let asked = "";
  let stops: readonly MapStop[] = [];
  let thinnedBy = "";
  let ask: AbortController | null = null;
  /** The box on its way, or "", and until when it is waited for: a request the network lost is asked again. */
  let pending = "";
  let waitUntil = 0;
  /** The box that last failed, when it may be asked again, and how long the next failure waits. */
  let failed = "";
  let retryAt = 0;
  let wait = RETRY_MS;
  if (!map.hasImage(STOP_ICON)) {
    const { width, height, data, pixelRatio } = diamondIcon(ratio, darkMapOn());
    map.addImage(STOP_ICON, { width, height, data }, { pixelRatio });
  }
  for (const [id, commuter] of [[BUS_ICON, false], [COMMUTER_BUS_ICON, true]] as const) {
    if (map.hasImage(id)) continue;
    const { width, height, data, pixelRatio } = busIcon(ratio, darkMapOn(), commuter);
    map.addImage(id, { width, height, data }, { pixelRatio });
  }
  if (!map.getSource(STOPS_SOURCE)) map.addSource(STOPS_SOURCE, { type: "geojson", data: { type: "FeatureCollection", features: [] } });
  const before = map.getLayer(ROUTE_BOTTOM_LAYER) ? ROUTE_BOTTOM_LAYER : undefined;
  // The bus signs under the names (the owner, 2026-12-24); a tap on a covered one still finds it (railInteraction.ts).
  const names = map.getLayer(BUS_UNDER) ? BUS_UNDER : before;
  for (const layer of stopLayers()) if (!map.getLayer(layer.id)) map.addLayer(layer, layer.id === BUS_STOPS || layer.id === COMMUTER_STOPS ? names : before);

  /** The stations the map draws from its own files with the switches as they are. */
  const drawnNow = () => options.stations.filter((s) => visibleLines(s, options.rail()).length > 0);
  /** Draw the stops, less those within reach of a station the map now shows (Metro off: VRE by a hidden Metro shows). */
  function draw() {
    const drawn = drawnNow();
    thinnedBy = drawn.map((s) => s.id).join();
    const next = stopFeatures(stops, drawn);
    stations = next.stations;
    if (!map.hasImage(DOCK_ICON) && [...stations.values()].some((s) => s.ferry)) {
      const { width, height, data, pixelRatio } = dockIcon(ratio, darkMapOn());
      map.addImage(DOCK_ICON, { width, height, data }, { pixelRatio });
    }
    // Each set of lines' colours its diamond or trolley, made once.
    for (const { properties: { icon: id, bus } } of next.data.features) {
      if (bus || map.hasImage(id)) continue;
      colouredIcons.add(id);
      const { width, height, data, pixelRatio } = stopIcon(id, ratio, darkMapOn());
      map.addImage(id, { width, height, data }, { pixelRatio });
    }
    (map.getSource(STOPS_SOURCE) as { setData?(data: unknown): void } | undefined)?.setData?.(next.data);
  }

  function sync() {
    const on = options.rail().metro || options.rail().marc;
    for (const id of STOP_LAYERS) map.setLayoutProperty(id, "visibility", on ? "visible" : "none");
    if (on && stops.length > 0 && drawnNow().map((s) => s.id).join() !== thinnedBy) draw();
    const b = map.getBounds();
    const box = on ? stopsBox(b.getWest(), b.getSouth(), b.getEast(), b.getNorth(), map.getZoom()) : null;
    if (!box) return;
    // The same stops already on their way: left to come. A ride's camera moves every second, and asking again each time
    // meant that no answer slower than that ever came (the v0.51.0 battery review).
    if (box === pending && Date.now() < waitUntil) return;
    // Back at the stops drawn too: an answer still to come for elsewhere would replace them.
    ask?.abort();
    pending = "";
    if (box === asked || (box === failed && Date.now() < retryAt)) return;
    if (box !== failed) wait = RETRY_MS;
    pending = box;
    waitUntil = Date.now() + LOST_MS;
    const mine = (ask = new AbortController());
    let answered = false;
    // No answer, or none soon (a crowded network): the stops kept with the fallback map meanwhile, where there are any.
    const standIn = () => {
      clearTimeout(slow);
      void import("./offlinePlan.ts")
        .then((m) => m.keptStops(box, BUS_MIN_ZOOM))
        .then((kept) => {
          if (!kept || answered || mine.signal.aborted) return;
          asked = "";
          stops = kept;
          draw();
        })
        .catch(() => undefined);
    };
    const slow = setTimeout(() => !answered && !mine.signal.aborted && standIn(), SLOW_MS);
    const refused = () => {
      if (mine.signal.aborted) return;
      standIn();
      pending = "";
      failed = box;
      retryAt = Date.now() + wait;
      wait = Math.min(wait * 2, RETRY_MOST_MS);
    };
    fetchImpl(`/api/transit/stops?${box}`, { headers: { Accept: "application/json" }, signal: mine.signal })
      .then((r) => (r.ok ? r.json() : null))
      .then((body: { stops?: MapStop[] } | null) => {
        if (mine.signal.aborted) return;
        // Remembered only when answered, so a refusal (429, 503) is asked again at a move a little later.
        if (!Array.isArray(body?.stops)) return refused();
        answered = true;
        clearTimeout(slow);
        pending = failed = "";
        asked = box;
        stops = body.stops;
        draw();
      })
      .catch(refused);
  }
  map.on("moveend", sync);
  sync();
  return {
    station: (id: string) => stations.get(id),
    /** The stops drawn now, as Stations: the road info panel's nearby station, for a rider without a pointer. */
    stations: (): Station[] => [...stations.values()],
    sync,
  };
}
