// Riders' snow and ice reports on the map (lib/winterMarks.ts; the owner, 2026-12-06): drawn while this is mounted
// (App mounts one while ice or snow is possible, before a ride and during it), asked again when the map comes to rest
// outside the box last asked (a ride's map moves with every fix, and must not ask with each), every few minutes, and
// when a report has just been sent (WINTER_SENT_EVENT). A press on a badge gives its words (mapOverlay tapCard).
// In a DC snow storm the same asking brings DC's plow status (lib/plowLines.ts), drawn under Go's routes.
import { useEffect, useState } from "react";
import type { Map as MapLibreMap } from "maplibre-gl";
import { cardLayer, setSource, tapCard, useMap } from "./mapOverlay.ts";
import { WINTER_LEVELS, WINTER_SENT_EVENT } from "../lib/winterLevels.ts";
import { t } from "../lib/i18n.ts";
import { ROUTE_BOTTOM_LAYER } from "../lib/railLayer.ts";
import { loadPlowStatus, plowFlakeIcon, plowGeoJson, plowLayerIds, plowLayers, PLOW_FLAKE_ICON, PLOW_FLAKE_RIM, PLOW_MIN_ZOOM, PLOW_SHADOW, PLOW_SHADOW_LAYER, PLOW_SOURCE, type PlowStatus } from "../lib/plowLines.ts";
import { loadWinterMarks, WINTER_MARK_LOOK, winterMarkIcon, winterMarkIconId, winterMarksGeoJson, winterMarksLayer, winterMarkWords, WINTER_MARKS_LAYER, WINTER_MARKS_SOURCE, type WinterMark } from "../lib/winterMarks.ts";

/** How often the marks are asked again with the map at rest, milliseconds. */
export const WINTER_MARKS_EVERY_MS = 5 * 60_000;
/** How far past the view's edges the box asked reaches, as a share of the view. */
const PAD = 0.5;

