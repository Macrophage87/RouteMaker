/**
 * Tapping or clicking a water or restroom icon: a small card with what it is
 * (drinking or untreated water; a flush, basic or unmapped restroom), its
 * name, the details OSM gives (free or fee, wheelchair access, a bottle filler,
 * the season and hours) and the standing caution that it is volunteers'
 * mapping.
 *
 * The card offers Ride here, or Add as stop with a route (lib/stopCard.ts;
 * Stephen 2026-10-19: "don't auto route"), so the press is the card's alone:
 * it no longer also places a point or sets Go's destination. It closes on the
 * next map click, on its own button and on Escape, does nothing while the
 * layer is off, and holds back while another card is open. The same points
 * are listed in words along the route (lib/waterLegend.ts), so nothing here is
 * the only way to them.
 */
import type * as maplibregl from "maplibre-gl";
import type { Map as MapLibreMap } from "maplibre-gl";
import { openMapCard, stopPresses } from "./app/mapOverlay.ts";
import { WATER_LAYER, waterCard, type WaterPoint } from "./lib/waterRestrooms.ts";
import { stopCardElement, type StopActionFor } from "./lib/stopCard.ts";

export interface WaterInteractionOptions {
  visible(): boolean;
  otherPopupOpen(): boolean;
  point(id: string): WaterPoint | undefined;
  /** The card's Ride here or Add as stop (lib/stopCard.ts). */
  actionFor?: StopActionFor;
}

/** Pixels around a tap that still count as on the icon. */
const TAP_SLOP = 6;

/** The card's contents, as DOM; what it says is waterCard's (tested there). */
export function waterCardElement(p: WaterPoint): HTMLElement {
  const card = waterCard(p);
  const root = document.createElement("div");
  root.className = "water-popup";
  const title = document.createElement("strong");
  title.className = "water-kind";
  title.textContent = card.kind;
  root.append(title);
  if (card.name) {
    const name = document.createElement("p");
    name.className = "water-name";
    name.textContent = card.name;
    root.append(name);
  }
  for (const line of card.details) {
    const detail = document.createElement("p");
    detail.className = "water-detail";
    detail.textContent = line;
    root.append(detail);
  }
  const caution = document.createElement("p");
  caution.className = "water-caution";
  caution.textContent = card.caution;
  root.append(caution);
  return root;
}

export function attachWaterInteraction(map: MapLibreMap, options: WaterInteractionOptions) {
  let popup: maplibregl.Popup | null = null;
  const close = () => {
    popup?.remove();
    popup = null;
  };
  /** The place a press at `point` (screen pixels) is on, shown, within the tap slop; undefined if none. */
  const at = ({ x, y }: { x: number; y: number }): WaterPoint | undefined => {
    if (!options.visible() || !map.getLayer(WATER_LAYER)) return undefined;
    const box: [[number, number], [number, number]] = [
      [x - TAP_SLOP, y - TAP_SLOP],
      [x + TAP_SLOP, y + TAP_SLOP],
    ];
    // On a sign with this one only just beside it: the sign's card, not both (app/signPress.ts).
    if ([...stopPresses].some((taken) => taken({ x, y }))) return undefined;
    const feature = map.queryRenderedFeatures(box, { layers: [WATER_LAYER] })[0];
    const id = (feature?.properties as { id?: string } | undefined)?.id;
    return id ? options.point(id) : undefined;
  };
  const onClick = (event: maplibregl.MapMouseEvent) => {
    close();
    if (options.otherPopupOpen()) return;
    if (event.originalEvent.target !== map.getCanvas()) return;
    const p = at(event.point);
    if (!p) return;
    const content = waterCardElement(p);
    const card = waterCard(p);
    const name = card.name ? `${card.kind}, ${card.name}` : card.kind;
    const action = options.actionFor?.([p.lon, p.lat], name) ?? null;
    // The action row alone (the words are waterCardElement's): no title or lines.
    const actions = action ? stopCardElement({ title: name, lines: [] }, action, close).querySelector(".place-card-actions") : null;
    if (actions) content.append(actions);
    content.addEventListener("keydown", (key) => {
      // Its own Escape is not also a sheet's, and the focus goes back to the map it opened from (the 2026-10-29 a11y review).
      if (key.key !== "Escape") return;
      key.preventDefault();
      close();
      map.getCanvas().focus();
    });
    popup = openMapCard(map, [p.lon, p.lat], content, { className: "rail-popup water-card", offset: 10, focusAfterOpen: false });
  };
  const onKey = (event: KeyboardEvent) => {
    // An Escape a sheet or dialog has handled already is not also the card's (as MapView's, review a11y-10).
    if (event.key === "Escape" && !event.defaultPrevented) close();
  };
  map.on("click", onClick);
  window.addEventListener("keydown", onKey);
  return {
    close,
    open: () => popup !== null,
    /** Whether a press at `point` is on a shown place (its card's, not the map's: lib/mapGlue.ts featureCardPress). */
    hits: (point: { x: number; y: number }) => at(point) !== undefined,
    detach() {
      close();
      map.off("click", onClick);
      window.removeEventListener("keydown", onKey);
    },
  };
}
