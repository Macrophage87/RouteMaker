/**
 * What the steep round left on the route (core/steep_round.py, the API's `steep_round.left`): the steepest very steep
 * stretch a hill-avoiding ride, or one warned of descents, still rides after a way round was looked for. Round 8 (the r7
 * panel of 2026-12-11, Cargo 1): Woodley Park to Meridian Hill Park ended on 850 ft (258 m) at 11% with a loaded cargo
 * bike, and nothing but the map's marker said so.
 */
import type { RouteResponse } from "./api.ts";
import { formatDistance } from "./format.ts";
import { t } from "./i18n.ts";

/** The route's note line, or null where the round did not run or left nothing very steep. */
export function steepRoundNote(route: Pick<RouteResponse, "steep_round"> | null | undefined): string | null {
  const left = route?.steep_round?.left;
  if (!left) return null;
  const params = { pct: left.grade_pct, distance: formatDistance(left.to_m - left.from_m) };
  return left.direction === "down"
    ? t("Very steep descent on this route: up to {pct}% for {distance}. No gentler way was found. Take it slowly.", params)
    : t("Very steep climb on this route: up to {pct}% for {distance}. No gentler way was found. You may need to walk it.", params);
}
