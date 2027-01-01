/** What an embedded route's map draws (embedMap.ts), read from the page's data (core/route_embed.py). Kept apart from
 * the map code so it can be tested without a browser. */
import type { RouteResponse } from "../lib/api.ts";
import { haversineM } from "../lib/geo.ts";
import { tEs } from "../lib/i18n.ts";

export type Position = [number, number];

export interface EmbedData {
  line: Position[];
  stops: Position[];
  /** Its ratings, trails and blazes, as the app's route has them; none for an opened file's. */
  route?: Partial<Pick<RouteResponse, "distance_m" | "stress_spans" | "trail_levels" | "trail_blazes" | "road_hazards">>;
  /** The link preview's picture, shown where the map cannot be drawn. */
  picture: string;
}

export interface EmbedPin {
  at: Position;
  text: string;
  label: string;
  kind: "start" | "finish" | "stop";
}

export function readEmbedData(doc: Pick<Document, "getElementById"> = document): EmbedData | null {
  try {
    const data = JSON.parse(doc.getElementById("embed-data")?.textContent ?? "") as EmbedData;
    return Array.isArray(data.line) && data.line.length > 1 && Array.isArray(data.stops) ? data : null;
  } catch {
    return null;
  }
}

/** A loop ends where it starts, within this: one pin for both. */
const LOOP_M = 50;

/** The pins in the route's order. */
export function pinsOf({ line, stops }: Pick<EmbedData, "line" | "stops">): EmbedPin[] {
  const [start, finish] = [line[0], line[line.length - 1]];
  const loop = haversineM(start, finish) <= LOOP_M;
  return [
    { at: start, text: "S", label: loop ? tEs("Start and finish") : tEs("Start"), kind: "start" },
    ...stops.map((at, i): EmbedPin => ({ at, text: String(i + 1), label: tEs("Stop {number}", { number: i + 1 }), kind: "stop" })),
    ...(loop ? [] : [{ at: finish, text: "F", label: tEs("Finish"), kind: "finish" } as EmbedPin]),
  ];
}
