// Map overlays drawn from outside MapView (v0.7.0: repair stands, places to see, bikeshare docks), as RideGroup
// does: wait for the map, draw, and undo on the way out; a tap gives a small card in words, or a stop's card.
import { useEffect, useRef, useState } from "react";
import { Popup, type Map as MapLibreMap, type MapMouseEvent, type PopupOptions } from "maplibre-gl";
import type { LonLat } from "../lib/geo.ts";
import type { FeatureCards } from "../lib/mapGlue.ts";
import { fitPopup, holdInRide, rideRoom, roomTop } from "../lib/popupFit.ts";
import { stopCardElement, type StopAction, type StopActionFor, type StopCardWords } from "../lib/stopCard.ts";

/** Run `draw` once the map is there (App sets it when MapView is ready), and again when its inputs change. */
export function useMap(getMap: () => MapLibreMap | null, draw: (map: MapLibreMap) => void | (() => void), deps: unknown[]) {
  const [map, setMap] = useState<MapLibreMap | null>(() => getMap());
  useEffect(() => {
    if (map) return;
    const id = window.setInterval(() => {
      const found = getMap();
      if (found) {
        setMap(found);
        window.clearInterval(id);
      }
    }, 500);
    return () => window.clearInterval(id);
  }, [map, getMap]);
  const drawRef = useRef(draw);
  drawRef.current = draw;
  useEffect(() => {
    if (!map) return;
    return drawRef.current(map) ?? undefined;
    // The caller's inputs decide when it redraws.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [map, ...deps]);
}

/** The map's part the panel does not cover, and whether motion is reduced (App sets them; lib/popupFit.ts). */
let stopFrame: { padding: () => { top: number; left: number; bottom: number; right: number }; instant: () => boolean } | null = null;
export function setStopCardFrame(frame: typeof stopFrame) {
  stopFrame = frame;
}

/** The map's part the panel does not cover, as setStopCardFrame gives it; the whole map before that. */
export const coveredEdges = () => stopFrame?.padding() ?? { top: 0, left: 0, bottom: 0, right: 0 };

/**
 * Open a map card at `point`, clear of the buttons over the map and of the panel (lib/popupFit.ts), and keep it so as
 * its words change. Every card with a close button opens through here: MapLibre alone puts one anywhere on the map, so
 * its close button could be under Go's top buttons. `still`: opened again by the app, not by a press, so the map stays.
 */
export function openMapCard(map: MapLibreMap, point: LonLat, body: HTMLElement, options: PopupOptions & { widest?: number; still?: boolean }): Popup {
  const { widest = 240, still = false, ...rest } = options;
  // In a ride the card goes above its place, or under it where there is no room above, and is held clear of the ride's
  // buttons (lib/popupFit.ts holdInRide): no side anchors (the far paddings), as the card itself is moved sideways.
  const room = rideRoom(map.getContainer());
  // Otherwise it goes under its place until there is room over it below the top buttons, so the pan does not flip it up
  // under them again.
  const padding = room ? { top: room.top, bottom: 0, left: -9999, right: -9999 } : { top: roomTop(coveredEdges()), bottom: 0, left: 0, right: 0 };
  const popup = new Popup({ ...rest, maxWidth: `${room ? Math.min(widest, room.right - room.left) : widest}px`, padding })
    .setLngLat(point)
    .setDOMContent(body)
    .addTo(map);
  const element = popup.getElement();
  const fit = () => {
    if (!element) return;
    if (room) holdInRide(map.getContainer(), element, map.project(point));
    else if (stopFrame && !still) fitPopup(map, element, stopFrame.padding(), stopFrame.instant());
  };
  // After the card's own move, which MapLibre listens for first.
  if (room) map.on("move", fit);
  // Its words changed: fitted in the next frame (fitting may change its size again), unless the rider has moved the map since.
  let frame = 0;
  const grown = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(() => {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(fit);
  });
  const stopFitting = () => {
    cancelAnimationFrame(frame);
    grown?.disconnect();
  };
  if (!room) map.on("dragstart", stopFitting);
  grown?.observe(body);
  popup.on("close", () => {
    map.off("move", fit);
    map.off("dragstart", stopFitting);
    stopFitting();
  });
  fit();
  return popup;
}

/** A small card on a tap, in words; the same facts are in the lists. A stop's card is stopCard's, below. */
export function tapCard(map: MapLibreMap, layer: string | string[], words: (id: string) => string[] | null): () => void {
  let popup: Popup | null = null;
  const onClick = (event: MapMouseEvent & { features?: Array<{ properties?: Record<string, unknown> }> }) => {
    const id = event.features?.[0]?.properties?.id;
    const lines = typeof id === "string" ? words(id) : null;
    if (!lines) return;
    popup?.remove();
    const body = document.createElement("div");
    body.className = "place-card";
    for (const [i, line] of lines.entries()) {
      const p = document.createElement(i === 0 ? "strong" : "p");
      p.textContent = line;
      body.appendChild(p);
    }
    popup = openMapCard(map, [event.lngLat.lng, event.lngLat.lat], body, { widest: 260, className: "rail-popup place-popup" });
  };
  const layers = typeof layer === "string" ? [layer] : layer;
  map.on("click", layers, onClick);
  return () => {
    map.off("click", layers, onClick);
    popup?.remove();
  };
}

// --- Stops' cards (lib/stopCard.ts): food, places to see, repair, and the lettered pins ----------------------

/** The stop card open now, if any: one at a time, whichever opened it, and the layer whose dot opened it. */
let stopPopup: Popup | null = null;
let stopFrom: string | null = null;
/** The layers whose points open a stop card, for MapView's main click (stopCards). */
export const stopLayers = new Set<string>();
/** Whether a press is for a sign that finds its own (app/signPress.ts). */
export const stopPresses = new Set<(point: { x: number; y: number }) => boolean>();

/** Close the stop card, if one is open (only if `layer`'s dot opened it, when given). */
export function closeStopCard(layer?: string) {
  if (layer !== undefined && stopFrom !== layer) return;
  stopPopup?.remove();
  stopPopup = null;
}

/** Open a stop's card at `point`, kept clear of the panel and a ride's buttons; `focus` moves the focus into it (a keyboard pick). */
export function openStopCard(map: MapLibreMap, point: LonLat, words: StopCardWords, action: StopAction | null, focus = false, from: string | null = null) {
  closeStopCard();
  // A keyboard pick: the focus goes back where it was (the list's row, the sheet) when the card closes.
  const returnTo = focus && document.activeElement instanceof HTMLElement && document.activeElement !== document.body ? document.activeElement : null;
  const body = stopCardElement(words, action, () => closeStopCard());
  const popup = openMapCard(map, point, body, { widest: 260, className: "rail-popup place-popup", offset: 12, focusAfterOpen: focus });
  const element = popup.getElement();
  // On the whole card, so Escape works from its close button too.
  element?.addEventListener("keydown", (event) => {
    if (event.key === "Escape") closeStopCard();
  });
  popup.on("close", () => {
    if (stopPopup === popup) stopPopup = null;
    const lost = document.activeElement === document.body || !document.activeElement?.isConnected;
    if (lost && returnTo?.isConnected) returnTo.focus();
  });
  stopPopup = popup;
  stopFrom = from;
}

/**
 * A layer's points as stops: a press opens the point's card (what's there, the website, Route here or Add as stop),
 * never a route by itself (Stephen 2026-10-19: "don't auto route"). `at` gives a point's place and words.
 */
export function stopCard(
  map: MapLibreMap,
  layer: string,
  at: (id: string) => { point: LonLat; words: StopCardWords } | null,
  actionFor: StopActionFor,
): () => void {
  const onClick = (event: MapMouseEvent & { features?: Array<{ properties?: Record<string, unknown> }> }) => {
    const id = event.features?.[0]?.properties?.id;
    const found = typeof id === "string" ? at(id) : null;
    if (!found) return;
    openStopCard(map, found.point, found.words, actionFor(found.point, found.words.title), false, layer);
  };
  map.on("click", layer, onClick);
  stopLayers.add(layer);
  return () => {
    map.off("click", layer, onClick);
    stopLayers.delete(layer);
    closeStopCard(layer);
  };
}

/**
 * A layer whose points open the page's own card (a survey spot's, SurveyCard.tsx), not a stop card: a press on one is
 * the card's in MapView's main click, as a stop's is (never a point or the destination).
 */
export function cardLayer(map: MapLibreMap, layer: string, onPick: (id: string) => void): () => void {
  const onClick = (event: MapMouseEvent & { features?: Array<{ properties?: Record<string, unknown> }> }) => {
    const id = event.features?.[0]?.properties?.id;
    if (typeof id === "string") onPick(id);
  };
  map.on("click", layer, onClick);
  stopLayers.add(layer);
  return () => {
    map.off("click", layer, onClick);
    stopLayers.delete(layer);
  };
}

/** The stop cards as MapView's main click sees them (lib/mapGlue.ts FeatureCards): a press on one is the card's. */
export function stopCards(map: MapLibreMap): FeatureCards {
  return {
    open: () => stopPopup !== null && stopPopup.isOpen(),
    hits: ({ x, y }) => {
      if ([...stopPresses].some((taken) => taken({ x, y }))) return true;
      const layers = [...stopLayers].filter((layer) => map.getLayer(layer) && map.getLayoutProperty(layer, "visibility") !== "none");
      if (layers.length === 0) return false;
      const slop = 6;
      return map.queryRenderedFeatures([[x - slop, y - slop], [x + slop, y + slop]], { layers }).length > 0;
    },
  };
}

export function setSource(map: MapLibreMap, id: string, data: object): void {
  const source = map.getSource(id) as { setData?: (d: object) => void } | undefined;
  if (source?.setData) source.setData(data);
  else map.addSource(id, { type: "geojson", data: data as never });
}
