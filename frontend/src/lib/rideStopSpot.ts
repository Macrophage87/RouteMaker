/**
 * A ride's stop card (Stephen 2026-12-13: "have the stop have a border, like a button, that would pop up when pressed.
 * It would show the spot on a local map, focusing on the stop, with either a dot or an arrow with distance for the
 * rider. From there you can close, skip, or mark done. That way a stray press won't mess with routing.").
 *
 * The card's small map is centred on the stop at a close zoom, north up. The rider is a dot where they are inside its
 * view, else an arrow at its edge pointing their way with the distance beside it. Worked out here in Web Mercator
 * pixels, as MapLibre draws (512 px tiles), so the dot and the arrow sit where the map would put them, with or without
 * the map itself (no WebGL: the box alone, the marks still right).
 */
import type { LonLat } from "./geo.ts";
import { haversineM } from "./geo.ts";
import { formatDistance, formatDistanceOneUnit } from "./format.ts";
import { compassWord } from "./navigate.ts";
import type { RideStopMark } from "./pointKinds.ts";
// A stop's pin's name (pointKinds.ts, beside the pin's other words, so the map does not load the card's module).
export { stopPinName } from "./pointKinds.ts";
import { t } from "./i18n.ts";

/** The card map's zoom: a few blocks round the stop (about 1.9 m a pixel here; a 320 px map spans some 600 m). Our default, unmeasured. */
export const STOP_CARD_ZOOM = 15;
/** How far in from the map's edge the dot counts as inside, and the arrow sits (px): clear of the edge and the credit. Our default, unmeasured. */
export const STOP_CARD_INSET_PX = 22;

/** Web Mercator pixels at `zoom` (MapLibre's 512 px tiles). */
export function mercatorPx([lon, lat]: LonLat, zoom: number): { x: number; y: number } {
  const size = 512 * 2 ** zoom;
  const sin = Math.sin((Math.max(-85, Math.min(85, lat)) * Math.PI) / 180);
  return { x: ((lon + 180) / 360) * size, y: (0.5 - Math.log((1 + sin) / (1 - sin)) / (4 * Math.PI)) * size };
}

/** Where the rider shows on the card's map. `x`, `y`: px from its top left. An arrow's `angle`: degrees clockwise from up. */
export type RiderOnCard = { kind: "dot"; x: number; y: number } | { kind: "arrow"; x: number; y: number; angle: number; metres: number };

/**
 * The rider on a `width` by `height` map centred on `stop` at `zoom`: a dot inside the view (`inset` px in from its
 * edge), else an arrow on that inset edge, on the line from the stop toward the rider, pointing their way.
 */
export function riderOnCard(stop: LonLat, rider: LonLat, width: number, height: number, zoom = STOP_CARD_ZOOM, inset = STOP_CARD_INSET_PX): RiderOnCard {
  const c = mercatorPx(stop, zoom);
  const r = mercatorPx(rider, zoom);
  const dx = r.x - c.x;
  const dy = r.y - c.y;
  const halfW = Math.max(1, width / 2 - inset);
  const halfH = Math.max(1, height / 2 - inset);
  if (Math.abs(dx) <= halfW && Math.abs(dy) <= halfH) return { kind: "dot", x: width / 2 + dx, y: height / 2 + dy };
  const k = Math.min(dx === 0 ? Infinity : halfW / Math.abs(dx), dy === 0 ? Infinity : halfH / Math.abs(dy));
  const angle = ((Math.atan2(dx, -dy) * 180) / Math.PI + 360) % 360;
  return { kind: "arrow", x: width / 2 + dx * k, y: height / 2 + dy * k, angle, metres: haversineM(stop, rider) };
}

/** The arrow's words for a screen reader, and its short label: "You are 0.6 mi southwest". */
export function riderAwaySaid(stop: LonLat, rider: LonLat): string {
  return t("You are {distance} {direction}", { distance: formatDistance(haversineM(stop, rider)), direction: compassWord(stop, rider) });
}
export function riderAwayShown(metres: number): string {
  return formatDistanceOneUnit(metres);
}

/**
 * The Next line's button name: "Next stop: Union Market, 0.8 mi. Open stop", or with details (2026-12-13) "Next stop:
 * Union Market, 0.8 mi. Open stop to see its details".
 */
export function nextStopButtonName(shown: string, distance: string, details = false): string {
  return details
    ? t("Next stop: {name}, {distance}. Open stop to see its details", { name: shown, distance })
    : t("Next stop: {name}, {distance}. Open stop", { name: shown, distance });
}

/** The card's heading: the stop's name, else "Stop 2". */
export function stopCardTitle(stop: Pick<RideStopMark, "number" | "name">): string {
  return stop.name ?? t("Stop {number}", { number: stop.number });
}
/**
 * The line under it: "Stop 2", or "Stop 2 · next" for the next stop. A stop with no name has "Stop 2" for its heading
 * already, so its line is "Next stop" on the next one and none on a later one (the 2026-12-13 review: not said twice).
 */
export function stopCardLine(stop: Pick<RideStopMark, "number" | "name">, next: boolean): string | null {
  if (!stop.name) return next ? t("Next stop") : null;
  return next ? t("Stop {number} · next", { number: stop.number }) : t("Stop {number}", { number: stop.number });
}

export const STOP_SKIP = t("Skip");
export const STOP_CLOSE = t("Close");
/** The card map's label for a screen reader. */
export const STOP_MAP_LABEL = t("Map around the stop");
/** The card's details, for a screen reader: the box that holds the rider's own words (2026-12-13). */
export const STOP_DETAILS_REGION = t("Stop details");

/** Said as a stop is skipped: nothing waits on the new route, which comes in behind. */
export function skippedSaid(stop: Pick<RideStopMark, "number" | "name">): string {
  return stop.name ? t("Skipped {name}.", { name: stop.name }) : t("Skipped stop {number}.", { number: stop.number });
}

/** The stops left out by Already done? unanswered: one by its name, more by their number. */
export function stopsSkippedSaid(stops: readonly Pick<RideStopMark, "number" | "name">[]): string {
  return stops.length > 1 ? t("Skipped {n} stops.", { n: stops.length }) : stops.map(skippedSaid).join("");
}

/** A stop with no name, on the Next line's button: "Stop 1 of 3". */
export function stopOfCount(number: number, count: number): string {
  return t("Stop {number} of {count}", { number, count: Math.max(number, count) });
}

/** A stop's details as the voice says them coming up: the first line with words, the rest left on the screen (v0.41.0 review). */
export function firstLine(details: string): string {
  return details.split(/\r?\n/).map((line) => line.trim()).find((line) => line !== "") ?? "";
}
