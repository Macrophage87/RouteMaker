/**
 * The mountain-bike trail areas zoomed out (stressStyle.js MTB_AREA; the owner, 2026-12-20: "Given the sparsity, maybe
 * something to indicate the number and difficulty of trails in the area too."). Below zoom 12 the trails the stress
 * tiles carry in view are measured, each piece within its own tile (a tile's features run into its neighbours' by the
 * tile buffer, which would otherwise count twice), joined into areas by distance on a fixed grid (so an area is the
 * same at every zoom), and drawn as one badge per area: its length, a bar split by difficulty and wider for a longer
 * area, and the name of the park it is in where the base map names one (Stephen, 2026-12-20: "Also make the bar wider
 * if there's more trails. If the area is named, include that."). Plain geometry in, plain numbers out, so node --test
 * can check it; `syncMtbAreas` runs it on the map when it comes to rest.
 *
 * WHERE THE NAMES COME FROM (looked at 2026-12-20 on our pinned archive, build.protomaps.com/20261218.pmtiles, over
 * Patapsco, Gunpowder and Fountainhead): the base map's `landuse` polygons (park, nature_reserve, national_park,
 * forest...) carry a kind but no name; the name is on the `pois` layer's point for the same OSM place, with the same
 * feature id, in the same tile. A tile at zoom z holds the points of places with min_zoom up to z + 1, which Protomaps
 * sets by size: Patapsco Valley State Park from 8, Fountainhead Regional Park from 11, a park's sub-area ("Patapsco
 * Valley State Park Woodstock Area") from 12. A `protected_area` (Patapsco Valley and Gunpowder Falls State Parks) has
 * its point but no polygon at all, so an area no named polygon holds takes, failing that, the named point among its
 * trails (within about a kilometre of one, half of them within ten) of the biggest place, the lowest min_zoom (`areaName`).
 * A park whose point sits in a tile not loaded yet gets no name until it loads. Names that are a road, a trail, a race course or a
 * leftover holding are never used (NOT_A_PARK), and an area with no named park round or among its trails stays
 * unnamed: never a name guessed from a trail's own name or from a park merely near it.
 */
import {
  MTB_AREA,
  MTB_AREA_LAYER_ID,
  MTB_AREA_SOURCE_ID,
  MTB_LEVELS,
  MTB_MIN_ZOOM,
  MTB_MODE_MIN_ZOOM,
  MTB_SIGN,
  MTB_TRAIL,
  MTB_UNRATED_KEY,
  STRESS_TILE_LAYER,
  accessibilityOn,
  mtbAreaTrailFilter,
} from "../stressStyle.js";
import { METRES_PER_MILE } from "./format.ts";
import { BASEMAP_SOURCE_ID, STRESS_SOURCE_ID } from "./mapStyle.ts";
import { barFoot, mtbAreaBox, mtbAreaHalf, mtbSignShape, signPixelRatio, type Box, type SignImageMap } from "./mtbSigns.ts";
import { hexToRgb, rasterise, type Raster, type Rgb } from "./stationIcons.ts";
import { metricFirst } from "./units.ts";

export { mtbAreaBox };

/** The Earth's circumference at the equator, in metres: one unit of Web Mercator across, there. */
const EARTH_M = 40_075_016.686;
/**
 * The bar's order and the `has_` keys: unrated (MTB_UNRATED_KEY) first, then green, blue, black, red. Stephen, 2026-12-20:
 * "Brown should probably go first. They tend to be natural surface trails people don't bother to rate".
 */
export const AREA_LEVEL_KEYS: readonly number[] = [MTB_UNRATED_KEY, ...MTB_LEVELS.map((l) => l.level)];

/**
 * The tiles below zoom 11 are simplified to one tile unit (src/core/stress_tiles.py, ST_Simplify), which cuts a winding
 * trail's corners: its length as drawn over its true length, by the tile's zoom. Measured 2026-12-20 on the Patapsco
 * tiles, one sample. From zoom 11 (and for a piece with no tile) the length is taken as it is.
 */
export const SIMPLIFIED_LENGTH_RATIO: Readonly<Record<number, number>> = { 7: 0.884, 8: 0.936, 9: 0.967, 10: 0.989 };
/** What a piece's measured length is multiplied by for its tile's zoom: 1 over the ratio above (zoom 7's below 7). */
export const lengthFactor = (tile: TileId | null) => (tile ? 1 / (SIMPLIFIED_LENGTH_RATIO[Math.max(tile.z, 7)] ?? 1) : 1);

export type TileId = { z: number; x: number; y: number };
/** A trail as one tile carries it: its lines in [lon, lat], its tile (null: measured whole), its level (null: unrated). */
export interface TrailPiece {
  tile: TileId | null;
  level: number | null;
  lines: ReadonlyArray<ReadonlyArray<readonly number[]>>;
}
/**
 * An area: metres of trail by AREA_LEVEL_KEYS, their sum, its [west, south, east, north], a point on a trail near its
 * middle, and (for its name, `areaName`) each segment's middle in Web Mercator and its metres, as [x, y, m, x, y, m...].
 */
export interface TrailArea {
  metres: number[];
  total: number;
  bounds: [number, number, number, number];
  at: [number, number];
  samples?: number[];
}

