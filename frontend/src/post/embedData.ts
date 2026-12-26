/** What an embedded route's map draws (embedMap.ts), read from the page's data (core/route_embed.py). Kept apart from
 * the map code so it can be tested without a browser. */
import { haversineM } from "../lib/geo.ts";

export type Position = [number, number];

export interface EmbedData {
  line: Position[];
  stops: Position[];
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

/** The line's extent as [[west, south], [east, north]]. */
export function extentOf(line: readonly Position[]): [Position, Position] {
  const out: [Position, Position] = [[Infinity, Infinity], [-Infinity, -Infinity]];
  for (const [lon, lat] of line) {
    out[0] = [Math.min(out[0][0], lon), Math.min(out[0][1], lat)];
    out[1] = [Math.max(out[1][0], lon), Math.max(out[1][1], lat)];
  }
  return out;
}

/** A loop ends where it starts, within this: one pin for both. */
const LOOP_M = 50;

/** The pins, the start last so it is drawn on top: stops by number, then the finish and the start. */
export function pinsOf({ line, stops }: Pick<EmbedData, "line" | "stops">): EmbedPin[] {
  const [start, finish] = [line[0], line[line.length - 1]];
  const loop = haversineM(start, finish) <= LOOP_M;
  return [
    ...stops.map((at, i): EmbedPin => ({ at, text: String(i + 1), label: `Stop ${i + 1}`, kind: "stop" })),
    ...(loop ? [] : [{ at: finish, text: "F", label: "Finish", kind: "finish" } as EmbedPin]),
    { at: start, text: "S", label: loop ? "Start and finish" : "Start", kind: "start" },
  ];
}
