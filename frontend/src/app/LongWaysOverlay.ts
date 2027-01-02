// The whole ways a very long trip may take (app/LongTripCard.tsx), each in its own color, the chosen one wider and on top,
// with a boat on each ferry crossing (Stephen, 2027-01-02). A press on a line chooses it.
import { Marker, type Map as MapLibreMap, type MapMouseEvent } from "maplibre-gl";
import { haversineM, type LonLat } from "../lib/geo.ts";
import { ICON_PATHS } from "../lib/iconPaths.ts";
import { wayColor } from "../lib/longTrips.ts";
import { firstBaseLabel } from "../lib/mapStyle.ts";
import { darkMapOn } from "../stressStyle.js";
import { useStressStyle } from "../useStressStyle.ts";
import { setSource, stopLayers, stopPresses, useMap } from "./mapOverlay.ts";

export const LONG_WAYS_SOURCE = "long-ways";
export const LONG_WAYS_CASING = "long-ways-casing";
export const LONG_WAYS_LINE = "long-ways-line";

/** One way on the map; `n`: its place in the list. */
export interface DrawnWay {
  n: number;
  line: LonLat[];
  boats: readonly LonLat[];
}

/** A press this far from a line is on it, in px: 24 px across. */
const PRESS_PX = 12;
/** Two ways' marks nearer than this are one ferry's. */
const SAME_FERRY_M = 2_000;

/** One mark for each ferry, whichever ways ride it. */
export function ferryMarks(ways: readonly DrawnWay[]): LonLat[] {
  const marks: LonLat[] = [];
  for (const boat of ways.flatMap((way) => way.boats)) if (!marks.some((mark) => haversineM(mark, boat) < SAME_FERRY_M)) marks.push(boat);
  return marks;
}

export function longWaysData(ways: readonly DrawnWay[], chosen: number, dark = darkMapOn()) {
  return {
    type: "FeatureCollection",
    features: ways.map(({ n, line }) => ({ type: "Feature", properties: { n, color: wayColor(n, dark), chosen: n === chosen }, geometry: { type: "LineString", coordinates: line } })),
  };
}

export interface LongWaysProps {
  getMap: () => MapLibreMap | null;
  ways: readonly DrawnWay[];
  chosen: number;
  /** Null once a way is picked: a press is the map's again. */
  onChoose: ((n: number) => void) | null;
}

export function LongWaysOverlay({ getMap, ways, chosen, onChoose }: LongWaysProps) {
  const style = useStressStyle();
  useMap(getMap, (map) => setSource(map, LONG_WAYS_SOURCE, longWaysData(ways, chosen)), [ways, chosen, style]);
  useMap(
    getMap,
    (map) => {
      const edge = darkMapOn() ? "#111827" : "#ffffff";
      const layout = { "line-join": "round", "line-cap": "round", "line-sort-key": ["case", ["get", "chosen"], 1, 0] };
      const add = (id: string, paint: object) => map.addLayer({ id, type: "line", source: LONG_WAYS_SOURCE, layout, paint } as never, firstBaseLabel(map.getStyle().layers as never));
      add(LONG_WAYS_CASING, { "line-color": edge, "line-width": ["case", ["get", "chosen"], 10, 6] });
      add(LONG_WAYS_LINE, { "line-color": ["get", "color"], "line-width": ["case", ["get", "chosen"], 6, 3] });
      return () => {
        for (const id of [LONG_WAYS_LINE, LONG_WAYS_CASING]) if (map.getLayer(id)) map.removeLayer(id);
      };
    },
    [style],
  );
  useMap(
    getMap,
    (map) => {
      const marks = ferryMarks(ways).map((at) => {
        const element = document.createElement("div");
        element.className = "long-trip-ferry";
        // The card says which ways ride ferries.
        element.setAttribute("aria-hidden", "true");
        element.innerHTML = `<svg viewBox="0 0 24 24">${ICON_PATHS.ferry}</svg>`;
        return new Marker({ element, anchor: "center" }).setLngLat(at).addTo(map);
      });
      return () => marks.forEach((mark) => mark.remove());
    },
    [ways],
  );
  useMap(
    getMap,
    (map) => {
      if (!onChoose) return;
      const at = ({ x, y }: { x: number; y: number }): number | null => {
        if (!map.getLayer(LONG_WAYS_LINE)) return null;
        // A stop's dot on the line opens its own card.
        const dots = [...stopLayers].filter((id) => map.getLayer(id));
        if (dots.length > 0 && map.queryRenderedFeatures([x, y], { layers: dots }).length > 0) return null;
        // The nearest: a wider box each time, the line on top first.
        for (const px of [2, PRESS_PX / 2, PRESS_PX]) {
          const [found] = map.queryRenderedFeatures([[x - px, y - px], [x + px, y + px]], { layers: [LONG_WAYS_LINE] });
          if (found) return found.properties.n as number;
        }
        return null;
      };
      // A press on a line is not also a new point on the map.
      const taken = (point: { x: number; y: number }) => at(point) !== null;
      const onClick = (event: MapMouseEvent) => {
        const n = at(event.point);
        if (n !== null) onChoose(n);
      };
      map.on("click", onClick);
      stopPresses.add(taken);
      return () => {
        map.off("click", onClick);
        stopPresses.delete(taken);
      };
    },
    [onChoose],
  );
  // Gone with the card. Its layers go first (the effect above).
  useMap(
    getMap,
    (map) => () => {
      if (map.getSource(LONG_WAYS_SOURCE)) map.removeSource(LONG_WAYS_SOURCE);
    },
    [],
  );
  return null;
}
