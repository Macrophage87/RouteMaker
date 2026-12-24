import type { RouteResponse } from "./api.ts";

type Climbed = Pick<RouteResponse, "climb_m"> & Partial<Pick<RouteResponse, "descent_m" | "profile" | "offline">>;

/**
 * Whether the route's climb and descent are figures at all. The API answers 0 and 0 for a line whose heights it does not
 * have (Walk, or a ride the router did not draw: core/api.py `_unrouted_line`), as a route planned on the phone does
 * (lib/offlinePlan.ts); a level route with heights has its elevation profile. Unknown, no climb is said, never "0 ft".
 */
export function climbKnown(route: Climbed): boolean {
  return !route.offline && (route.climb_m > 0 || (route.descent_m ?? 0) > 0 || !!route.profile);
}
