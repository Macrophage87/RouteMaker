// The layers in every mode whose code and data wait until the view first needs them; only these checks are in the first
// load. The Wilderness areas (app/WildernessOverlay.ts) wait until the view reaches one, so a DC or Baltimore rider never
// downloads the 103 KB file; the ghost bikes (app/GhostBikesOverlay.ts), until the map is close enough to show them; the Planet Walk
// (app/PlanetWalkOverlay.ts) and DC's boundary stones (app/BoundaryStonesOverlay.ts), until it is close in on them.
// The ferry crossings (app/FerriesOverlay.ts) show from far out, so theirs only wait until the page has started, as the
// time zone lines' (app/TimeZonesOverlay.ts) does.
import { createElement, useState } from "react";
import type { Map as MapLibreMap } from "maplibre-gl";
import type { LonLat } from "../lib/geo.ts";
import type { SpotRow } from "../lib/spotNearby.ts";
import type { FerriesProps } from "./FerriesOverlay.ts";
import { later } from "./later.tsx";
import { useMap } from "./mapOverlay.ts";
import type { StopSignsProps } from "./stopSigns.ts";
import type { TimeZonesProps } from "./TimeZonesOverlay.ts";

const WildernessOverlay = later(() => import("./WildernessOverlay.ts").then((m) => m.WildernessOverlay));

/** The zoom the areas show from (WildernessOverlay.ts WILDERNESS_MIN_ZOOM; the test holds the two equal). */
export const NEAR_ZOOM = 8;
/** West, south, east, north, round every area in the file: the mountains, Pine Island Sound, the Everglades, then north from
 * Pennsylvania, then North Carolina to Florida (the test holds them to it). */
export const WILDERNESS_BOXES = [
  [-83.7, 36.6, -78.1, 39.1],
  [-82.3, 26.4, -82, 26.9],
  [-81.6, 24.8, -80.3, 25.9],
  [-79.5, 41.5, -79.2, 41.9], // Allegheny
  [-74.5, 39.4, -74.2, 39.6], // Brigantine
  [-74.5, 40.6, -74.4, 40.8], // Great Swamp
  [-73, 40.6, -72.8, 40.8], // Fire Island
  [-74.8, 41.8, -73.9, 42.5], // Catskills
  [-75.3, 43.1, -73.3, 44.5], // Adirondacks
  [-73.2, 42.8, -72.8, 44.2], // Green Mountains
  [-71.7, 43.8, -70.8, 44.4], // White Mountains
  [-70.1, 41.5, -69.9, 41.7], // Monomoy
  [-67.4, 44.8, -67.1, 45.2], // Moosehorn
  [-84.7, 34.6, -81.8, 36.5], // the southern mountains
  [-80, 35.5, -79.8, 35.7], // Birkhead Mountains
  [-77.3, 34.7, -76.1, 35.5], // Croatan, Swanquarter
  [-80.9, 32.8, -79.3, 33.9], // Congaree, Francis Marion, Cape Romain
  [-82.6, 30.2, -81.1, 31.6], // Okefenokee, the Georgia coast
  [-85, 29.9, -83.9, 30.3], // Apalachicola, St. Marks
  [-83.1, 29, -83, 29.2], // Cedar Keys
  [-82.8, 27.5, -82.5, 28.8], // Chassahowitzka, Passage Key
  [-81.8, 29, -81.3, 29.5], // Ocala
  [-80.5, 27.7, -80.4, 27.9], // Pelican Island
  [-82.2, 24.4, -81.2, 24.9], // Florida Keys
];

/** Whether the view has reached what `reached` looks for, from the first time on. */
function useNear(getMap: () => MapLibreMap | null, reached: (map: MapLibreMap) => boolean): boolean {
  const [near, setNear] = useState(false);
  useMap(
    getMap,
    (map) => {
      if (near) return;
      const look = () => {
        if (reached(map)) setNear(true);
      };
      look();
      map.on("moveend", look);
      return () => void map.off("moveend", look);
    },
    [near],
  );
  return near;
}

