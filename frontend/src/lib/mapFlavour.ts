/**
 * THE DARK MAP. The owner, 2026-11-01: battery audit: the base map is the Protomaps dark flavour when the page is in
 * the dark theme, and in a ride or Roam between sunset and sunrise, to save screen power on OLED phones (a dark
 * pixel there is an unlit one), unless the rider chose Settings > Display > Colors > Always light (the owner,
 * 2026-12-08: the Ride map went dark before sunrise under Always light; that choice now holds on the bike too).
 * No other control: it follows the theme and the light, as the panels follow the theme (styles.css). It changes live, in place: the base map's layers keep their ids and layout between
 * the flavours (only their paint differs, flavour.test), so the paint is set again layer by layer and the sprite
 * swapped, and every overlay layer (the stress lines, the route, the dots, the stations) stays where it is. A
 * setStyle would rebuild the style and drop every layer added since load.
 *
 * The dark flavour is Protomaps' own, with this app's light-map changes made the same way (withClearRoadLabels:
 * the street names, state and county lines), and one change of its own: the background is the earth's colour, so
 * beyond the archive's edge is as dark as the land. The street and trail names take the dark flavour's label halo
 * with light text (stressStyle.js ROAD_LABEL), so they are not white bands on an unlit screen. The overlay's dark-map colours are in stressStyle.js (DARK_MAP),
 * routeColours.ts (casingOnMap), lib/darkPaint.ts and stationIcons.ts (OUTLINE_DARK_MAP); darkMap.test.ts holds
 * each one to 3:1 on the dark map's surfaces, as the light map's are held on its own.
 */
import { intervalsLayers } from "./intervals.ts";
import { layers as protomapsLayers, namedFlavor, type Flavor } from "@protomaps/basemaps";
import { accessibilityOn, darkMapOn, setDarkMap, withClearRoadLabels } from "../stressStyle.js";
import { BASEMAP_SOURCE_ID } from "./mapStyle.ts";
import { lightColours } from "./lightGround.ts";
import { isDark, nextLightChange } from "./lightTimes.ts";
import { sunSpot } from "./themeClock.ts";
import { STOP_LABEL_LAYER, STOP_LABEL_PAINT } from "./stopLabels.ts";
import { DARK_PAINT, GHOST_LAYER, GHOST_PAINT, applyDarkPaint, type DarkPaintMap, type PaintTable } from "./darkPaint.ts";
import { topoDarkPaint, topoLayers } from "./topoLines.ts";
import { CHOICE_CASING_LAYER, CHOICE_CASING_OPACITY } from "./routeChoice.ts";
import { COVERAGE_GROUND, coverageMaskLayers } from "./mapGlue.ts";
import { DC_MASK_LAYERS } from "./dcBoundary.ts";
import { SCENIC_CASING_LAYER, SCENIC_COLOUR, scenicPointLayers } from "./scenicLayer.ts";
import { restrictedDarkPaint, restrictedLightPaint } from "./restrictedSites.ts";

export type MapFlavour = "light" | "dark";

/**
 * Protomaps' dark land, parks, water, buildings and streets lifted a few shades: theirs read as almost pure black
 * (the owner, 2026-11-01: "make the base layer on the dark a little more apparent"). Still dark for OLED savings, and
 * nothing goes above the lightest road, DARK_MAP.topSurface (#474747), which the overlay colours are checked against.
 */
