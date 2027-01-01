// The ghost bikes on the map (lib/ghostBikes.ts): part of the map, with no switch, in every mode. Code and data wait
// until the map is first close enough to show them (app/wildernessNear.ts GhostBikes). Over the route's line, as the
// water and the campsites are, since most stand at the road's edge. The file has every area's, served yet or not; those
// on this map are drawn and listed.
import { useEffect, useState } from "react";
import type { Map as MapLibreMap } from "maplibre-gl";
import ghostBikesUrl from "../amenity-data/ghost-bikes.json?url&no-inline";
import { GHOST_BIKES_LAYER, GHOST_BIKES_SOURCE_ID, ghostBikeIcon, ghostBikeWords, ghostBikesGeoJson, ghostBikesLayer, ghostImage, ghostSpotRows, offGhostBike, parseGhostBikes, type GhostBike } from "../lib/ghostBikes.ts";
import { signPixelRatio } from "../lib/mtbSigns.ts";
import { ROUTE_LINE_LAYERS } from "../lib/routeTrailLayers.ts";
import { insideCoverage, untilAreasKnown, type LonLat } from "../lib/geo.ts";
import type { SpotRow } from "../lib/spotNearby.ts";
import { MTB_SIGN, accessibilityOn } from "../stressStyle.js";
import { useStressStyle } from "../useStressStyle.ts";
import { closeStopCard, openStopCard, setSource, useMap } from "./mapOverlay.ts";
import { onSignPress } from "./signPress.ts";

async function loadGhostBikes(): Promise<GhostBike[] | null> {
  try {
    const response = await fetch(ghostBikesUrl);
    const bikes = response.ok ? parseGhostBikes(await response.json()) : null;
    if (!bikes) return null;
    await untilAreasKnown();
    return bikes.filter(({ x, y }) => insideCoverage([x, y]));
  } catch {
    return null;
  }
}

export async function ghostRowsNear(from: LonLat): Promise<SpotRow[]> {
  return ghostSpotRows((await loadGhostBikes()) ?? [], from);
}

/** `riding`: the card is the name and what it is, nothing to read on the move. Never "Ride here": it is no destination. */
export function GhostBikesOverlay({ getMap, riding }: { getMap: () => MapLibreMap | null; riding: boolean }) {
  const [bikes, setBikes] = useState<GhostBike[] | null>(null);
  const style = useStressStyle();
  useEffect(() => {
    if (bikes) return;
    let live = true;
    const ask = () => void loadGhostBikes().then((found) => live && found && setBikes(found));
    ask();
    // No signal: asked for again when the phone is back online.
    window.addEventListener("online", ask);
    return () => {
      live = false;
      window.removeEventListener("online", ask);
    };
  }, [bikes]);
  useMap(
    getMap,
    (map) => {
      if (!bikes) return;
      const strong = accessibilityOn();
      const scale = strong ? MTB_SIGN.strongScale : 1;
      for (const gone of [false, true]) {
        if (map.hasImage(ghostImage(strong, gone))) continue;
        const { pixelRatio, ...image } = ghostBikeIcon(signPixelRatio(), scale, gone);
        map.addImage(ghostImage(strong, gone), image, { pixelRatio });
      }
      setSource(map, GHOST_BIKES_SOURCE_ID, ghostBikesGeoJson(bikes));
      if (map.getLayer(GHOST_BIKES_LAYER)) map.removeLayer(GHOST_BIKES_LAYER);
      // Just over the route's line, as lib/waterRestrooms.ts waterLayerBefore (importing it would split App's chunk).
      const order = map.getLayersOrder();
      const top = Math.max(...ROUTE_LINE_LAYERS.map((line) => order.indexOf(line)));
      map.addLayer(ghostBikesLayer() as never, top < 0 ? undefined : order[top + 1]);
      const offPress = onSignPress(map, { layer: GHOST_BIKES_LAYER, names: GHOST_BIKES_LAYER, slop: 10, off: (dx, dy) => offGhostBike(dx, dy) }, (id) => {
        const bike = bikes.find((b) => b.id === id);
        if (bike) openStopCard(map, [bike.x, bike.y], ghostBikeWords(bike, riding), null, false, GHOST_BIKES_LAYER);
      });
      return () => {
        offPress();
        closeStopCard(GHOST_BIKES_LAYER);
      };
    },
    [bikes, style, riding],
  );
  return null;
}
