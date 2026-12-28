/**
 * The rating examples help page's maps (docs/generator/rating_examples.py; the owner, 2026-12-28: "shows exactly the
 * street or junction with an embedded map"): each street drawn over the site's own base map, or a ring round the
 * junction. A map is made as it nears the screen and removed once it is well past, since a browser keeps only a few
 * WebGL maps alive at once and a phone should not draw fifteen. Moved with two fingers on a phone, as the other posts'
 * maps, so the page still scrolls with one.
 *
 * The maps are hidden from screen readers and left out of the keyboard's order: the words beside each say which street
 * it is, and its links open the same spot in RouteMaker and OpenStreetMap. Without WebGL a map stays hidden.
 */
import "maplibre-gl/dist/maplibre-gl.css";
import * as maplibregl from "maplibre-gl";
import { ACKNOWLEDGEMENTS_LINK } from "../lib/mapStyle.ts";
import { mapGlyphRequest } from "../lib/mapGlyphAssets.ts";
import { mapStyle } from "./baseMap.ts";
import { type Spot, extentOf, spotFeatures, watchSpots } from "./spotData.ts";

const COLOR = "#c2410c";
const SOURCE = "spot";

/** Draws one spot's map in `host`; the answer takes it away again. */
function drawSpot(host: HTMLElement, spot: Spot): () => void {
  const map = new maplibregl.Map({
    container: host,
    style: mapStyle(),
    bounds: extentOf(spot),
    fitBoundsOptions: { padding: 40, maxZoom: 16 },
    attributionControl: false,
    cooperativeGestures: true,
    transformRequest: mapGlyphRequest,
  });
  map.addControl(new maplibregl.NavigationControl({ visualizePitch: false, showCompass: false }), "top-right");
  const credits = new maplibregl.AttributionControl({ compact: true, customAttribution: ACKNOWLEDGEMENTS_LINK });
  map.addControl(credits, "bottom-right");
  // Folded to its (i), as in embedMap.ts, so it covers no street.
  credits._updateCompactMinimize();
  const unfocusable = () => host.querySelectorAll<HTMLElement>("canvas, a, button, summary, [tabindex]").forEach((el) => (el.tabIndex = -1));
  unfocusable();
  map.on("load", () => {
    map.addSource(SOURCE, { type: "geojson", data: spotFeatures(spot) as maplibregl.GeoJSONSourceSpecification["data"] });
    const round = { "line-join": "round", "line-cap": "round" } as const;
    const lines = ["==", ["geometry-type"], "LineString"] as maplibregl.FilterSpecification;
    const points = ["==", ["geometry-type"], "Point"] as maplibregl.FilterSpecification;
    // See-through, so the street's name still reads.
    map.addLayer({ id: "spot-casing", type: "line", source: SOURCE, filter: lines, layout: round, paint: { "line-color": "#ffffff", "line-width": 11, "line-opacity": 0.8 } });
    map.addLayer({ id: "spot-line", type: "line", source: SOURCE, filter: lines, layout: round, paint: { "line-color": COLOR, "line-width": 6, "line-opacity": 0.8 } });
    map.addLayer({ id: "spot-ring-casing", type: "circle", source: SOURCE, filter: points, paint: { "circle-radius": 24, "circle-opacity": 0, "circle-stroke-color": "#ffffff", "circle-stroke-width": 9 } });
    map.addLayer({ id: "spot-ring", type: "circle", source: SOURCE, filter: points, paint: { "circle-radius": 26, "circle-opacity": 0, "circle-stroke-color": COLOR, "circle-stroke-width": 5 } });
    unfocusable();
  });
  map.once("idle", unfocusable);
  return () => map.remove();
}

export function start(doc: Document = document): void {
  watchSpots(doc, drawSpot);
}
