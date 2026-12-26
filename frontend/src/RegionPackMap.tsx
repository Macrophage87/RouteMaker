// The map in Settings' popout of maps for no signal (RegionPackDialog.tsx): what there is a map for, what is on this
// phone, and the map picked. Pressed, it says where; the lists under it are the way in for a keyboard or a screen reader.
import type { MouseEvent } from "react";
import type { Box, LonLat } from "./lib/geo.ts";
import { PACK_MAP_LABEL, mapHolds, squaresArea, storedAreas, type KeptPack, type PackInfo, type PackList } from "./lib/regionPack.ts";
import { SQUARE_DEG, squareXY } from "./lib/squares.ts";

type AnyMap = PackInfo | KeptPack;
type Shape = LonLat[][][];

/** Ground wider than this, in degrees, opens on what is near the rider, with Show all beside it. Our default. */
const WIDE_DEG = 6;
/** How far from the rider "near" goes. Our default. */
const REACH_MILES = 200;
const MILES_PER_DEG = 69.09;
/** The drawing's own size; it is as wide as the popout. */
export const MAP_W = 320;
export const MAP_H = 250;
const PAD = 8;
/** Never drawn closer than this: a route's own few squares alone would tell nobody where they are. */
const LEAST_DEG = 2;

/** Where a map covers: its squares, or a whole pack's area as listed, now or last time. */
function shapeOf(map: AnyMap): Shape {
  if (map.squares) return squaresArea(Object.keys(map.squares)).shape;
  return ("area" in map && map.area ? map.area : storedAreas()?.areas[map.id])?.shape ?? [];
}
const shapesOf = (maps: readonly AnyMap[]): Shape => {
  const squares = new Set(maps.flatMap((map) => Object.keys(map.squares ?? {})));
  return [...squaresArea(squares).shape, ...maps.filter((map) => !map.squares).flatMap(shapeOf)];
};
const isFar = (map: AnyMap): boolean => ("area" in map && map.area ? map.area : map.squares ? null : storedAreas()?.areas[map.id])?.far === true;

/** The box round `shape`, or round what of it is `within`; null for nothing. */
function boxOf(shape: Shape, within: Box = [-Infinity, -Infinity, Infinity, Infinity]): Box | null {
  let [w, s, e, n] = [Infinity, Infinity, -Infinity, -Infinity];
  for (const [ring] of shape) {
    const xs = ring.map((p) => p[0]);
    const ys = ring.map((p) => p[1]);
    const [x0, y0, x1, y1] = [Math.max(within[0], Math.min(...xs)), Math.max(within[1], Math.min(...ys)), Math.min(within[2], Math.max(...xs)), Math.min(within[3], Math.max(...ys))];
    if (x0 >= x1 || y0 >= y1) continue;
    [w, s, e, n] = [Math.min(w, x0), Math.min(s, y0), Math.max(e, x1), Math.max(n, y1)];
  }
  return w < e ? [w, s, e, n] : null;
}
const inBox = (a: Box, b: Box) => a[0] >= b[0] && a[1] >= b[1] && a[2] <= b[2] && a[3] <= b[3];
const around = (a: Box, b: Box): Box => [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[2], b[2]), Math.max(a[3], b[3])];

export interface Frames {
  /** Everything, but what lies far off from where the rider is (Southwest Florida from Virginia, and the reverse). */
  all: Box | null;
  /** The ground near the rider, where all is wide; else null. */
  near: Box | null;
}

export function framesOf(maps: readonly AnyMap[], here: LonLat | null): Frames {
  const hereFar = !!here && maps.some((map) => isFar(map) && mapHolds(map, here));
  const side = maps.filter((map) => isFar(map) === hereFar);
  const shape = shapesOf(side.length ? side : maps);
  const all = boxOf(shape);
  if (!all || !here || all[2] - all[0] <= WIDE_DEG) return { all, near: null };
  const y = REACH_MILES / MILES_PER_DEG;
  const x = y / Math.cos((here[1] * Math.PI) / 180);
  return { all, near: boxOf(shape, [here[0] - x, here[1] - y, here[0] + x, here[1] + y]) };
}

