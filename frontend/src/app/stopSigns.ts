// A small set of stops with an icon of their own, on the map in every mode with no switch: the Planet Walk's planets
// (PlanetWalkOverlay.ts) and DC's boundary stones (BoundaryStonesOverlay.ts). A press opens the stop's card.
import type { Map as MapLibreMap } from "maplibre-gl";
import type { LonLat } from "../lib/geo.ts";
import { MAP_LABEL_FONT } from "../lib/mapGlyphs.ts";
import { signPixelRatio } from "../lib/mtbSigns.ts";
import { ROUTE_NAME_LAYER_ID } from "../lib/routeNames.ts";
import { ROUTE_LINE_LAYERS } from "../lib/routeTrailLayers.ts";
import type { Raster } from "../lib/stationIcons.ts";
import type { StopActionFor, StopCardWords } from "../lib/stopCard.ts";
import { MTB_SIGN, ROAD_LABEL, TRAIL_LABEL_LAYER_ID, accessibilityOn, darkMapOn } from "../stressStyle.js";
import { useStressStyle } from "../useStressStyle.ts";
import { closeStopCard, openStopCard, setSource, useMap } from "./mapOverlay.ts";
import { onSignPress } from "./signPress.ts";

export interface StopSigns {
  /** The layer's and its source's id. */
  layer: string;
  /** The icon's size, in CSS px. */
  px: number;
  minZoom: number;
  nameMinZoom: number;
  filter?: unknown;
  /** Each point's `icon` is one of `icons`, its `name` the label. */
  geoJson: () => object;
  icons: readonly string[];
  draw: (icon: string, pixelRatio: number, scale: number) => Raster;
  /** `noRide`: no Ride here. */
  card: (id: string, riding: boolean) => { at: LonLat; words: StopCardWords; noRide?: boolean } | null;
}

export interface StopSignsProps {
  getMap: () => MapLibreMap | null;
  riding: boolean;
  actionFor: StopActionFor;
}

export function stopSignsLayer({ layer, px, minZoom, nameMinZoom, filter }: StopSigns, dark = darkMapOn(), strong = accessibilityOn()) {
  const size = strong ? 18 : 14;
  return {
    id: layer,
    type: "symbol",
    source: layer,
    minzoom: minZoom,
    ...(filter ? { filter } : {}),
    layout: {
      "icon-image": ["concat", `${layer}-`, ["get", "icon"], strong ? "-strong" : ""],
      "icon-allow-overlap": true,
      // They hide nothing: a fountain beside one keeps its icon.
      "icon-ignore-placement": true,
      "text-ignore-placement": true,
      "icon-padding": 0,
      "text-field": ["step", ["zoom"], "", nameMinZoom, ["get", "name"]],
      "text-font": [MAP_LABEL_FONT],
      "text-size": size,
      "text-variable-anchor": ["left", "right", "top", "bottom"],
      "text-radial-offset": ((px / 2) * (strong ? MTB_SIGN.strongScale : 1) + 1) / size,
      "text-justify": "auto",
      "text-optional": true,
    },
    paint: { "text-color": dark ? "#ffffff" : "#1f2937", "text-halo-color": dark ? ROAD_LABEL.darkHalo : ROAD_LABEL.halo, "text-halo-width": strong ? 4 : 2.5 },
  };
}

export function useStopSigns(signs: StopSigns, { getMap, riding, actionFor }: StopSignsProps): void {
  const style = useStressStyle();
  const { layer } = signs;
  useMap(
    getMap,
    (map) => {
      const strong = accessibilityOn();
      for (const icon of signs.icons) {
        const id = `${layer}-${icon}${strong ? "-strong" : ""}`;
        if (map.hasImage(id)) continue;
        const { pixelRatio, ...image } = signs.draw(icon, signPixelRatio(), strong ? MTB_SIGN.strongScale : 1);
        map.addImage(id, image, { pixelRatio });
      }
      setSource(map, layer, signs.geoJson());
      if (map.getLayer(layer)) map.removeLayer(layer);
      // Over the trails' and the route's names. A ride has those lifted (lib/rideLabelOrder.ts), so then over the route's
      // line; and a ride's start or end never moves the signs, since a lifted name goes home to its place under them.
      const under = riding ? ROUTE_LINE_LAYERS : [...ROUTE_LINE_LAYERS, ROUTE_NAME_LAYER_ID, TRAIL_LABEL_LAYER_ID];
      const order = map.getLayersOrder();
      const top = Math.max(...under.map((line) => order.indexOf(line)));
      map.addLayer(stopSignsLayer(signs) as never, top < 0 ? undefined : order[top + 1]);
    },
    [style],
  );
  useMap(
    getMap,
    (map) => {
      const radius = (signs.px / 2) * (accessibilityOn() ? MTB_SIGN.strongScale : 1);
      const offPress = onSignPress(map, { layer, names: layer, slop: 8, off: (dx, dy) => Math.max(Math.hypot(dx, dy) - radius, 0) }, (id) => {
        const card = signs.card(id, riding);
        if (card) openStopCard(map, card.at, card.words, card.noRide ? null : actionFor(card.at, card.words.title), false, layer);
      });
      return () => {
        offPress();
        closeStopCard(layer);
      };
    },
    [style, riding, actionFor],
  );
}
