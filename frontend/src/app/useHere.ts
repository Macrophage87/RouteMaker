// The rider's location as the planner holds it (App.tsx): its own module, with its own rendered test (useHere.test.tsx).
import { useEffect, useState } from "react";
import type { Fix } from "../lib/geolocation.ts";
import { writeLastSpot } from "../lib/openingView.ts";

/**
 * The rider's location ("Use my location", Go's start), in memory; its point alone, rounded to about 1 km (0.6 mi), is
 * kept on this device for where the map opens next time (lib/openingView.ts) and for the sun the colors follow
 * (lib/themeClock.ts), again only when the point moves.
 */
export function useHere(): [Fix | null, (fix: Fix | null) => void] {
  const [here, setHere] = useState<Fix | null>(null);
  const point = here?.point;
  useEffect(() => {
    if (point) writeLastSpot(point);
  }, [point]);
  return [here, setHere];
}
