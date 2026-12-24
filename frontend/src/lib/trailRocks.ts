/**
 * Mountain-bike trails on the route (Stephen 2026-11-07: "Use the trail color in the ribbon and brown dots that look
 * like rocks on the edges"): the ride's ribbon (AheadGraph.tsx) there in the trail's colour (its level's, or the unrated
 * trails' brown), with stones along both edges, in the trail's blaze color where it has one (Stephen 2026-12-24: "have
 * the blaze color be the rock color") and brown where not. The route line has the trail signs instead (lib/routeTrailLayers.ts).
 */
import type { TrailBlazeSpan } from "./api.ts";
import { BLAZE_BAND, BLAZE_RIM } from "./routeTrailLayers.ts";

export const TRAIL_ROCK = { fill: "#8a5a2e", edge: "#4a2c12" } as const;
/** Reads round a black stone on the light panel and the dark one. */
const BLACK_ROCK_EDGE = "#a8a29e";

/** A stone's fill and edge `atM` metres along the route: the shade of the blaze there, as on the route line, on a dark edge (gray round black), else brown. */
export function trailRock(blazes: readonly TrailBlazeSpan[], atM: number): { fill: string; edge: string } {
  const blaze = blazes.find((b) => atM >= b.from_m && atM < b.to_m)?.blaze;
  const fill = blaze && Object.hasOwn(BLAZE_BAND, blaze) ? BLAZE_BAND[blaze] : undefined;
  return fill ? { fill, edge: blaze === "black" ? BLACK_ROCK_EDGE : BLAZE_RIM } : TRAIL_ROCK;
}
