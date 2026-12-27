// The Places to see layer on the map (lib/placeSigns.ts), code loaded the first time its switch is on: a sign at each
// best-known place, "+N" for the others close by. A press on one place opens its card, never a route by itself; a press
// on a sign with "+N" zooms in to where it splits. Under the route, as the repair stands are.
import { useMemo } from "react";
import type { Map as MapLibreMap } from "maplibre-gl";
import type { SightPlace } from "../lib/places.ts";
import { PLACES_LAYER, PLACES_SOURCE_ID, PLACE_NAME_LAYER, PLACE_TAG_LAYER, SIGN_PX, addPlaceImages, offSign, placeSignLayers, signZoom, signsByZoom, signsGeoJson, splitCamera } from "../lib/placeSigns.ts";
import { signPixelRatio } from "../lib/mtbSigns.ts";
import { ROUTE_BOTTOM_LAYER } from "../lib/railLayer.ts";
import type { StopActionFor, StopCardWords } from "../lib/stopCard.ts";
import { accessibilityOn } from "../stressStyle.js";
import { useStressStyle } from "../useStressStyle.ts";
import { closeStopCard, openStopCard, setSource, useMap } from "./mapOverlay.ts";
import { onSignPress } from "./signPress.ts";

const LAYERS = [PLACE_NAME_LAYER, PLACE_TAG_LAYER, PLACES_LAYER];

export interface PlacesOverlayProps {
  getMap: () => MapLibreMap | null;
  places: readonly SightPlace[] | null;
  on: boolean;
  /** A place's card (lib/stopWords.ts sightWords), given by App: imported here, it would split App's chunk. */
  words: (place: SightPlace, at: Date) => StopCardWords;
  actionFor: StopActionFor;
  /** The map's part clear of the panel and the sheet (App framePadding). */
  framePadding: () => { top: number; bottom: number; left: number; right: number };
}

export function PlacesOverlay({ getMap, places, on, words, actionFor, framePadding }: PlacesOverlayProps) {
  // The accessibility switch and the dark map change how the signs are drawn.
  const style = useStressStyle();
  const strong = accessibilityOn();
  const signsAt = useMemo(() => signsByZoom(places ?? [], strong), [places, strong]);
  const shown = on && places !== null && places.length > 0;
  useMap(
    getMap,
    (map) => {
      if (!shown) return;
      addPlaceImages(map, signPixelRatio());
      let drawn = -1;
      const draw = () => {
        const zoom = signZoom(map.getZoom());
        if (zoom === drawn) return;
        drawn = zoom;
        setSource(map, PLACES_SOURCE_ID, signsGeoJson(signsAt(zoom), zoom, strong));
      };
      draw();
      for (const id of LAYERS) if (map.getLayer(id)) map.removeLayer(id);
      const before = map.getLayer(ROUTE_BOTTOM_LAYER) ? ROUTE_BOTTOM_LAYER : undefined;
      for (const layer of placeSignLayers(PLACES_LAYER, PLACES_SOURCE_ID)) map.addLayer(layer as never, before);
      map.on("zoom", draw);
      const offPress = onSignPress(
        map,
        { layer: PLACES_LAYER, parts: [PLACE_TAG_LAYER], names: PLACE_NAME_LAYER, slop: (44 - SIGN_PX) / 2, off: (dx, dy, p) => offSign(dx, dy, typeof p.more === "string" ? p.more : "") },
        (id) => {
          const sign = signsAt(drawn).find((s) => s.place.id === id);
          if (!sign) return;
          if (sign.others.length > 0) {
            closeStopCard();
            const { clientWidth, clientHeight } = map.getContainer();
            const padding = framePadding();
            const view = { width: clientWidth - padding.left - padding.right, height: clientHeight - padding.top - padding.bottom };
            // Moved by offset, not padding: easeTo leaves its padding on the map, and the next fitBounds adds its own to it.
            const offset: [number, number] = [(padding.left - padding.right) / 2, (padding.top - padding.bottom) / 2];
            map.easeTo({ ...splitCamera(sign, map.getZoom(), signsAt, view), padding: { top: 0, bottom: 0, left: 0, right: 0 }, offset, duration: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 600 });
            return;
          }
          const { place } = sign;
          openStopCard(map, [place.lon, place.lat], words(place, new Date()), actionFor([place.lon, place.lat], place.name), false, PLACES_LAYER);
        },
      );
      return () => {
        map.off("zoom", draw);
        offPress();
        closeStopCard(PLACES_LAYER);
        for (const id of LAYERS) if (map.getLayer(id)) map.removeLayer(id);
      };
    },
    [shown, signsAt, style, words, actionFor, framePadding],
  );
  return null;
}
