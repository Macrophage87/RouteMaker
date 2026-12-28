/**
 * A Network and advocacy post's headline map (core/network_posts.py draws the page whole and says why; the owner,
 * 2026-12-13: "Have the headline show all the sections, but make it a zoomable, clickable map that will take you to
 * that particular section's info"). Every place's shape on the site's own map, thick enough to see (the owner,
 * 2026-12-13: "Make the map lines thicker"), with its marker, fitted to them all. Beside it, the ranked list of places
 * (placeCards.ts; the owner chose "map plus ranked cards", 2026-12-15): a tap on a card, a shape or a marker opens
 * that place, and the map zooms to it and draws it stronger than the rest; closing it fits the map to all again.
 * Panned and zoomed with two fingers on a phone so the page still scrolls with one, as a Featured routes post's map.
 *
 * The map is hidden from screen readers and the markers are left out of the keyboard's order: the list holds the
 * same places, each a button. Without WebGL the map stays hidden, the first figure under the summary stays in its
 * place, and the cards still open their places. With reduced motion the map jumps instead of flying.
 */
import "maplibre-gl/dist/maplibre-gl.css";
// The app's stylesheet too, whose colors and fonts this page is drawn with.
import "../styles.css";
import "../fonts/fonts.css";
import * as maplibregl from "maplibre-gl";
import type { Map as MapLibreMap, MapLayerMouseEvent } from "maplibre-gl";
import { ACKNOWLEDGEMENTS_LINK, MAP_CREDITS } from "../lib/mapStyle.ts";
import { mapGlyphRequest } from "../lib/mapGlyphAssets.ts";
import { mapStyle } from "./baseMap.ts";
import { enhancePlaces } from "./placeCards.ts";

import { type NetworkSection, extentOf, markerOf, readNetworkData, shapeFeatures } from "./networkMap.ts";

const SHAPE_COLOUR = "#c2410c";
const SOURCE = "network-shapes";
/** Below this zoom the headline map leaves points' markers out. */
const POINT_MARKS_ZOOM = 13;

const SELECTED_COLOUR = "#7c2d12";

/** Every place's shape and marker on the map, and the chosen place's shape drawn over them (`highlight`). */
function drawShapes(map: MapLibreMap, sections: readonly NetworkSection[], choose: (id: string) => void): Map<string, HTMLElement> {
  map.addSource(SOURCE, { type: "geojson", data: shapeFeatures(sections) as maplibregl.GeoJSONSourceSpecification["data"] });
  const lines = ["==", ["geometry-type"], "LineString"] as maplibregl.FilterSpecification;
  const points = ["==", ["geometry-type"], "Point"] as maplibregl.FilterSpecification;
  const none = ["==", ["get", "id"], ""] as maplibregl.FilterSpecification;
  const round = { "line-join": "round", "line-cap": "round" } as const;
  map.addLayer({ id: "network-casing", type: "line", source: SOURCE, filter: lines, layout: round, paint: { "line-color": "#ffffff", "line-width": 12 } });
  map.addLayer({ id: "network-lines", type: "line", source: SOURCE, filter: lines, layout: round, paint: { "line-color": SHAPE_COLOUR, "line-width": 7 } });
  map.addLayer({ id: "network-points", type: "circle", source: SOURCE, filter: points, paint: { "circle-radius": 9, "circle-color": SHAPE_COLOUR, "circle-stroke-color": "#ffffff", "circle-stroke-width": 3 } });
  map.addLayer({ id: "network-chosen-casing", type: "line", source: SOURCE, filter: none, layout: round, paint: { "line-color": "#ffffff", "line-width": 16 } });
  map.addLayer({ id: "network-chosen", type: "line", source: SOURCE, filter: none, layout: round, paint: { "line-color": SELECTED_COLOUR, "line-width": 10 } });
  map.addLayer({ id: "network-chosen-point", type: "circle", source: SOURCE, filter: none, paint: { "circle-radius": 13, "circle-color": SELECTED_COLOUR, "circle-stroke-color": "#ffffff", "circle-stroke-width": 4 } });
  const markers = new Map<string, HTMLElement>();
  for (const section of sections) {
    const element = markerOf(document, section);
    element.addEventListener("click", (event) => {
      event.stopPropagation();
      choose(section.id);
    });
    markers.set(section.id, element);
    new maplibregl.Marker({ element }).setLngLat(section.at).addTo(map);
  }
  return markers;
}

