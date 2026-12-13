/**
 * A Network and advocacy post's headline map (core/network_posts.py draws the page whole and says why; the owner,
 * 2026-12-13: "Have the headline show all the sections, but make it a zoomable, clickable map that will take you to
 * that particular section's info"). Every section's shape on the site's own map, thick enough to see (the owner,
 * 2026-12-13: "Make the map lines thicker"), with its marker, fitted to them all. A click or tap on a shape or marker
 * goes to that section's anchor, which the page's `:target` style highlights. Panned and zoomed with two fingers on a
 * phone so the page still scrolls with one, as a Featured routes post's map.
 *
 * A section with a shape and no figure of its own also gets a small still map of it (`showInset`).
 *
 * The markers are left out of the keyboard's order and of what a screen reader reads: the page's "In this post" list
 * under the map holds the same links. Without WebGL the map stays hidden and the first figure under the summary
 * stays in its place.
 */
import "maplibre-gl/dist/maplibre-gl.css";
import * as maplibregl from "maplibre-gl";
import type { Map as MapLibreMap, MapLayerMouseEvent } from "maplibre-gl";
import { ACKNOWLEDGEMENTS_LINK, MAP_CREDITS } from "../lib/mapStyle.ts";
import { mapGlyphRequest } from "../lib/mapGlyphAssets.ts";
import { mapStyle } from "./baseMap.ts";
import { showMinimaps } from "./minimaps.ts";

import { type NetworkSection, extentOf, markerLink, readNetworkData, shapeFeatures } from "./networkMap.ts";

const SHAPE_COLOUR = "#c2410c";
const SOURCE = "network-shapes";
/** Below this zoom the headline map leaves points' markers out. */
const POINT_MARKS_ZOOM = 13;

/** Every section's shape and marker on a map (the headline map's and each inset's). */
function drawShapes(map: MapLibreMap, sections: readonly NetworkSection[]): void {
  map.addSource(SOURCE, { type: "geojson", data: shapeFeatures(sections) as maplibregl.GeoJSONSourceSpecification["data"] });
  const lines = ["==", ["geometry-type"], "LineString"] as maplibregl.FilterSpecification;
  const points = ["==", ["geometry-type"], "Point"] as maplibregl.FilterSpecification;
  const round = { "line-join": "round", "line-cap": "round" } as const;
  map.addLayer({ id: "network-casing", type: "line", source: SOURCE, filter: lines, layout: round, paint: { "line-color": "#ffffff", "line-width": 12 } });
  map.addLayer({ id: "network-lines", type: "line", source: SOURCE, filter: lines, layout: round, paint: { "line-color": SHAPE_COLOUR, "line-width": 7 } });
  map.addLayer({ id: "network-points", type: "circle", source: SOURCE, filter: points, paint: { "circle-radius": 9, "circle-color": SHAPE_COLOUR, "circle-stroke-color": "#ffffff", "circle-stroke-width": 3 } });
  for (const section of sections) {
    new maplibregl.Marker({ element: markerLink(document, section) }).setLngLat(section.at).addTo(map);
  }
}

/**
 * A section's own small map, for a section with a shape and no figure of its own (the owner, 2026-12-13: "Make one
 * of those section maps for every section"): still, fitted to its shape, with its neighbors' shapes in view. Made as
 * the reader nears it and let go once far past (minimaps.ts), so a long post holds only a few maps. Only a picture:
 * the section's words say where it is, so the host is hidden from screen readers. Returns what lets it go.
 */
function showInset(host: HTMLElement, sections: readonly NetworkSection[], section: NetworkSection): () => void {
  let map: MapLibreMap;
  try {
    map = new maplibregl.Map({
      container: host,
      style: mapStyle(),
      bounds: extentOf([section]),
      fitBoundsOptions: { padding: 40, maxZoom: 15 },
      interactive: false,
      attributionControl: false,
      transformRequest: mapGlyphRequest,
    });
  } catch (error) {
    host.hidden = true;
    throw error;
  }
  map.addControl(new maplibregl.AttributionControl({ compact: false, customAttribution: MAP_CREDITS[0] }), "bottom-right");
  map.on("load", () => drawShapes(map, sections));
  // Its box stays when the map is let go, so the page does not jump.
  return () => map.remove();
}

function showMap(host: HTMLElement, sections: NetworkSection[]): MapLibreMap {
  const map = new maplibregl.Map({
    container: host,
    style: mapStyle(),
    bounds: extentOf(sections),
    fitBoundsOptions: { padding: 48, maxZoom: 16 },
    attributionControl: false,
    cooperativeGestures: true,
    transformRequest: mapGlyphRequest,
  });
  map.addControl(new maplibregl.NavigationControl({ visualizePitch: false, showCompass: false }), "top-right");
  map.addControl(new maplibregl.AttributionControl({ compact: false, customAttribution: `${MAP_CREDITS[0]} | ${ACKNOWLEDGEMENTS_LINK}` }), "bottom-right");
  map.getCanvas().setAttribute("aria-label", host.getAttribute("aria-label") ?? "Map");
  map.on("load", () => {
    drawShapes(map, sections);
    const go = (event: MapLayerMouseEvent) => {
      const id = event.features?.[0]?.properties?.id;
      if (typeof id !== "string") return;
      // Already the address's section (chosen before, then scrolled back up): no hashchange, so go there by hand.
      if (window.location.hash === `#${id}`) document.getElementById(id)?.scrollIntoView();
      else window.location.hash = id;
    };
    for (const layer of ["network-lines", "network-points"]) {
      map.on("click", layer, go);
      map.on("mouseenter", layer, () => (map.getCanvas().style.cursor = "pointer"));
      map.on("mouseleave", layer, () => (map.getCanvas().style.cursor = ""));
    }
    // A point's marker (a crossing) waits for a closer look, so the places' markers stay clear of it on the whole
    // city; its dot shows meanwhile (network_posts STYLE .zoomed-out).
    const zoomedOut = () => host.classList.toggle("zoomed-out", map.getZoom() < POINT_MARKS_ZOOM);
    zoomedOut();
    map.on("zoom", zoomedOut);
    // The first figure under the summary stood in for the map till now (network_posts STYLE .lead).
    host.classList.add("map-ready");
  });
  return map;
}

export function start(doc: Document = document): void {
  const host = doc.getElementById("network-map");
  const sections = readNetworkData(doc);
  if (!host || sections.length === 0) return;
  host.hidden = false;
  try {
    showMap(host, sections);
  } catch {
    // No WebGL: the list and the figures stay as the page drew them, and no section map is tried.
    host.hidden = true;
    return;
  }
  // The section maps' boxes show from here (network_posts STYLE .maps-on), so they can be seen nearing the screen.
  doc.body.classList.add("maps-on");
  showMinimaps(doc, sections, (inset, section) => showInset(inset, sections, section), undefined, ".section-inset[data-section]", (section) => section !== undefined);
}
