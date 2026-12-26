/**
 * The maps for no signal along a planned route, added by themselves where the rider turned that on (Settings' Maps for no
 * signal, "Add maps for rides I plan"): once the route has stayed on screen a while, or on Start or Save. A start also
 * notes which kept squares were used, and holds them until the ride ends (lib/ridePool.ts). Nothing is done during the ride. The code comes on first use.
 */
import { useEffect, useRef } from "react";
import type { LonLat } from "./lib/geo.ts";

/** A route shown this long counts as one planned, not passed over on the way to another. Our default. */
export const RIDE_MAPS_AFTER_MS = 15_000;

/** On Save too (App.tsx). */
export function keepRideMaps(line: readonly LonLat[], started = false): void {
  void import("./lib/regionPack.ts").then((m) => m.keepAlong(line, started)).catch(() => undefined);
}

export function useRideMaps(line: readonly LonLat[] | null, riding: boolean): void {
  const now = useRef(line);
  now.current = line;
  useEffect(() => {
    if (!riding) return;
    if (now.current) keepRideMaps(now.current, true);
    return () => void import("./lib/regionPack.ts").then((m) => m.rideOver()).catch(() => undefined);
  }, [riding]);
  useEffect(() => {
    if (!line || riding) return;
    const timer = setTimeout(() => keepRideMaps(line), RIDE_MAPS_AFTER_MS);
    return () => clearTimeout(timer);
  }, [line, riding]);
}
