// The ferry crossings on the map (Stephen, 2026-12-27: "If there are cross-bay ferries show the trip there"): part of
// the map, as roads are, with no switch. A press opens a ferry's card (lib/ferries.ts). The base map draws none. The file is amenity-data/ferries.json, by
// scripts/build_ferries.py, for every area served yet or not; those with an end on this map are drawn.
import { useEffect, useState } from "react";
import type { Map as MapLibreMap, MapMouseEvent } from "maplibre-gl";
import ferriesUrl from "../amenity-data/ferries.json?url&no-inline";
import { ferryName, ferryWords, type Ferry, type FerryActionFor } from "../lib/ferries.ts";
import { insideCoverage, untilAreasKnown } from "../lib/geo.ts";
import { t } from "../lib/i18n.ts";
import { MAP_LABEL_FONT } from "../lib/mapGlyphs.ts";
import { firstBaseLabel } from "../lib/mapStyle.ts";
import { accessibilityOn, darkMapOn } from "../stressStyle.js";
import { useStressStyle } from "../useStressStyle.ts";
import { closeStopCard, openStopCard, setSource, stopPresses, useMap } from "./mapOverlay.ts";
import { linesAt } from "./signPress.ts";

export const FERRIES_SOURCE_ID = "ferries";
export const FERRIES_LINE_LAYER = "ferries-line";
export const FERRIES_LABEL_LAYER = "ferries-label";

/** The base map's first road over its water: the crossings go under every road, trail and route. */
const FIRST_ROAD = "roads_tunnels_other_casing";
/** Long crossings show from far out, a harbor's short ones once there is room (`zoom`, scripts/build_ferries.py). */
const SHOWN = [">=", ["zoom"], ["get", "zoom"]];

/** Ferries that share their water (the water taxis at Alexandria) are all offered on the card of the one pressed, this many at most. */
const ALSO_HERE = 4;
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

interface FerryData {
  type: string;
  features: Ferry[];
}

async function loadFerries(): Promise<FerryData | null> {
  try {
    const response = await fetch(ferriesUrl);
    const data = response.ok ? await response.json() : null;
    if (!Array.isArray(data?.features)) return null;
    await untilAreasKnown();
    const here = (data.features as Ferry[]).filter(({ geometry: { coordinates: line } }) => insideCoverage(line[0]) || insideCoverage(line[line.length - 1]));
    return { ...data, features: here.map((f, id) => ({ ...f, properties: { ...f.properties, id } })) };
  } catch {
    return null;
  }
}

/** The card of the first of `ferries` at the press, with a button for each other one there. */
function openFerryCard(map: MapLibreMap, at: [number, number], ferries: Ferry[], riding: boolean, actionFor: FerryActionFor, focus = false) {
  const [ferry, ...others] = ferries;
  const words = ferryWords(ferry, riding);
  if (others.length > 0) {
    words.more = document.createElement("div");
    words.more.className = "place-card-also";
    const head = document.createElement("p");
    head.textContent = t("Also here:");
    words.more.append(head);
    for (const other of others) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "link";
      const { by } = other.properties;
      button.textContent = ferryName(other) === words.title && by ? `${words.title} · ${by}` : ferryName(other);
      button.addEventListener("click", () => openFerryCard(map, at, [other, ...ferries.filter((f) => f !== other)], riding, actionFor, true));
      words.more.append(button);
    }
  }
  openStopCard(map, at, words, actionFor(ferry), focus, FERRIES_LINE_LAYER);
}

export interface FerriesProps {
  getMap: () => MapLibreMap | null;
  riding: boolean;
  actionFor: FerryActionFor;
}

export function FerriesOverlay({ getMap, riding, actionFor }: FerriesProps) {
  const [data, setData] = useState<FerryData | null>(null);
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
  useMap(
    getMap,
    (map) => {
      if (!data) return;
      const at = (point: { x: number; y: number }): Ferry[] => {
        const found = linesAt(map, point, FERRIES_LINE_LAYER, FERRIES_LABEL_LAYER).map((f) => data.features[f.properties.id as number]);
        // A crossing OpenStreetMap has in pieces is one ferry; two companies' on one crossing are two.
        const same = (f: Ferry, g: Ferry) => ferryName(f) === ferryName(g) && (!f.properties.by || !g.properties.by || f.properties.by === g.properties.by);
        return found.filter((f, i) => found.findIndex((g) => same(f, g)) === i).slice(0, ALSO_HERE);
      };
      const taken = (point: { x: number; y: number }) => at(point).length > 0;
      const onClick = (event: MapMouseEvent) => {
        // Another sign that finds its own press has it (app/signPress.ts).
        if ([...stopPresses].some((other) => other !== taken && other(event.point))) return;
        const ferries = at(event.point);
        if (ferries.length > 0) openFerryCard(map, [event.lngLat.lng, event.lngLat.lat], ferries, riding, actionFor);
      };
      map.on("click", onClick);
      stopPresses.add(taken);
      return () => {
        map.off("click", onClick);
        stopPresses.delete(taken);
        closeStopCard(FERRIES_LINE_LAYER);
      };
    },
    [data, riding, actionFor],
  );
  return null;
}
