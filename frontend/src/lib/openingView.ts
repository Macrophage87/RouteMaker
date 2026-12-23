/**
 * Where the map opens (Stephen 2026-12-22: "The map always opens in dc and pans away. When far away, this adds
 * time."): the rider's last location, to about 1 km (0.6 mi), kept on this device only (localStorage) and never
 * sent. Unset, outside the map, or with storage blocked, the map opens on DC as before.
 *
 * The map's areas (GET /api/coverage) are kept too, so a spot in an area beyond DC-Baltimore is on the map, and its
 * pan limits hold it, before the API answers. They are public, and the API's answer replaces them each visit (an area
 * it no longer serves then leaves the pan limits, and the map moves inside them).
 */
import { browserStore, type KeyValueStore } from "./accessMode.ts";
import { addKeptRings, insideCoverage, type LonLat } from "./geo.ts";

export const AREAS_KEY = "routemaker.mapAreas";

/** Where the map opens with no spot in the link and none kept. */
export const DC_CENTRE: LonLat = [-77.03, 38.9];

/** Where the map opens: a link's spot (`#at=`), else the rider's last spot, else DC. */
export function openingCentre(openAt: LonLat | null | undefined, lastSpot: LonLat | null | undefined): LonLat {
  return openAt ?? lastSpot ?? DC_CENTRE;
}

interface MapMove {
  center: LonLat;
  zoom: number;
  offset?: [number, number];
}

/** A move of the map: `jump` is there at once (the first move to the rider: a flight from far away only costs
 * time), else a flight. */
export function moveMap(
  map: { flyTo(to: MapMove): unknown; easeTo(to: MapMove & { animate: boolean }): unknown },
  to: MapMove,
  jump: boolean,
): void {
  if (jump) map.easeTo({ ...to, animate: false });
  else map.flyTo(to);
}

/** The areas kept from the last visit, set as the map's (lib/geo.ts) until the API answers. */
export function restoreAreas(store: KeyValueStore | null = browserStore()): void {
  try {
    const raw = store?.getItem(AREAS_KEY);
    if (!raw) return;
    const rings: unknown = JSON.parse(raw);
    const ok = Array.isArray(rings) && rings.length > 0 && rings.every((ring) =>
      Array.isArray(ring) && ring.length >= 4 && ring.every((p) => Array.isArray(p) && Number.isFinite(p[0]) && Number.isFinite(p[1])));
    if (ok) addKeptRings(rings as number[][][]);
  } catch {
    // Unreadable: the built-in areas stand until the API answers.
  }
}

export function keepAreas(rings: readonly (readonly number[])[][], store: KeyValueStore | null = browserStore()): void {
  try {
    // Longitude and latitude only (a ring's point may carry a third number).
    store?.setItem(AREAS_KEY, JSON.stringify(rings.map((ring) => ring.map((p) => [p[0], p[1]]))));
  } catch {
    // Blocked site data: the built-in areas next time.
  }
}

export const LAST_SPOT_KEY = "routemaker.lastSpot";

/** Two decimals of a degree: about 1 km (0.6 mi), enough to open the map nearby and no closer. */
export function roundSpot(point: LonLat): LonLat {
  return [Math.round(point[0] * 100) / 100, Math.round(point[1] * 100) / 100];
}

export function readLastSpot(store: KeyValueStore | null = browserStore()): LonLat | null {
  try {
    const raw = store?.getItem(LAST_SPOT_KEY);
    if (!raw) return null;
    const [lon, lat] = raw.split(",").map(Number);
    const point: LonLat = [lon, lat];
    return Number.isFinite(lon) && Number.isFinite(lat) && insideCoverage(point) ? point : null;
  } catch {
    return null;
  }
}

/** Keeps the rider's location, rounded, when it is on the map; a spot off the map is not kept. */
export function writeLastSpot(point: LonLat, store: KeyValueStore | null = browserStore()): void {
  const [lon, lat] = roundSpot(point);
  // The rounded spot, as it will be read: one at an area's edge can round to just outside it.
  if (!insideCoverage([lon, lat])) return;
  try {
    const value = `${lon},${lat}`;
    if (store?.getItem(LAST_SPOT_KEY) !== value) store?.setItem(LAST_SPOT_KEY, value);
  } catch {
    // Blocked site data: the map opens on DC next time.
  }
}
