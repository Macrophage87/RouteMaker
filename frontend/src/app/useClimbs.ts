// The Climbs layer's data (lib/climbs.ts), from the map cells: the climbs near the view for the map, those the route
// may ride for its list, and those by a pressed spot for the road panel. Zoomed out, only the biggest are loaded. Nothing is loaded while the layer is off.
import { useMemo, useState } from "react";
import type { Map as MapLibreMap } from "maplibre-gl";
import { climbCells, CLIMBS_FAR_CELLS, CLIMBS_MIN_ZOOM, CLIMBS_NEAR_ZOOM, parseClimbs, type Climb, type ClimbCategory, type ClimbsStatus } from "../lib/climbs.ts";
import type { LonLat } from "../lib/geo.ts";
import { useCellsAlong, useCellsInView } from "./cells.ts";
import { useMap } from "./mapOverlay.ts";

export interface ClimbsNow {
  /** Near the view; null before the first are in. */
  data: Climb[] | null;
  status: ClimbsStatus;
  /** By the route's line, and by the pressed spot: null with none, while loading, or where they could not be had. */
  byRoute: Climb[] | null;
  bySpot: Climb[] | null;
}

/** Whether the map is zoomed out past where every climb near the view is loaded; followed only while the layer is on. */
function useZoomedOut(getMap: () => MapLibreMap | null, on: boolean): boolean {
  const [out, setOut] = useState(false);
  useMap(
    getMap,
    (map) => {
      if (!on) return;
      const look = () => setOut(map.getZoom() < CLIMBS_NEAR_ZOOM);
      map.on("move", look);
      look();
      return () => void map.off("move", look);
    },
    [on],
  );
  return out;
}

export function useClimbs(getMap: () => MapLibreMap | null, on: boolean, from: ClimbCategory, route: readonly LonLat[] | null, spot: LonLat | null): ClimbsNow {
  const cells = on ? climbCells(from).join(" ") : "";
  const near = useCellsInView(getMap, cells, CLIMBS_NEAR_ZOOM);
  const far = useCellsInView(getMap, on ? CLIMBS_FAR_CELLS : "", CLIMBS_MIN_ZOOM);
  // The squares that draw at this zoom say the status: the others keep the one they had when last in view.
  const seen = useZoomedOut(getMap, on) ? far && { ...far, status: far.status === "empty" ? ("ready" as const) : far.status } : near;
  const along = useCellsAlong(cells, route);
  const at = useCellsAlong(cells, useMemo(() => spot && [spot], [spot]));
  return {
    data: useMemo(() => {
      if (!near && !far) return null;
      const held = parseClimbs(near?.rows ?? []);
      const ids = new Set(held.map((c) => c.id));
      return [...held, ...parseClimbs(far?.rows ?? []).filter((c) => !ids.has(c.id))];
    }, [near, far]),
    status: seen?.status ?? "loading",
    byRoute: useMemo(() => along && parseClimbs(along), [along]),
    bySpot: useMemo(() => at && parseClimbs(at), [at]),
  };
}
