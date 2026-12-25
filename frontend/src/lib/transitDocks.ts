/**
 * The docks a transit trip's share bike is taken from and returned to (Bikeshare + transit), as map markers beside plain
 * Bikeshare's (lib/bikeshare.ts dockMarkers): the take step's end and the share-bike step's end, numbered in the order
 * ridden and named by their steps' own words. The plan has no counts for them, so none is said.
 */
import type { RouteResponse } from "./api.ts";
import type { DockMarker } from "./bikeshare.ts";
import type { LonLat } from "./geo.ts";
import { stepText } from "./rideTrip.ts";

export function transitDocks(route: Pick<RouteResponse, "geometry" | "transit"> | null | undefined): DockMarker[] {
  const docks: DockMarker[] = [];
  for (const step of route?.transit?.steps ?? []) {
    if (step.mode !== "take" && step.mode !== "bikeshare") continue;
    const line = (step.route_line ? route?.geometry.coordinates : step.coordinates) as LonLat[] | undefined;
    const at = line?.[line.length - 1];
    if (at) docks.push({ role: step.mode === "take" ? "take" : "return", lon: at[0], lat: at[1], badge: String(docks.length + 1), label: stepText(step) });
  }
  return docks;
}