export const DARK_LIFT: Partial<Flavor> = {
  earth: "#2a2c30",
  buildings: "#35373c",
  park_a: "#26352d",
  park_b: "#24392e",
  wood_a: "#283029",
  wood_b: "#283029",
  scrub_a: "#2c302c",
  scrub_b: "#2c302c",
  pedestrian: "#2f3034",
  school: "#302d2d",
  hospital: "#302d2e",
  industrial: "#2e2e30",
  military: "#2f2d2d",
  zoo: "#2c302c",
  aerodrome: "#2d2e31",
  sand: "#2e2e30",
  beach: "#333336",
  water: "#2b3c52",
  minor_service: "#3d3e41",
  minor_a: "#434446",
  minor_b: "#3d3e41",
  link: "#434446",
  major: "#454547",
  highway: "#474747",
  pier: "#3d3e41",
  other: "#3d3e41",
  tunnel_other: "#36373a",
  tunnel_minor: "#36373a",
  tunnel_link: "#36373a",
  tunnel_major: "#36373a",
  tunnel_highway: "#36373a",
  bridges_other: "#3d3e41",
  bridges_minor: "#3d3e41",
  bridges_link: "#434446",
  bridges_major: "#454547",
  runway: "#3e3f42",
  // The low-zoom land cover too, so the region view is not near-black either.
  landcover: {
    grassland: "#29372b",
    barren: "#323230",
    urban_area: "#2e2f32",
    farmland: "#2b322c",
    glacier: "#38383a",
    scrub: "#2f322b",
    forest: "#263832",
  },
};

/** The flavour's colours: Protomaps' own, the light one's ground quieter (lib/lightGround.ts), the dark one lifted (DARK_LIFT) with its background the earth's (above). */
export function flavourColours(flavour: MapFlavour, strong: boolean = accessibilityOn()): Flavor {
  if (flavour !== "dark") return lightColours(strong);
  const lifted = { ...namedFlavor(flavour), ...DARK_LIFT } as Flavor;
  return { ...lifted, background: lifted.earth };
}

/** The base map's layers in a flavour, with this app's label and boundary changes (stressStyle.js). */
export function basemapLayers(flavour: MapFlavour, strong: boolean = accessibilityOn()): unknown[] {
  return withClearRoadLabels(protomapsLayers(BASEMAP_SOURCE_ID, flavourColours(flavour, strong), { lang: "en" }), strong, flavour === "dark");
}

/** The base map's layers, and the coverage mask's ground in the same colours (mapGlue.ts COVERAGE_GROUND), to repaint together. */
function groundLayers(flavour: MapFlavour, strong?: boolean): unknown[] {
  const colours = flavourColours(flavour, strong);
  return [...basemapLayers(flavour, strong), ...COVERAGE_GROUND.map(({ id, like }) => ({ id, paint: { "fill-color": colours[like] } }))];
}

// Sunrise and sunset, shared with the page's theme (lib/lightTimes.ts), which must not load this module at startup.
export { isDark, nextLightChange };

/**
 * What decides the flavour. `onBike`: a ride or Roam (MapView's rideLabels). `at`: where the sun is reckoned, [lon,
 * lat]: the page's theme's place (lib/themeClock.ts sunSpot) unless a test says otherwise, so
 * a ride's map and the page turn dark at the same moment rather than a minute or two apart.
 * `tunnel`: the rider is in a tunnel, or about to be (lib/tunnelDark.ts; the owner, 2026-11-01).
 * `alwaysLight`: the rider chose Always light (lib/themeClock.ts): the sun does not turn the bike's map dark.
 */
export interface FlavourInputs {
  themeDark: boolean;
  onBike: boolean;
  now: number;
  at?: readonly [number, number];
  tunnel?: boolean;
  alwaysLight?: boolean;
}

/** Dark in the dark theme, and on the bike in a tunnel or (unless Always light) between sunset and sunrise; else light. */
export function mapFlavourFor({ themeDark, onBike, now, at = sunSpot(), tunnel = false, alwaysLight = false }: FlavourInputs): MapFlavour {
  return themeDark || (onBike && (tunnel || (!alwaysLight && isDark(now, at[1], at[0])))) ? "dark" : "light";
}

/** The paint to set to go from one flavour's base layers to the other's: each property that differs, by layer id. */
export function basemapPaintChanges(from: readonly unknown[], to: readonly unknown[]): Array<{ id: string; name: string; value: unknown }> {
  type Layer = { id: string; paint?: Record<string, unknown> };
  const before = new Map((from as Layer[]).map((layer) => [layer.id, layer.paint ?? {}]));
  const out: Array<{ id: string; name: string; value: unknown }> = [];
  for (const layer of to as Layer[]) {
    const old = before.get(layer.id) ?? {};
    const paint = layer.paint ?? {};
    for (const name of new Set([...Object.keys(old), ...Object.keys(paint)])) {
      if (JSON.stringify(old[name]) !== JSON.stringify(paint[name])) out.push({ id: layer.id, name, value: paint[name] });
    }
  }
  return out;
}