const mercX = (lon: number) => (lon + 180) / 360;
function mercY(lat: number): number {
  const sin = Math.sin((Math.max(-85, Math.min(85, lat)) * Math.PI) / 180);
  return 0.5 - Math.log((1 + sin) / (1 - sin)) / (4 * Math.PI);
}
const lonOf = (x: number) => x * 360 - 180;
const latOf = (y: number) => (Math.atan(Math.sinh(Math.PI * (1 - 2 * y))) * 180) / Math.PI;
/** Metres in one Mercator unit at `y`: the circumference times the cosine of the latitude. */
const metresPerUnit = (y: number) => EARTH_M / Math.cosh(Math.PI * (1 - 2 * y));

/**
 * The grid's cell, in Mercator units: MTB_AREA.joinM at 39 degrees north (our area's middle). Lines in one cell or
 * two touching cells join, so trails nearer than about a cell always do, and none farther than about three.
 */
const cellUnits = (joinM: number) => joinM / (EARTH_M * Math.cos((39 * Math.PI) / 180));

/** The part of the segment a-b inside the box, by Liang-Barsky, or null. */
function clip(ax: number, ay: number, bx: number, by: number, x0: number, y0: number, x1: number, y1: number): [number, number, number, number] | null {
  let t0 = 0;
  let t1 = 1;
  const dx = bx - ax;
  const dy = by - ay;
  for (const [p, q] of [
    [-dx, ax - x0],
    [dx, x1 - ax],
    [-dy, ay - y0],
    [dy, y1 - ay],
  ]) {
    if (p === 0) {
      if (q < 0) return null;
      continue;
    }
    const r = q / p;
    if (p < 0) {
      if (r > t1) return null;
      if (r > t0) t0 = r;
    } else {
      if (r < t0) return null;
      if (r < t1) t1 = r;
    }
  }
  return [ax + t0 * dx, ay + t0 * dy, ax + t1 * dx, ay + t1 * dy];
}

/** Only the coarsest of tiles that cover each other (a parent kept on screen while its children load). */
function coarsest(pieces: readonly TrailPiece[]): TrailPiece[] {
  const tiles = new Set(pieces.flatMap((p) => (p.tile ? [`${p.tile.z}/${p.tile.x}/${p.tile.y}`] : [])));
  const covered = (t: TileId) => {
    for (let z = t.z - 1; z >= 0; z -= 1) {
      const shift = t.z - z;
      if (tiles.has(`${z}/${t.x >> shift}/${t.y >> shift}`)) return true;
    }
    return false;
  };
  return pieces.filter((p) => !p.tile || !covered(p.tile));
}

const levelIndex = (level: number | null) => {
  const i = level === null ? -1 : AREA_LEVEL_KEYS.indexOf(level);
  return i === -1 || level === MTB_UNRATED_KEY ? 0 : i;
};

/** About this many samples an area keeps for its name (`areaName` tests each in each park's polygons). */
export const AREA_SAMPLES = 200;

/**
 * The samples [x, y, m...] thinned to about `count` by length: walking along them, one kept for each `total / count`
 * metres passed, carrying the metres since the last kept, so they still add up to `total`.
 */
export function thinSamples(samples: readonly number[], total: number, count: number = AREA_SAMPLES): number[] {
  if (samples.length <= 3 * count) return [...samples];
  const step = total / count;
  const out: number[] = [];
  let held = 0;
  for (let i = 0; i < samples.length; i += 3) {
    held += samples[i + 2];
    if (held >= step || i + 3 >= samples.length) {
      out.push(samples[i], samples[i + 1], held);
      held = 0;
    }
  }
  return out;
}

/**
 * The trail areas of `pieces`, longest first. Each piece counts only inside its own tile; lines within about `joinM`
 * of each other are one area (union-find over a fixed Mercator grid, so the areas are the same at every zoom).
 */
