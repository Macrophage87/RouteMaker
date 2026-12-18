/**
 * The stop card's small map (RideStopCard.tsx): the app's own base map in the flavour the ride's map is in, still (no
 * pan or zoom: the ride's own map is the one to explore), centred on the stop at lib/rideStopSpot.ts STOP_CARD_ZOOM,
 * with the route's line drawn. Made only while the card is open and let go as it closes, so a phone holds one more
 * WebGL map for those seconds alone. Loaded with the card's first opening, so the ride's screen does not wait on it.
 * The stop and the rider are drawn over it by the card (HTML, placed by lib/rideStopSpot.ts), so they show even where
 * this map cannot be made.
 */
import * as maplibregl from "maplibre-gl";
import type { LonLat } from "./lib/geo.ts";
import { buildStyle } from "./lib/mapStyle.ts";
import { basemapLayers, mapFlavourFor } from "./lib/mapFlavour.ts";
import { mapGlyphRequest } from "./lib/mapGlyphAssets.ts";
import { currentThemeChoice, themeIsDark } from "./lib/themeClock.ts";
import { STOP_CARD_ZOOM } from "./lib/rideStopSpot.ts";

const LINE = "stop-card-route";

/** Draws the card's map in `host`; returns what lets it go. Throws where no map can be made (no WebGL). */
// The base map's pmtiles protocol and MapLibre's worker are the page's, set up by the ride's own map (MapView.tsx
// registerPmtiles), which is always there under the ride's screen; not imported here, so MapView stays in its chunk.
export function showStopMap(host: HTMLElement, stop: LonLat, line: readonly LonLat[]): () => void {
  const flavour = mapFlavourFor({ themeDark: themeIsDark(), onBike: true, now: Date.now(), alwaysLight: currentThemeChoice() === "light" });
  const map = new maplibregl.Map({
    container: host,
    style: buildStyle(window.location.origin, basemapLayers(flavour), flavour) as maplibregl.StyleSpecification,
    center: stop,
    zoom: STOP_CARD_ZOOM,
    interactive: false,
    attributionControl: false,
    transformRequest: mapGlyphRequest,
  });
  map.addControl(new maplibregl.AttributionControl({ compact: true }), "bottom-right");
  // The drawing alone is hidden from screen readers (the card names the place); the attribution beside it stays
  // reachable, its button and links in the tab order.
  map.getCanvasContainer().setAttribute("aria-hidden", "true");
  map.on("load", () => {
    if (line.length < 2) return;
    map.addSource(LINE, { type: "geojson", data: { type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: line.map((p) => [p[0], p[1]]) } } });
    const dark = flavour === "dark";
    map.addLayer({ id: `${LINE}-casing`, type: "line", source: LINE, layout: { "line-join": "round", "line-cap": "round" }, paint: { "line-color": dark ? "#0f172a" : "#ffffff", "line-width": 8 } });
    map.addLayer({ id: LINE, type: "line", source: LINE, layout: { "line-join": "round", "line-cap": "round" }, paint: { "line-color": dark ? "#60a5fa" : "#1d4ed8", "line-width": 4 } });
  });
  return () => map.remove();
}
