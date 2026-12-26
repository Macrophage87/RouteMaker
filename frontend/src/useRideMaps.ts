/**
 * The maps for no signal along a planned route, added by themselves where the rider turned that on (Settings' Maps for no
 * signal, "Add maps for rides I plan"): once the route has stayed on screen a while, or on Start or Save. A start also
 * notes which kept squares were used, and holds them until the ride ends (lib/ridePool.ts), as does each other line the
 * ride takes; nothing is downloaded for those. The code comes on first use.
 */
import { useEffect, useRef } from "react";
import type { LonLat } from "./lib/geo.ts";

/** A route shown this long counts as one planned, not passed over on the way to another. Our default. */
export const RIDE_MAPS_AFTER_MS = 15_000;

let loading: Promise<typeof import("./lib/regionPack.ts")> | null = null;
/** The code, loaded once: all that waits on this one promise runs in the order it was asked, so a ride's end never comes after the next one's start. */
export const rideMapsCode = () =>
  (loading ??= import("./lib/regionPack.ts").catch((error) => {
    loading = null;
    throw error;
  }));

/** On Save too (App.tsx). */
export function keepRideMaps(line: readonly LonLat[], started = false): void {
  void rideMapsCode().then((m) => m.keepAlong(line, started)).catch(() => undefined);
}

/** `line`: the planned route on screen. `ridden`: the line of the ride under way as it is now (App.tsx), null for none. */
export function useRideMaps(line: readonly LonLat[] | null, riding: boolean, ridden: readonly LonLat[] | null): void {
  const started = useRef(false);
  useEffect(() => {
    if (!riding) return;
    return () => {
      started.current = false;
      void rideMapsCode().then((m) => m.rideOver()).catch(() => undefined);
    };
  }, [riding]);
  useEffect(() => {
    if (!riding || !ridden) return;
    if (started.current) void rideMapsCode().then((m) => m.holdRide(ridden)).catch(() => undefined);
    else keepRideMaps(ridden, true);
    started.current = true;
  }, [riding, ridden]);
  useEffect(() => {
    if (!line || riding) return;
    const timer = setTimeout(() => keepRideMaps(line), RIDE_MAPS_AFTER_MS);
    return () => clearTimeout(timer);
  }, [line, riding]);
}