export function trailAreas(pieces: readonly TrailPiece[], joinM: number = MTB_AREA.joinM): TrailArea[] {
  // Each line's segments, in Mercator, clipped to its tile. Each line joins on its own, not its whole piece: a
  // zoomed-out tile merges every trail with the same facts into one feature of many lines (src/core/stress_tiles.py),
  // so a piece can hold trails all over a tile 90 miles across.
  const segs: number[][] = [];
  const levels: number[] = [];
  const factors: number[] = [];
  for (const piece of coarsest(pieces)) {
    const n = piece.tile ? 2 ** piece.tile.z : 0;
    const [x0, y0, x1, y1] = piece.tile ? [piece.tile.x / n, piece.tile.y / n, (piece.tile.x + 1) / n, (piece.tile.y + 1) / n] : [-Infinity, -Infinity, Infinity, Infinity];
    for (const line of piece.lines) {
      const out: number[] = [];
      for (let i = 1; i < line.length; i += 1) {
        const part = clip(mercX(line[i - 1][0]), mercY(line[i - 1][1]), mercX(line[i][0]), mercY(line[i][1]), x0, y0, x1, y1);
        if (part && (part[0] !== part[2] || part[1] !== part[3])) out.push(...part);
      }
      if (out.length === 0) continue;
      segs.push(out);
      levels.push(levelIndex(piece.level));
      factors.push(lengthFactor(piece.tile));
    }
  }
  // Join by the grid: every line in a cell with the cell's first, then each cell with its neighbours.
  const parent = segs.map((_, i) => i);
  const find = (i: number): number => {
    while (parent[i] !== i) i = parent[i] = parent[parent[i]];
    return i;
  };
  const union = (a: number, b: number) => {
    const ra = find(a);
    const rb = find(b);
    if (ra !== rb) parent[Math.max(ra, rb)] = Math.min(ra, rb);
  };
  const cell = cellUnits(joinM);
  const owner = new Map<number, number>();
  const key = (ix: number, iy: number) => ix * 4_194_304 + iy;
  const visit = (x: number, y: number, piece: number) => {
    const k = key(Math.floor(x / cell), Math.floor(y / cell));
    const was = owner.get(k);
    if (was === undefined) owner.set(k, piece);
    else union(was, piece);
  };
  segs.forEach((s, piece) => {
    for (let i = 0; i < s.length; i += 4) {
      const steps = Math.max(1, Math.ceil(Math.hypot(s[i + 2] - s[i], s[i + 3] - s[i + 1]) / (cell / 2)));
      for (let k = 0; k <= steps; k += 1) visit(s[i] + ((s[i + 2] - s[i]) * k) / steps, s[i + 1] + ((s[i + 3] - s[i + 1]) * k) / steps, piece);
    }
  });
  for (const [k, piece] of owner) {
    const ix = Math.floor(k / 4_194_304);
    const iy = k - ix * 4_194_304;
    for (const [dx, dy] of [
      [1, 0],
      [0, 1],
      [1, 1],
      [1, -1],
    ]) {
      const other = owner.get(key(ix + dx, iy + dy));
      if (other !== undefined) union(piece, other);
    }
  }
  // Each area's sums: metres by level, its box, and its length-weighted middle.
  type Sum = { metres: number[]; box: number[]; cx: number; cy: number; pieces: number[]; samples: number[] };
  const sums = new Map<number, Sum>();
  segs.forEach((s, piece) => {
    const root = find(piece);
    let sum = sums.get(root);
    if (!sum) sums.set(root, (sum = { metres: AREA_LEVEL_KEYS.map(() => 0), box: [Infinity, Infinity, -Infinity, -Infinity], cx: 0, cy: 0, pieces: [], samples: [] }));
    sum.pieces.push(piece);
    for (let i = 0; i < s.length; i += 4) {
      const mx = (s[i] + s[i + 2]) / 2;
      const my = (s[i + 1] + s[i + 3]) / 2;
      const m = Math.hypot(s[i + 2] - s[i], s[i + 3] - s[i + 1]) * metresPerUnit(my) * factors[piece];
      sum.metres[levels[piece]] += m;
      sum.cx += mx * m;
      sum.cy += my * m;
      sum.samples.push(mx, my, m);
      sum.box = [Math.min(sum.box[0], s[i], s[i + 2]), Math.min(sum.box[1], s[i + 1], s[i + 3]), Math.max(sum.box[2], s[i], s[i + 2]), Math.max(sum.box[3], s[i + 1], s[i + 3])];
    }
  });
  const areas: TrailArea[] = [];
  for (const sum of sums.values()) {
    const total = sum.metres.reduce((a, b) => a + b, 0);
    if (total <= 0) continue;
    // The middle, moved onto the nearest point of a trail, so the badge sits on one.
    const cx = sum.cx / total;
    const cy = sum.cy / total;
    let best: [number, number] = [cx, cy];
    let bestD = Infinity;
    for (const piece of sum.pieces) {
      const s = segs[piece];
      for (let i = 0; i < s.length; i += 4) {
        const dx = s[i + 2] - s[i];
        const dy = s[i + 3] - s[i + 1];
        const span = dx * dx + dy * dy;
        const t = span === 0 ? 0 : Math.max(0, Math.min(1, ((cx - s[i]) * dx + (cy - s[i + 1]) * dy) / span));
        const x = s[i] + dx * t;
        const y = s[i + 1] + dy * t;
        const d = (x - cx) ** 2 + (y - cy) ** 2;
        if (d < bestD) [bestD, best] = [d, [x, y]];
      }
    }
    const [w, n, e, s] = sum.box;
    areas.push({ metres: sum.metres, total, bounds: [lonOf(w), latOf(s), lonOf(e), latOf(n)], at: [lonOf(best[0]), latOf(best[1])], samples: thinSamples(sum.samples, total) });
  }
  return areas.sort((a, b) => b.total - a.total);
}

/** The trails a querySourceFeatures answer holds, as pieces, each with the tile MapLibre read it from. */
export function piecesOf(features: ReadonlyArray<unknown>): TrailPiece[] {
  const pieces: TrailPiece[] = [];
  for (const raw of features) {
    const f = raw as { tile?: TileId; _x?: number; _y?: number; _z?: number; properties?: Record<string, unknown> | null; geometry?: { type?: string; coordinates?: unknown } | null };
    const g = f.geometry;
    const lines = g?.type === "LineString" ? [g.coordinates as number[][]] : g?.type === "MultiLineString" ? (g.coordinates as number[][][]) : [];
    if (lines.length === 0) continue;
    const tile = f.tile ?? (typeof f._z === "number" && typeof f._x === "number" && typeof f._y === "number" ? { z: f._z, x: f._x, y: f._y } : null);
    const level = f.properties?.mtb_level;
    pieces.push({ tile, level: typeof level === "number" ? level : null, lines });
  }
  return pieces;
}

