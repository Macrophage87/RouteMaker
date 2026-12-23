// The Campsites layer on the map (lib/campsites.ts): loaded, code and data, the first time its switch is on, and drawn
// in Go, Plan, Ride and Roam alike, over the route's line as the water is (a site is a few feet off the towpath). A
// press opens the site's card (lib/stopCard.ts), never a route by itself.
import { useEffect, useState } from "react";
import type { Map as MapLibreMap } from "maplibre-gl";
import { campsiteIcon, campsitePoint, campsitesGeoJson, campsitesLayer, campsiteWords, CAMPSITE_ICON_ID, CAMPSITES_LAYER, CAMPSITES_SOURCE_ID, loadCampsites, type Campsite } from "../lib/campsites.ts";
import { ROUTE_LINE_LAYERS } from "../lib/routeTrailLayers.ts";
import type { StopActionFor } from "../lib/stopCard.ts";
import { WATER_LAYER, waterLayerBefore } from "../lib/waterRestrooms.ts";
import { setSource, stopCard, useMap } from "./mapOverlay.ts";

export interface CampsitesOverlayProps {
  getMap: () => MapLibreMap | null;
  /** The data file's address. */
  url: string;
  on: boolean;
  pixelRatio: number;
  actionFor: StopActionFor;
  /** Whether the file could not be had, for the switch's status line. */
  onMissing: (missing: boolean) => void;
}

export function CampsitesOverlay({ getMap, url, on, pixelRatio, actionFor, onMissing }: CampsitesOverlayProps) {
  const [campsites, setCampsites] = useState<Campsite[] | null>(null);
  const needed = on && campsites === null;
  useEffect(() => {
    if (!needed) return;
    let live = true;
    const ask = () =>
      void loadCampsites(url).then((data) => {
        if (!live) return;
        setCampsites(data);
        onMissing(data === null);
      });
    ask();
    // Turned on with no signal: asked for again when the phone is back online.
    window.addEventListener("online", ask);
    return () => {
      live = false;
      window.removeEventListener("online", ask);
    };
  }, [needed, url, onMissing]);
  useMap(
    getMap,
    (map) => {
      if (!campsites) return;
      if (!map.hasImage(CAMPSITE_ICON_ID)) {
        const { pixelRatio: ratio, ...image } = campsiteIcon(pixelRatio);
        map.addImage(CAMPSITE_ICON_ID, image, { pixelRatio: ratio });
      }
      setSource(map, CAMPSITES_SOURCE_ID, campsitesGeoJson(campsites));
      // Over the water's icons too: the higher layer is placed first, and a site's own well would hide its tent.
      if (!map.getLayer(CAMPSITES_LAYER)) map.addLayer(campsitesLayer() as never, waterLayerBefore(map.getLayersOrder(), [...ROUTE_LINE_LAYERS, WATER_LAYER]));
      map.setLayoutProperty(CAMPSITES_LAYER, "visibility", on ? "visible" : "none");
      const byId = new Map(campsites.map((c) => [c.id, c]));
      return stopCard(
        map,
        CAMPSITES_LAYER,
        (id) => {
          const c = byId.get(id);
          return c ? { point: campsitePoint(c), words: campsiteWords(c, new Date()) } : null;
        },
        actionFor,
      );
    },
    [campsites, on, pixelRatio, actionFor],
  );
  return null;
}