export function WinterMarks({ getMap }: { getMap: () => MapLibreMap | null }) {
  const origin = window.location.origin;
  const [marks, setMarks] = useState<WinterMark[] | null>(null);
  const [plows, setPlows] = useState<PlowStatus | null>(null);
  // Asking: on mount, on each rest of the map, on a timer.
  useMap(
    getMap,
    (map) => {
      let live = true;
      let asked: { west: number; south: number; east: number; north: number } | null = null;
      // The box the plow status answered: narrower than `asked` when the view is wide (routemaker/plowed.py SHOWN_SPAN_DEG).
      let plowBox: number[] | null = null;
      const ask = () => {
        const b = map.getBounds();
        const w = (b.getEast() - b.getWest()) * PAD;
        const h = (b.getNorth() - b.getSouth()) * PAD;
        asked = { west: b.getWest() - w, south: b.getSouth() - h, east: b.getEast() + w, north: b.getNorth() + h };
        void loadWinterMarks(origin, asked).then((found) => {
          // The same answer again changes nothing: an open card stays open.
          if (live && found) setMarks((had) => (JSON.stringify(had) === JSON.stringify(found) ? had : found));
        });
        void loadPlowStatus(origin, asked).then((found) => {
          if (!live || !found) return;
          plowBox = found.storm && found.box ? found.box : null;
          setPlows((had) => (JSON.stringify(had) === JSON.stringify(found) ? had : found));
        });
      };
      // The map at rest: asked only once the view has left the box last asked.
      const moved = () => {
        const b = map.getBounds();
        const out = (w: number, s: number, e: number, n: number) => b.getWest() < w || b.getSouth() < s || b.getEast() > e || b.getNorth() > n;
        if (!asked || out(asked.west, asked.south, asked.east, asked.north) || (plowBox && out(plowBox[0], plowBox[1], plowBox[2], plowBox[3]))) ask();
      };
      ask();
      map.on("moveend", moved);
      window.addEventListener(WINTER_SENT_EVENT, ask);
      const timer = window.setInterval(() => {
        if (document.visibilityState !== "hidden") ask();
      }, WINTER_MARKS_EVERY_MS);
      return () => {
        live = false;
        map.off("moveend", moved);
        window.removeEventListener(WINTER_SENT_EVENT, ask);
        window.clearInterval(timer);
      };
    },
    [origin],
  );
  // Drawing.
  useMap(
    getMap,
    (map) => {
      if (!marks) return;
      const ratio = Math.min(Math.max(globalThis.devicePixelRatio || 1, 1), 3);
      for (const level of [1, 2, 3, 4, 5]) {
        if (map.hasImage(winterMarkIconId(level))) continue;
        const { pixelRatio, ...image } = winterMarkIcon(level, ratio);
        map.addImage(winterMarkIconId(level), image, { pixelRatio });
      }
      setSource(map, WINTER_MARKS_SOURCE, winterMarksGeoJson(marks));
      if (!map.getLayer(WINTER_MARKS_LAYER)) map.addLayer(winterMarksLayer() as never);
      map.setLayoutProperty(WINTER_MARKS_LAYER, "visibility", "visible");
      const offCard = tapCard(map, WINTER_MARKS_LAYER, (id) => {
        const mark = marks[Number(id)];
        return mark ? winterMarkWords(mark) : null;
      });
      // A press on a badge is the badge's, never a point or the destination (MapView's main click).
      const offLayer = cardLayer(map, WINTER_MARKS_LAYER, () => {});
      return () => {
        offCard();
        offLayer();
      };
    },
    [marks],
  );
  // DC's plow status, in a storm only: a shadow under the stress colours, snowflakes over them. No press of its own:
  // a press on a street stays the map's.
  useMap(
    getMap,
    (map) => {
      const ids = plowLayerIds();
      if (!plows?.storm) {
        for (const id of ids) if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", "none");
        return;
      }
      setSource(map, PLOW_SOURCE, plowGeoJson(plows));
      const ratio = Math.min(Math.max(globalThis.devicePixelRatio || 1, 1), 3);
      if (!map.hasImage(PLOW_FLAKE_ICON)) {
        const { pixelRatio, ...image } = plowFlakeIcon(ratio);
        map.addImage(PLOW_FLAKE_ICON, image, { pixelRatio });
      }
      const { shadow, over } = plowLayers();
      // The shadow under the lowest stress line, so the colour sits on it; the flakes under the closed streets' casing
      // (closureMap.ts CLOSURE_LINE_LAYERS[0]), which sits under the street names (closuresUnderNames), else under Go's
      // other routes (routeChoice.ts CHOICE_CASING_LAYER), else the route. Named here: importing them costs the first load.
      const stress = map.getStyle?.()?.layers?.find((layer) => layer.id.startsWith("stress-"))?.id;
      const below = ["closure-casing", "route-choice-casing", ROUTE_BOTTOM_LAYER].find((id) => map.getLayer(id));
      if (!map.getLayer(PLOW_SHADOW_LAYER)) map.addLayer(shadow as never, stress ?? below);
      for (const layer of over) if (!map.getLayer(String(layer.id))) map.addLayer(layer as never, below);
      for (const id of ids) map.setLayoutProperty(id, "visibility", "visible");
    },
    [plows],
  );
  // The key, on the map itself while anything wintry is drawn (the owner, 2026-12-11: "If there's winter weather,
  // show a key directly on the map"): a row for each report level on the map, and in a DC storm what the plow marks
  // mean. Words only, no control. Styled here, not in styles.css: this part loads only in winter.
  useMap(
    getMap,
    (map) => {
      // The plow rows only where plow marks are drawn: in a storm, with some in the answer, close enough in to show.
      let control: { onAdd: () => HTMLElement; onRemove: () => void } | null = null;
      const draw = () => {
        if (control) map.removeControl(control);
        control = null;
        const zoom = typeof map.getZoom === "function" ? map.getZoom() : PLOW_MIN_ZOOM;
        const node = winterKey(marks ?? [], Boolean(plows && plowsDrawn(plows)) && zoom >= PLOW_MIN_ZOOM);
        if (!node) return;
        const added = { onAdd: () => node, onRemove: () => node.remove() };
        control = added;
        map.addControl(added, "bottom-right");
      };
      draw();
      map.on("zoomend", draw);
      return () => {
        map.off("zoomend", draw);
        if (control) map.removeControl(control);
      };
    },
    [marks, plows],
  );
  // Gone with the part that showed them.
  useEffect(
    () => () => {
      const map = getMap();
      if (map?.getLayer(WINTER_MARKS_LAYER)) map.setLayoutProperty(WINTER_MARKS_LAYER, "visibility", "none");
      for (const id of plowLayerIds()) if (map?.getLayer(id)) map.setLayoutProperty(id, "visibility", "none");
    },
    [getMap],
  );
  return null;
}

