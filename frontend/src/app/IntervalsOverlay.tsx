// The Intervals layer on the map (lib/intervals.ts): a pink highlight under the stress lines, so their colour stays on
// top, and arrows over them where a stretch holds one way only. No tap of its own: a press on a highlighted road
// is the road's, as ever (a point in Plan, the road panel). Drawn from outside MapView as the Scenic overlay is
// (app/mapOverlay.ts); App decides when it shows (its switch, Go and Plan, not the Mass Ride map).
import { useMemo, useRef } from "react";
import type { Map as MapLibreMap } from "maplibre-gl";
import { useCellsInView } from "./cells.ts";
import { setSource, useMap } from "./mapOverlay.ts";
import { STRESS_SOURCE_ID } from "../lib/mapStyle.ts";
import { ROUTE_BOTTOM_LAYER } from "../lib/railLayer.ts";
import { INTERVALS_LAYERS, INTERVALS_MIN_ZOOM, INTERVALS_SOURCE, intervalsGeoJson, intervalsLayers, parseIntervals, type IntervalStretch, type IntervalsStatus } from "../lib/intervals.ts";
import { stressOverlayLayers } from "../stressStyle.js";
import { useStressStyle } from "../useStressStyle.ts";

/** The stretches near the view while `on`, from the map cells; the status is for the Layers sheet. */
export function useIntervals(getMap: () => MapLibreMap | null, on: boolean): { data: IntervalStretch[] | null; status: IntervalsStatus } {
  const seen = useCellsInView(getMap, on ? "intervals" : "", INTERVALS_MIN_ZOOM);
  return { data: useMemo(() => seen && parseIntervals(seen.rows), [seen]), status: seen?.status ?? "loading" };
}

function lowestStressLayer(map: MapLibreMap): string | undefined {
  return (stressOverlayLayers(STRESS_SOURCE_ID) as Array<{ id: string }>).map((layer) => layer.id).find((id) => map.getLayer(id));
}

export function IntervalsOverlay({ getMap, on, data }: { getMap: () => MapLibreMap | null; on: boolean; data: readonly IntervalStretch[] | null }) {
  // The dark map's paint follows the style key, as the Scenic overlay's does.
  const style = useStressStyle();
  // The style the layers on the map were made for; null while hidden.
  const drawnFor = useRef<typeof style | null>(null);
  useMap(
    getMap,
    (map) => {
      if (!on || !data) {
        for (const id of INTERVALS_LAYERS) if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", "none");
        if (map.getSource(INTERVALS_SOURCE)) setSource(map, INTERVALS_SOURCE, intervalsGeoJson([]));
        drawnFor.current = null;
        return;
      }
      setSource(map, INTERVALS_SOURCE, intervalsGeoJson(data));
      // More stretches as the map moves: the layers stay as they are.
      if (drawnFor.current === style && INTERVALS_LAYERS.every((id) => map.getLayer(id))) return;
      drawnFor.current = style;
      const [line, arrows] = intervalsLayers();
      for (const id of INTERVALS_LAYERS) if (map.getLayer(id)) map.removeLayer(id);
      map.addLayer(line as never, lowestStressLayer(map) ?? (map.getLayer(ROUTE_BOTTOM_LAYER) ? ROUTE_BOTTOM_LAYER : undefined));
      map.addLayer(arrows as never, map.getLayer(ROUTE_BOTTOM_LAYER) ? ROUTE_BOTTOM_LAYER : undefined);
    },
    [on, data, style],
  );
  return null;
}
