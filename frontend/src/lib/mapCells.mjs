/**
 * Cuts the whole-map data files into zoom 9 tile squares ("cells"), so the app can load only the ones a view needs.
 *
 * A row is stored whole in every cell its geometry touches, with its place in the full file: joined cells drop the
 * repeats and sort by it, which gives the source's rows back in order. A place is a text made from the row's own id and
 * size, not its row number, which one added row would shift in every later cell: so a cell changes, and is downloaded
 * again, only when a row in it does, and cells of two builds join (sw/swCore.mjs). The source files are not changed.
 */

/** About 38 miles (61 km) across here: a phone view is one to four cells. */
export const CELL_ZOOM = 9;

/** A site's gates and open ways carry only its id, so its kind is looked up. */
function gatedSites(features) {
  return new Set(features.filter((f) => f.properties.kind === "gated").map((f) => f.properties.site));
}
const siteOf = ({ properties: p }) => p.site ?? p.gate ?? p.open;

/** A whole number as text that sorts as the numbers do. */
function sortable(n, width) {
  const text = n.toString(36).padStart(width, "0");
  if (!Number.isInteger(n) || n < 0 || text.length > width) throw new Error(`map cells: no place for ${n}`);
  return text;
}

const KINDS = ["military", "secured", "closed", "gated"];
/**
 * The closed sites' places: by kind, then OSM way id, as the file has them. A relation (or a hand-drawn site) follows
 * some way in the file, so its place is that way's and how many come between; then the row's number within its site.
 * That can change while the row does not, so after a "|" comes what a cell of another build knows the row by (a gated
 * site always has a way's id, so its place does not).
 */
function sitePlaces(features) {
  const kinds = new Map(features.filter((f) => f.properties.kind).map((f) => [f.properties.site, f.properties.kind]));
  let [site, kind, way, after, piece] = [null, null, 0, 0, 0];
  return (row) => {
    const id = siteOf(row);
    if (id === site) piece++;
    else {
      const own = /^[wg]\d+$/.test(id) ? Number(id.slice(1)) : null;
      if (kinds.get(id) !== kind) [kind, way, after] = [kinds.get(id), 0, 0];
      [way, after] = own === null ? [way, after + 1] : [own, 0];
      [site, piece] = [id, 0];
    }
    return sortable(KINDS.indexOf(kind), 1) + sortable(way, 7) + sortable(after, 2) + sortable(piece, 2) + (kind === "gated" ? "" : `|${id}.${piece}`);
  };
}

/**
 * The biggest first, as the file has them; those equal to the meter by id, not as the file has them. Known by the id
 * alone: a build can measure the same climb anew.
 */
const biggestFirst = (size) => () => (row) => `${sortable(9_999_999 - row[size], 5)}|${row.id}`;

const EVENT_CLIMBS = "climb-data/event-climbs.json";

const line = (row) => ({ type: "LineString", coordinates: row.line });

/**
 * The layers: `file` under src/, `rows` its list, `geometry` a row's GeoJSON geometry, `places`, which makes what gives
 * each row its place, called in the file's order, and `pick`, for a layer that holds part of its file, which makes the
 * test of a row. The closed sites are two layers because gated communities are
 * drawn only from zoom 14 and the rest from zoom 10 (lib/restrictedSites.ts); the climbs because Category 5, most of
 * them, shows only when a rider asks for it (lib/climbs.ts climbCells). HC and Category 1 are also in a layer of their
 * own, each in its summit's cell alone, for the map zoomed out (lib/climbs.ts CLIMBS_FAR_CELLS). `handKept` is a second
 * file whose rows join the first's: the climbs closed to bikes except at events, which no map build finds.
 */
export const CELL_LAYERS = [
  {
    name: "closed",
    file: "restricted-data/restricted-sites.json",
    rows: (doc) => doc.features,
    geometry: (row) => row.geometry,
    places: sitePlaces,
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
    places: sitePlaces,
    pick: (rows) => {
      const gated = gatedSites(rows);
      return (row) => gated.has(siteOf(row));
    },
  },
  { name: "climbs", file: "climb-data/climbs.json", handKept: EVENT_CLIMBS, rows: (doc) => doc.climbs, geometry: line, places: biggestFirst("r"), pick: () => (row) => row.c !== "5" },
  { name: "climbs-5", file: "climb-data/climbs.json", handKept: EVENT_CLIMBS, rows: (doc) => doc.climbs, geometry: line, places: biggestFirst("r"), pick: () => (row) => row.c === "5" },
  {
    name: "climbs-far",
    file: "climb-data/climbs.json",
    handKept: EVENT_CLIMBS,
    rows: (doc) => doc.climbs,
    geometry: (row) => ({ type: "Point", coordinates: [row.x, row.y] }),
    places: biggestFirst("r"),
    pick: () => (row) => row.c === "HC" || row.c === "1",
  },
  {
    name: "intervals",
    file: "interval-data/intervals.json",
    // The reader is lib/intervals.ts parseIntervals, in the same build. A version it does not read needs a new layer name
    // too: with no signal after an update, the last build's squares are read (sw/swCore.mjs).
    rows: (doc) => {
      if (doc.version !== 1) throw new Error(`map cells: intervals.json is version ${doc.version}, not 1`);
      return doc.intervals;
    },
    geometry: line,
    places: biggestFirst("l"),
  },
  {
    name: "food",
    file: "amenity-data/food.json",
    rows: (doc) => doc.points,
    geometry: (row) => ({ type: "Point", coordinates: [row.x, row.y] }),
    places: () => (row) => row.id[0] + sortable(Number(row.id.slice(1)), 7),
  },
];

/** A longitude and latitude in cell units (Web Mercator, as the map draws it). */
function project([lon, lat]) {
  const n = 2 ** CELL_ZOOM;
  const s = Math.sin((lat * Math.PI) / 180);
  const at = [((lon + 180) / 360) * n, (0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI)) * n];
  if (!at.every(Number.isFinite)) throw new Error(`map cells: no usable coordinates in ${lon}, ${lat}`);
  return at;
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
  if (cells.size === 0) throw new Error(`map cells: a ${type} with no usable coordinates`);
  return cells;
}

const byCell = ([a], [b]) => {
  const [ax, ay] = a.split("/").map(Number);
  const [bx, by] = b.split("/").map(Number);
  return ax - bx || ay - by;
};

/**
 * One layer cut up: its row count, and each cell's JSON by "x/y", west to east. A cell is `{at, rows}`: the rows as the
 * source has them, and each one's place (CELL_LAYERS). No two rows share what they are known by.
 */
export function splitLayer(layer, doc) {
  const all = layer.rows(doc);
  const picked = layer.pick?.(all) ?? (() => true);
  const placeOf = layer.places(all);
  const cells = new Map();
  const places = new Set();
  for (const row of all) {
    const at = placeOf(row);
    if (!picked(row)) continue;
    const known = at.slice(at.indexOf("|") + 1);
    if (places.has(known)) throw new Error(`map cells: two rows of ${layer.name} at ${at}`);
    places.add(known);
    const json = JSON.stringify(row);
    for (const key of cellsTouched(layer.geometry(row))) {
      const cell = cells.get(key) ?? { at: [], rows: [] };
      cells.set(key, cell);
      cell.at.push(at);
      cell.rows.push(json);
    }
  }
  const text = ({ at, rows }) => `{"at":${JSON.stringify(at)},"rows":[\n${rows.join(",\n")}\n]}\n`;
  return { count: places.size, cells: new Map([...cells].sort(byCell).map(([key, cell]) => [key, text(cell)])) };
}
