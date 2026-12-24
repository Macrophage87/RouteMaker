/**
 * The rider's last location as it is kept on this device (lib/openingView.ts writes it), to about 1 km (0.6 mi).
 * Its own small module, so the page's theme (lib/themeClock.ts), which runs before anything is drawn, reads it without
 * loading the map's areas.
 */
import { browserStore, type KeyValueStore } from "./accessMode.ts";
import type { LonLat } from "./geo.ts";

export const LAST_SPOT_KEY = "routemaker.lastSpot";

/** The kept spot, on the map or not; null when none is kept, it does not read as a place, or storage refuses. */
export function keptSpot(store: KeyValueStore | null = browserStore()): LonLat | null {
  try {
    const raw = store?.getItem(LAST_SPOT_KEY);
    if (!raw) return null;
    const [lon, lat] = raw.split(",").map(Number);
    return Math.abs(lon) <= 180 && Math.abs(lat) <= 90 ? [lon, lat] : null;
  } catch {
    return null;
  }
}