/** The frame that shows `map`: the one there is where it can, or the usual one, widened to it; one far off, alone. */
export function frameFor(map: AnyMap, now: Box, { all, near }: Frames): Box {
  const own = boxOf(shapeOf(map));
  if (!own || inBox(own, now)) return now;
  const usual = near ?? all ?? own;
  if (isFar(map) && (!all || !inBox(own, all))) return own;
  return around(usual, own);
}

/** The outline of a map's ground: of squares, the sides no other of them shares. */
function outlineOf(map: AnyMap, xy: (p: LonLat) => string): string {
  if (!map.squares) return ringsOf(shapeOf(map), xy);
  const has = map.squares;
  const side = (a: [number, number], b: [number, number]) => `M${xy([a[0] * SQUARE_DEG, a[1] * SQUARE_DEG])}L${xy([b[0] * SQUARE_DEG, b[1] * SQUARE_DEG])}`;
  return Object.keys(has)
    .flatMap((id) => {
      const [x, y] = squareXY(id);
      return [
        has[`${x - 1}_${y}`] ? "" : side([x, y], [x, y + 1]),
        has[`${x + 1}_${y}`] ? "" : side([x + 1, y], [x + 1, y + 1]),
        has[`${x}_${y - 1}`] ? "" : side([x, y], [x + 1, y]),
        has[`${x}_${y + 1}`] ? "" : side([x, y + 1], [x + 1, y + 1]),
      ];
    })
    .join("");
}
const ringsOf = (shape: Shape, xy: (p: LonLat) => string) => shape.map((polygon) => polygon.map((ring) => `M${ring.map(xy).join("L")}Z`).join("")).join("");

// Towns for finding one's way: names on every map, so not translated; the larger first, as one whose name would lie on
// an earlier one's is left out.
const TOWNS: readonly [string, number, number][] = [
  ["Washington", -77.037, 38.907],
  ["New York", -74.006, 40.713],
  ["Boston", -71.059, 42.36],
  ["Pittsburgh", -79.996, 40.44],
  ["Richmond", -77.436, 37.541],
  ["Philadelphia", -75.165, 39.953],
  ["Buffalo", -78.878, 42.886],
  ["Portland", -70.257, 43.661],
  ["Baltimore", -76.612, 39.29],
  ["Roanoke", -79.941, 37.271],
  ["Norfolk", -76.286, 36.851],
  ["Albany", -73.756, 42.653],
  ["Charleston", -81.633, 38.35],
  ["Cumberland", -78.763, 39.652],
  ["Burlington", -73.212, 44.476],
  ["Bangor", -68.777, 44.801],
  ["Frederick", -77.41, 39.414],
  ["Charlottesville", -78.477, 38.03],
  ["Salisbury", -75.6, 38.366],
  ["Annapolis", -76.492, 38.978],
  ["Fredericksburg", -77.461, 38.303],
  ["Leesburg", -77.564, 39.116],
  ["Fort Myers", -81.872, 26.64],
  ["Sarasota", -82.531, 27.336],
  ["Naples", -81.795, 26.142],
];

/**
 * "Perhaps show a map of what covers what" (Stephen, 2026-11-15): the ground there is a map for, that on this phone filled,
 * the one picked outlined, where the rider is, and a few towns. Drawn from the maps' squares, so it shows with no signal.
 * `onTap`: the place pressed, and where on the drawing.
 */