/** Whether an answer has plow marks to draw: a storm can count while the view holds none of DC's. */
export function plowsDrawn(status: PlowStatus): boolean {
  return status.storm && [status.plowed, status.areas, status.partial, status.partial_areas, status.unplowed, status.unplowed_areas].some((list) => list.length > 0);
}

/** The winter key's element, or null when nothing wintry is drawn. */
export function winterKey(marks: readonly WinterMark[], storm: boolean): HTMLElement | null {
  const levels = [...new Set(marks.map((mark) => mark.level))].sort((a, b) => a - b);
  if (!levels.length && !storm) return null;
  const key = document.createElement("ul");
  key.className = "maplibregl-ctrl winter-key";
  // A list still, though it shows no bullets (Safari reads a bulletless list as none).
  key.setAttribute("role", "list");
  key.setAttribute("aria-label", t("Snow and ice key"));
  Object.assign(key.style, {
    listStyle: "none",
    padding: "6px 8px",
    background: "var(--bg, #fff)",
    color: "var(--text, #16181d)",
    border: "1px solid var(--border, #cfd4dc)",
    borderRadius: "8px",
    // As the map's other small text: larger in accessibility mode (styles.css access-mode).
    fontSize: document.documentElement.classList.contains("access-mode") ? "max(1rem, 15px)" : "13px",
    lineHeight: "1.3",
    maxWidth: "15rem",
  });
  const row = (swatch: HTMLElement, words: string) => {
    const item = document.createElement("li");
    Object.assign(item.style, { display: "flex", alignItems: "center", gap: "6px", margin: "2px 0" });
    swatch.setAttribute("aria-hidden", "true");
    const label = document.createElement("span");
    label.textContent = words;
    item.append(swatch, label);
    key.append(item);
  };
  for (const level of levels) {
    const disc = document.createElement("span");
    const look = WINTER_MARK_LOOK[level] ?? WINTER_MARK_LOOK[1];
    disc.textContent = String(level);
    Object.assign(disc.style, {
      flex: "none",
      width: "18px",
      height: "18px",
      borderRadius: "50%",
      border: "1.5px solid #111827",
      // The map badge's light ring, so the disc stands off the dark panel too.
      boxShadow: "0 0 0 1px #e5e7eb",
      background: look.fill,
      color: level <= 2 ? "#111827" : "#ffffff",
      fontWeight: "700",
      fontSize: "11px",
      display: "inline-flex",
      alignItems: "center",
      justifyContent: "center",
    });
    row(disc, t(WINTER_LEVELS.find((l) => l.level === level)?.label ?? ""));
  }
  if (storm) {
    const band = (flakes: boolean) => {
      const swatch = document.createElement("span");
      swatch.textContent = flakes ? "\u2744\u2744\u2744" : "";
      Object.assign(swatch.style, {
        flex: "none",
        width: "30px",
        height: "14px",
        borderRadius: "7px",
        background: PLOW_SHADOW,
        color: "#ffffff",
        fontSize: "10px",
        lineHeight: "14px",
        textAlign: "center",
        textShadow: `0 0 1px ${PLOW_FLAKE_RIM}`,
      });
      return swatch;
    };
    row(band(true), t("Not plowed yet"));
    row(band(false), t("Plowed"));
  }
  return key;
}