/**
 * The bar's width in CSS px for an area of `metres`: MTB_AREA.bar `width` at `fromM` or less, `maxWidth` at `toM` or
 * more, on a log scale between (so a park twice another's length is the same step wider, small or big), in even
 * pixels, so it stays centred under the badge.
 */
export function mtbAreaBarWidth(metres: number): number {
  const { width, maxWidth, fromM, toM } = MTB_AREA.bar;
  const t = Math.min(Math.max(Math.log(Math.max(metres, 1) / fromM) / Math.log(toM / fromM), 0), 1);
  return 2 * Math.round((width + (maxWidth - width) * t) / 2);
}

/**
 * The bar's coloured part in whole CSS pixels by level (AREA_LEVEL_KEYS order): each level's share of the length, at
 * least `min` for any level the area has, so one short black trail still shows. With a `gap` between each two levels,
 * the colours and gaps together fill `bar`.
 */
export function barUnits(metres: readonly number[], bar: number = MTB_AREA.bar.width, min: number = MTB_AREA.bar.minPx, gap: number = MTB_AREA.bar.gap): number[] {
  const total = metres.reduce((a, b) => a + Math.max(b, 0), 0);
  if (total <= 0) return metres.map((_, i) => (i === 0 ? bar : 0));
  const width = bar - gap * (metres.filter((m) => m > 0).length - 1);
  const ideal = metres.map((m) => (Math.max(m, 0) / total) * width);
  const units = ideal.map((v, i) => (metres[i] > 0 ? Math.max(min, Math.floor(v)) : 0));
  // Then a pixel at a time: to the level furthest under its share, or from the one furthest over it (never below `min`).
  const pick = (ok: (j: number) => boolean, by: (j: number) => number) => {
    let best = -1;
    for (let j = 0; j < units.length; j += 1) if (ok(j) && (best === -1 || by(j) > by(best))) best = j;
    return best;
  };
  let sum = units.reduce((a, b) => a + b, 0);
  while (sum !== width) {
    const i = sum < width ? pick((j) => metres[j] > 0, (j) => ideal[j] - units[j]) : pick((j) => units[j] > min, (j) => units[j] - ideal[j]);
    if (i === -1) break;
    units[i] += sum < width ? 1 : -1;
    sum += sum < width ? 1 : -1;
  }
  return units;
}

/** The badge's colours, in AREA_LEVEL_KEYS order: the unrated trails' brown (darker with the switch), then each level's. */
const barColours = (strong: boolean) => [strong ? MTB_TRAIL.strongColor : MTB_TRAIL.color, ...MTB_LEVELS.map((l) => l.color)];

/** The bar's whole width in CSS px from its `units` (barUnits): its colours and the gaps between them. */
export const unitsWidth = (units: readonly number[]) => units.reduce((a, b) => a + b, 0) + MTB_AREA.bar.gap * Math.max(units.filter((u) => u > 0).length - 1, 0);

/**
 * The badge's image: the brown badge with its peaks (mtbSigns.ts "area"), and under it the bar in `units` (barUnits,
 * a white gap between two levels), in one white outline. The image is as wide as the wider of the badge and the bar
 * (mtbAreaHalf), the badge in its middle.
 */
export function mtbAreaIcon(units: readonly number[], strong: boolean, pixelRatio = 2): Raster {
  const scale = strong ? MTB_SIGN.strongScale : 1;
  const { at } = mtbSignShape("area");
  const o = MTB_SIGN.outline;
  const half = MTB_AREA.px / 2 + o;
  const bar = { ...MTB_AREA.bar, width: unitsWidth(units) };
  const side = mtbAreaHalf(bar.width);
  const density = pixelRatio * scale;
  const w = Math.ceil(2 * side * density);
  const h = Math.ceil((half + barFoot()) * density);
  const colours = barColours(strong).map(hexToRgb);
  const brown = colours[0];
  const white = hexToRgb(MTB_SIGN.outlineColor);
  // Each level's span along the bar, left to right, a `gap` of white between two.
  const spans: Array<[number, number, Rgb]> = [];
  for (const [i, u] of units.entries()) {
    if (u <= 0) continue;
    const from = spans.length ? spans[spans.length - 1][1] + bar.gap : 0;
    spans.push([from, from + u, colours[i]]);
  }
  // The bar's outline: a rounded box `o` round the coloured part.
  const outer = { x: bar.width / 2 + o, top: bar.top - o, bottom: bar.top + bar.height + o, r: bar.radius };
  const inOutline = (dx: number, dy: number) => {
    if (Math.abs(dx) > outer.x || dy < outer.top || dy > outer.bottom) return false;
    const cx = Math.max(Math.abs(dx) - (outer.x - outer.r), 0);
    const cy = Math.max(outer.top + outer.r - dy, dy - (outer.bottom - outer.r), 0);
    return Math.hypot(cx, cy) <= outer.r;
  };
  return rasterise(
    w,
    pixelRatio,
    (x, y): Rgb | null => {
      const dx = x / density - side;
      const dy = y / density - half;
      const bx = dx + bar.width / 2;
      if (dy >= bar.top && dy <= bar.top + bar.height && bx >= 0 && bx <= bar.width) {
        const span = spans.find(([, to]) => bx < to) ?? spans[spans.length - 1];
        return span && bx >= span[0] ? span[2] : white;
      }
      const part = at(dx, dy);
      if (part) return part === "fill" ? brown : white;
      return inOutline(dx, dy) ? white : null;
    },
    h,
  );
}

