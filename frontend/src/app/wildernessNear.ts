// Two layers in every mode whose code and data wait until the view first needs them; only these checks are in the first
// load. The Wilderness areas (app/WildernessOverlay.ts) wait until the view reaches one, so a DC or Baltimore rider never
// downloads the 103 KB file; the ghost bikes (app/GhostBikesOverlay.ts), until the map is close enough to show them.
import { createElement, useState } from "react";
import type { Map as MapLibreMap } from "maplibre-gl";
import type { LonLat } from "../lib/geo.ts";
import type { SpotRow } from "../lib/spotNearby.ts";
import { later } from "./later.tsx";
import { useMap } from "./mapOverlay.ts";

const WildernessOverlay = later(() => import("./WildernessOverlay.ts").then((m) => m.WildernessOverlay));

/** The zoom the areas show from (WildernessOverlay.ts WILDERNESS_MIN_ZOOM; the test holds the two equal). */
export const NEAR_ZOOM = 8;
/** West, south, east, north, round every area in the file: the mountains, Pine Island Sound, the Everglades, then north from
 * Pennsylvania (the test holds them to it). */
export const WILDERNESS_BOXES = [
  [-83.7, 36.6, -78.1, 39.1],
  [-82.3, 26.4, -82, 26.9],
  [-81.6, 24.8, -80.3, 25.9],
  [-79.5, 41.5, -79.2, 41.9], // Allegheny
  [-74.5, 39.4, -74.2, 39.6], // Brigantine
  [-74.5, 40.6, -74.4, 40.8], // Great Swamp
  [-73, 40.6, -72.8, 40.8], // Fire Island
  [-73.2, 42.8, -72.8, 44.2], // Green Mountains
  [-71.7, 43.8, -70.8, 44.4], // White Mountains
  [-70.1, 41.5, -69.9, 41.7], // Monomoy
  [-67.4, 44.8, -67.1, 45.2], // Moosehorn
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

const GhostBikesOverlay = later(() => import("./GhostBikesOverlay.ts").then((m) => m.GhostBikesOverlay));
/** The zoom they show from (lib/ghostBikes.ts GHOST_BIKES_MIN_ZOOM, not imported for the reason NEAR_ZOOM is not). */
const nearEnough = (map: MapLibreMap) => map.getZoom() >= 14;

/** The ghost bikes (app/GhostBikesOverlay.ts), in every mode, once the map is close enough to show them. */
export function GhostBikes({ getMap, riding }: { getMap: () => MapLibreMap | null; riding: boolean }) {
  return useNear(getMap, nearEnough) ? createElement(GhostBikesOverlay, { getMap, riding }) : null;
}

/** The ghost bikes near a tapped spot, for its card's list; none where the file cannot be had. */
export const ghostRowsNear = (at: LonLat): Promise<SpotRow[]> => import("./GhostBikesOverlay.ts").then((m) => m.ghostRowsNear(at)).catch(() => []);
