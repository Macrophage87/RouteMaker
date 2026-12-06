// Riders' snow and ice reports on the map (lib/winterMarks.ts; the owner, 2026-12-06): drawn while this is mounted (the
// ice card before a ride, Ride during one), asked again when the map comes to rest somewhere new, every few minutes,
// and when `again` changes (the rider's own report just sent). A press on a badge gives its words (mapOverlay tapCard).
import { useEffect, useState } from "react";
import type { Map as MapLibreMap } from "maplibre-gl";
import { cardLayer, setSource, tapCard, useMap } from "./mapOverlay.ts";
import { loadWinterMarks, winterMarkIcon, winterMarkIconId, winterMarksGeoJson, winterMarksLayer, winterMarkWords, WINTER_MARKS_LAYER, WINTER_MARKS_SOURCE, type WinterMark } from "../lib/winterMarks.ts";

/** How often the marks are asked again with the map at rest, milliseconds. */
export const WINTER_MARKS_EVERY_MS = 5 * 60_000;
/** How far past the view's edges the box asked reaches, as a share of the view. */
const PAD = 0.5;

export function WinterMarks({ getMap, again = 0 }: { getMap: () => MapLibreMap | null; again?: number }) {
  const origin = window.location.origin;
  const [marks, setMarks] = useState<WinterMark[] | null>(null);
  // Asking: on mount, on each rest of the map, on a timer.
  useMap(
    getMap,
    (map) => {
      let live = true;
      const ask = () => {
        const b = map.getBounds();
        const w = (b.getEast() - b.getWest()) * PAD;
        const h = (b.getNorth() - b.getSouth()) * PAD;
        void loadWinterMarks(origin, { west: b.getWest() - w, south: b.getSouth() - h, east: b.getEast() + w, north: b.getNorth() + h }).then((found) => {
          if (live && found) setMarks(found);
        });
      };
      ask();
      map.on("moveend", ask);
      const timer = window.setInterval(ask, WINTER_MARKS_EVERY_MS);
      return () => {
        live = false;
        map.off("moveend", ask);
        window.clearInterval(timer);
      };
    },
    [origin, again],
  );
  // Drawing.
  useMap(
    getMap,
    (map) => {
      if (!marks) return;
      const ratio = Math.min(Math.max(globalThis.devicePixelRatio || 1, 1), 3);
      for (const level of [1, 2, 3, 4, 5]) {
        if (map.hasImage(winterMarkIconId(level))) continue;
        const { pixelRatio, ...image } = winterMarkIcon(level, ratio);
        map.addImage(winterMarkIconId(level), image, { pixelRatio });
      }
      setSource(map, WINTER_MARKS_SOURCE, winterMarksGeoJson(marks));
      if (!map.getLayer(WINTER_MARKS_LAYER)) map.addLayer(winterMarksLayer() as never);
      map.setLayoutProperty(WINTER_MARKS_LAYER, "visibility", "visible");
      const offCard = tapCard(map, WINTER_MARKS_LAYER, (id) => {
        const mark = marks[Number(id)];
        return mark ? winterMarkWords(mark) : null;
      });
      // A press on a badge is the badge's, never a point or the destination (MapView's main click).
      const offLayer = cardLayer(map, WINTER_MARKS_LAYER, () => {});
      return () => {
        offCard();
        offLayer();
      };
    },
    [marks],
  );
  // Gone with the part that showed them.
  useEffect(
    () => () => {
      const map = getMap();
      if (map?.getLayer(WINTER_MARKS_LAYER)) map.setLayoutProperty(WINTER_MARKS_LAYER, "visibility", "none");
    },
    [getMap],
  );
  return null;
}
