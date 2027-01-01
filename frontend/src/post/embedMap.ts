/**
 * A shared route's map in another site's frame (core/route_embed.py draws the page and says why; the owner,
 * 2026-12-26): the line, its start, finish and stops on the site's own base map, fitted to the route. On a phone it
 * moves with two fingers, and on a computer it zooms with Ctrl and the wheel, so the page around it still scrolls.
 * Without WebGL the link preview's picture stands in.
 */
import "maplibre-gl/dist/maplibre-gl.css";
// The app's stylesheet too, whose colors and fonts this page is drawn with.
import "../styles.css";
import "../fonts/fonts.css";
import * as maplibregl from "maplibre-gl";
import { embedLayers } from "../lib/embedCode.ts";
import { tEs } from "../lib/i18n.ts";
import { ACKNOWLEDGEMENTS_LINK } from "../lib/mapStyle.ts";
import { mapGlyphRequest } from "../lib/mapGlyphAssets.ts";
import { mapStyle } from "./baseMap.ts";
import { drawLook, stressKey } from "./embedLayers.ts";
import { type EmbedData, type EmbedPin, pinsOf, readEmbedData } from "./embedData.ts";

// Share as image's colors (app/shareCardRender.ts).
const PIN = { start: "#157338", finish: "#b91c1c", stop: "#374151" } as const;

function pinElement({ text, label, kind }: EmbedPin): HTMLElement {
  const el = document.createElement("div");
  el.textContent = text;
  el.setAttribute("role", "img");
  el.setAttribute("aria-label", label);
  el.title = label;
  el.style.cssText = `box-sizing:border-box;width:26px;height:26px;border:3px solid #fff;border-radius:${kind === "finish" ? "4px" : "50%"};background:${PIN[kind]};color:#fff;font-weight:700;font-size:13px;line-height:20px;text-align:center${kind === "start" ? ";z-index:1" : ""}`;
  return el;
}

function draw(host: HTMLElement, data: EmbedData): void {
  const layers = embedLayers(window.location.search);
  // Before the map, which fits the route to the room the key leaves.
  if (layers.includes("stress") || data.route?.stress_spans?.length) host.after(stressKey(document));
  const map = new maplibregl.Map({
    container: host,
    style: mapStyle(),
    bounds: data.line.reduce((all, at) => all.extend(at), new maplibregl.LngLatBounds()),
    // More at the right, clear of the zoom buttons, and at the bottom, clear of the folded credits.
    fitBoundsOptions: { padding: { top: 40, right: 60, bottom: 60, left: 40 }, maxZoom: 16 },
    attributionControl: false,
    cooperativeGestures: true,
    transformRequest: mapGlyphRequest,
    locale: { "Map.Title": tEs("Map of the route") },
  });
  map.addControl(new maplibregl.NavigationControl({ visualizePitch: false, showCompass: false }), "top-right");
  const credits = new maplibregl.AttributionControl({ compact: true, customAttribution: ACKNOWLEDGEMENTS_LINK });
  map.addControl(credits, "bottom-right");
  // Folded to its (i), as in figureMap.ts, so it covers no route.
  credits._updateCompactMinimize();
  for (const pin of pinsOf(data)) new maplibregl.Marker({ element: pinElement(pin) }).setLngLat(pin.at).addTo(map);
  map.on("load", () => {
    drawLook(map, data, layers);
  });
}

export function start(doc: Document = document): void {
  const host = doc.getElementById("embed-map");
  const data = readEmbedData(doc);
  if (!host || !data) return;
  try {
    draw(host, data);
  } catch {
    // No WebGL: the picture, which has no stress colors.
    doc.querySelector(".key")?.remove();
    const picture = doc.createElement("img");
    picture.src = data.picture;
    picture.alt = tEs("Map of the route");
    host.replaceChildren(picture);
  }
}
