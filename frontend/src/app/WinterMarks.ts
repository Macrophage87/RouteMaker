// Riders' snow and ice reports on the map (lib/winterMarks.ts; the owner, 2026-12-06): drawn while this is mounted
// (App mounts one while ice or snow is possible, before a ride and during it), asked again when the map comes to rest
// outside the box last asked (a ride's map moves with every fix, and must not ask with each), every few minutes, and
// when a report has just been sent (WINTER_SENT_EVENT). A press on a badge gives its words (mapOverlay tapCard).
// In a DC snow storm the same asking brings DC's plow status (lib/plowLines.ts), drawn under the route.
import { useEffect, useState } from "react";
import type { Map as MapLibreMap } from "maplibre-gl";
import { cardLayer, setSource, tapCard, useMap } from "./mapOverlay.ts";
import { ROUTE_BOTTOM_LAYER } from "../lib/railLayer.ts";
import {
  loadPlowStatus,
  plowGeoJson,
  plowLayers,
  PLOW_SOURCE,
  type PlowStatus,
} from "../lib/plowLines.ts";
import { WINTER_SENT_EVENT } from "../lib/winterLevels.ts";
import {
  loadWinterMarks,
  winterMarkIcon,
  winterMarkIconId,
  winterMarksGeoJson,
  winterMarksLayer,
  winterMarkWords,
  WINTER_MARKS_LAYER,
  WINTER_MARKS_SOURCE,
  type WinterMark,
} from "../lib/winterMarks.ts";

/** How often the marks are asked again with the map at rest, milliseconds. */
export const WINTER_MARKS_EVERY_MS = 5 * 60_000;
/** How far past the view's edges the box asked reaches, as a share of the view. */
const PAD = 0.5;

export function WinterMarks({ getMap }: { getMap: () => MapLibreMap | null }) {
  const origin = window.location.origin;
  const [marks, setMarks] = useState<WinterMark[] | null>(null);
  const [plows, setPlows] = useState<PlowStatus | null>(null);
  // Asking: on mount, on each rest of the map, on a timer.
  useMap(
    getMap,
    (map) => {
      let live = true;
      let asked: {
        west: number;
        south: number;
        east: number;
        north: number;
      } | null = null;
      const ask = () => {
        const b = map.getBounds();
        const w = (b.getEast() - b.getWest()) * PAD;
        const h = (b.getNorth() - b.getSouth()) * PAD;
        asked = {
          west: b.getWest() - w,
          south: b.getSouth() - h,
          east: b.getEast() + w,
          north: b.getNorth() + h,
        };
        void loadWinterMarks(origin, asked).then((found) => {
          // The same answer again changes nothing: an open card stays open.
          if (live && found)
            setMarks((had) =>
              JSON.stringify(had) === JSON.stringify(found) ? had : found,
            );
        });
        void loadPlowStatus(origin, asked).then((found) => {
          if (live && found)
            setPlows((had) =>
              JSON.stringify(had) === JSON.stringify(found) ? had : found,
            );
        });
      };
      // The map at rest: asked only once the view has left the box last asked.
      const moved = () => {
        const b = map.getBounds();
        if (
          !asked ||
          b.getWest() < asked.west ||
          b.getEast() > asked.east ||
          b.getSouth() < asked.south ||
          b.getNorth() > asked.north
        )
          ask();
      };
      ask();
      map.on("moveend", moved);
      window.addEventListener(WINTER_SENT_EVENT, ask);
      const timer = window.setInterval(() => {
        if (document.visibilityState !== "hidden") ask();
      }, WINTER_MARKS_EVERY_MS);
      return () => {
        live = false;
        map.off("moveend", moved);
        window.removeEventListener(WINTER_SENT_EVENT, ask);
        window.clearInterval(timer);
      };
    },
    [origin],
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
      if (!map.getLayer(WINTER_MARKS_LAYER))
        map.addLayer(winterMarksLayer() as never);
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
  // DC's plow status, in a storm only, under the route. No press of its own: a press on a street stays the map's.
  useMap(
    getMap,
    (map) => {
      const layers = plowLayers();
      if (!plows?.storm) {
        for (const layer of layers)
          if (map.getLayer(String(layer.id)))
            map.setLayoutProperty(String(layer.id), "visibility", "none");
        return;
      }
      setSource(map, PLOW_SOURCE, plowGeoJson(plows));
      const below = map.getLayer(ROUTE_BOTTOM_LAYER)
        ? ROUTE_BOTTOM_LAYER
        : undefined;
      for (const layer of layers) {
        const id = String(layer.id);
        if (!map.getLayer(id)) map.addLayer(layer as never, below);
        map.setLayoutProperty(id, "visibility", "visible");
      }
    },
    [plows],
  );
  // Gone with the part that showed them.
  useEffect(
    () => () => {
      const map = getMap();
      if (map?.getLayer(WINTER_MARKS_LAYER))
        map.setLayoutProperty(WINTER_MARKS_LAYER, "visibility", "none");
      for (const layer of plowLayers())
        if (map?.getLayer(String(layer.id)))
          map.setLayoutProperty(String(layer.id), "visibility", "none");
    },
    [getMap],
  );
  return null;
}
