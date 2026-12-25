/**
 * The steep downhills Ride warns of (the owner, 2026-12-25, picked "Yes, steep downhills only": "Says once, "In 500 feet,
 * steep downhill", where it averages 10% or more for about 400 ft (120 m)"). Read from the elevation chart's heights, so
 * nothing is said where the route has none (an offline one). Climbs are never said.
 */
import type { RouteResponse } from "./api.ts";

/** An average drop of this much, over STEEP_DOWN_M. The owner's pick. */
export const STEEP_DOWN_PCT = 10;
/** Four of the chart's samples, 30 m apart. The owner's pick. */
export const STEEP_DOWN_M = 120;
/** One that starts this near the end of the last is the same hill, not said again. Our default, unmeasured. */
export const STEEP_AGAIN_M = 300;

/**
 * On a named trail this long nothing is said: rail trails and towpaths are graded nearly flat, but the heights are the
 * hillside's they are cut into, and drew 10% drops on the Great Allegheny Passage. Our default, unmeasured.
 */
export const GRADED_TRAIL_M = 3000;

/** Where each steep downhill starts, metres along the route as the profile counts them. */
export function steepDownhills({ profile, description }: Pick<RouteResponse, "profile" | "description">): number[] {
  const { m = [], elevation_m: height = [] } = profile ?? {};
  const graded = (description ?? []).filter((e) => e.kind === "stretch" && e.facility === "path" && e.to_m - e.from_m >= GRADED_TRAIL_M && !/^(?:unnamed )?(?:path|sidewalk)\b/.test(e.street ?? "path"));
  const starts: number[] = [];
  let endM = -Infinity;
  for (let i = 0, j = 0; i < m.length; i++) {
    // The first sample STEEP_DOWN_M on, a metre short at most: the last sample of a leg is not on the 30 m grid.
    while (j < m.length && m[j] - m[i] < STEEP_DOWN_M - 1) j++;
    if (j === m.length) break;
    const drop = height.slice(i, j + 1).includes(null) ? 0 : height[i]! - height[j]!;
    if (drop * 100 < STEEP_DOWN_PCT * (m[j] - m[i])) continue;
    if (graded.some((e) => e.from_m <= m[i] && m[i] < e.to_m)) continue;
    // Not one the ride starts on: the rider sees it.
    if (m[i] > 0 && m[i] - endM > STEEP_AGAIN_M) starts.push(m[i]);
    endM = m[j];
  }
  return starts;
}