/** The image's id: plain or the switch's, the bar's width and its split. */
export const mtbAreaImageId = (units: readonly number[], strong: boolean) => `mtb-area-${strong ? "s" : "p"}-w${unitsWidth(units)}-${units.join("-")}`;

/** The area's length as the badge says it: "14 mi", "3.2 mi" under ten, or "23 km" in metric mode. */
export function mtbAreaLabel(metres: number, metric: boolean = metricFirst()): string {
  const value = Math.max(metres / (metric ? 1000 : METRES_PER_MILE), 0.1);
  return `${value < 9.95 ? value.toFixed(1) : Math.round(value)} ${metric ? "km" : "mi"}`;
}

/** A name wrapped at word breaks to lines of about `chars` letters (a longer word alone on its line), two evened out. */
function wrapName(name: string, chars: number): string[] {
  const words = name.trim().split(/\s+/).filter(Boolean);
  const out: string[] = [];
  for (const word of words) {
    const last = out.length - 1;
    if (last >= 0 && out[last].length + 1 + word.length <= chars) out[last] += ` ${word}`;
    else out.push(word);
  }
  if (out.length !== 2) return out;
  // The break that makes the longer line shortest.
  let best = out;
  for (let i = 1; i < words.length; i += 1) {
    const two = [words.slice(0, i).join(" "), words.slice(i).join(" ")];
    if (Math.max(...two.map((l) => l.length)) < Math.max(...best.map((l) => l.length))) best = two;
  }
  return best;
}

/**
 * A park's name as the badge says it: wrapped at word breaks to lines of about `chars` letters (a longer word alone on
 * its line), two lines evened out ("Seneca Creek" over "State Park", not "Park" alone), at most `lines` of them, the
 * last ending "…" where the name runs on.
 */
export function mtbAreaName(name: string, chars: number = MTB_AREA.text.nameChars, lines: number = MTB_AREA.text.nameLines): string {
  const out = wrapName(name, chars);
  if (out.length <= lines) return out.join("\n");
  const kept = out.slice(0, lines);
  kept[lines - 1] = `${kept[lines - 1].slice(0, chars - 1).trimEnd()}…`;
  return kept.join("\n");
}

/**
 * A name too long for the badge's lines that starts with another named place's ("Patapsco Valley State Park Orange
 * Grove Area", in Patapsco Valley State Park) loses that parent's name: its tail is what tells it from the park's other
 * parts. Otherwise the name as it is (mtbAreaName ends it with "…" where it runs on).
 */
export function mtbAreaShortName(name: string, parents: Iterable<string>, chars: number = MTB_AREA.text.nameChars, lines: number = MTB_AREA.text.nameLines): string {
  if (wrapName(name, chars).length <= lines) return name;
  let parent = "";
  for (const p of parents) if (p.length > parent.length && name.length > p.length && name.startsWith(`${p} `)) parent = p;
  return parent ? name.slice(parent.length).trim() : name;
}

/** The badge's words: the park's name (mtbAreaName) over the length, or the length alone. */
export const mtbAreaWords = (metres: number, metric: boolean, name?: string | null) => (name ? `${mtbAreaName(name)}\n${mtbAreaLabel(metres, metric)}` : mtbAreaLabel(metres, metric));

/**
 * The base map's kinds an area is named for: parks, reserves, protected land and forests (not a golf course, a cemetery
 * or a recreation ground, which is a ball field or a race course more often than a trail's park).
 */
export const AREA_NAME_KINDS: readonly string[] = ["national_park", "nature_reserve", "park", "protected_area", "forest", "wood"];

/**
 * A general rule, not a list of places: a name that says the place is a road, a trail, a race course or a leftover
 * holding (an easement, a residual or surplus parcel) is not the park a rider would look for, so it names nothing
 * ("Baltimore-Washington Parkway", "Torrey C Brown Rail Trail", "Glatfelter Easement", "Pimlico Race Course" are all
 * mapped as parks or reserves).
 */
export const NOT_A_PARK = /\b(parkway|easement|residual|surplus|trail|race ?course)\b/i;

/** Whether a base map point names a place an area can be named for: a name, a kind above, and not NOT_A_PARK. */
const parkName = (f: BaseFeature): string | null => {
  const name = f.properties?.name;
  if (typeof name !== "string" || !name.trim() || NOT_A_PARK.test(name) || !AREA_NAME_KINDS.includes(String(f.properties?.kind))) return null;
  return name.trim();
};

/**
 * A named place of the base map: its name, its polygons in Web Mercator (rings of [x, y]) and their box, [x0, y0, x1,
 * y1]; or, a place with no polygon in the tiles (a `protected_area` never has one), none, and its point and min_zoom.
 */
export interface NamedPlace {
  name: string;
  polygons: number[][][][];
  box: [number, number, number, number];
  point?: [number, number];
  minZoom?: number;
}

type BaseFeature = { id?: unknown; properties?: Record<string, unknown> | null; geometry?: { type?: string; coordinates?: unknown } | null };

/**
 * The named places in two querySourceFeatures answers of the base map: its `pois` points (a name, a kind, an id) and
 * its `landuse` polygons (a kind and an id, no name). A point names the polygons with its id, every tile's piece of
 * them; a point with none in the tiles is a place of its point alone (`areaName`'s fallback).
 */
