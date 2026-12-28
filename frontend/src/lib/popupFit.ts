/**
 * A map card kept in the part of the map the panel does not cover (Stephen 2026-10-19: "when pressing the metro in
 * go mode the popup makes it hard to use"). MapLibre places a card inside the whole map, and on a phone the Go sheet
 * covers the map's lower half, so a station's card could open under it. The map is panned just enough instead.
 */

/** A box in pixels from the map's top left corner. */
export interface Box {
  top: number;
  left: number;
  bottom: number;
  right: number;
}

/**
 * How far to pan the map ([x, y], in pixels, as for map.panBy) so `card` sits inside `room`. Where the card is
 * taller or wider than the room, its top (left) edge is kept in view: the name and the buttons come first.
 */
export function popupPan(card: Box, room: Box): [number, number] {
  const along = (start: number, end: number, roomStart: number, roomEnd: number): number => {
    if (start < roomStart || end - start > roomEnd - roomStart) return start - roomStart;
    if (end > roomEnd) return end - roomEnd;
    return 0;
  };
  return [along(card.left, card.right, room.left, room.right), along(card.top, card.bottom, room.top, room.bottom)];
}

interface PannableMap {
  getContainer(): HTMLElement;
  panBy(offset: [number, number], options?: { duration?: number }): unknown;
}

/** A card is never held under this height for want of room, in pixels: its name and its buttons. Our default. */
const CARD_MIN = 120;
/** The buttons stay at a held card's foot only where they leave this much over them, in pixels: another button (34) and
 * its focus ring. Our default. */
const OVER_ROW = 38;

/**
 * Hold a card taller than the room to it (Plan's sheet at half height leaves little map): its words scroll, under its X,
 * and its buttons stay in view at its foot (styles.css .card-held). Measured afresh each time, as its words change.
 */
function holdHeight(element: HTMLElement, roomHeight: number) {
  const body = element.querySelector<HTMLElement>(".maplibregl-popup-content > :first-child");
  if (!body) return;
  const scrolled = body.scrollTop;
  body.style.maxHeight = "";
  body.style.scrollPaddingBottom = "";
  const row = body.querySelector<HTMLElement>(":scope > .station-actions");
  if (row) row.style.position = "";
  body.classList.remove("card-held");
  if (element.getBoundingClientRect().height <= roomHeight) return;
  // Measured again: held, its words are narrower, so it is taller.
  body.classList.add("card-held");
  const over = element.getBoundingClientRect().height - roomHeight;
  const held = Math.max(CARD_MIN, Math.floor(body.getBoundingClientRect().height - over));
  body.style.maxHeight = `${held}px`;
  if (row) {
    // What the keyboard goes to is scrolled clear of the buttons (WCAG 2.4.11), a row two or three lines high with
    // larger text. Too high for the card to show anything over it, the row scrolls with the words instead.
    const rowHeight = Math.ceil(row.getBoundingClientRect().height);
    if (held - rowHeight < OVER_ROW) row.style.position = "static";
    else body.style.scrollPaddingBottom = `${rowHeight}px`;
  }
  body.scrollTop = scrolled;
}

/** Where a card's top may be, in pixels from the map's: below the top buttons (Menu, Go/Plan, Layers), which `padding` frames. */
export const roomTop = (padding: { top: number }) => padding.top + 24;

/** Pan `map` so the open card `element` is clear of the panel, held to the room there is where it is taller; `padding` is
 * the map's framing (App's framePadding). */
export function fitPopup(map: PannableMap, element: HTMLElement, padding: { top: number; left: number; bottom: number; right: number }, instant: boolean) {
  const frame = map.getContainer().getBoundingClientRect();
  // A smaller margin than a route's framing above the panel, so a card
  // may cover the attribution.
  const room = { top: roomTop(padding), left: Math.max(padding.left - 32, 8), right: frame.width - 8, bottom: frame.height - Math.max(padding.bottom - 60, 8) };
  holdHeight(element, room.bottom - room.top);
  const rect = element.getBoundingClientRect();
  // Less room than the least a card is held to (larger text on a small phone): up beside the top buttons, not down under
  // the sheet, which would cover what the keyboard goes to in it.
  room.top = Math.min(room.top, Math.max(8, room.bottom - rect.height));
  const card = { top: rect.top - frame.top, left: rect.left - frame.left, bottom: rect.bottom - frame.top, right: rect.right - frame.left };
  const [x, y] = popupPan(card, room);
  if (Math.abs(x) >= 1 || Math.abs(y) >= 1) map.panBy([x, y], { duration: instant ? 0 : 250 });
}

/** A ride's round buttons keep this much space from a card, in pixels. */
const RIDE_GAP = 8;

/**
 * The part of the map a card can be read in during a ride or Roam: under the compass, above the bottom panel and left
 * of the side buttons, which are all drawn over the map's cards. Null outside a ride.
 */
export function rideRoom(map: HTMLElement): Box | null {
  const box = (selector: string) => document.querySelector(selector)?.getBoundingClientRect();
  const middle = box(".ride-middle");
  const rail = box(".ride-rail");
  if (!middle || !rail) return null;
  const frame = map.getBoundingClientRect();
  return {
    top: (box(".ride-compass")?.bottom ?? middle.top) - frame.top + RIDE_GAP,
    left: RIDE_GAP,
    right: rail.left - frame.left - RIDE_GAP,
    bottom: middle.bottom - frame.top - RIDE_GAP,
  };
}

/**
 * Keep the open card `element` inside the ride's room by moving the card, not the map: the map follows the rider, so
 * the next fix would undo a pan. Called as the card opens and at each move of the map; the card's tip still points at
 * its place (`at`, on the map, in pixels). A place that has left the map takes its card with it.
 */
export function holdInRide(map: HTMLElement, element: HTMLElement, at: { x: number; y: number }): void {
  const room = rideRoom(map);
  if (!room) return;
  const frame = map.getBoundingClientRect();
  element.style.translate = "";
  const rect = element.getBoundingClientRect();
  const seen = at.x >= 0 && at.y >= 0 && at.x <= frame.width && at.y <= frame.height;
  const card = { top: rect.top - frame.top, left: rect.left - frame.left, bottom: rect.bottom - frame.top, right: rect.right - frame.left };
  const [x, y] = seen ? popupPan(card, room) : [0, 0];
  element.style.translate = `${-x}px ${-y}px`;
  const tip = element.querySelector<HTMLElement>(".maplibregl-popup-tip");
  if (tip) tip.style.translate = `${Math.max(20 - rect.width / 2, Math.min(rect.width / 2 - 20, x))}px 0`;
}
