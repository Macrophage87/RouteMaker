/**
 * Cuts the whole-map data files into zoom 9 tile squares ("cells"), so the app can load only the ones a view needs.
 *
 * A row is stored whole in every cell its geometry touches, with its position in the full file: joined cells drop the
 * repeats and sort by it, which gives the source's rows back in order. The source files are not changed.
 */

/** About 38 miles (61 km) across here: a phone view is one to four cells. */
export const CELL_ZOOM = 9;

/** A site's gates and open ways carry only its id, so its kind is looked up. */
function gatedSites(features) {
  return new Set(features.filter((f) => f.properties.kind === "gated").map((f) => f.properties.site));
}
const siteOf = ({ properties: p }) => p.site ?? p.gate ?? p.open;

const line = (row) => ({ type: "LineString", coordinates: row.line });

/**
 * The layers: `file` under src/, `rows` its list, `geometry` a row's GeoJSON geometry, and `pick`, for a layer that
 * holds part of its file, which makes the test of a row. The closed sites are two layers because gated communities are
 * drawn only from zoom 14 and the rest from zoom 10 (lib/restrictedSites.ts).
 */
export const CELL_LAYERS = [
  {
    name: "closed",
    file: "restricted-data/restricted-sites.json",
    rows: (doc) => doc.features,
    geometry: (row) => row.geometry,
    pick: (rows) => {
      const gated = gatedSites(rows);
      return (row) => !gated.has(siteOf(row));
    },
  },
  {
    name: "closed-gated",
    file: "restricted-data/restricted-sites.json",
    rows: (doc) => doc.features,
    geometry: (row) => row.geometry,
    pick: (rows) => {
      const gated = gatedSites(rows);
      return (row) => gated.has(siteOf(row));
    },
  },
  { name: "climbs", file: "climb-data/climbs.json", rows: (doc) => doc.climbs, geometry: line },
  { name: "intervals", file: "interval-data/intervals.json", rows: (doc) => doc.intervals, geometry: line },
  { name: "food", file: "amenity-data/food.json", rows: (doc) => doc.points, geometry: (row) => ({ type: "Point", coordinates: [row.x, row.y] }) },
];

/** A longitude and latitude in cell units (Web Mercator, as the map draws it). */
function project([lon, lat]) {
  const n = 2 ** CELL_ZOOM;
  const s = Math.sin((lat * Math.PI) / 180);
  return [((lon + 180) / 360) * n, (0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI)) * n];
}

/** Under a millimeter: rounding never drops a row from a cell whose edge it lies on. */
const EDGE = 1e-9;

/** Whether the segment a-b meets the cell x, y (Liang-Barsky clipping). */
function segmentMeets([ax, ay], [bx, by], x, y) {
  let from = 0;
  let to = 1;
  for (const [start, delta, low] of [[ax, bx - ax, x], [ay, by - ay, y]]) {
    const near = low - EDGE - start;
    const far = low + 1 + EDGE - start;
    if (delta === 0) {
      if (near > 0 || far < 0) return false;
      continue;
    }
    from = Math.max(from, Math.min(near / delta, far / delta));
    to = Math.min(to, Math.max(near / delta, far / delta));
    if (from > to) return false;
  }
  return true;
}

function addPath(points, cells) {
  for (let i = 0; i < points.length; i++) {
    const a = points[i];
    const b = points[i + 1] ?? a;
    for (let x = Math.floor(Math.min(a[0], b[0]) - EDGE); x <= Math.max(a[0], b[0]) + EDGE; x++) {
      for (let y = Math.floor(Math.min(a[1], b[1]) - EDGE); y <= Math.max(a[1], b[1]) + EDGE; y++) {
        const key = `${x}/${y}`;
        if (!cells.has(key) && segmentMeets(a, b, x, y)) cells.add(key);
      }
    }
  }
}

/** Whether a point is inside a polygon's rings (even-odd, so a hole is outside). */
function inside(px, py, rings) {
  let odd = false;
  for (const ring of rings) {
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const [ax, ay] = ring[i];
      const [bx, by] = ring[j];
      if (ay > py !== by > py && px < ((bx - ax) * (py - ay)) / (by - ay) + ax) odd = !odd;
    }
  }
  return odd;
}

function addPolygon(rings, cells) {
  const edge = new Set();
  for (const ring of rings) addPath(ring, edge);
  for (const key of edge) cells.add(key);
  // A cell no edge meets is wholly inside or wholly outside, so its center decides.
  const at = [...edge].map((key) => key.split("/").map(Number));
  const ys = at.map(([, y]) => y);
  const xs = at.map(([x]) => x);
  for (let x = Math.min(...xs) + 1; x < Math.max(...xs); x++) {
    for (let y = Math.min(...ys) + 1; y < Math.max(...ys); y++) {
      if (!edge.has(`${x}/${y}`) && inside(x + 0.5, y + 0.5, rings)) cells.add(`${x}/${y}`);
    }
  }
}

/** The cells ("x/y") a GeoJSON geometry touches. */
export function cellsTouched({ type, coordinates: c }) {
  const cells = new Set();
  const path = (points) => points.map(project);
  if (type === "Point") addPath([project(c)], cells);
  else if (type === "LineString") addPath(path(c), cells);
  else if (type === "MultiLineString") for (const part of c) addPath(path(part), cells);
  else if (type === "Polygon") addPolygon(c.map(path), cells);
  else if (type === "MultiPolygon") for (const part of c) addPolygon(part.map(path), cells);
  else throw new Error(`map cells: cannot place a ${type}`);
  if (cells.size === 0 || cells.has("NaN/NaN")) throw new Error(`map cells: a ${type} with no usable coordinates`);
  return cells;
}

/** JSON that keeps -0, which the intervals file holds and JSON.stringify writes as 0. */
const rowJson = (row) => JSON.stringify(row, (_key, value) => (Object.is(value, -0) ? JSON.rawJSON("-0") : value));

const byCell = ([a], [b]) => {
  const [ax, ay] = a.split("/").map(Number);
  const [bx, by] = b.split("/").map(Number);
  return ax - bx || ay - by;
};

/**
 * One layer cut up: its row count, and each cell's JSON by "x/y", west to east. A cell is `{at, rows}`: the rows as the
 * source has them, and each one's position in the source's whole list.
 */
export function splitLayer(layer, doc) {
  const all = layer.rows(doc);
  const picked = layer.pick?.(all) ?? (() => true);
  const cells = new Map();
  let count = 0;
  all.forEach((row, at) => {
    if (!picked(row)) return;
    count++;
    const json = rowJson(row);
    for (const key of cellsTouched(layer.geometry(row))) {
      const cell = cells.get(key) ?? { at: [], rows: [] };
      cells.set(key, cell);
      cell.at.push(at);
      cell.rows.push(json);
    }
  });
  const text = ({ at, rows }) => `{"at":[${at}],"rows":[\n${rows.join(",\n")}\n]}\n`;
  return { count, cells: new Map([...cells].sort(byCell).map(([key, cell]) => [key, text(cell)])) };
}