export function namedPlaces(pois: ReadonlyArray<unknown>, landuse: ReadonlyArray<unknown>): NamedPlace[] {
  const names = new Map<unknown, string>();
  const points = new Map<unknown, NamedPlace>();
  for (const raw of pois) {
    const f = raw as BaseFeature;
    const name = parkName(f);
    if (f.id === undefined || f.id === null || !name) continue;
    names.set(f.id, name);
    const c = f.geometry?.type === "Point" ? (f.geometry.coordinates as number[]) : null;
    const minZoom = Number(f.properties?.min_zoom);
    if (c && !points.has(f.id)) points.set(f.id, { name, polygons: [], box: [Infinity, Infinity, -Infinity, -Infinity], point: [mercX(c[0]), mercY(c[1])], minZoom: Number.isFinite(minZoom) ? minZoom : Infinity });
  }
  const places = new Map<unknown, NamedPlace>();
  for (const raw of landuse) {
    const f = raw as BaseFeature;
    const name = names.get(f.id);
    if (!name) continue;
    const g = f.geometry;
    if (!g) continue;
    const polygons = g.type === "Polygon" ? [g.coordinates as number[][][]] : g.type === "MultiPolygon" ? (g.coordinates as number[][][][]) : [];
    let place = places.get(f.id);
    if (!place) places.set(f.id, (place = { name, polygons: [], box: [Infinity, Infinity, -Infinity, -Infinity] }));
    for (const polygon of polygons) {
      const rings = polygon.map((ring) => ring.map(([lon, lat]) => [mercX(lon), mercY(lat)]));
      for (const [x, y] of rings[0] ?? []) place.box = [Math.min(place.box[0], x), Math.min(place.box[1], y), Math.max(place.box[2], x), Math.max(place.box[3], y)];
      if (rings.length) place.polygons.push(rings);
    }
  }
  const withPolygons = [...places.entries()].filter(([, p]) => p.polygons.length > 0);
  const polygonIds = new Set(withPolygons.map(([id]) => id));
  return [...withPolygons.map(([, p]) => p), ...[...points.entries()].filter(([id]) => !polygonIds.has(id)).map(([, p]) => p)];
}

/** Whether (x, y) is inside the polygon (its outer ring less its holes), by the even-odd rule over every ring. */
function inPolygon(x: number, y: number, rings: readonly number[][][]): boolean {
  let inside = false;
  for (const ring of rings) {
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i, i += 1) {
      const [xi, yi] = ring[i];
      const [xj, yj] = ring[j];
      if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside;
    }
  }
  return inside;
}

/** About how near an area's trails a place's point must sit to name it, when no polygon does: metres. */
export const POINT_NAME_M = 1000;
/**
 * And how near that point MTB_AREA.nameShare of the trails' length must be, in metres, as a point says nothing of how
 * far its park runs. Our default: half of Patapsco Valley's trails, along 15 miles of river, are within 8 km of its point.
 */
export const POINT_REACH_M = 10_000;

/**
 * The area's name: of the named places that hold `share` or more of its trails' length, the smallest by its box (a
 * park's sub-area before the park, a park before the state forest round it). Failing that, of the places known by
 * their point alone (a state park mapped as a `protected_area`), one whose point is within about POINT_NAME_M of a trail and
 * has `share` of the trails within POINT_REACH_M, the biggest (lowest min_zoom) first, then the nearest the badge. Null
 * with none: a name is never guessed.
 */
export function areaName(area: TrailArea, places: readonly NamedPlace[], share: number = MTB_AREA.nameShare): string | null {
  const samples = area.samples ?? [];
  if (samples.length === 0 || area.total <= 0) return null;
  let best: { name: string; size: number } | null = null;
  for (const place of places) {
    if (place.polygons.length === 0) continue;
    const [x0, y0, x1, y1] = place.box;
    const size = (x1 - x0) * (y1 - y0);
    if (best && size >= best.size) continue;
    let held = 0;
    for (let i = 0; i < samples.length; i += 3) {
      const x = samples[i];
      const y = samples[i + 1];
      if (x < x0 || x > x1 || y < y0 || y > y1) continue;
      if (place.polygons.some((rings) => inPolygon(x, y, rings))) held += samples[i + 2];
    }
    if (held >= share * area.total) best = { name: place.name, size };
  }
  if (best) return best.name;
  const [ax, ay] = [mercX(area.at[0]), mercY(area.at[1])];
  const unit = metresPerUnit(ay);
  // The area's box, POINT_NAME_M out: no point outside it is near a trail, so its samples are not measured.
  const [w, s, e, n] = area.bounds;
  const pad = POINT_NAME_M / unit;
  const [x0, y0, x1, y1] = [mercX(w) - pad, mercY(n) - pad, mercX(e) + pad, mercY(s) + pad];
  let point: { name: string; minZoom: number; d: number } | null = null;
  for (const place of places) {
    if (place.polygons.length > 0 || !place.point) continue;
    const [x, y] = place.point;
    if (x < x0 || x > x1 || y < y0 || y > y1) continue;
    let nearest = Infinity;
    let held = 0;
    for (let i = 0; i < samples.length; i += 3) {
      const off = Math.hypot(samples[i] - x, samples[i + 1] - y) * unit;
      // A sample stands for a stretch of trail, half a mile or more in a big park (thinSamples): half of it is allowed.
      nearest = Math.min(nearest, off - samples[i + 2] / 2);
      if (off <= POINT_REACH_M) held += samples[i + 2];
    }
    if (nearest > POINT_NAME_M || held < share * area.total) continue;
    const minZoom = place.minZoom ?? Infinity;
    const d = (x - ax) ** 2 + (y - ay) ** 2;
    if (!point || minZoom < point.minZoom || (minZoom === point.minZoom && d < point.d)) point = { name: place.name, minZoom, d };
  }
  return point?.name ?? null;
}

