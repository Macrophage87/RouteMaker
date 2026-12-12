/**
 * The leg ridden now, drawn over the rest (Stephen, riding a 14-stop loop: "Ideally we should focus mainly on the next
 * point and put the other routes as lower alpha"): on a ride with stops, the route from the rider to the next stop not
 * yet reached is drawn at full strength and the rest of it (the later legs, and the part ridden) at LATER_LEG_OPACITY,
 * the leg on top where the route crosses or doubles back on itself. A ride to one place has no focus and is drawn as
 * before.
 */
import { haversineM, type LonLat } from "./geo.ts";

/** The later legs' and the ridden part's strength beside the leg ridden now. Our default, unmeasured. */
export const LATER_LEG_OPACITY = 0.35;

/** The leg ridden now, in metres along the route's own vertices (navigate.ts lineAlong). */
export interface LegFocus {
  fromM: number;
  toM: number;
}

interface LineFeature {
  type: "Feature";
  properties?: Record<string, unknown> | null;
  geometry: { type: string; coordinates: unknown };
}

interface Collection {
  type: "FeatureCollection";
  features: LineFeature[];
}

const key = (p: readonly number[]) => `${p[0]},${p[1]}`;

function cutAt(a: LonLat, b: LonLat, share: number): LonLat {
  return [a[0] + (b[0] - a[0]) * share, a[1] + (b[1] - a[1]) * share];
}

/**
 * One line cut where the leg begins and ends: its pieces, each with `focus` 1 on the leg and 0 off it. `startM` is the
 * line's first vertex's metres along the route.
 */
function cutLine(coordinates: readonly LonLat[], startM: number, focus: LegFocus): { focus: 0 | 1; coordinates: LonLat[] }[] {
  const out: { focus: 0 | 1; coordinates: LonLat[] }[] = [];
  const on = (m: number): 0 | 1 => (m >= focus.fromM && m < focus.toM ? 1 : 0);
  let atM = startM;
  let piece: LonLat[] = [coordinates[0]];
  let state = on(atM);
  for (let i = 1; i < coordinates.length; i += 1) {
    const a = coordinates[i - 1];
    const b = coordinates[i];
    const length = haversineM(a, b);
    const endM = atM + length;
    // A leg's end on a vertex.
    if (on(atM) !== state) {
      if (piece.length >= 2) out.push({ focus: state, coordinates: piece });
      piece = [a];
      state = on(atM);
    }
    // The leg's ends inside this step, in order.
    for (const edge of [focus.fromM, focus.toM]) {
      if (edge > atM && edge < endM && length > 0) {
        const cut = cutAt(a, b, (edge - atM) / length);
        piece.push(cut);
        if (piece.length >= 2) out.push({ focus: state, coordinates: piece });
        piece = [cut];
        state = on(edge);
      }
    }
    piece.push(b);
    atM = endM;
  }
  if (piece.length >= 2) out.push({ focus: state, coordinates: piece });
  return out;
}

/**
 * The route's line features (the line itself, its stress sections, its lane marks or trails, in the route's order),
 * each cut at the leg's ends and marked `focus` 1 on the leg, 0 off it. A feature's place along the route is read from
 * the route's own vertices it shares, the first at or after the one before it, so a section that begins between two
 * vertices or a mark with gaps before it are placed right. Unchanged with no focus.
 */
export function focusFeatures<T extends LineFeature | Collection>(data: T, route: readonly LonLat[], focus: LegFocus | null): T | Collection {
  if (!focus || route.length < 2) return data;
  const features: LineFeature[] = data.type === "FeatureCollection" ? (data as Collection).features : [data as LineFeature];
  const alongs = new Map<string, number[]>();
  let m = 0;
  route.forEach((p, i) => {
    if (i > 0) m += haversineM(route[i - 1], p);
    const k = key(p);
    const list = alongs.get(k);
    if (list) list.push(m);
    else alongs.set(k, [m]);
  });
  let cursorM = 0;
  const out: LineFeature[] = [];
  for (const feature of features) {
    if (feature.geometry.type !== "LineString") {
      out.push(feature);
      continue;
    }
    const coordinates = feature.geometry.coordinates as LonLat[];
    if (coordinates.length < 2) continue;
    // The first of its vertices that is the route's, at or after the last feature's start; the metres back to its own start.
    let startM = cursorM;
    let back = 0;
    for (let i = 0; i < coordinates.length; i += 1) {
      if (i > 0) back += haversineM(coordinates[i - 1], coordinates[i]);
      const found = alongs.get(key(coordinates[i]))?.find((at) => at - back >= cursorM - 1);
      if (found !== undefined) {
        startM = Math.max(0, found - back);
        break;
      }
    }
    cursorM = startM;
    for (const piece of cutLine(coordinates, startM, focus)) {
      out.push({ type: "Feature", properties: { ...(feature.properties ?? {}), focus: piece.focus }, geometry: { type: "LineString", coordinates: piece.coordinates } });
    }
  }
  return { type: "FeatureCollection", features: out };
}

/** A route layer's opacity with a leg in focus: its own on the leg, LATER_LEG_OPACITY of it off it; its own with none. */
export function focusedOpacity(base: number, focus: LegFocus | null): number | unknown[] {
  if (!focus || base === 0) return base;
  return ["*", base, ["case", ["==", ["get", "focus"], 0], LATER_LEG_OPACITY, 1]];
}

/** The leg drawn over the rest where the route meets itself (a layer's `line-sort-key`); undefined with no focus. */
export function focusSortKey(focus: LegFocus | null): unknown[] | undefined {
  return focus ? ["coalesce", ["get", "focus"], 1] : undefined;
}
