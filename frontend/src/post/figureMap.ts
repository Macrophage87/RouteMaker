/**
 * A live map figure on a Network and advocacy post (figureView.ts says what and why): GeoJSON areas or points on the
 * site's own base map (baseMap.ts, as the headline map's), colored by the view's bins, fitted to the data. A tap or a
 * click puts that feature's numbers in the line under the map. Panned and zoomed with two fingers on a phone so the page
 * still scrolls with one; nothing flies (it is fitted once, without animation), so reduced motion needs nothing more.
 */
import "maplibre-gl/dist/maplibre-gl.css";
import * as maplibregl from "maplibre-gl";
import type { MapLayerMouseEvent } from "maplibre-gl";
import { ACKNOWLEDGEMENTS_LINK, MAP_CREDITS } from "../lib/mapStyle.ts";
import { mapGlyphRequest } from "../lib/mapGlyphAssets.ts";
import { mapStyle } from "./baseMap.ts";
import { type BinnedView, type GeoCollection, paintedFeatures, readout } from "./figureView.ts";

const SOURCE = "figure-data";

/** Every position in a geometry, however nested. */
function positions(coords: unknown, out: [number, number][] = []): [number, number][] {
  if (Array.isArray(coords) && typeof coords[0] === "number" && typeof coords[1] === "number") out.push([coords[0], coords[1]]);
  else if (Array.isArray(coords)) for (const c of coords) positions(c, out);
  return out;
}

/** The data's extent as [[west, south], [east, north]], or null with no positions. */
export function dataExtent(data: GeoCollection): [[number, number], [number, number]] | null {
  let [west, south, east, north] = [Infinity, Infinity, -Infinity, -Infinity];
  for (const f of data.features) {
    for (const [lon, lat] of positions(f.geometry?.coordinates)) {
      west = Math.min(west, lon);
      east = Math.max(east, lon);
      south = Math.min(south, lat);
      north = Math.max(north, lat);
    }
  }
  return Number.isFinite(west) ? [[west, south], [east, north]] : null;
}

export function drawMap(host: HTMLElement, data: GeoCollection, view: BinnedView, show: (text: string) => void): { resize(): void } {
  const painted = paintedFeatures(data, view);
  const bounds = dataExtent(painted) ?? [[-180, -85], [180, 85]];
  const map = new maplibregl.Map({
    container: host,
    style: mapStyle(),
    bounds,
    // Room for the zoom buttons (top right) and the attribution (bottom right).
    fitBoundsOptions: { padding: { top: 56, right: 56, bottom: 40, left: 24 }, maxZoom: 15 },
    attributionControl: false,
    cooperativeGestures: true,
    transformRequest: mapGlyphRequest,
  });
  map.addControl(new maplibregl.NavigationControl({ visualizePitch: false, showCompass: false }), "top-right");
  const credits = new maplibregl.AttributionControl({ compact: true, customAttribution: `${MAP_CREDITS[0]} | ${ACKNOWLEDGEMENTS_LINK}` });
  map.addControl(credits, "bottom-right");
  // MapLibre opens the compact credits when added; fold them to their (i) as its own first drag does, so they cover no data.
  credits._updateCompactMinimize();
  map.on("load", () => {
    map.addSource(SOURCE, { type: "geojson", data: painted as maplibregl.GeoJSONSourceSpecification["data"] });
    const chosen = ["==", ["get", "__i"], -1] as maplibregl.FilterSpecification;
    let layers: string[];
    if (view.kind === "areas") {
      map.addLayer({ id: "figure-fill", type: "fill", source: SOURCE, paint: { "fill-color": ["get", "__color"], "fill-opacity": 0.65 } });
      map.addLayer({ id: "figure-edge", type: "line", source: SOURCE, paint: { "line-color": "#ffffff", "line-width": 0.8 } });
      map.addLayer({ id: "figure-chosen", type: "line", source: SOURCE, filter: chosen, paint: { "line-color": "#111827", "line-width": 3 } });
      layers = ["figure-fill"];
    } else {
      map.addLayer({
        id: "figure-dots",
        type: "circle",
        source: SOURCE,
        paint: { "circle-color": ["get", "__color"], "circle-radius": ["get", "__r"], "circle-opacity": 0.85, "circle-stroke-color": "#ffffff", "circle-stroke-width": 1.5 },
      });
      map.addLayer({
        id: "figure-chosen",
        type: "circle",
        source: SOURCE,
        filter: chosen,
        paint: { "circle-color": "rgba(0,0,0,0)", "circle-radius": ["+", ["get", "__r"], 3], "circle-stroke-color": "#111827", "circle-stroke-width": 3 },
      });
      layers = ["figure-dots"];
    }
    const pick = (event: MapLayerMouseEvent) => {
      const props = event.features?.[0]?.properties;
      if (!props) return;
      map.setFilter("figure-chosen", ["==", ["get", "__i"], props.__i as number]);
      show(readout(props, view));
    };
    for (const layer of layers) {
      // The readout (a live region) changes on a click or tap only: a hover that rewrote it would announce every area crossed.
      map.on("click", layer, pick);
      map.on("mouseenter", layer, () => (map.getCanvas().style.cursor = "pointer"));
      map.on("mouseleave", layer, () => (map.getCanvas().style.cursor = ""));
    }
  });
  return {
    resize: () => map.resize(),
  };
}
