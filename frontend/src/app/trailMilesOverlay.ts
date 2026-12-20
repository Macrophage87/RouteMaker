// The trail mile markers on the map (lib/trailMiles.ts; OWNER-DECISIONS 465), drawn from outside MapView as the
// v0.7.0 overlays are: from the trail zooms in, always (no switch), with a tap card in words; the posts and each
// line's computed whole miles (computedMiles). The road panel names the nearest for a trail way, which is the
// keyboard's and screen reader's way to them.
//
// Shown on a route (Stephen, 2026-12-20): the signs go just over the route's names (ROUTE_NAME_LAYER_ID), so a route
// along a trail does not hide them and they are placed before its names (MapLibre places the higher layer first), and
// under the stops' names, the route's mile dots and hazard marks, which MapView adds above the names at load (before
// this runs). In a ride they are lifted with the names and dots, in the same order (lib/rideLabelOrder.ts).
import type { Map as MapLibreMap } from "maplibre-gl";
import { setSource, tapCard, useMap } from "./mapOverlay.ts";
import { ROUTE_NAME_LAYER_ID } from "../lib/routeNames.ts";
import { waterLayerBefore } from "../lib/waterRestrooms.ts";
import { computedMiles, MILES_LAYER, MILES_SOURCE_ID, mileSignImages, milesCard, milesGeoJson, milesLayer, type TrailMiles } from "../lib/trailMiles.ts";

export function TrailMilesOverlay({ getMap, data, pixelRatio }: { getMap: () => MapLibreMap | null; data: TrailMiles | null; pixelRatio: number }) {
  useMap(
    getMap,
    (map) => {
      const marks = data ? [...data.markers, ...computedMiles(data)] : [];
      if (marks.length === 0) return;
      for (const [id, { pixelRatio: ratio, stretchX, stretchY, ...image }] of mileSignImages(pixelRatio)) {
        if (!map.hasImage(id)) map.addImage(id, image, { pixelRatio: ratio, stretchX, stretchY });
      }
      setSource(map, MILES_SOURCE_ID, milesGeoJson(marks));
      if (!map.getLayer(MILES_LAYER)) map.addLayer(milesLayer() as never, waterLayerBefore(map.getLayersOrder(), [ROUTE_NAME_LAYER_ID]));
      const byId = new Map(marks.map((m) => [m.id, m]));
      return tapCard(map, MILES_LAYER, (id) => {
        const marker = byId.get(id);
        return marker ? milesCard(marker) : null;
      });
    },
    // pixelRatio is left out: the images are added once (hasImage), so a new ratio would change nothing.
    [data],
  );
  return null;
}