/** The sprite for a flavour: Protomaps' sprites come in both (scripts/fetch_basemap.sh writes sprites/v4/<flavour>). */
export function spriteFor(origin: string, flavour: MapFlavour): string {
  return `${origin}/basemap/sprites/v4/${flavour}`;
}

/** The class on the page's root while the dark map shows: the map's focus ring turns light (styles.css). */
export const MAP_DARK_CLASS = "map-dark";

/** Every overlay layer's dark-map paint, by id: lib/darkPaint.ts's and the topo lines' (lib/topoLines.ts). */
export function overlayDarkPaint(): PaintTable {
  return { ...DARK_PAINT, ...topoDarkPaint(), ...restrictedDarkPaint() };
}

/** The light-map paint of the layers overlayDarkPaint paints for the dark map, to put back when the map turns light. */
export function overlayLightPaint(): Array<{ id: string; paint?: Record<string, unknown> }> {
  return [
    ...coverageMaskLayers(),
    ...(DC_MASK_LAYERS as unknown as Array<{ id: string; paint: Record<string, unknown> }>),
    { id: SCENIC_CASING_LAYER, paint: { "line-color": SCENIC_COLOUR } },
    ...(scenicPointLayers(false) as Array<{ id: string; paint?: Record<string, unknown> }>),
    ...(intervalsLayers(false) as Array<{ id: string; paint?: Record<string, unknown> }>),
    { id: CHOICE_CASING_LAYER, paint: { "line-opacity": CHOICE_CASING_OPACITY } },
    { id: GHOST_LAYER, paint: GHOST_PAINT },
    { id: STOP_LABEL_LAYER, paint: STOP_LABEL_PAINT },
    ...(topoLayers(true, false) as Array<{ id: string; paint?: Record<string, unknown> }>),
    ...restrictedLightPaint(),
  ];
}

/** The accessibility switch on the light map: its ground (lib/lightGround.ts) and the region's edge, painted again in place. */
export function repaintLightGround(map: DarkPaintMap): void {
  if (darkMapOn()) return;
  const strong = accessibilityOn();
  const edge = coverageMaskLayers(strong).flatMap(({ id, paint }) => Object.entries(paint).map(([name, value]) => ({ id, name, value })));
  for (const { id, name, value } of [...basemapPaintChanges(groundLayers("light", !strong), groundLayers("light", strong)), ...edge]) {
    if (map.getLayer(id)) map.setPaintProperty(id, name, value);
  }
}

/** The parts of a MapLibre map the change uses. */
export interface FlavourMap extends DarkPaintMap {
  setSprite(url: string): unknown;
}

/**
 * Put the map in `to` from `from`, in place: the base map's paint and sprite, then the overlay's dark-map colours
 * (darkPaint.ts, and by the palette's repaint, which setDarkMap tells: the stress lines and the route's casing).
 * `overlayLight` is the light paint of darkPaint's layers, to put back.
 */
export function applyMapFlavour(
  map: FlavourMap,
  from: MapFlavour,
  to: MapFlavour,
  origin: string,
  overlayLight: ReadonlyArray<{ id: string; paint?: Record<string, unknown> }> = overlayLightPaint(),
  root: { classList: { toggle(name: string, on: boolean): unknown } } | null = typeof document === "undefined" ? null : document.documentElement,
): void {
  const dark = to === "dark";
  if (from !== to) {
    for (const { id, name, value } of basemapPaintChanges(groundLayers(from), groundLayers(to))) {
      if (map.getLayer(id)) map.setPaintProperty(id, name, value);
    }
    map.setSprite(spriteFor(origin, to));
  }
  root?.classList.toggle(MAP_DARK_CLASS, dark);
  setDarkMap(dark);
  applyDarkPaint(map, dark, overlayLight, overlayDarkPaint());
}
