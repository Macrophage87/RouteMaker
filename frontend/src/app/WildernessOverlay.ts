// The federal Wilderness areas on the map (the owner, 2026-12-24: "Adding in which areas are protected wilderness on
// the map would be a good addition too"): part of the map, as parks are, with no switch and no card. Bikes are not
// allowed in them (16 U.S.C. 1133(c)), nor in New York's own in the Adirondacks and Catskills (6 NYCRR 196.7). The file is amenity-data/wilderness.json, by scripts/build_wilderness.py,
// for every area served yet or not; those that reach onto this map are drawn.
// app/wildernessNear.ts mounts this once the view reaches one, and the service worker keeps the file from then.
import { useEffect, useState } from "react";
import type { Map as MapLibreMap } from "maplibre-gl";
import wildernessUrl from "../amenity-data/wilderness.json?url&no-inline";
import { insideCoverage, untilAreasKnown, type LonLat } from "../lib/geo.ts";
import { t } from "../lib/i18n.ts";
import { MAP_LABEL_FONT } from "../lib/mapGlyphs.ts";
import { firstBaseLabel } from "../lib/mapStyle.ts";
import { PARK_NAME_LAYER_ID, accessibilityOn, darkMapOn } from "../stressStyle.js";
import { useStressStyle } from "../useStressStyle.ts";
import { setSource, useMap } from "./mapOverlay.ts";

export const WILDERNESS_SOURCE_ID = "wilderness";
export const WILDERNESS_TINT_LAYER = "wilderness-tint";
export const WILDERNESS_EDGE_LAYER = "wilderness-edge";
export const WILDERNESS_LABEL_LAYER = "wilderness-label";
/** As app/wildernessNear.ts NEAR_ZOOM, not imported from it: that would split its imports out of App's chunk (1.2 KB). */
export const WILDERNESS_MIN_ZOOM = 8;
export const WILDERNESS_LABEL_MIN_ZOOM = 9;

/** The base map's first road over its water: the tint and edge go under it, so under every road, trail and route. */
const FIRST_ROAD = "roads_tunnels_other_casing";

/** The base map's park names, but for a wilderness's: ours says it, with "No bikes", and two would crowd each other out. */
const notWilderness = ["let", "n", ["coalesce", ["get", "name"], ""], ["!=", ["slice", ["var", "n"], ["max", 0, ["-", ["length", ["var", "n"]], 10]]], "Wilderness"]];

type Layer = { id: string; type: string; paint: Record<string, unknown> } & Record<string, unknown>;

/** The layers, bottom first, for the light map or the dark, plain or with the accessibility switch. Our colours, picked by eye. */
export function wildernessLayers(dark = darkMapOn(), strong = accessibilityOn()): Layer[] {
  const ink = dark ? "#a9c7b8" : "#3d5a4e";
  const source = WILDERNESS_SOURCE_ID;
  return [
    {
      id: WILDERNESS_TINT_LAYER,
      type: "fill",
      source,
      minzoom: WILDERNESS_MIN_ZOOM,
      paint: { "fill-color": ink, "fill-opacity": strong ? 0.24 : 0.16 },
    },
    {
      id: WILDERNESS_EDGE_LAYER,
      type: "line",
      source,
      minzoom: WILDERNESS_MIN_ZOOM,
      layout: { "line-join": "round" },
      paint: { "line-color": ink, "line-width": strong ? 2 : 1.25, "line-dasharray": [4, 2] },
    },
    {
      id: WILDERNESS_LABEL_LAYER,
      type: "symbol",
      source,
      minzoom: WILDERNESS_LABEL_MIN_ZOOM,
      layout: {
        "text-field": ["format", ["get", "name"], {}, "\n", {}, t("No bikes"), { "font-scale": 0.82 }],
        "text-font": [MAP_LABEL_FONT],
        "text-size": strong ? 16 : 14,
        "text-max-width": 9,
        // The map names an area once per tile it is in: this keeps two of one area's names apart close in.
        "text-padding": ["step", ["zoom"], 8, 9.5, 40],
      },
      paint: {
        "text-color": dark ? (strong ? "#ffffff" : "#c6ddd1") : strong ? "#14261d" : "#2f4a3e",
        "text-halo-color": dark ? "#1f1f1f" : "#ffffff",
        "text-halo-width": 2.5,
      },
    },
  ];
}

interface Area {
  geometry: { type: "Polygon"; coordinates: LonLat[][] } | { type: "MultiPolygon"; coordinates: LonLat[][][] };
}
/** Whether any corner of the area is on this map: one over its edge is drawn whole. */
const onMap = ({ geometry: g }: Area) => (g.type === "Polygon" ? [g.coordinates] : g.coordinates).some((rings) => rings[0].some(insideCoverage));

async function loadWilderness(): Promise<object | null> {
  try {
    const response = await fetch(wildernessUrl);
    const data = response.ok ? await response.json() : null;
    if (!Array.isArray(data?.features)) return null;
    await untilAreasKnown();
    return { ...data, features: (data.features as Area[]).filter(onMap) };
  } catch {
    return null;
  }
}

export function WildernessOverlay({ getMap }: { getMap: () => MapLibreMap | null }) {
  const [data, setData] = useState<object | null>(null);
  const style = useStressStyle();
  useEffect(() => {
    if (data) return;
    let live = true;
    const ask = () => void loadWilderness().then((found) => live && found && setData(found));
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
      if (data) setSource(map, WILDERNESS_SOURCE_ID, data);
    },
    [data],
  );
  // Again when the map turns dark or light, or the accessibility switch turns.
  useMap(
    getMap,
    (map) => {
      if (!data) return;
      for (const layer of wildernessLayers()) {
        if (map.getLayer(layer.id)) {
          for (const [name, value] of Object.entries(layer.paint)) map.setPaintProperty(layer.id, name as never, value as never);
          if (layer.type === "symbol") map.setLayoutProperty(layer.id, "text-size", (layer.layout as Record<string, unknown>)["text-size"] as never);
          continue;
        }
        // The name under the base map's own names, which are placed first: it gives way to a street's or a town's.
        const label = firstBaseLabel(map.getStyle().layers as never);
        map.addLayer(layer as never, layer.type !== "symbol" && map.getLayer(FIRST_ROAD) ? FIRST_ROAD : label);
        if (layer.type === "symbol" && map.getLayer(PARK_NAME_LAYER_ID)) map.setFilter(PARK_NAME_LAYER_ID, ["all", map.getFilter(PARK_NAME_LAYER_ID) ?? true, notWilderness] as never);
      }
    },
    [data, style],
  );
  return null;
}