/**
 * The areas whose badges stay at this zoom, longest first. First every area's last box (`boxOf`, most wanted first:
 * with its name, then the badge alone) is placed, longest first, where it overlaps no box already placed (`pad` px
 * out); an area whose bare badge does not fit is left out until the map is zoomed in. Then, longest first, each kept
 * area takes the first of its earlier boxes that overlaps no other kept area's box, so a long name never hides a
 * shorter area's whole badge: the name gives way instead. `fit` is the index of the box it ends with.
 */
export function thinAreas<T extends { total: number }>(areas: readonly T[], place: (area: T) => { x: number; y: number }, boxOf: (area: T) => Box | readonly Box[], pad = 4): Array<{ area: T; fit: number }> {
  type Rect = { l: number; r: number; t: number; b: number };
  const overlaps = (a: Rect, b: Rect) => a.l < b.r && b.l < a.r && a.t < b.b && b.t < a.b;
  const kept: Array<{ area: T; at: { x: number; y: number }; boxes: readonly Box[]; fit: number; rect: Rect }> = [];
  const rectOf = (at: { x: number; y: number }, box: Box): Rect => ({ l: at.x + box.left - pad, r: at.x + box.right + pad, t: at.y + box.top - pad, b: at.y + box.bottom + pad });
  for (const area of [...areas].sort((a, b) => b.total - a.total)) {
    const at = place(area);
    const given = boxOf(area);
    const boxes: readonly Box[] = Array.isArray(given) ? given : [given as Box];
    if (boxes.length === 0) continue;
    const fit = boxes.length - 1;
    const rect = rectOf(at, boxes[fit]);
    if (kept.some((k) => overlaps(rect, k.rect))) continue;
    kept.push({ area, at, boxes, fit, rect });
  }
  for (const k of kept) {
    for (let fit = 0; fit < k.fit; fit += 1) {
      const rect = rectOf(k.at, k.boxes[fit]);
      if (kept.some((other) => other !== k && overlaps(rect, other.rect))) continue;
      k.fit = fit;
      k.rect = rect;
      break;
    }
  }
  return kept.map(({ area, fit }) => ({ area, fit }));
}

/**
 * A badge's feature: its point, image, words (with `name`, mtbAreaWords), its image's half-width and bar's width (the
 * words' place, the press's box), length, area's box and the levels it has (the key's fade, `has_`).
 */
export function mtbAreaFeature(area: TrailArea, strong: boolean, metric: boolean, name?: string | null) {
  const bar = mtbAreaBarWidth(area.total);
  const units = barUnits(area.metres, bar);
  const [w, s, e, n] = area.bounds;
  return {
    type: "Feature" as const,
    geometry: { type: "Point" as const, coordinates: area.at },
    properties: {
      image: mtbAreaImageId(units, strong),
      label: mtbAreaWords(area.total, metric, name),
      bar,
      half: mtbAreaHalf(bar),
      total: Math.round(area.total),
      w,
      s,
      e,
      n,
      ...Object.fromEntries(AREA_LEVEL_KEYS.map((k, i) => [`has_${k}`, area.metres[i] > 0])),
    },
  };
}

/** The parts of a MapLibre map the badges use. */
export interface MtbAreaMap extends SignImageMap {
  getLayer(id: string): unknown;
  getSource(id: string): unknown;
  getLayoutProperty(id: string, name: string): unknown;
  getZoom(): number;
  querySourceFeatures(id: string, options: { sourceLayer: string; filter: unknown }): ReadonlyArray<unknown>;
  project(lngLat: [number, number]): { x: number; y: number };
  removeImage(id: string): void;
  on(type: string, listener: (event: { sourceId?: string }) => void): unknown;
  off(type: string, listener: (event: { sourceId?: string }) => void): unknown;
  triggerRepaint(): void;
}

/**
 * Keep the badges' source and images in step with the map: worked out again when the map comes to rest ("idle") after
 * it moved, a stress tile came, or `mark` was called (units); only set when they changed, so the render that follows
 * does not start it again. An image that neither this update's badges nor the last one's use is removed.
 */
