/**
 * The site's own base map for the blogs' pages (a Featured routes post's maps, postPage.tsx; a Network and advocacy
 * post's headline map, networkPage.ts): the app's style over its PMTiles archive, its worker and fonts served by the
 * site itself.
 */
import * as maplibregl from "maplibre-gl";
import maplibreWorkerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import { PMTiles, Protocol } from "pmtiles";
import { layers as protomapsLayers } from "@protomaps/basemaps";
import { lightColours } from "../lib/lightGround.ts";
import { BASEMAP_SOURCE_ID, buildStyle } from "../lib/mapStyle.ts";
import { RangeSource } from "../lib/rangeSource.ts";
import { BASEMAP, accessibilityOn, withClearRoadLabels } from "../stressStyle.js";

let protocolOn = false;

export function mapStyle(): maplibregl.StyleSpecification {
  if (!protocolOn) {
    maplibregl.setWorkerUrl(maplibreWorkerUrl);
    const protocol = new Protocol();
    protocol.add(new PMTiles(new RangeSource(BASEMAP.path)));
    maplibregl.addProtocol("pmtiles", protocol.tile);
    protocolOn = true;
  }
  const layers = withClearRoadLabels(protomapsLayers(BASEMAP_SOURCE_ID, lightColours(accessibilityOn()), { lang: "en" }));
  return buildStyle(window.location.origin, layers) as maplibregl.StyleSpecification;
}