/** Draws the chosen place stronger than the rest and zooms to it, or with none fits the map to every place again. */
function highlight(map: MapLibreMap, sections: readonly NetworkSection[], markers: Map<string, HTMLElement>, id: string | null): void {
  const chosen = sections.find((s) => s.id === id);
  const only = (kind: string) => ["all", ["==", ["geometry-type"], kind], ["==", ["get", "id"], chosen?.id ?? ""]] as maplibregl.FilterSpecification;
  map.setFilter("network-chosen-casing", only("LineString"));
  map.setFilter("network-chosen", only("LineString"));
  map.setFilter("network-chosen-point", only("Point"));
  map.setPaintProperty("network-lines", "line-opacity", chosen ? 0.45 : 1);
  map.setPaintProperty("network-points", "circle-opacity", chosen ? 0.45 : 1);
  for (const [key, element] of markers) element.classList.toggle("selected", key === chosen?.id);
  const still = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
  map.fitBounds(extentOf(chosen ? [chosen] : sections), { padding: 48, maxZoom: 16, animate: !still });
}

/**
 * Brings the opened place into view without a jump down the page. On a phone its sheet covers the page's lower part,
 * so the map comes up into the part above it; on a desk the panel takes the list's place beside the map, so the two
 * come into view together.
 */
function placeIntoView(host: HTMLElement): void {
  const desk = window.matchMedia?.("(min-width: 64rem)").matches ?? false;
  const box = (desk ? (host.closest(".network-layout") ?? host) : host).getBoundingClientRect();
  if (box.top >= 0 && (desk || box.bottom <= window.innerHeight * 0.42)) return;
  const still = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
  window.scrollTo({ top: window.scrollY + box.top - 8, behavior: still ? "auto" : "smooth" });
}

function showMap(host: HTMLElement, sections: NetworkSection[], choose: (id: string) => void, ready: (show: (id: string | null) => void) => void): void {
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
  map.on("load", () => {
    const markers = drawShapes(map, sections, choose);
    const go = (event: MapLayerMouseEvent) => {
      const id = event.features?.[0]?.properties?.id;
      if (typeof id === "string") choose(id);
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
    // The map is hidden from screen readers (the list says the same), so nothing in it may take keyboard focus
    // either: the canvas, the zoom buttons and the credits' links are for a pointer.
    const unfocusable = () => host.querySelectorAll<HTMLElement>("canvas, a, button, [tabindex]").forEach((el) => (el.tabIndex = -1));
    unfocusable();
    map.once("idle", unfocusable);
    ready((id) => highlight(map, sections, markers, id));
  });
}

export function start(doc: Document = document): void {
  const host = doc.getElementById("network-map");
  const sections = readNetworkData(doc);
  // The map draws the place opened before it was ready (a link to a place) once it is.
  let shown: string | null = null;
  let draw: ((id: string | null) => void) | null = null;
  const cards = enhancePlaces(doc, (id) => {
    shown = id;
    draw?.(id);
    if (id && host && !host.hidden) placeIntoView(host);
  });
  if (!host || sections.length === 0) return;
  host.hidden = false;
  try {
    showMap(host, sections, (id) => cards?.select(id), (show) => {
      draw = show;
      if (shown) show(shown);
    });
  } catch {
    // No WebGL: the list and the figures stay as the page drew them.
    host.hidden = true;
  }
}
