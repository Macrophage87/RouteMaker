/**
 * Trailmaxxing's flag for a heavy-traffic road it could not get round (the r7 panel, 2026-12-11: Columbia to Ellicott
 * City rode 0.28 mi of a 40 mph LTS 4 road with nothing said; Stephen the same day kept the ride type's distance
 * ceiling, measured from the target distance): one short line with the route's warnings, naming the road and its
 * length, as Novice and Nervous's flag does (lib/noviceOffer.ts), in the same words. The server says when
 * (core.held_busy: more than 100 m of LTS 4 or Avoid road ridden).
 */
import type { RouteResponse } from "./api.ts";
import { formatDistance } from "./format.ts";
import { t } from "./i18n.ts";

/** The flag's one line, or null where the route has none or is Go's first route (the full plan decides it). */
export function heldBusyText(route: Pick<RouteResponse, "held_busy" | "provisional"> | null): string | null {
  const note = route?.held_busy;
  if (!note || route?.provisional === true) return null;
  const distance = formatDistance(note.busiest.metres);
  const street = note.busiest.name;
  return street ? t("Busy road ahead: {street}, {distance}.", { street, distance }) : t("Busy road ahead: {distance}.", { distance });
}
