// A ferry pressed on the map (Stephen, 2027-01-01: "You should be able to click on the track for the ferry and find out
// it's landing points as well as it's websites. Also adding that crossing to a route."): what its card says, and where its
// crossing goes in a route. Drawn and pressed in app/FerriesOverlay.ts; the facts are scripts/build_ferries.py's.
import { haversineM, type LonLat } from "./geo.ts";
import { t } from "./i18n.ts";
import type { StopAction, StopCardWords } from "./stopCard.ts";

/** A landing, a point on the ferry's own line, and the other landing: a route through the three takes the ferry. */
export type Crossing = readonly [LonLat, LonLat, LonLat];

export interface Ferry {
  properties: {
    zoom: number;
    name?: string;
    no_bikes?: true;
    /** Who runs it. */
    by?: string;
    web?: string;
    /** Its landings' names, where its own name does not say them. */
    ends?: [string, string];
    seasonal?: true;
    /** Absent where routes do not take it. */
    cross?: Crossing;
  };
  geometry: { coordinates: LonLat[] };
}

/** What a ferry's card offers; null when nothing (a ride under way, or a ride type with no stops). */
export type FerryActionFor = (ferry: Ferry) => StopAction | null;

export const ferryName = ({ properties: p }: Ferry): string => p.name ?? p.ends?.join(" – ") ?? p.by ?? t("Ferry");

/** `riding`: its name and landings alone, nothing to read on the move. */
export function ferryWords(ferry: Ferry, riding: boolean): StopCardWords {
  const { by, ends, no_bikes, cross, seasonal, web } = ferry.properties;
  const title = ferryName(ferry);
  const lines = ends && ferry.properties.name ? [`${ends[0]} – ${ends[1]}`] : [];
  if (riding) return { title, lines };
  if (by && by !== title) lines.push(by);
  if (seasonal && !/seasonal/i.test(title)) lines.push(t("Seasonal."));
  lines.push(no_bikes ? t("No bikes") : cross ? t("Check times, fare and bike rules.") : t("Bike rule unclear"));
  return { title, lines, website: web };
}

/**
 * The crossing put in a route where it adds the least distance, boarding at whichever landing does: the new points, and
 * the index of the landing boarded at. `mark` makes the three pairs (two stops and a via). On a loop, the way home is a
 * place for it too. With a start alone it goes after it; with nothing, it is the route. `onFerry`: whether a point is on
 * another ferry's line, whose own two legs stay whole.
 */
export function addCrossing(points: readonly LonLat[], [a, on, b]: Crossing, loop: boolean, mark: (crossing: Crossing) => LonLat[], onFerry: (index: number) => boolean = () => false): { points: LonLat[]; index: number } {
  let best = { cost: Number.POSITIVE_INFINITY, index: points.length, back: false };
  const last = loop && points.length > 1 ? points.length : Math.max(points.length - 1, Math.min(points.length, 1));
  for (let index = 1; index <= last; index += 1) {
    if (onFerry(index - 1) || onFerry(index)) continue;
    const from = points[index - 1];
    const to = points.length > 1 ? points[index % points.length] : null;
    for (const back of [false, true]) {
      const [board, land] = back ? [b, a] : [a, b];
      const cost = haversineM(from, board) + (to ? haversineM(land, to) - haversineM(from, to) : 0);
      if (cost < best.cost) best = { cost, index, back };
    }
  }
  const made = mark(best.back ? [b, on, a] : [a, on, b]);
  return { points: [...points.slice(0, best.index), ...made, ...points.slice(best.index)], index: best.index };
}

/** How near the planned line comes to the point on the ferry when it takes it (our default; a simplified line is within 20 m), and on a short ferry a third of the way to a landing. */
const ON_FERRY_M = 100;

/** Whether a planned line takes the ferry. */
export function takesFerry(line: readonly LonLat[], [a, on, b]: Crossing): boolean {
  const near = Math.min(ON_FERRY_M, haversineM(a, on) / 3, haversineM(on, b) / 3);
  const east = Math.cos((on[1] * Math.PI) / 180) * 111_320;
  const flat = line.map(([x, y]) => [(x - on[0]) * east, (y - on[1]) * 111_320]);
  return flat.some(([x1, y1], i) => {
    const [x2, y2] = flat[i + 1] ?? [x1, y1];
    const [dx, dy] = [x2 - x1, y2 - y1];
    const along = dx || dy ? Math.min(1, Math.max(0, -(x1 * dx + y1 * dy) / (dx * dx + dy * dy))) : 0;
    return Math.hypot(x1 + along * dx, y1 + along * dy) <= near;
  });
}
