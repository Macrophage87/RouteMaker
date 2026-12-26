/**
 * An embedded route's look (embedMap.ts): the route drawn as the app draws it, in its traffic stress (the owner,
 * 2026-12-26: "Can you also add our line style?"), over the map layers on in the rider's map when they copied the code
 * ("Can it show stress tiles, topo, trails, etc?"). The server draws the stress tiles, so they go through the app's own
 * queue (lib/stressProtocol.ts), two at a time.
 */
import * as maplibregl from "maplibre-gl";
import type { EmbedLayer } from "../lib/embedCode.ts";
import { type OverlayMap, type RouteSectionsMap, addStressOverlay, routeLineData, setRouteSections } from "../lib/mapGlue.ts";
import { type MtbAreaMap, syncMtbAreas } from "../lib/mtbAreas.ts";
import { routeClasses } from "../lib/routeColours.ts";
import { ROUTE_SOURCE, type RouteLineMap, addRouteLine } from "../lib/routeLine.ts";
import { registerStressProtocol } from "../lib/stressProtocol.ts";
import { type TopoMap, syncTopoLines } from "../lib/topoLines.ts";
import { DEFAULT_WHEN, currentTiers, setMtbTrails } from "../stressStyle.js";
import type { EmbedData } from "./embedData.ts";

function addLayers(map: maplibregl.Map, layers: readonly EmbedLayer[]): void {
  syncTopoLines(map as unknown as TopoMap, layers.includes("topo"));
  const mtb = layers.includes("mtb");
  if (!mtb && !layers.includes("stress")) return;
  registerStressProtocol(maplibregl);
  setMtbTrails(mtb, { remember: false });
  addStressOverlay(map as unknown as OverlayMap, window.location.origin, layers.includes("stress"), DEFAULT_WHEN);
  if (mtb) syncMtbAreas(map as unknown as MtbAreaMap).mark();
}

/** The layers, then the route over them; a route with no ratings (an opened file's) is one blue line. */
export function drawLook(map: maplibregl.Map, data: EmbedData, layers: readonly EmbedLayer[]): void {
  addLayers(map, layers);
  const route = { ...data.route, geometry: { type: "LineString" as const, coordinates: data.line } } as Parameters<typeof addRouteLine>[1] & Parameters<typeof setRouteSections>[1] & object;
  addRouteLine(map as unknown as RouteLineMap, route, false);
  (map.getSource(ROUTE_SOURCE) as maplibregl.GeoJSONSource).setData(routeLineData(route) as never);
  setRouteSections(map as unknown as RouteSectionsMap, route, false);
}

/** What the colors mean, calmest first. */
export function stressKey(doc: Document): HTMLElement {
  const key = doc.createElement("p");
  key.className = "key";
  key.append("Traffic stress:");
  const add = (words: string, color: string, edge: string) => {
    const item = doc.createElement("span");
    const swatch = doc.createElement("i");
    swatch.style.backgroundColor = color;
    swatch.style.borderColor = edge;
    item.append(swatch, words);
    key.append(item);
  };
  const path = routeClasses().find(({ key: name }) => name === "path");
  if (path) add("Off-road path", path.color, path.color);
  for (const { tier, color, casing } of currentTiers()) add({ 1: "1 calm", 4: "4 busy", 5: "Avoid" }[tier as number] ?? String(tier), color, casing === "#ffffff" ? "#1c1917" : casing);
  return key;
}
