// The ferry crossings on the map (Stephen, 2026-12-27: "If there are cross-bay ferries show the trip there"): part of
// the map, as roads are, with no switch and no card. The base map draws none. The file is amenity-data/ferries.json, by
// scripts/build_ferries.py, for every area served yet or not; those with an end on this map are drawn.
import { useEffect, useState } from "react";
import type { Map as MapLibreMap } from "maplibre-gl";
import ferriesUrl from "../amenity-data/ferries.json?url&no-inline";
import { insideCoverage, untilAreasKnown, type LonLat } from "../lib/geo.ts";
import { t } from "../lib/i18n.ts";
import { MAP_LABEL_FONT } from "../lib/mapGlyphs.ts";
import { firstBaseLabel } from "../lib/mapStyle.ts";
import { accessibilityOn, darkMapOn } from "../stressStyle.js";
import { useStressStyle } from "../useStressStyle.ts";
import { setSource, useMap } from "./mapOverlay.ts";

export const FERRIES_SOURCE_ID = "ferries";
export const FERRIES_LINE_LAYER = "ferries-line";
export const FERRIES_LABEL_LAYER = "ferries-label";

/** The base map's first road over its water: the crossings go under every road, trail and route. */
const FIRST_ROAD = "roads_tunnels_other_casing";
/** Long crossings show from far out, a harbor's short ones once there is room (`zoom`, scripts/build_ferries.py). */
const SHOWN = [">=", ["zoom"], ["get", "zoom"]];

interface Ferry {
  properties: { zoom: number; name?: string; no_bikes?: true };
  geometry: { coordinates: LonLat[] };
}
type Layer = { id: string; type: string; paint: Record<string, unknown> } & Record<string, unknown>;

/** The layers, bottom first, for the light map or the dark, plain or with the accessibility switch. Our colours, picked by eye. */
export function ferryLayers(dark = darkMapOn(), strong = accessibilityOn()): Layer[] {
  const ink = dark ? "#a5b8d0" : "#3f5673";
  return [
    {
      id: FERRIES_LINE_LAYER,
      type: "line",
      source: FERRIES_SOURCE_ID,
      filter: SHOWN,
      layout: { "line-join": "round" },
      paint: { "line-color": ink, "line-width": strong ? 2.5 : 1.5, "line-dasharray": [4, 3] },
    },
    {
      id: FERRIES_LABEL_LAYER,
      type: "symbol",
      source: FERRIES_SOURCE_ID,
      // A zoom after its line, when there is room for the name.
      filter: ["all", ["has", "name"], [">=", ["zoom"], ["+", ["get", "zoom"], 1]]],
      layout: {
        "symbol-placement": "line",
        "symbol-spacing": 400,
        "text-field": ["case", ["has", "no_bikes"], ["concat", ["get", "name"], " (", t("No bikes"), ")"], ["get", "name"]],
        "text-font": [MAP_LABEL_FONT],
        "text-size": strong ? 15 : 13,
      },
      paint: { "text-color": dark ? "#d5deea" : "#2b3d55", "text-halo-color": dark ? "#1f1f1f" : "#ffffff", "text-halo-width": 2 },
    },
  ];
}

async function loadFerries(): Promise<object | null> {
  try {
    const response = await fetch(ferriesUrl);
    const data = response.ok ? await response.json() : null;
    if (!Array.isArray(data?.features)) return null;
    await untilAreasKnown();
    return { ...data, features: (data.features as Ferry[]).filter(({ geometry: { coordinates: line } }) => insideCoverage(line[0]) || insideCoverage(line[line.length - 1])) };
  } catch {
    return null;
  }
}

export function FerriesOverlay({ getMap }: { getMap: () => MapLibreMap | null }) {
  const [data, setData] = useState<object | null>(null);
  const style = useStressStyle();
  useEffect(() => {
    if (data) return;
    let live = true;
    const ask = () => void loadFerries().then((found) => live && found && setData(found));
    ask();
    // No signal: asked for again when the phone is back online.
    window.addEventListener("online", ask);
    return () => {
      live = false;
      window.removeEventListener("online", ask);
    };
  }, [data]);
  useMap(
    getMap,
    (map) => {
      if (data) setSource(map, FERRIES_SOURCE_ID, data);
    },
    [data],
  );
  // Again when the map turns dark or light, or the accessibility switch turns.
  useMap(
    getMap,
    (map) => {
      if (!data) return;
      for (const layer of ferryLayers()) {
        if (map.getLayer(layer.id)) {
          for (const [name, value] of Object.entries(layer.paint)) map.setPaintProperty(layer.id, name as never, value as never);
          if (layer.type === "symbol") map.setLayoutProperty(layer.id, "text-size", (layer.layout as Record<string, unknown>)["text-size"] as never);
          continue;
        }
        map.addLayer(layer as never, layer.type !== "symbol" && map.getLayer(FIRST_ROAD) ? FIRST_ROAD : firstBaseLabel(map.getStyle().layers as never));
      }
    },
    [data, style],
  );
  return null;
}
