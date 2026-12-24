// The Wilderness areas on the map (app/WildernessOverlay.ts), in every mode: code and data wait until the view first
// reaches one, so a DC or Baltimore rider never downloads the 58 KB file. Only this check is in the first load.
import { createElement, useState } from "react";
import type { Map as MapLibreMap } from "maplibre-gl";
import { later } from "./later.tsx";
import { useMap } from "./mapOverlay.ts";

const WildernessOverlay = later(() => import("./WildernessOverlay.ts").then((m) => m.WildernessOverlay));

/** The zoom the areas show from (WildernessOverlay.ts WILDERNESS_MIN_ZOOM; the test holds the two equal). */
export const NEAR_ZOOM = 8;
/** West, south, east, north, round every area in the file: the mountains, Pine Island Sound, the Everglades (the test holds them to it). */
export const WILDERNESS_BOXES = [
  [-83.7, 36.6, -78.1, 39.1],
  [-82.3, 26.4, -82, 26.9],
  [-81.6, 24.8, -80.3, 25.9],
];

export function Wilderness({ getMap }: { getMap: () => MapLibreMap | null }) {
  const [near, setNear] = useState(false);
  useMap(
    getMap,
    (map) => {
      if (near) return;
      const look = () => {
        if (map.getZoom() < NEAR_ZOOM) return;
        const b = map.getBounds();
        if (WILDERNESS_BOXES.some(([w, s, e, n]) => b.getWest() < e && b.getEast() > w && b.getSouth() < n && b.getNorth() > s)) setNear(true);
      };
      look();
      map.on("moveend", look);
      return () => void map.off("moveend", look);
    },
    [near],
  );
  return near ? createElement(WildernessOverlay, { getMap }) : null;
}