export function RegionPackMap({
  maps,
  kept,
  picked,
  here,
  frame,
  onTap,
}: {
  maps: readonly AnyMap[];
  kept: readonly KeptPack[];
  picked: AnyMap | null;
  here: LonLat | null;
  frame: Box | null;
  onTap: (tap: Tap) => void;
}) {
  // Its place is kept while the list is on its way.
  const [w, s, e, n] = frame ?? [0, 0, 1, 1];
  const mid: LonLat = [(w + e) / 2, (s + n) / 2];
  const k = Math.cos((mid[1] * Math.PI) / 180);
  const scale = Math.min((MAP_W - 2 * PAD) / (Math.max(e - w, LEAST_DEG) * k), (MAP_H - 2 * PAD) / Math.max(n - s, LEAST_DEG * k));
  const at = ([lon, lat]: LonLat): [number, number] => [MAP_W / 2 + (lon - mid[0]) * k * scale, MAP_H / 2 - (lat - mid[1]) * scale];
  const xy = (p: LonLat) => at(p).map((v) => v.toFixed(1)).join(",");
  const shows = ([x, y]: readonly [number, number]) => x > 0 && x < MAP_W && y > 0 && y < MAP_H;

  const spot = here && shows(at(here)) ? at(here) : null;
  const named: { x: number; y: number; from: number; to: number; left: boolean; dot: boolean; name: string }[] = [];
  for (const [name, lon, lat] of frame ? TOWNS : []) {
    const [x, y] = at([lon, lat]);
    if (!shows([x, y])) continue;
    // A town near the right edge has its name on its left; one under the rider's dot, clear of it.
    const wide = name.length * 6 + 6;
    const left = x + wide > MAP_W;
    const dot = !spot || Math.hypot(spot[0] - x, spot[1] - y) > 9;
    const gap = dot ? 4 : 10;
    const town = { x: left ? x - gap : x + gap, y, from: left ? x - gap - wide : x - 4, to: left ? x + 4 : x + gap + wide, left, dot, name };
    if (!named.some((other) => Math.abs(other.y - y) < 13 && other.from < town.to && town.from < other.to)) named.push(town);
  }

  const press = (event: MouseEvent<SVGSVGElement>) => {
    const box = event.currentTarget.getBoundingClientRect();
    if (!frame || !box.width) return;
    const zoom = Math.min(box.width / MAP_W, box.height / MAP_H);
    const x = (event.clientX - box.left - box.width / 2) / zoom;
    const y = (event.clientY - box.top - box.height / 2) / zoom;
    const place = (dx: number, dy: number): LonLat => [mid[0] + (x + dx / zoom) / (k * scale), mid[1] - (y + dy / zoom) / scale];
    onTap({ x: event.clientX - box.left, y: event.clientY - box.top, place });
  };
  const outline = picked && frame ? outlineOf(picked, xy) : "";
  return (
    <svg className="region-pack-map" viewBox={`0 0 ${MAP_W} ${MAP_H}`} role="img" aria-label={PACK_MAP_LABEL} onClick={press}>
      {frame && <path d={ringsOf(shapesOf(maps), xy)} className="ground" />}
      {frame && <path d={ringsOf(shapesOf(kept), xy)} className="kept" />}
      {outline && <path d={outline} className="picked-edge" />}
      {outline && <path d={outline} className="picked" />}
      {named.map(({ x, y, left, dot, name }) => (
        <g key={name} className="region-pack-town" aria-hidden="true">
          {dot && <circle cx={left ? x + 4 : x - 4} cy={y} r="2.5" />}
          <text x={x} y={y + 4} textAnchor={left ? "end" : "start"}>
            {name}
          </text>
        </g>
      ))}
      {spot && <circle className="region-pack-here" cx={spot[0]} cy={spot[1]} r="6" />}
    </svg>
  );
}

/** A press on the map: where on it, in the page's pixels, and the place there, or so many pixels beside it. */
export interface Tap {
  x: number;
  y: number;
  place: (dx: number, dy: number) => LonLat;
}

/** What the map draws: every map listed, and those kept that are not (a route's own, one from before). */
export const drawnMaps = (list: PackList | null | undefined, kept: readonly KeptPack[]): AnyMap[] => {
  const listed = new Set(list?.packs.map((p) => p.id));
  return [...(list?.packs ?? []), ...kept.filter((k) => !listed.has(k.id))];
};
