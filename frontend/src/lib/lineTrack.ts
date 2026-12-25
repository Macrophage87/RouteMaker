/**
 * Places on a made-up ride of a planned line: where the rider is at a distance along it, and straight on past a turn.
 * Shared by the cue bench (cueBench.ts) and the simulated ride (sim/simRide.tsx).
 */
import type { LonLat } from "./geo.ts";
import { pointAt, type RideModel } from "./navigate.ts";

const R = 6371008.8;

/** A point `metres` from `p` on a bearing (degrees from north). */
export function moved(p: LonLat, bearingDeg: number, metres: number): LonLat {
  const b = (bearingDeg * Math.PI) / 180;
  const dLat = (metres * Math.cos(b)) / R;
  const dLon = (metres * Math.sin(b)) / (R * Math.cos((p[1] * Math.PI) / 180));
  return [p[0] + (dLon * 180) / Math.PI, p[1] + (dLat * 180) / Math.PI];
}

/** Degrees from north, a to b. */
export function bearingOf(a: LonLat, b: LonLat): number {
  const la = (a[1] * Math.PI) / 180;
  const lb = (b[1] * Math.PI) / 180;
  const dl = ((b[0] - a[0]) * Math.PI) / 180;
  const y = Math.sin(dl) * Math.cos(lb);
  const x = Math.cos(la) * Math.sin(lb) - Math.sin(la) * Math.cos(lb) * Math.cos(dl);
  return ((Math.atan2(y, x) * 180) / Math.PI + 360) % 360;
}

export interface Placed {
  point: LonLat;
  headingDeg: number;
}

type Line = Pick<RideModel, "coordinates" | "along" | "lengthM">;

/** `m` metres along the line, heading the way it runs there. */
export function onLine(line: Line, m: number): Placed {
  return { point: pointAt(line, m), headingDeg: bearingOf(pointAt(line, Math.max(0, m - 3)), pointAt(line, Math.min(line.lengthM, m + 3))) };
}

/** `pastM` metres past the turn at `atM`, ridden straight on instead of turning. */
export function straightOn(line: Line, atM: number, pastM: number): Placed {
  const at = pointAt(line, atM);
  const headingDeg = bearingOf(pointAt(line, Math.max(0, atM - 20)), at);
  return { point: moved(at, headingDeg, pastM), headingDeg };
}
