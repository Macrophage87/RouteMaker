// Riders' snow and ice reports on the map (lib/winterMarks.ts; the owner, 2026-12-06): drawn while this is mounted
// (App mounts one while ice or snow is possible, before a ride and during it), asked again when the map comes to rest
// outside the box last asked (a ride's map moves with every fix, and must not ask with each), every few minutes, and
// when a report has just been sent (WINTER_SENT_EVENT). A press on a badge gives its words (mapOverlay tapCard).
// In a DC snow storm the same asking brings DC's plow status (lib/plowLines.ts), drawn under Go's routes.
import { useEffect, useState } from "react";
import type { Map as MapLibreMap } from "maplibre-gl";
import { cardLayer, setSource, tapCard, useMap } from "./mapOverlay.ts";
import { WINTER_SENT_EVENT } from "../lib/winterLevels.ts";
import { ROUTE_BOTTOM_LAYER } from "../lib/railLayer.ts";
import { loadPlowStatus, plowFlakeIcon, plowGeoJson, plowLayerIds, plowLayers, plowTruckIcon, PLOW_FLAKE_ICON, PLOW_TRUCK_ICON, PLOW_SHADOW_LAYER, PLOW_SOURCE, type PlowStatus } from "../lib/plowLines.ts";
import { loadWinterMarks, winterMarkIcon, winterMarkIconId, winterMarksGeoJson, winterMarksLayer, winterMarkWords, WINTER_MARKS_LAYER, WINTER_MARKS_SOURCE, type WinterMark } from "../lib/winterMarks.ts";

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
      let asked: { west: number; south: number; east: number; north: number } | null = null;
      // The box the plow status answered: narrower than `asked` when the view is wide (routemaker/plowed.py SHOWN_SPAN_DEG).
      let plowBox: number[] | null = null;
      const ask = () => {
        const b = map.getBounds();
        const w = (b.getEast() - b.getWest()) * PAD;
        const h = (b.getNorth() - b.getSouth()) * PAD;
        asked = { west: b.getWest() - w, south: b.getSouth() - h, east: b.getEast() + w, north: b.getNorth() + h };
        void loadWinterMarks(origin, asked).then((found) => {
          // The same answer again changes nothing: an open card stays open.
          if (live && found) setMarks((had) => (JSON.stringify(had) === JSON.stringify(found) ? had : found));
        });
        void loadPlowStatus(origin, asked).then((found) => {
          if (!live || !found) return;
          plowBox = found.storm && found.box ? found.box : null;
          setPlows((had) => (JSON.stringify(had) === JSON.stringify(found) ? had : found));
        });
      };
      // The map at rest: asked only once the view has left the box last asked.
      const moved = () => {
        const b = map.getBounds();
        const out = (w: number, s: number, e: number, n: number) => b.getWest() < w || b.getSouth() < s || b.getEast() > e || b.getNorth() > n;
        if (!asked || out(asked.west, asked.south, asked.east, asked.north) || (plowBox && out(plowBox[0], plowBox[1], plowBox[2], plowBox[3]))) ask();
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
  // DC's plow status, in a storm only: a shadow under the stress colours, snowflakes over them. No press of its own:
  // a press on a street stays the map's.
  useMap(
    getMap,
    (map) => {
      const ids = plowLayerIds();
      if (!plows?.storm) {
        for (const id of ids) if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", "none");
        return;
      }
      setSource(map, PLOW_SOURCE, plowGeoJson(plows));
      const ratio = Math.min(Math.max(globalThis.devicePixelRatio || 1, 1), 3);
      for (const [id, draw] of [[PLOW_FLAKE_ICON, plowFlakeIcon], [PLOW_TRUCK_ICON, plowTruckIcon]] as const) {
        if (map.hasImage(id)) continue;
        const { pixelRatio, ...image } = draw(ratio);
        map.addImage(id, image, { pixelRatio });
      }
      const { shadow, over } = plowLayers();
      // The shadow under the lowest stress line, so the colour sits on it; the flakes under the closed streets' casing
      // (closureMap.ts CLOSURE_LINE_LAYERS[0]), which sits under the street names (closuresUnderNames), else under Go's
      // other routes (routeChoice.ts CHOICE_CASING_LAYER), else the route. Named here: importing them costs the first load.
      const stress = map.getStyle?.()?.layers?.find((layer) => layer.id.startsWith("stress-"))?.id;
      const below = ["closure-casing", "route-choice-casing", ROUTE_BOTTOM_LAYER].find((id) => map.getLayer(id));
      if (!map.getLayer(PLOW_SHADOW_LAYER)) map.addLayer(shadow as never, stress ?? below);
      for (const layer of over) if (!map.getLayer(String(layer.id))) map.addLayer(layer as never, below);
      for (const id of ids) map.setLayoutProperty(id, "visibility", "visible");
    },
    [plows],
  );
  // Gone with the part that showed them.
  useEffect(
    () => () => {
      const map = getMap();
      if (map?.getLayer(WINTER_MARKS_LAYER)) map.setLayoutProperty(WINTER_MARKS_LAYER, "visibility", "none");
      for (const id of plowLayerIds()) if (map?.getLayer(id)) map.setLayoutProperty(id, "visibility", "none");
    },
    [getMap],
  );
  return null;
}