export function syncMtbAreas(map: MtbAreaMap): { mark(): void; update(): void; stop(): void } {
  let dirty = true;
  let last = "";
  let state = "";
  let used = new Set<string>();
  const ours = new Set<string>();
  // The areas' names (`areaName`) by area, for the base map's tiles as they were (`baseTiles`, one more for each of
  // its tiles that came) at a whole zoom.
  let baseTiles = 0;
  let namesAt = "";
  const names = new Map<string, string | null>();
  const areaKey = (area: TrailArea) => `${Math.round(area.total)}|${area.bounds.map((v) => v.toFixed(5)).join(",")}`;
  const update = () => {
    const source = map.getSource(MTB_AREA_SOURCE_ID) as { setData?(data: object): void } | undefined;
    if (!source?.setData) return;
    const zoom = map.getZoom();
    const strong = accessibilityOn();
    const metric = metricFirst();
    const shown = Boolean(map.getLayer(MTB_AREA_LAYER_ID)) && map.getLayoutProperty(MTB_AREA_LAYER_ID, "visibility") !== "none" && zoom >= MTB_MODE_MIN_ZOOM && zoom < MTB_MIN_ZOOM && Boolean(map.getSource(STRESS_SOURCE_ID));
    const areas = (shown ? trailAreas(piecesOf(map.querySourceFeatures(STRESS_SOURCE_ID, { sourceLayer: STRESS_TILE_LAYER, filter: mtbAreaTrailFilter() }))) : []).filter(
      (a) => zoom >= MTB_AREA.smallZoom || a.total >= MTB_AREA.minM,
    );
    // The parks' names, from the base map's tiles in view (see the top of this file): the named points, then only their
    // polygons. An area's name is kept while the base map's tiles and the zoom are the same, so a rest that changed
    // neither asks nothing again.
    const namesNow = `${baseTiles}|${Math.floor(zoom)}`;
    if (namesNow !== namesAt) {
      names.clear();
      namesAt = namesNow;
    }
    const missing = areas.filter((area) => !names.has(areaKey(area)));
    if (missing.length > 0) {
      const kinds = ["in", ["get", "kind"], ["literal", AREA_NAME_KINDS]];
      const pois = map.getSource(BASEMAP_SOURCE_ID) ? map.querySourceFeatures(BASEMAP_SOURCE_ID, { sourceLayer: "pois", filter: ["all", kinds, ["has", "name"]] }) : [];
      const ids = [...new Set(pois.map((f) => (f as { id?: unknown }).id).filter((id) => typeof id === "number" || typeof id === "string"))];
      const places = ids.length > 0 ? namedPlaces(pois, map.querySourceFeatures(BASEMAP_SOURCE_ID, { sourceLayer: "landuse", filter: ["all", kinds, ["in", ["id"], ["literal", ids]]] })) : [];
      const parents = places.map((p) => p.name);
      for (const area of missing) {
        const name = places.length ? areaName(area, places) : null;
        names.set(areaKey(area), name ? mtbAreaShortName(name, parents) : null);
      }
    }
    const named = areas.map((area) => ({ area, total: area.total, name: names.get(areaKey(area)) ?? null }));
    // A badge keeps its name only where the name fits too; else it shows without it.
    const drawn = thinAreas(
      named,
      (a) => map.project(a.area.at),
      (a) => {
        const bar = mtbAreaBarWidth(a.total);
        const bare = mtbAreaBox(mtbAreaLabel(a.total, metric), strong, bar);
        return a.name ? [mtbAreaBox(mtbAreaWords(a.total, metric, a.name), strong, bar), bare] : [bare];
      },
    );
    const features = drawn.map(({ area, fit }) => mtbAreaFeature(area.area, strong, metric, fit === 0 ? area.name : null));
    const now = new Set<string>();
    for (const [i, feature] of features.entries()) {
      const id = feature.properties.image;
      now.add(id);
      if (map.hasImage(id)) continue;
      const area = drawn[i].area.area;
      const { pixelRatio, ...image } = mtbAreaIcon(barUnits(area.metres, mtbAreaBarWidth(area.total)), strong, signPixelRatio());
      map.addImage(id, image, { pixelRatio });
      ours.add(id);
    }
    const data = JSON.stringify(features);
    if (data !== last) {
      last = data;
      source.setData({ type: "FeatureCollection", features });
    }
    // An image goes once neither this update's badges nor the last one's use it (the last data may still be drawing).
    for (const id of [...ours]) {
      if (now.has(id) || used.has(id)) continue;
      if (map.hasImage(id)) map.removeImage(id);
      ours.delete(id);
    }
    used = now;
  };
  // What else changes the badges and comes with a render: the layer shown or hidden, the zoom band, the trails' filter,
  // the switch. The units come with no render: MapView's subscribeUnits calls `mark`.
  const stateNow = () => `${map.getLayer(MTB_AREA_LAYER_ID) ? String(map.getLayoutProperty(MTB_AREA_LAYER_ID, "visibility")) : "absent"}|${JSON.stringify(mtbAreaTrailFilter())}|${accessibilityOn()}`;
  const onIdle = () => {
    const s = stateNow();
    if (!dirty && s === state) return;
    dirty = false;
    state = s;
    update();
  };
  const onMove = () => void (dirty = true);
  // A stress tile changes the areas; a base map tile may bring a park's name.
  const onData = (event: { sourceId?: string }) => {
    if (event.sourceId === BASEMAP_SOURCE_ID) baseTiles += 1;
    if (event.sourceId === STRESS_SOURCE_ID || event.sourceId === BASEMAP_SOURCE_ID) dirty = true;
  };
  map.on("idle", onIdle);
  map.on("moveend", onMove);
  map.on("sourcedata", onData);
  return {
    mark: () => {
      dirty = true;
      map.triggerRepaint();
    },
    update,
    stop: () => {
      map.off("idle", onIdle);
      map.off("moveend", onMove);
      map.off("sourcedata", onData);
    },
  };
}
