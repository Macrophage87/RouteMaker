/**
 * Whether the live map is new enough for Mountain Bike's "ATV trails" switch to do anything (try-out of v0.50.0). It
 * comes with GET /api/coverage (`properties.atv_trails`, core/routing.py atv_trails_ready), so the line by the switch
 * goes with the map swap, with no release. Not known: no line.
 */
import { useEffect, useSyncExternalStore } from "react";
import { fetchCoverage } from "./mapGlue.ts";

let ready: boolean | null = null;
const listeners = new Set<() => void>();

/** Take GET /api/coverage's properties. */
export function setAtvTrailsReady(properties: Record<string, unknown> | null | undefined): void {
  const said = properties?.atv_trails;
  ready = typeof said === "boolean" ? said : null;
  for (const listener of listeners) listener();
}

const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => void listeners.delete(listener);
};
const waiting = () => ready === false;

/**
 * Whether the switch waits for the next map. Each time it comes on screen (`shown`) saying so, it asks again: the map
 * may have been swapped since the page opened. The browser answers from its own copy while that is fresh.
 */
export function useAtvTrailsWait(shown: boolean): boolean {
  const wait = useSyncExternalStore(subscribe, waiting, waiting);
  const look = wait && shown;
  useEffect(() => {
    if (look) void fetchCoverage(window.location.origin).then((coverage) => coverage && setAtvTrailsReady(coverage.properties));
  }, [look]);
  return wait;
}
