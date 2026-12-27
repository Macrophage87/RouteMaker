// The Planet Walk's Sun and planets on the map (lib/planetWalk.ts): part of the map, with no switch, in every mode. A press opens the planet's card, with Ride here as at other stops.
import type { Map as MapLibreMap } from "maplibre-gl";
import { MAP_LABEL_FONT } from "../lib/mapGlyphs.ts";
import { signPixelRatio } from "../lib/mtbSigns.ts";
import { PLANET_PX, WALK_STOPS, planetIcon, walkGeoJson, walkWords } from "../lib/planetWalk.ts";
import { ROUTE_LINE_LAYERS } from "../lib/routeTrailLayers.ts";
import type { StopActionFor } from "../lib/stopCard.ts";
import { MTB_SIGN, ROAD_LABEL, TRAIL_LABEL_LAYER_ID, accessibilityOn, darkMapOn } from "../stressStyle.js";
import { ROUTE_NAME_LAYER_ID } from "../lib/routeNames.ts";
import { useStressStyle } from "../useStressStyle.ts";
import { closeStopCard, openStopCard, setSource, useMap } from "./mapOverlay.ts";
import { PLANETS_LAYER, onSignPress } from "./signPress.ts";

export { walkSpotRows } from "../lib/planetWalk.ts";

export const PLANETS_MIN_ZOOM = 13;
/** Mercury to Mars from here: further out they would lie on the Sun. */
export const INNER_MIN_ZOOM = 15;
const NAME_MIN_ZOOM = 16;

const planetImage = (id: string, strong: boolean) => `planet-${id}${strong ? "-strong" : ""}`;

export function planetsLayer(dark = darkMapOn(), strong = accessibilityOn()) {
  const size = strong ? 18 : 14;
  return {
    id: PLANETS_LAYER,
    type: "symbol",
    source: PLANETS_LAYER,
    minzoom: PLANETS_MIN_ZOOM,
    filter: ["step", ["zoom"], ["!", ["get", "inner"]], INNER_MIN_ZOOM, true],
    layout: {
      "icon-image": ["concat", "planet-", ["get", "id"], strong ? "-strong" : ""],
      "icon-allow-overlap": true,
      // An egg hides nothing: a fountain beside Pluto keeps its icon.
      "icon-ignore-placement": true,
      "text-ignore-placement": true,
      "icon-padding": 0,
      "text-field": ["step", ["zoom"], "", NAME_MIN_ZOOM, ["get", "name"]],
      "text-font": [MAP_LABEL_FONT],
      "text-size": size,
      "text-variable-anchor": ["left", "right", "top", "bottom"],
      "text-radial-offset": ((PLANET_PX / 2) * (strong ? MTB_SIGN.strongScale : 1) + 1) / size,
      "text-justify": "auto",
      "text-optional": true,
    },
    paint: { "text-color": dark ? "#ffffff" : "#1f2937", "text-halo-color": dark ? ROAD_LABEL.darkHalo : ROAD_LABEL.halo, "text-halo-width": strong ? 4 : 2.5 },
  };
}

export interface PlanetWalkProps {
  getMap: () => MapLibreMap | null;
  riding: boolean;
  actionFor: StopActionFor;
}

export function PlanetWalkOverlay({ getMap, riding, actionFor }: PlanetWalkProps) {
  const style = useStressStyle();
  useMap(
    getMap,
    (map) => {
      const strong = accessibilityOn();
      const scale = strong ? MTB_SIGN.strongScale : 1;
      for (const { id } of WALK_STOPS) {
        if (map.hasImage(planetImage(id, strong))) continue;
        const { pixelRatio, ...image } = planetIcon(id, signPixelRatio(), scale);
        map.addImage(planetImage(id, strong), image, { pixelRatio });
      }
      setSource(map, PLANETS_LAYER, walkGeoJson());
      if (map.getLayer(PLANETS_LAYER)) map.removeLayer(PLANETS_LAYER);
      // Over the trail's and the route's names. A ride has those lifted (lib/rideLabelOrder.ts), so then over the route's
      // line; and a ride's start or end never moves the planets, since a lifted name goes home to its place under them.
      const under = riding ? ROUTE_LINE_LAYERS : [...ROUTE_LINE_LAYERS, ROUTE_NAME_LAYER_ID, TRAIL_LABEL_LAYER_ID];
      const order = map.getLayersOrder();
      const top = Math.max(...under.map((line) => order.indexOf(line)));
      map.addLayer(planetsLayer() as never, top < 0 ? undefined : order[top + 1]);
    },
    [style],
  );
  useMap(
    getMap,
    (map) => {
      const radius = (PLANET_PX / 2) * (accessibilityOn() ? MTB_SIGN.strongScale : 1);
      const offPress = onSignPress(map, { layer: PLANETS_LAYER, names: PLANETS_LAYER, slop: 8, off: (dx, dy) => Math.max(Math.hypot(dx, dy) - radius, 0) }, (id) => {
        const stop = WALK_STOPS.find((s) => s.id === id);
        if (stop) openStopCard(map, stop.at, walkWords(stop, riding), actionFor(stop.at, stop.name), false, PLANETS_LAYER);
      });
      return () => {
        offPress();
        closeStopCard(PLANETS_LAYER);
      };
    },
    [style, riding, actionFor],
  );
  return null;
}
