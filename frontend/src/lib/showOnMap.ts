/**
 * Show on map in a ride: a place found (lib/detourSearch.ts), said and framed beside the rider. On its own because the
 * planner's page uses it before a ride, and the Detour search loads with the ride.
 */
import type { LonLat } from "./geo.ts";
import { t } from "./i18n.ts";
import { placeLetter } from "./letteredPlaces.ts";
import type { Nearby } from "./nearest.ts";

/** A row's Show on map, named as Find food's is: "Show on map: Drinking water, marker B". */
export function detourShowName(item: Nearby, index: number): string {
  return t("Show on map: {place}, marker {letter}", { place: item.place.title, letter: placeLetter(index) });
}

/** Said as Show on map frames the place. */
export function detourShownSaid(item: Nearby, index: number): string {
  return t("Showing {place} on the map, marker {letter}.", { place: item.place.title, letter: placeLetter(index) });
}

/** A box on the screen, in CSS pixels (a getBoundingClientRect). */
export interface ScreenBox {
  top: number;
  bottom: number;
  left: number;
  right: number;
}

/**
 * Show on map's padding in a ride: the map between the ride's card and its bottom panel (`middle`) and left of its
 * side buttons (`rail`), with room above the place for its pin, which stands 40 px over its point. Where the screen is
 * short (Large text's card), the paddings shrink together so at least 120 px of map stays each way.
 */
export function rideOpenPadding(map: ScreenBox, middle: ScreenBox | null, rail: ScreenBox | null): ScreenBox {
  const top = Math.max(0, (middle?.top ?? map.top) - map.top) + 60;
  const bottom = Math.max(0, map.bottom - (middle?.bottom ?? map.bottom)) + 30;
  const right = Math.max(0, map.right - (rail?.left ?? map.right)) + 30;
  const left = 40;
  const fit = (a: number, b: number, size: number): [number, number] => {
    const room = Math.max(0, size - 120);
    if (a + b <= room) return [a, b];
    const k = room / (a + b);
    return [Math.floor(a * k), Math.floor(b * k)];
  };
  const [t1, b1] = fit(top, bottom, map.bottom - map.top);
  const [l1, r1] = fit(left, right, map.right - map.left);
  return { top: t1, bottom: b1, left: l1, right: r1 };
}

/** The box that frames the place and the rider together, [west, south] and [east, north]: Show on map's view. */
export function frameAround(points: readonly LonLat[]): [LonLat, LonLat] {
  const lons = points.map((p) => p[0]);
  const lats = points.map((p) => p[1]);
  return [
    [Math.min(...lons), Math.min(...lats)],
    [Math.max(...lons), Math.max(...lats)],
  ];
}