const nearWilderness = (map: MapLibreMap) => {
  if (map.getZoom() < NEAR_ZOOM) return false;
  const b = map.getBounds();
  return WILDERNESS_BOXES.some(([w, s, e, n]) => b.getWest() < e && b.getEast() > w && b.getSouth() < n && b.getNorth() > s);
};

export function Wilderness({ getMap }: { getMap: () => MapLibreMap | null }) {
  return useNear(getMap, nearWilderness) ? createElement(WildernessOverlay, { getMap }) : null;
}

/** The ferry crossings (app/FerriesOverlay.ts), in every mode; apart so the first load does not wait on their code or file. */
const FerriesOverlay = later(() => import("./FerriesOverlay.ts").then((m) => m.FerriesOverlay));
export const Ferries = (props: FerriesProps) => createElement(FerriesOverlay, props);

/** The time zone lines (app/TimeZonesOverlay.ts), in every mode, where the areas served are on both sides of one. */
const TimeZonesOverlay = later(() => import("./TimeZonesOverlay.ts").then((m) => m.TimeZonesOverlay));
export const TimeZones = (props: TimeZonesProps) => createElement(TimeZonesOverlay, props);

const GhostBikesOverlay = later(() => import("./GhostBikesOverlay.ts").then((m) => m.GhostBikesOverlay));
/** The zoom they show from (lib/ghostBikes.ts GHOST_BIKES_MIN_ZOOM, not imported for the reason NEAR_ZOOM is not). */
const nearEnough = (map: MapLibreMap) => map.getZoom() >= 16;

/** The ghost bikes (app/GhostBikesOverlay.ts), in every mode, once the map is close enough to show them. */
export function GhostBikes({ getMap, riding }: { getMap: () => MapLibreMap | null; riding: boolean }) {
  return useNear(getMap, nearEnough) ? createElement(GhostBikesOverlay, { getMap, riding }) : null;
}

type StopSignsFile = { Overlay: (props: StopSignsProps) => null; rowsNear: (at: LonLat) => SpotRow[] };
type Box = readonly [west: number, south: number, east: number, north: number];
/** A set of stops with icons of its own (app/stopSigns.ts), its code asked for once the map is at `zoom` and in `box`. */
function stopSigns(load: () => Promise<StopSignsFile>, zoom: number, [w, s, e, n]: Box) {
  const Overlay = later(() => load().then((m) => m.Overlay));
  const near = (map: MapLibreMap) => {
    const b = map.getBounds();
    return map.getZoom() >= zoom && b.getWest() < e && b.getEast() > w && b.getSouth() < n && b.getNorth() > s;
  };
  return {
    Signs: (props: StopSignsProps) => (useNear(props.getMap, near) ? createElement(Overlay, props) : null),
    rows: async (at: LonLat) => (at[0] > w && at[0] < e && at[1] > s && at[1] < n ? (await load()).rowsNear(at) : []),
  };
}

/** Round the walk and a quarter mile more (the tests hold both boxes to that), from PlanetWalkOverlay.ts PLANETS_MIN_ZOOM. */
export const PLANET_WALK_BOX: Box = [-76.622, 39.093, -76.564, 39.155];
const planets = stopSigns(() => import("./PlanetWalkOverlay.ts"), 13, PLANET_WALK_BOX);
export const PlanetWalk = planets.Signs;
/** Round DC's first border, from BoundaryStonesOverlay.ts STONES_MIN_ZOOM. */
export const STONES_BOX: Box = [-77.178, 38.786, -76.904, 39];
const stones = stopSigns(() => import("./BoundaryStonesOverlay.ts"), 16, STONES_BOX);
export const BoundaryStones = stones.Signs;

/** The ghost bikes, planets and boundary stones near a tapped spot, for its card's list; none where their code or file cannot be had. */
export const ghostRowsNear = (at: LonLat): Promise<SpotRow[]> =>
  Promise.all([import("./GhostBikesOverlay.ts").then((m) => m.ghostRowsNear(at)), planets.rows(at), stones.rows(at)].map((rows) => rows.catch(() => []))).then((rows) => rows.flat());
