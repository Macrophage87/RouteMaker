// The Climbs layer's data (lib/climbs.ts), from the map cells: the climbs near the view for the map, those the route
// may ride for its list, and those by a pressed spot for the road panel. Nothing is loaded while the layer is off.
import { useMemo } from "react";
import type { Map as MapLibreMap } from "maplibre-gl";
import { climbCells, CLIMBS_MIN_ZOOM, parseClimbs, type Climb, type ClimbCategory, type ClimbsStatus } from "../lib/climbs.ts";
import type { LonLat } from "../lib/geo.ts";
import { useCellsAlong, useCellsInView } from "./cells.ts";

export interface ClimbsNow {
  /** Near the view; null before the first are in. */
  data: Climb[] | null;
  status: ClimbsStatus;
  /** By the route's line, and by the pressed spot: null with none, while loading, or where they could not be had. */
  byRoute: Climb[] | null;
  bySpot: Climb[] | null;
}

export function useClimbs(getMap: () => MapLibreMap | null, on: boolean, from: ClimbCategory, route: readonly LonLat[] | null, spot: LonLat | null): ClimbsNow {
  const cells = on ? climbCells(from).join(" ") : "";
  const seen = useCellsInView(getMap, cells, CLIMBS_MIN_ZOOM);
  const along = useCellsAlong(cells, route);
  const at = useCellsAlong(cells, useMemo(() => spot && [spot], [spot]));
  return {
    data: useMemo(() => seen && parseClimbs(seen.rows), [seen]),
    status: seen?.status ?? "loading",
    byRoute: useMemo(() => along && parseClimbs(along), [along]),
    bySpot: useMemo(() => at && parseClimbs(at), [at]),
  };
}
